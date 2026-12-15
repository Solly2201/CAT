import request from "supertest";
import bcrypt from "bcrypt";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createApp } from "../app.js";
import { User } from "../models/user.js";
import { signAccessToken, signRefreshToken } from "../lib/jwt.js";
import { hashVerificationToken } from "../lib/email-verification.js";
import { revokeAllSessions, revokeSession, rotateSession, startSession } from "../services/refresh-sessions.js";

vi.mock("../models/user.js", () => ({
  User: {
    exists: vi.fn(),
    create: vi.fn(),
    findOne: vi.fn(),
    findById: vi.fn(),
    updateOne: vi.fn()
  }
}));

// Rotation itself (the conditional swap, grace window and family
// revocation) is enforced by MongoDB and tested against a real server in
// services/refresh-sessions.integration.test.ts. Here the routes' handling
// of each outcome is under test.
vi.mock("../services/refresh-sessions.js", () => ({
  startSession: vi.fn(),
  rotateSession: vi.fn(),
  revokeSession: vi.fn(),
  revokeAllSessions: vi.fn()
}));

const sessions = {
  start: startSession as unknown as ReturnType<typeof vi.fn>,
  rotate: rotateSession as unknown as ReturnType<typeof vi.fn>,
  revoke: revokeSession as unknown as ReturnType<typeof vi.fn>,
  revokeAll: revokeAllSessions as unknown as ReturnType<typeof vi.fn>
};

const FAMILY = "64b7f9c2e1a2b3c4d5e6f7aa";

const userModel = User as unknown as {
  exists: ReturnType<typeof vi.fn>;
  create: ReturnType<typeof vi.fn>;
  findOne: ReturnType<typeof vi.fn>;
  findById: ReturnType<typeof vi.fn>;
  updateOne: ReturnType<typeof vi.fn>;
};

// Mongoose queries are thenable AND chainable -- the routes use both
// "await User.findOne()" and "await User.findOne().select(...)", so the
// stub has to support both shapes.
const query = (value: unknown) => {
  const thenable = Promise.resolve(value) as Promise<unknown> & { select: () => Promise<unknown> };
  thenable.select = () => Promise.resolve(value);
  return thenable;
};

const PASSWORD = "CorrectHorse!2026";
const passwordHash = bcrypt.hashSync(PASSWORD, 4);

type FakeUser = {
  id: string;
  fullName: string;
  email: string;
  passwordHash: string;
  role: string;
  emailVerified: boolean;
  emailVerification?: { tokenHash: string; expiresAt: Date };
  save: ReturnType<typeof vi.fn>;
};

const fakeUser = (overrides: Partial<FakeUser> = {}): FakeUser => ({
  id: "user-1",
  fullName: "Asha Citizen",
  email: "asha@example.com",
  passwordHash,
  role: "CITIZEN",
  emailVerified: true,
  save: vi.fn().mockResolvedValue(undefined),
  ...overrides
});

const validRegistration = {
  fullName: "Asha Citizen",
  email: "Asha@Example.com",
  password: PASSWORD,
  acceptedDisclaimer: true
};

beforeEach(() => {
  vi.clearAllMocks();
  sessions.start.mockImplementation(async (sub: string, ver: number) =>
    signRefreshToken({ sub, ver, fam: FAMILY, jti: "first" })
  );
  sessions.rotate.mockImplementation(async (payload: { sub: string; ver?: number }) => ({
    kind: "rotated",
    refreshToken: signRefreshToken({ sub: payload.sub, ver: payload.ver ?? 0, fam: FAMILY, jti: "next" })
  }));
  sessions.revoke.mockResolvedValue(undefined);
  sessions.revokeAll.mockResolvedValue(1);
});

