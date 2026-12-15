import { createHash, randomBytes } from "node:crypto";
import { Types } from "mongoose";
import { RefreshSession, type RefreshSessionRevocationReason } from "../models/refresh-session.js";
import { signRefreshToken, type RefreshTokenPayload } from "../lib/jwt.js";

/** A sign-in lasts at most 30 days, however often it is refreshed. */
export const SESSION_LIFETIME_MS = 30 * 24 * 60 * 60 * 1000;
/** Each refresh token is valid for 7 days, capped by the session's end. */
export const REFRESH_TOKEN_LIFETIME_MS = 7 * 24 * 60 * 60 * 1000;
/**
 * How long the token just replaced is still accepted. Two tabs share one
 * stored token and can both refresh in the same instant; the loser must
 * not look like a thief. Within the window it gets an access token but no
 * new refresh token, so the family never forks.
 */
export const ROTATION_GRACE_MS = 20_000;

const newTokenId = () => randomBytes(32).toString("base64url");
export const hashTokenId = (tokenId: string) => createHash("sha256").update(tokenId).digest("hex");

const mint = (userId: string, ver: number, family: string, tokenId: string, sessionEnd: Date, now: Date) => {
  const remainingMs = Math.min(REFRESH_TOKEN_LIFETIME_MS, sessionEnd.getTime() - now.getTime());
  return signRefreshToken({ sub: userId, ver, fam: family, jti: tokenId }, Math.max(1, Math.floor(remainingMs / 1000)));
};

/** Opens a new session family at sign-in and returns its first refresh token. */
export const startSession = async (userId: string, ver: number, now = new Date()): Promise<string> => {
  const family = new Types.ObjectId();
  const tokenId = newTokenId();
  const expiresAt = new Date(now.getTime() + SESSION_LIFETIME_MS);
  await RefreshSession.create({ _id: family, userId, tokenHash: hashTokenId(tokenId), expiresAt });
  return mint(userId, ver, family.toString(), tokenId, expiresAt, now);
};

export type RotationResult =
  | { kind: "rotated"; refreshToken: string }
  | { kind: "grace" }
  | { kind: "reuse" }
  | { kind: "invalid" };

/**
 * Exchanges the presented refresh token for its successor.
 *
 * The swap is one conditional findOneAndUpdate, so of two concurrent
 * requests with the same token exactly one rotates; the other falls into
 * the grace check. Anything else that fails to match a live family is
 * either expired/revoked (invalid) or an old token of a live family
 * (reuse), which revokes the family.
 */
export const rotateSession = async (
  payload: Pick<RefreshTokenPayload, "sub" | "ver" | "fam" | "jti">,
  now = new Date()
): Promise<RotationResult> => {
  if (!payload.fam || !payload.jti || !Types.ObjectId.isValid(payload.fam) || !Types.ObjectId.isValid(payload.sub)) {
    return { kind: "invalid" };
  }
  const presented = hashTokenId(payload.jti);
  const live = { _id: payload.fam, userId: payload.sub, revokedAt: null, expiresAt: { $gt: now } };
  const nextId = newTokenId();

  const rotated = await RefreshSession.findOneAndUpdate(
    { ...live, tokenHash: presented },
    { $set: { tokenHash: hashTokenId(nextId), previousTokenHash: presented, rotatedAt: now } },
    { new: true }
  ).lean();
  if (rotated) {
    return { kind: "rotated", refreshToken: mint(payload.sub, payload.ver ?? 0, payload.fam, nextId, rotated.expiresAt, now) };
  }

  const session = await RefreshSession.findOne(live).lean();
  if (!session) return { kind: "invalid" };

  if (
    session.previousTokenHash === presented &&
    session.rotatedAt &&
    now.getTime() - new Date(session.rotatedAt).getTime() <= ROTATION_GRACE_MS
  ) {
    return { kind: "grace" };
  }

  await revokeSession(payload.fam, payload.sub, "reuse", now);
  return { kind: "reuse" };
};

/** Ends one session family. Idempotent; unknown or foreign families are ignored. */
export const revokeSession = async (
  family: string,
  userId: string,
  reason: RefreshSessionRevocationReason,
  now = new Date()
): Promise<void> => {
  if (!Types.ObjectId.isValid(family) || !Types.ObjectId.isValid(userId)) return;
  await RefreshSession.updateOne(
    { _id: family, userId, revokedAt: null },
    { $set: { revokedAt: now, revokedReason: reason } }
  );
};

/** Ends every live session family of a user. */
export const revokeAllSessions = async (
  userId: string,
  reason: RefreshSessionRevocationReason,
  now = new Date()
): Promise<number> => {
  if (!Types.ObjectId.isValid(userId)) return 0;
  const result = await RefreshSession.updateMany(
    { userId, revokedAt: null },
    { $set: { revokedAt: now, revokedReason: reason } }
  );
  return result.modifiedCount;
};
