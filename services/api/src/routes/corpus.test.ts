import request from "supertest";
import { afterEach, describe, expect, it, vi } from "vitest";
import { createApp } from "../app.js";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("corpus proxy", () => {
  it("bounds every upstream call with a timeout signal", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(new Response(JSON.stringify([]), { status: 200 }));

    const response = await request(createApp()).get("/api/corpus/sources");

    expect(response.status).toBe(200);
    const init = fetchSpy.mock.calls[0][1] as RequestInit;
    expect(init.signal).toBeInstanceOf(AbortSignal);
  });

  it("answers 504 when the AI service does not respond in time", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(
      Object.assign(new Error("The operation was aborted due to timeout"), { name: "TimeoutError" })
    );

    const response = await request(createApp()).get("/api/corpus/search?q=bail");

    expect(response.status).toBe(504);
  });

  it("answers 503 when the AI service is unreachable", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("fetch failed"));

    const response = await request(createApp()).get("/api/corpus/sections/bns/103");

    expect(response.status).toBe(503);
  });
});
