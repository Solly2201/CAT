import request from "supertest";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createApp } from "../app.js";
import { CivicReport } from "../models/civic-report.js";
import { signAccessToken } from "../lib/jwt.js";

// Kept apart from civic.test.ts: report creation has a per-IP rate limit
// shared by every request in one test file.
const { saveMock, removeMock } = vi.hoisted(() => ({ saveMock: vi.fn(), removeMock: vi.fn() }));

vi.mock("../models/civic-report.js", () => ({
  CivicReport: { create: vi.fn(), find: vi.fn(), findOne: vi.fn() }
}));

vi.mock("../services/local-file-storage.js", () => ({
  LocalFileStorage: class {
    save = saveMock;
    read = vi.fn();
    remove = removeMock;
  }
}));

const reportModel = CivicReport as unknown as {
  create: ReturnType<typeof vi.fn>;
  find: ReturnType<typeof vi.fn>;
  findOne: ReturnType<typeof vi.fn>;
};

const token = signAccessToken({ sub: "64b7f9c2e1a2b3c4d5e6f701", role: "CITIZEN" });

const png = () => {
  const chunk = (type: string, data: Buffer) => {
    const length = Buffer.alloc(4);
    length.writeUInt32BE(data.length, 0);
    return Buffer.concat([length, Buffer.from(type, "ascii"), data, Buffer.alloc(4)]);
  };
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    chunk("IHDR", Buffer.alloc(13)),
    chunk("IDAT", Buffer.from([0x78, 0x9c, 0x63, 0x00])),
    chunk("IEND", Buffer.alloc(0))
  ]);
};

const postWithImage = () =>
  request(createApp())
    .post("/api/civic/reports")
    .set("Authorization", `Bearer ${token}`)
    .field("category", "pothole")
    .field("title", "Deep pothole outside the bus stop")
    .field("description", "A large pothole has been here for weeks and buses swerve around it.")
    .field("latitude", "19.07609")
    .field("longitude", "72.87742")
    .field("acknowledgeDuplicates", "true")
    .attach("image", png(), { filename: "photo.png", contentType: "image/png" });

beforeEach(() => {
  vi.clearAllMocks();
  reportModel.findOne.mockResolvedValue(null);
  saveMock.mockResolvedValue({ scope: "originals", storedName: "generated-name.png" });
  removeMock.mockResolvedValue(undefined);
});

describe("civic upload cleanup", () => {
  it("removes the stored image when the unique index rejects a racing duplicate", async () => {
    reportModel.findOne.mockResolvedValueOnce(null).mockResolvedValueOnce({ id: "64b7f9c2e1a2b3c4d5e6f7aa" });
    reportModel.create.mockRejectedValue(Object.assign(new Error("E11000 duplicate key"), { code: 11000 }));

    const response = await postWithImage();

    expect(response.status).toBe(409);
    expect(saveMock).toHaveBeenCalledTimes(1);
    expect(removeMock).toHaveBeenCalledWith("originals", "generated-name.png");
  });

  it("removes the stored image on an unexpected insert failure", async () => {
    reportModel.create.mockRejectedValue(new Error("write concern timeout"));

    const response = await postWithImage();

    expect(response.status).toBe(500);
    expect(removeMock).toHaveBeenCalledWith("originals", "generated-name.png");
  });

  it("still answers when the cleanup itself fails", async () => {
    reportModel.create.mockRejectedValue(new Error("write concern timeout"));
    removeMock.mockRejectedValue(new Error("EACCES"));

    const response = await postWithImage();

    expect(response.status).toBe(500);
  });
});
