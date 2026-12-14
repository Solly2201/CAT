import request from "supertest";
import { describe, expect, it, vi } from "vitest";
import { createApp } from "../app.js";

vi.mock("../models/user.js", () => ({
  User: { findOne: vi.fn(() => ({ select: async () => null })) }
}));

describe("credential rate limit", () => {
  it("allows 20 failed sign-ins per window and refuses the 21st", async () => {
    const app = createApp();
    const attempt = () =>
      request(app).post("/api/auth/login").send({ email: "someone@example.com", password: "wrong-password-1" });

    for (let index = 0; index < 20; index += 1) {
      expect((await attempt()).status).toBe(401);
    }
    const blocked = await attempt();
    expect(blocked.status).toBe(429);
    expect(blocked.body.message).toMatch(/Too many attempts/);
  });
});