describe("POST /api/auth/register", () => {
  it("creates an account and issues a verification challenge", async () => {
    userModel.exists.mockResolvedValue(null);
    userModel.create.mockImplementation(async (doc: Partial<FakeUser>) =>
      fakeUser({ ...doc, emailVerified: false })
    );

    const response = await request(createApp()).post("/api/auth/register").send(validRegistration);

    expect(response.status).toBe(201);
    expect(response.body.user.email).toBe("asha@example.com");
    expect(response.body.user.emailVerified).toBe(false);
    expect(response.body.user.passwordHash).toBeUndefined();

    // Outside production the token is handed back so the flow is completable
    // locally -- this project has no mail transport.
    expect(response.body.verification.deliveredVia).toBe("api-response");
    expect(response.body.verification.token).toMatch(/^[0-9a-f]{64}$/);

    // Only the hash is persisted, never the raw token.
    const created = userModel.create.mock.calls[0][0];
    expect(created.emailVerification.tokenHash).toBe(hashVerificationToken(response.body.verification.token));
    expect(created.emailVerification.tokenHash).not.toBe(response.body.verification.token);
    expect(created.emailVerified).toBe(false);
  });

  it("rejects an invalid registration", async () => {
    const response = await request(createApp())
      .post("/api/auth/register")
      .send({ fullName: "A", email: "not-an-email", password: "short", acceptedDisclaimer: false });

    expect(response.status).toBe(400);
    expect(userModel.create).not.toHaveBeenCalled();
  });

  it("rejects a duplicate email", async () => {
    userModel.exists.mockResolvedValue({ _id: "existing" });

    const response = await request(createApp()).post("/api/auth/register").send(validRegistration);

    expect(response.status).toBe(409);
    expect(userModel.create).not.toHaveBeenCalled();
  });
});

describe("POST /api/auth/verify-email", () => {
  it("verifies an account and clears the challenge", async () => {
    const token = "a".repeat(64);
    const user = fakeUser({
      emailVerified: false,
      emailVerification: { tokenHash: hashVerificationToken(token), expiresAt: new Date(Date.now() + 60000) }
    });
    userModel.findOne.mockReturnValue(query(user));

    const response = await request(createApp()).post("/api/auth/verify-email").send({ token });

    expect(response.status).toBe(200);
    expect(response.body.user.emailVerified).toBe(true);
    expect(user.emailVerified).toBe(true);
    expect(user.emailVerification).toBeUndefined();
    expect(user.save).toHaveBeenCalledTimes(1);
    expect(userModel.findOne).toHaveBeenCalledWith({
      "emailVerification.tokenHash": hashVerificationToken(token)
    });
  });

  it("rejects an expired challenge", async () => {
    const token = "b".repeat(64);
    const user = fakeUser({
      emailVerified: false,
      emailVerification: { tokenHash: hashVerificationToken(token), expiresAt: new Date(Date.now() - 60000) }
    });
    userModel.findOne.mockReturnValue(query(user));

    const response = await request(createApp()).post("/api/auth/verify-email").send({ token });

    expect(response.status).toBe(400);
    expect(user.save).not.toHaveBeenCalled();
  });

  it("rejects an unknown token", async () => {
    userModel.findOne.mockReturnValue(query(null));

    const response = await request(createApp()).post("/api/auth/verify-email").send({ token: "c".repeat(64) });

    expect(response.status).toBe(400);
  });
});

describe("POST /api/auth/resend-verification", () => {
  it("issues a fresh challenge for an unverified account", async () => {
    const user = fakeUser({ emailVerified: false });
    userModel.findOne.mockReturnValue(query(user));

    const response = await request(createApp())
      .post("/api/auth/resend-verification")
      .send({ email: "asha@example.com" });

    expect(response.status).toBe(200);
    expect(response.body.verification.token).toMatch(/^[0-9a-f]{64}$/);
    expect(user.save).toHaveBeenCalledTimes(1);
  });

  it("does not reveal whether an address is registered", async () => {
    userModel.findOne.mockReturnValue(query(null));
    const unknown = await request(createApp())
      .post("/api/auth/resend-verification")
      .send({ email: "nobody@example.com" });

    userModel.findOne.mockReturnValue(query(fakeUser({ emailVerified: false })));
    const known = await request(createApp())
      .post("/api/auth/resend-verification")
      .send({ email: "asha@example.com" });

    expect(unknown.status).toBe(200);
    expect(unknown.body.message).toBe(known.body.message);
    expect(unknown.body.verification).toBeUndefined();
  });
});

