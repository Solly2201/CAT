import { describe, expect, it } from "vitest";
import { detectImageFormat, readExifOrientation, stripImageMetadata } from "./image-sanitize.js";

// Fixtures are hand-built containers, not real photographs: the
// sanitiser walks structure and never decodes pixels, so a file with a
// known secret in its metadata is a sharper test than a real JPEG.

const GPS_SECRET = "GPS:19.0760N,72.8777E-DEVICE-SERIAL-1234";

const jpegSegment = (marker: number, payload: Buffer) => {
  const header = Buffer.from([0xff, marker, 0x00, 0x00]);
  header.writeUInt16BE(payload.length + 2, 2);
  return Buffer.concat([header, payload]);
};

const buildJpeg = () =>
  Buffer.concat([
    Buffer.from([0xff, 0xd8]), // SOI
    jpegSegment(0xe1, Buffer.concat([Buffer.from("Exif\0\0"), Buffer.from(GPS_SECRET)])), // APP1 EXIF
    jpegSegment(0xfe, Buffer.from("comment: taken at home")), // COM
    jpegSegment(0xdb, Buffer.from([0x00, 0x01, 0x02, 0x03])), // DQT (structural)
    Buffer.from([0xff, 0xda, 0x00, 0x02]), // SOS
    Buffer.from([0x11, 0x22, 0x33, 0x44]), // entropy-coded data
    Buffer.from([0xff, 0xd9]) // EOI
  ]);

const pngChunk = (type: string, data: Buffer) => {
  const length = Buffer.alloc(4);
  length.writeUInt32BE(data.length, 0);
  return Buffer.concat([length, Buffer.from(type, "ascii"), data, Buffer.alloc(4)]);
};

const buildPng = () =>
  Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    pngChunk("IHDR", Buffer.alloc(13)),
    pngChunk("tEXt", Buffer.concat([Buffer.from("Comment\0"), Buffer.from(GPS_SECRET)])),
    pngChunk("eXIf", Buffer.from(GPS_SECRET)),
    pngChunk("IDAT", Buffer.from([0x78, 0x9c, 0x63, 0x00])),
    pngChunk("IEND", Buffer.alloc(0))
  ]);

describe("detectImageFormat", () => {
  it("identifies images by magic bytes, not by a claimed type", () => {
    expect(detectImageFormat(buildJpeg())).toBe("image/jpeg");
    expect(detectImageFormat(buildPng())).toBe("image/png");
  });

  it("rejects anything that is not a supported image", () => {
    expect(detectImageFormat(Buffer.from("#!/bin/sh\nrm -rf /"))).toBeNull();
    expect(detectImageFormat(Buffer.from("GIF89a"))).toBeNull();
    expect(detectImageFormat(Buffer.alloc(0))).toBeNull();
    // A PDF renamed to .jpg with an image/jpeg content type.
    expect(detectImageFormat(Buffer.from("%PDF-1.7"))).toBeNull();
  });
});

describe("stripImageMetadata", () => {
  it("removes EXIF/GPS and comment segments from a JPEG", () => {
    const original = buildJpeg();
    expect(original.includes(GPS_SECRET)).toBe(true);

    const result = stripImageMetadata(original);

    expect(result).not.toBeNull();
    expect(result!.format).toBe("image/jpeg");
    expect(result!.bytes.includes(GPS_SECRET)).toBe(false);
    expect(result!.bytes.includes("comment: taken at home")).toBe(false);
    expect(result!.bytes.length).toBeLessThan(original.length);
  });

  it("keeps the JPEG structurally intact", () => {
    const bytes = stripImageMetadata(buildJpeg())!.bytes;

    // Still starts with SOI and retains the quantisation table and scan.
    expect(bytes.subarray(0, 2).equals(Buffer.from([0xff, 0xd8]))).toBe(true);
    expect(bytes.includes(Buffer.from([0xff, 0xdb]))).toBe(true);
    expect(bytes.includes(Buffer.from([0xff, 0xda]))).toBe(true);
    // The entropy-coded scan data is preserved byte for byte.
    expect(bytes.includes(Buffer.from([0x11, 0x22, 0x33, 0x44]))).toBe(true);
  });

  it("removes text and eXIf chunks from a PNG while keeping image data", () => {
    const original = buildPng();
    expect(original.includes(GPS_SECRET)).toBe(true);

    const result = stripImageMetadata(original);

    expect(result).not.toBeNull();
    expect(result!.format).toBe("image/png");
    expect(result!.bytes.includes(GPS_SECRET)).toBe(false);
    expect(result!.bytes.includes("tEXt")).toBe(false);
    expect(result!.bytes.includes("eXIf")).toBe(false);
    expect(result!.bytes.includes("IHDR")).toBe(true);
    expect(result!.bytes.includes("IDAT")).toBe(true);
    expect(result!.bytes.includes("IEND")).toBe(true);
  });

  it("returns null for a non-image so callers must reject it", () => {
    expect(stripImageMetadata(Buffer.from("<?php system($_GET[0]); ?>"))).toBeNull();
  });

  it("does not hang or throw on truncated input", () => {
    const truncatedJpeg = buildJpeg().subarray(0, 8);
    const truncatedPng = buildPng().subarray(0, 20);

    expect(() => stripImageMetadata(truncatedJpeg)).not.toThrow();
    expect(() => stripImageMetadata(truncatedPng)).not.toThrow();
  });
});

