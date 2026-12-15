import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import mongoose from "mongoose";
import { RefreshSession } from "../models/refresh-session.js";
import { verifyRefreshToken } from "../lib/jwt.js";
import {
  ROTATION_GRACE_MS,
  SESSION_LIFETIME_MS,
  revokeAllSessions,
  revokeSession,
  rotateSession,
  startSession
} from "./refresh-sessions.js";
import { clearCollections, startMongo, stopMongo } from "../test/mongo.js";

/**
 * Refresh-token rotation against a real MongoDB. The guarantees are the
 * conditional update (exactly one winner per token) and the TTL index, and
 * neither exists in a mock.
 */

const userId = () => new mongoose.Types.ObjectId().toString();
const claims = (token: string) => verifyRefreshToken(token);

beforeAll(async () => {
  await startMongo();
}, 120_000);

afterEach(async () => {
  await clearCollections();
});

afterAll(async () => {
  await stopMongo();
});

describe("refresh-token rotation", () => {
  it("rotates once per token and stores only hashes", async () => {
    const user = userId();
    const first = await startSession(user, 0);

    const result = await rotateSession(claims(first));
    expect(result.kind).toBe("rotated");
    const second = result.kind === "rotated" ? result.refreshToken : "";
    expect(claims(second).fam).toBe(claims(first).fam);
    expect(claims(second).jti).not.toBe(claims(first).jti);

    const stored = await RefreshSession.findById(claims(first).fam).lean();
    expect(JSON.stringify(stored)).not.toContain(claims(second).jti!);
    expect(stored?.tokenHash).toMatch(/^[0-9a-f]{64}$/);

    // The successor works in turn.
    expect((await rotateSession(claims(second))).kind).toBe("rotated");
  });

  it("lets exactly one of two concurrent refreshes rotate; the other gets the grace answer", async () => {
    const token = await startSession(userId(), 0);

    const results = await Promise.all([rotateSession(claims(token)), rotateSession(claims(token))]);
    const kinds = results.map((r) => r.kind).sort();

    expect(kinds).toEqual(["grace", "rotated"]);
    const stored = await RefreshSession.findById(claims(token).fam).lean();
    expect(stored?.revokedAt).toBeUndefined();
  });

  it("treats a used token after the grace window as theft and revokes the family", async () => {
    const start = new Date("2026-12-15T10:00:00Z");
    const first = await startSession(userId(), 0, start);
    const rotated = await rotateSession(claims(first), start);
    const second = rotated.kind === "rotated" ? rotated.refreshToken : "";

    const later = new Date(start.getTime() + ROTATION_GRACE_MS + 1_000);
    expect((await rotateSession(claims(first), later)).kind).toBe("reuse");

    // The legitimate holder's current token is dead too: the family is gone.
    expect((await rotateSession(claims(second), later)).kind).toBe("invalid");
    const stored = await RefreshSession.findById(claims(first).fam).lean();
    expect(stored?.revokedReason).toBe("reuse");
  });

  it("detects reuse of a token two generations old even inside the grace window", async () => {
    const first = await startSession(userId(), 0);
    const r1 = await rotateSession(claims(first));
    const second = r1.kind === "rotated" ? r1.refreshToken : "";
    await rotateSession(claims(second));

    expect((await rotateSession(claims(first))).kind).toBe("reuse");
  });

  it("refuses a token whose user id does not own the family", async () => {
    const token = await startSession(userId(), 0);
    const forged = { ...claims(token), sub: userId() };

    expect((await rotateSession(forged)).kind).toBe("invalid");
  });

  it("never extends a session past its absolute lifetime", async () => {
    const start = new Date("2026-12-15T10:00:00Z");
    const token = await startSession(userId(), 0, start);
    const nearEnd = new Date(start.getTime() + SESSION_LIFETIME_MS - 60_000);

    const result = await rotateSession(claims(token), nearEnd);
    expect(result.kind).toBe("rotated");
    // The successor expires with the session, not seven days later.
    const { exp } = claims(result.kind === "rotated" ? result.refreshToken : "") as unknown as { exp: number };
    expect(exp * 1000).toBeLessThanOrEqual(start.getTime() + SESSION_LIFETIME_MS);

    const afterEnd = new Date(start.getTime() + SESSION_LIFETIME_MS + 1);
    expect((await rotateSession(claims(token), afterEnd)).kind).toBe("invalid");
  });

  it("logout revokes one device; logout-all revokes every device of that user only", async () => {
    const user = userId();
    const other = userId();
    const phone = await startSession(user, 0);
    const laptop = await startSession(user, 0);
    const someoneElse = await startSession(other, 0);

    await revokeSession(claims(phone).fam!, user, "logout");
    expect((await rotateSession(claims(phone))).kind).toBe("invalid");
    expect((await rotateSession(claims(laptop))).kind).toBe("rotated");

    // A family cannot be revoked by naming a different user.
    await revokeSession(claims(someoneElse).fam!, user, "logout");
    expect((await rotateSession(claims(someoneElse))).kind).toBe("rotated");

    expect(await revokeAllSessions(user, "logout_all")).toBe(1);
    const live = await RefreshSession.countDocuments({ userId: user, revokedAt: null });
    expect(live).toBe(0);
    expect(await RefreshSession.countDocuments({ userId: other, revokedAt: null })).toBe(1);
  });

  it("has a TTL index so ended sessions are deleted by MongoDB", async () => {
    const indexes = await RefreshSession.collection.indexes();
    const ttl = indexes.find((index) => index.key.expiresAt === 1);
    expect(ttl?.expireAfterSeconds).toBe(0);
  });
});