describe("POST /api/auth/login", () => {
  it("returns a token and the public user for a verified account", async () => {
    userModel.findOne.mockReturnValue(query(fakeUser()));

    const response = await request(createApp())
      .post("/api/auth/login")
      .send({ email: "asha@example.com", password: PASSWORD });

    expect(response.status).toBe(200);
    expect(typeof response.body.token).toBe("string");
    expect(response.body.user).toEqual({
      id: "user-1",
      fullName: "Asha Citizen",
      email: "asha@example.com",
      role: "CITIZEN",
      emailVerified: true
    });
  });

  it("rejects an unverified account with a machine-readable reason", async () => {
    userModel.findOne.mockReturnValue(query(fakeUser({ emailVerified: false })));

    const response = await request(createApp())
      .post("/api/auth/login")
      .send({ email: "asha@example.com", password: PASSWORD });

    expect(response.status).toBe(403);
    expect(response.body.reason).toBe("email_not_verified");
  });

  it("rejects a wrong password", async () => {
    userModel.findOne.mockReturnValue(query(fakeUser()));

    const response = await request(createApp())
      .post("/api/auth/login")
      .send({ email: "asha@example.com", password: "WrongPassword!2026" });

    expect(response.status).toBe(401);
    expect(response.body.token).toBeUndefined();
  });
});

describe("GET /api/auth/me", () => {
  it("rejects an unauthenticated request", async () => {
    const response = await request(createApp()).get("/api/auth/me");

    expect(response.status).toBe(401);
    expect(userModel.findById).not.toHaveBeenCalled();
  });

  it("rejects a malformed token", async () => {
    const response = await request(createApp()).get("/api/auth/me").set("Authorization", "Bearer not-a-jwt");

    expect(response.status).toBe(401);
  });

  it("returns the current user for a valid token", async () => {
    userModel.findById.mockResolvedValue(fakeUser());
    const token = signAccessToken({ sub: "user-1", role: "CITIZEN" });

    const response = await request(createApp()).get("/api/auth/me").set("Authorization", "Bearer " + token);

    expect(response.status).toBe(200);
    expect(response.body.user.id).toBe("user-1");
    expect(userModel.findById).toHaveBeenCalledWith("user-1");
  });
});