// A real EXIF layout: TIFF header, IFD0 with Orientation plus a GPS-like
// ASCII tag whose value lives in the data area, in either byte order.
const exifWithOrientation = (orientation: number, little: boolean) => {
  const secret = Buffer.from(`${GPS_SECRET}\0`, "ascii");
  const tiff = Buffer.alloc(8 + 2 + 2 * 12 + 4 + secret.length);
  const w16 = (v: number, o: number) => (little ? tiff.writeUInt16LE(v, o) : tiff.writeUInt16BE(v, o));
  const w32 = (v: number, o: number) => (little ? tiff.writeUInt32LE(v, o) : tiff.writeUInt32BE(v, o));
  tiff.write(little ? "II" : "MM", 0, "binary");
  w16(42, 2);
  w32(8, 4);
  w16(2, 8);
  // 0x010f Make (ASCII) pointing at the secret
  w16(0x010f, 10); w16(2, 12); w32(secret.length, 14); w32(8 + 2 + 24 + 4, 18);
  // 0x0112 Orientation (SHORT)
  w16(0x0112, 22); w16(3, 24); w32(1, 26); w16(orientation, 30);
  w32(0, 34);
  secret.copy(tiff, 38);
  return Buffer.concat([Buffer.from("Exif\0\0", "binary"), tiff]);
};

const jpegWithExif = (exif: Buffer) =>
  Buffer.concat([
    Buffer.from([0xff, 0xd8]),
    jpegSegment(0xe1, exif),
    jpegSegment(0xdb, Buffer.from([0x00, 0x01, 0x02, 0x03])),
    Buffer.from([0xff, 0xda, 0x00, 0x02, 0x11, 0x22, 0xff, 0xd9])
  ]);

describe("EXIF orientation", () => {
  for (const little of [true, false]) {
    it(`keeps only the Orientation tag (${little ? "little" : "big"}-endian source)`, () => {
      const exif = exifWithOrientation(6, little);
      expect(readExifOrientation(exif)).toBe(6);
      const out = stripImageMetadata(jpegWithExif(exif))!.bytes;
      expect(out.includes(Buffer.from("GPS:"))).toBe(false);
      expect(out.includes(Buffer.from("DEVICE-SERIAL"))).toBe(false);
      // The rebuilt APP1 is the second segment and carries orientation 6.
      expect(out[2]).toBe(0xff);
      expect(out[3]).toBe(0xe1);
      const len = out.readUInt16BE(4);
      expect(readExifOrientation(out.subarray(6, 4 + len))).toBe(6);
      // Structural segments and scan data are unchanged.
      expect(out.subarray(-8).equals(Buffer.from([0xff, 0xda, 0x00, 0x02, 0x11, 0x22, 0xff, 0xd9]))).toBe(true);
    });
  }

  it("emits no EXIF block for the default orientation", () => {
    const out = stripImageMetadata(jpegWithExif(exifWithOrientation(1, true)))!.bytes;
    expect(out.includes(Buffer.from("Exif"))).toBe(false);
  });

  it("ignores malformed EXIF without throwing", () => {
    expect(readExifOrientation(Buffer.from("Exif\0\0MM\0*\0\0\0\xff", "binary"))).toBeNull();
    const out = stripImageMetadata(jpegWithExif(Buffer.from("Exif\0\0garbage", "binary")))!.bytes;
    expect(out.includes(Buffer.from("garbage"))).toBe(false);
  });
});
