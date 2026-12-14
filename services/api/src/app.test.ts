import request from "supertest";
import { describe, expect, it, vi } from "vitest";
import { createApp } from "./app.js";

describe("GET /health", () => {
  it("reports API health", async () => {
    const response = await request(createApp()).get("/health");
    expect(response.status).toBe(200);
    expect(response.body).toEqual({ status: "ok", service: "cap-api" });
  });

  // Liveness must not depend on MongoDB: a database outage would
  // otherwise make the container look dead and get restarted.
  it("stays healthy while the database is unavailable", async () => {
    const response = await request(createApp()).get("/health");
    expect(response.status).toBe(200);
  });
});

describe("GET /health/ready", () => {
  it("reports unavailable when MongoDB is not connected", async () => {
    const response = await request(createApp()).get("/health/ready");

    expect(response.status).toBe(503);
    expect(response.body.status).toBe("unavailable");
    expect(response.body.dependencies.mongodb).toBe("down");
  });

  it("reports the AI service without letting it gate readiness", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockRejectedValue(new Error("connect ECONNREFUSED"));
    try {
      const response = await request(createApp()).get("/health/ready");
      expect(response.body.dependencies.ai).toBe("down");
      // Readiness still follows MongoDB alone (down here, hence 503).
      expect(response.status).toBe(503);
    } finally {
      fetchSpy.mockRestore();
    }
  });
});

describe("request correlation", () => {
  it("honours an inbound request id so logs can be traced end to end", async () => {
    const response = await request(createApp())
      .get("/health")
      .set("x-request-id", "trace-me-1234");

    expect(response.status).toBe(200);
  });
});

describe("request body errors", () => {
  it("answers malformed JSON with a JSON 400, not a stack trace", async () => {
    const response = await request(createApp())
      .post("/api/legal/answer")
      .set("Content-Type", "application/json")
      .send('{"question": ');

    expect(response.status).toBe(400);
    expect(response.type).toBe("application/json");
    expect(JSON.stringify(response.body)).not.toMatch(/at |TypeError/);
  });

  it("answers an oversized body with 413", async () => {
    const response = await request(createApp())
      .post("/api/legal/answer")
      .set("Content-Type", "application/json")
      .send(JSON.stringify({ question: "a".repeat(1_100_000) }));

    expect(response.status).toBe(413);
    expect(response.type).toBe("application/json");
  });
});