describe("POST /api/auth/refresh", () => {
  const refreshFor = (user: FakeUser, ver = 0) => signRefreshToken({ sub: user.id, ver, fam: FAMILY, jti: "current" });

  it("exchanges a valid refresh token for a fresh pair", async () => {
    const user = fakeUser({ id: "64b7f9c2e1a2b3c4d5e6f701" });
    userModel.findById.mockReturnValue(query({ ...user, tokenVersion: 0 }));

    const response = await request(createApp())
      .post("/api/auth/refresh")
      .send({ refreshToken: refreshFor(user) });

    expect(response.status).toBe(200);
    expect(typeof response.body.token).toBe("string");
    expect(typeof response.body.refreshToken).toBe("string");
    expect(response.body.user.email).toBe(user.email);

    // The new access token really works as a bearer credential.
    userModel.findById.mockReturnValue(query(user));
    const me = await request(createApp())
      .get("/api/auth/me")
      .set("Authorization", `Bearer ${response.body.token}`);
    expect(me.status).toBe(200);
  });

  it("rejects an access token presented as a refresh token", async () => {
    const user = fakeUser({ id: "64b7f9c2e1a2b3c4d5e6f701" });
    const accessToken = signAccessToken({ sub: user.id, role: "CITIZEN", ver: 0 });

    const response = await request(createApp())
      .post("/api/auth/refresh")
      .send({ refreshToken: accessToken });

    expect(response.status).toBe(401);
    expect(userModel.findById).not.toHaveBeenCalled();
  });

  it("rejects a refresh token as a bearer credential", async () => {
    const user = fakeUser({ id: "64b7f9c2e1a2b3c4d5e6f701" });

    const response = await request(createApp())
      .get("/api/auth/me")
      .set("Authorization", `Bearer ${refreshFor(user)}`);

    expect(response.status).toBe(401);
  });

  it("rejects a refresh token whose tokenVersion was revoked", async () => {
    const user = fakeUser({ id: "64b7f9c2e1a2b3c4d5e6f701" });
    // Token minted at version 0; account has since been bumped to 1.
    userModel.findById.mockReturnValue(query({ ...user, tokenVersion: 1 }));

    const response = await request(createApp())
      .post("/api/auth/refresh")
      .send({ refreshToken: refreshFor(user, 0) });

    expect(response.status).toBe(401);
  });

  it("carries the STORED role into the new access token after a role change", async () => {
    const user = fakeUser({ id: "64b7f9c2e1a2b3c4d5e6f701", role: "AUTHORITY" });
    userModel.findById.mockReturnValue(query({ ...user, tokenVersion: 0 }));

    const response = await request(createApp())
      .post("/api/auth/refresh")
      .send({ refreshToken: refreshFor(user) });

    expect(response.status).toBe(200);
    const decoded = JSON.parse(Buffer.from(response.body.token.split(".")[1], "base64url").toString());
    expect(decoded.role).toBe("AUTHORITY");
  });

  it("rejects a deleted or unverified account", async () => {
    const user = fakeUser({ id: "64b7f9c2e1a2b3c4d5e6f701" });

    userModel.findById.mockReturnValue(query(null));
    const deleted = await request(createApp())
      .post("/api/auth/refresh")
      .send({ refreshToken: refreshFor(user) });
    expect(deleted.status).toBe(401);

    userModel.findById.mockReturnValue(query({ ...user, tokenVersion: 0, emailVerified: false }));
    const unverified = await request(createApp())
      .post("/api/auth/refresh")
      .send({ refreshToken: refreshFor(user) });
    expect(unverified.status).toBe(401);
  });

  it("rejects garbage", async () => {
    const response = await request(createApp())
      .post("/api/auth/refresh")
      .send({ refreshToken: "not-a-jwt" });

    expect(response.status).toBe(401);
  });

  it("rotates: the presented token is exchanged for its successor", async () => {
    const user = fakeUser({ id: "64b7f9c2e1a2b3c4d5e6f701" });
    userModel.findById.mockReturnValue(query({ ...user, tokenVersion: 2 }));

    const response = await request(createApp())
      .post("/api/auth/refresh")
      .send({ refreshToken: refreshFor(user, 2) });

    expect(response.status).toBe(200);
    expect(sessions.rotate).toHaveBeenCalledWith(
      expect.objectContaining({ sub: user.id, ver: 2, fam: FAMILY, jti: "current" })
    );
    const decoded = JSON.parse(Buffer.from(response.body.refreshToken.split(".")[1], "base64url").toString());
    expect(decoded.jti).toBe("next");
  });

  it("answers a concurrent refresh in the grace window with an access token only", async () => {
    const user = fakeUser({ id: "64b7f9c2e1a2b3c4d5e6f701" });
    userModel.findById.mockReturnValue(query({ ...user, tokenVersion: 0 }));
    sessions.rotate.mockResolvedValue({ kind: "grace" });

    const response = await request(createApp())
      .post("/api/auth/refresh")
      .send({ refreshToken: refreshFor(user) });

    expect(response.status).toBe(200);
    expect(typeof response.body.token).toBe("string");
    expect(response.body.refreshToken).toBeUndefined();
  });

  it("revokes on reuse and says so", async () => {
    const user = fakeUser({ id: "64b7f9c2e1a2b3c4d5e6f701" });
    userModel.findById.mockReturnValue(query({ ...user, tokenVersion: 0 }));
    sessions.rotate.mockResolvedValue({ kind: "reuse" });

    const response = await request(createApp())
      .post("/api/auth/refresh")
      .send({ refreshToken: refreshFor(user) });

    expect(response.status).toBe(401);
    expect(response.body.reason).toBe("session_revoked");
    expect(response.body.token).toBeUndefined();
  });

  it("rejects a token of an expired or revoked session", async () => {
    const user = fakeUser({ id: "64b7f9c2e1a2b3c4d5e6f701" });
    userModel.findById.mockReturnValue(query({ ...user, tokenVersion: 0 }));
    sessions.rotate.mockResolvedValue({ kind: "invalid" });

    const response = await request(createApp())
      .post("/api/auth/refresh")
      .send({ refreshToken: refreshFor(user) });

    expect(response.status).toBe(401);
  });

  it("rejects a pre-rotation token that names no session", async () => {
    const user = fakeUser({ id: "64b7f9c2e1a2b3c4d5e6f701" });
    userModel.findById.mockReturnValue(query({ ...user, tokenVersion: 0 }));

    const response = await request(createApp())
      .post("/api/auth/refresh")
      .send({ refreshToken: signRefreshToken({ sub: user.id, ver: 0 }) });

    expect(response.status).toBe(401);
    expect(sessions.rotate).not.toHaveBeenCalled();
  });

  it("revokes the session when the account no longer accepts it", async () => {
    const user = fakeUser({ id: "64b7f9c2e1a2b3c4d5e6f701" });
    userModel.findById.mockReturnValue(query({ ...user, tokenVersion: 1 }));

    const response = await request(createApp())
      .post("/api/auth/refresh")
      .send({ refreshToken: refreshFor(user, 0) });

    expect(response.status).toBe(401);
    expect(sessions.revoke).toHaveBeenCalledWith(FAMILY, user.id, "account");
    expect(sessions.rotate).not.toHaveBeenCalled();
  });
});

