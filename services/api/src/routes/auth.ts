import { Router } from "express";
import rateLimit from "express-rate-limit";
import bcrypt from "bcrypt";
import {
  loginSchema,
  refreshSchema,
  registerSchema,
  resendVerificationSchema,
  verifyEmailSchema,
  disclaimerVersion
} from "@cap/contracts";
import { User } from "../models/user.js";
import { signAccessToken, verifyRefreshToken } from "../lib/jwt.js";
import { revokeAllSessions, revokeSession, rotateSession, startSession } from "../services/refresh-sessions.js";
import { toPublicUser } from "../lib/users.js";
import { requireAuth } from "../middleware/auth.js";
import { devVerification, hashVerificationToken, issueVerificationToken } from "../lib/email-verification.js";
import { isMailConfigured, sendVerificationEmail } from "../lib/mailer.js";
import { env } from "../config/env.js";

export const authRouter = Router();

// Password guessing and verification-token guessing are the abuse paths
// here, so credential endpoints get a budget far below the global 100 per
// 15 minutes. Successful sign-ins do not count against it, so a citizen
// who mistypes once is not locked out by their later successes.
const credentialRateLimiter = rateLimit({
  windowMs: 15 * 60 * 1000,
  limit: 20,
  skipSuccessfulRequests: true,
  standardHeaders: "draft-8",
  legacyHeaders: false,
  message: { message: "Too many attempts. Please wait a few minutes and try again." }
});

const VERIFICATION_SENT_MESSAGE =
  "Account created. Confirm your email address to finish activating the account.";

// In production the verification token must reach the user by email; with
// no transport configured, registration would create accounts nobody can
// ever activate. Refusing honestly beats a silent dead end. Development
// keeps the token-in-response flow either way.
const productionCannotDeliverMail = () => env.NODE_ENV === "production" && !isMailConfigured();

authRouter.post("/register", credentialRateLimiter, async (request, response, next) => {
  try {
    if (productionCannotDeliverMail()) {
      return response
        .status(503)
        .json({ message: "Self-registration is temporarily unavailable. Please try again later." });
    }

    const input = registerSchema.parse(request.body);
    const existing = await User.exists({ email: input.email.toLowerCase() });
    if (existing) return response.status(409).json({ message: "An account already exists for this email." });

    const issued = issueVerificationToken();
    const user = await User.create({
      fullName: input.fullName,
      email: input.email.toLowerCase(),
      passwordHash: await bcrypt.hash(input.password, 12),
      profilePhotoUrl: input.profilePhotoUrl,
      role: "CITIZEN",
      emailVerified: false,
      emailVerification: { tokenHash: issued.tokenHash, expiresAt: issued.expiresAt },
      disclaimerAcceptance: { version: disclaimerVersion, acceptedAt: new Date() }
    });

    // Best-effort: a mail outage degrades to "use resend later" rather
    // than failing a registration that already created the account.
    if (isMailConfigured()) await sendVerificationEmail(user.email, issued.token);

    const verification = devVerification(issued);
    return response.status(201).json({
      user: toPublicUser(user),
      message: VERIFICATION_SENT_MESSAGE,
      ...(verification ? { verification } : {})
    });
  } catch (error) {
    return next(error);
  }
});

// Completes the verification challenge. Deliberately does not sign the
// user in: verification proves control of the address, login still needs
// the password. Lookup is by token hash only, and an expired challenge is
// rejected without distinguishing itself from an unknown one.
authRouter.post("/verify-email", credentialRateLimiter, async (request, response, next) => {
  try {
    const input = verifyEmailSchema.parse(request.body);
    const user = await User.findOne({
      "emailVerification.tokenHash": hashVerificationToken(input.token)
    }).select("+emailVerification");

    if (!user || !user.emailVerification || user.emailVerification.expiresAt.getTime() < Date.now()) {
      return response
        .status(400)
        .json({ message: "This verification link is invalid or has expired. Request a new one." });
    }

    user.emailVerified = true;
    user.emailVerification = undefined;
    await user.save();

    return response.json({
      user: toPublicUser(user),
      message: "Email verified. You can sign in now."
    });
  } catch (error) {
    return next(error);
  }
});

// Re-issues a verification challenge. Always answers 200 with the same
// message whether or not the address exists, so it cannot be used to
// enumerate accounts.
authRouter.post("/resend-verification", credentialRateLimiter, async (request, response, next) => {
  try {
    const input = resendVerificationSchema.parse(request.body);
    const genericMessage =
      "If that address belongs to an unverified account, a new verification link has been issued.";
    const user = await User.findOne({ email: input.email.toLowerCase() });
    if (!user || user.emailVerified) return response.json({ message: genericMessage });

    const issued = issueVerificationToken();
    user.emailVerification = { tokenHash: issued.tokenHash, expiresAt: issued.expiresAt };
    await user.save();

    if (isMailConfigured()) await sendVerificationEmail(user.email, issued.token);

    const verification = devVerification(issued);
    return response.json({ message: genericMessage, ...(verification ? { verification } : {}) });
  } catch (error) {
    return next(error);
  }
});

