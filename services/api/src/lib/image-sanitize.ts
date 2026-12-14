// Image type verification and metadata stripping, with no dependencies.
//
// A phone photo's EXIF block routinely carries GPS coordinates, device
// identity and a timestamp. The citizen chose the location on the report;
// they did not choose to publish where they were standing. So metadata is
// removed BEFORE the file is persisted -- original bytes never reach disk.
//
// Written by hand against the JPEG/PNG containers rather than pulling in
// an image stack: dropping metadata segments needs a container walk, not
// decoding. The trade-off is JPEG and PNG only, which is the allow-list.
//
// One value is carried over: the EXIF Orientation tag. Without it a phone
// photo taken in portrait is displayed on its side, which makes evidence
// harder to read. It is re-emitted as a minimal EXIF block that holds that
// single tag and nothing else (no GPS, device, time or thumbnail).
//
// Deliberately out of scope: face or number-plate masking, any computer
// vision, re-encoding, thumbnails.

export type ImageFormat = "image/jpeg" | "image/png";

const PNG_SIGNATURE = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);

// Identify by magic bytes: a client-supplied Content-Type is a claim, not
// evidence. Storage decisions use this, and a mismatch is rejected upstream.
export const detectImageFormat = (buffer: Buffer): ImageFormat | null => {
  if (buffer.length >= 3 && buffer[0] === 0xff && buffer[1] === 0xd8 && buffer[2] === 0xff) return "image/jpeg";
  if (buffer.length >= 8 && buffer.subarray(0, 8).equals(PNG_SIGNATURE)) return "image/png";
  return null;
};

const EXIF_HEADER = Buffer.from("Exif\0\0", "binary");
const ORIENTATION_TAG = 0x0112;

/** Orientation (1-8) from an APP1 EXIF payload, or null. Never throws. */
export const readExifOrientation = (payload: Buffer): number | null => {
  try {
    if (payload.length < 14 || !payload.subarray(0, 6).equals(EXIF_HEADER)) return null;
    const tiff = payload.subarray(6);
    const order = tiff.toString("binary", 0, 2);
    if (order !== "II" && order !== "MM") return null;
    const le = order === "II";
    const u16 = (o: number) => (le ? tiff.readUInt16LE(o) : tiff.readUInt16BE(o));
    const u32 = (o: number) => (le ? tiff.readUInt32LE(o) : tiff.readUInt32BE(o));
    if (u16(2) !== 42) return null;
    const ifd = u32(4);
    const count = u16(ifd);
    for (let i = 0; i < count; i += 1) {
      const entry = ifd + 2 + i * 12;
      if (entry + 12 > tiff.length) return null;
      if (u16(entry) === ORIENTATION_TAG && u16(entry + 2) === 3) {
        const value = u16(entry + 8);
        return value >= 1 && value <= 8 ? value : null;
      }
    }
    return null;
  } catch {
    return null;
  }
};

/** A complete APP1 segment holding only the Orientation tag (big-endian TIFF). */
export const orientationOnlyApp1 = (orientation: number): Buffer => {
  const tiff = Buffer.alloc(8 + 2 + 12 + 4);
  tiff.write("MM", 0, "binary");
  tiff.writeUInt16BE(42, 2);
  tiff.writeUInt32BE(8, 4); // IFD0 offset
  tiff.writeUInt16BE(1, 8); // one entry
  tiff.writeUInt16BE(ORIENTATION_TAG, 10);
  tiff.writeUInt16BE(3, 12); // SHORT
  tiff.writeUInt32BE(1, 14); // count
  tiff.writeUInt16BE(orientation, 18); // value, left-justified
  tiff.writeUInt32BE(0, 22); // no next IFD
  const payload = Buffer.concat([EXIF_HEADER, tiff]);
  const header = Buffer.from([0xff, 0xe1, 0x00, 0x00]);
  header.writeUInt16BE(payload.length + 2, 2);
  return Buffer.concat([header, payload]);
};

// Rebuild a JPEG without its APPn segments (APP1 EXIF/GPS, APP13 IPTC,
// APP2 ICC/MPF) or COM comments. Structural segments and the entropy-coded
// scan are copied through untouched, so pixels are never re-encoded.
const stripJpegMetadata = (buffer: Buffer): Buffer => {
  const output: Buffer[] = [Buffer.from([0xff, 0xd8])]; // SOI
  let offset = 2;
  let orientation: number | null = null;

  while (offset < buffer.length) {
    if (buffer[offset] !== 0xff) break; // Not a marker boundary: malformed.

    const marker = buffer[offset + 1];
    if (marker === undefined) break;

    // Start of scan: the rest is entropy-coded data, copy verbatim.
    if (marker === 0xda) {
      output.push(buffer.subarray(offset));
      break;
    }

    // Standalone markers carry no length payload.
    if (marker === 0xd8 || (marker >= 0xd0 && marker <= 0xd9) || marker === 0x01) {
      output.push(buffer.subarray(offset, offset + 2));
      offset += 2;
      continue;
    }

    const length = buffer.readUInt16BE(offset + 2);
    if (length < 2 || offset + 2 + length > buffer.length) break; // Malformed: stop.

    const isAppSegment = marker >= 0xe0 && marker <= 0xef;
    const isComment = marker === 0xfe;
    if (marker === 0xe1 && orientation === null) {
      orientation = readExifOrientation(buffer.subarray(offset + 4, offset + 2 + length));
    }
    if (!isAppSegment && !isComment) {
      output.push(buffer.subarray(offset, offset + 2 + length));
    }
    offset += 2 + length;
  }

  // Orientation 1 is the default and needs no tag.
  if (orientation !== null && orientation !== 1) output.splice(1, 0, orientationOnlyApp1(orientation));
  return Buffer.concat(output);
};

// Ancillary PNG chunks that can carry text, timestamps or an embedded
// EXIF block. Critical chunks (IHDR/PLTE/IDAT/IEND) and rendering-
// relevant ones (gAMA, sRGB, ...) are preserved.
const PNG_CHUNKS_TO_DROP = new Set(["tEXt", "zTXt", "iTXt", "eXIf", "tIME"]);

const stripPngMetadata = (buffer: Buffer): Buffer => {
  const output: Buffer[] = [buffer.subarray(0, 8)];
  let offset = 8;

  while (offset + 8 <= buffer.length) {
    const length = buffer.readUInt32BE(offset);
    const type = buffer.toString("ascii", offset + 4, offset + 8);
    const chunkEnd = offset + 12 + length; // length + type + data + CRC
    if (chunkEnd > buffer.length) break; // Malformed: stop.

    if (!PNG_CHUNKS_TO_DROP.has(type)) {
      output.push(buffer.subarray(offset, chunkEnd));
    }
    offset = chunkEnd;
    if (type === "IEND") break;
  }

  return Buffer.concat(output);
};

/**
 * Returns the bytes that are safe to persist, or null when the buffer is
 * not a supported image. Callers must treat null as a rejection.
 */
export const stripImageMetadata = (buffer: Buffer): { format: ImageFormat; bytes: Buffer } | null => {
  const format = detectImageFormat(buffer);
  if (format === null) return null;
  const bytes = format === "image/jpeg" ? stripJpegMetadata(buffer) : stripPngMetadata(buffer);
  return { format, bytes };
};