describe("POST /api/auth/logout", () => {
  it("revokes the presented token's session", async () => {
    const token = signRefreshToken({ sub: "64b7f9c2e1a2b3c4d5e6f701", ver: 0, fam: FAMILY, jti: "x" });

    const response = await request(createApp()).post("/api/auth/logout").send({ refreshToken: token });

    expect(response.status).toBe(204);
    expect(sessions.revoke).toHaveBeenCalledWith(FAMILY, "64b7f9c2e1a2b3c4d5e6f701", "logout");
  });

  it("answers 204 without revealing anything for a bad or missing token", async () => {
    const garbage = await request(createApp()).post("/api/auth/logout").send({ refreshToken: "nope" });
    const missing = await request(createApp()).post("/api/auth/logout").send({});

    expect(garbage.status).toBe(204);
    expect(missing.status).toBe(204);
    expect(sessions.revoke).not.toHaveBeenCalled();
  });
});

describe("login refresh token issuance", () => {
  it("returns a refresh token alongside the access token", async () => {
    const user = fakeUser({ id: "64b7f9c2e1a2b3c4d5e6f701" });
    userModel.findOne.mockReturnValue(query({ ...user, tokenVersion: 0 }));

    const response = await request(createApp())
      .post("/api/auth/login")
      .send({ email: user.email, password: PASSWORD });

    expect(response.status).toBe(200);
    expect(typeof response.body.refreshToken).toBe("string");
    const decoded = JSON.parse(
      Buffer.from(response.body.refreshToken.split(".")[1], "base64url").toString()
    );
    expect(decoded.aud).toBe("cap-refresh");
    expect(sessions.start).toHaveBeenCalledWith(user.id, 0);
    // The refresh token carries no role: the stored role is re-read at
    // refresh time instead of being trusted for seven days.
    expect(decoded.role).toBeUndefined();
  });
});

describe("POST /api/auth/logout-all", () => {
  const userId = "64b7f9c2e1a2b3c4d5e6f7c1";

  it("revokes every session by bumping the token version it was issued under", async () => {
    userModel.updateOne.mockResolvedValue({ matchedCount: 1, modifiedCount: 1 });
    const token = signAccessToken({ sub: userId, role: "CITIZEN", ver: 3 });

    const response = await request(createApp())
      .post("/api/auth/logout-all")
      .set("Authorization", `Bearer ${token}`);

    expect(response.status).toBe(204);
    expect(userModel.updateOne).toHaveBeenCalledWith(
      { _id: userId, tokenVersion: 3 },
      { $inc: { tokenVersion: 1 } }
    );
    expect(sessions.revokeAll).toHaveBeenCalledWith(userId, "logout_all");
  });

  it("rejects a token from an already-revoked session", async () => {
    userModel.updateOne.mockResolvedValue({ matchedCount: 0, modifiedCount: 0 });
    const token = signAccessToken({ sub: userId, role: "CITIZEN", ver: 0 });

    const response = await request(createApp())
      .post("/api/auth/logout-all")
      .set("Authorization", `Bearer ${token}`);

    expect(response.status).toBe(401);
  });

  it("requires authentication", async () => {
    const response = await request(createApp()).post("/api/auth/logout-all");
    expect(response.status).toBe(401);
    expect(userModel.updateOne).not.toHaveBeenCalled();
  });
});