authRouter.post("/login", credentialRateLimiter, async (request, response, next) => {
  try {
    const input = loginSchema.parse(request.body);
    const user = await User.findOne({ email: input.email.toLowerCase() }).select("+passwordHash");
    if (!user || !(await bcrypt.compare(input.password, user.passwordHash))) {
      return response.status(401).json({ message: "Email or password is incorrect." });
    }
    if (!user.emailVerified) {
      return response.status(403).json({
        message: "Verify your email before signing in.",
        reason: "email_not_verified"
      });
    }

    return response.json({
      token: signAccessToken({ sub: user.id, role: user.role, ver: user.tokenVersion ?? 0 }),
      refreshToken: await startSession(user.id, user.tokenVersion ?? 0),
      user: toPublicUser(user)
    });
  } catch (error) {
    return next(error);
  }
});

const SESSION_ENDED = { message: "Your session is invalid or has expired." };

// Exchanges a valid refresh token for a fresh access/refresh pair, so a
// session no longer simply ends after fifteen minutes.
//
// Refresh tokens rotate: each is accepted once, and its successor is
// returned (services/refresh-sessions.ts). Presenting an already-used
// token revokes that sign-in's whole family and answers 401 with reason
// "session_revoked", because a second copy of the token exists. Tokens
// issued before rotation existed carry no family and must sign in again.
//
// Every refresh re-reads the account: tokenVersion is compared against
// stored state (so bumping it still revokes the whole session, refresh
// token included), and the new access token carries the *stored* role, so
// a promotion or demotion takes effect at the next refresh rather than
// surviving for the refresh token's seven days. The refresh token's
// distinct audience means an access token cannot be replayed here, nor a
// refresh token used as a bearer credential (see lib/jwt.ts).
authRouter.post("/refresh", async (request, response, next) => {
  try {
    const input = refreshSchema.parse(request.body);

    let payload;
    try {
      payload = verifyRefreshToken(input.refreshToken);
    } catch {
      return response.status(401).json(SESSION_ENDED);
    }
    if (!payload.fam || !payload.jti) return response.status(401).json(SESSION_ENDED);

    const user = await User.findById(payload.sub);
    if (!user || (user.tokenVersion ?? 0) !== (payload.ver ?? 0) || !user.emailVerified) {
      await revokeSession(payload.fam, payload.sub, "account");
      return response.status(401).json(SESSION_ENDED);
    }

    const rotation = await rotateSession(payload);
    if (rotation.kind === "reuse") {
      request.log.warn({ event: "refresh_token_reuse", userId: payload.sub }, "refresh token reused; session revoked");
      return response.status(401).json({ ...SESSION_ENDED, reason: "session_revoked" });
    }
    if (rotation.kind === "invalid") return response.status(401).json(SESSION_ENDED);

    const token = signAccessToken({ sub: user.id, role: user.role, ver: user.tokenVersion ?? 0 });
    // In the grace window the client keeps the refresh token another tab
    // has just stored; returning none keeps the family from forking.
    return response.json(
      rotation.kind === "rotated"
        ? { token, refreshToken: rotation.refreshToken, user: toPublicUser(user) }
        : { token, user: toPublicUser(user) }
    );
  } catch (error) {
    return next(error);
  }
});

/**
 * Signs out this device: revokes the presented refresh token's family.
 * Always 204, so the endpoint reveals nothing about the token; the access
 * token in the browser lapses within 15 minutes and is discarded anyway.
 */
authRouter.post("/logout", async (request, response, next) => {
  try {
    const input = refreshSchema.safeParse(request.body);
    if (input.success) {
      try {
        const payload = verifyRefreshToken(input.data.refreshToken);
        if (payload.fam) await revokeSession(payload.fam, payload.sub, "logout");
      } catch {
        // Expired or forged: nothing to revoke.
      }
    }
    return response.status(204).end();
  } catch (error) {
    return next(error);
  }
});

authRouter.get("/me", requireAuth, async (request, response, next) => {
  try {
    const user = await User.findById(request.auth?.userId);
    if (!user) return response.status(404).json({ message: "User not found." });
    return response.json({ user: toPublicUser(user) });
  } catch (error) {
    return next(error);
  }
});

/**
 * Signs the caller out of every session. Incrementing tokenVersion makes
 * every refresh token already issued fail at /auth/refresh, and every
 * access token fail on privileged routes, which re-read the version.
 * A citizen access token used on a stateless route lapses at its 15-minute
 * expiry. Conditional on the version the token carries, so a token that
 * was itself already revoked cannot bump the counter again.
 */
authRouter.post("/logout-all", requireAuth, async (request, response, next) => {
  try {
    const result = await User.updateOne(
      { _id: request.auth!.userId, tokenVersion: request.auth!.tokenVersion },
      { $inc: { tokenVersion: 1 } }
    );
    if (result.matchedCount === 0) {
      return response.status(401).json(SESSION_ENDED);
    }
    // tokenVersion alone already fails every refresh; marking the families
    // revoked as well keeps the session records truthful.
    await revokeAllSessions(request.auth!.userId, "logout_all");
    return response.status(204).end();
  } catch (error) {
    return next(error);
  }
});
