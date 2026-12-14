import { describe, expect, it } from "vitest";
import { detectPii, maskPii, verhoeffValid } from "./pii.js";

// Aadhaar-format numbers below are constructed to pass or fail the
// Verhoeff check; none is a real person's number.
const verhoeffDigit = (body: string): string => {
  for (let d = 0; d <= 9; d += 1) if (verhoeffValid(body + d)) return String(d);
  throw new Error("unreachable");
};
const VALID_AADHAAR = "23456789012".replace(/.$/, "") + "1";
const aadhaar = VALID_AADHAAR.slice(0, 11) + verhoeffDigit(VALID_AADHAAR.slice(0, 11));
const invalidAadhaar = aadhaar.slice(0, 11) + String((Number(aadhaar[11]) + 1) % 10);

describe("detectPii", () => {
  it("finds contact details and identifiers", () => {
    const text = `Call me on +91 98765 43210 or 9876543210, mail ravi.k@example.org, Aadhaar ${aadhaar.slice(0, 4)} ${aadhaar.slice(4, 8)} ${aadhaar.slice(8)}, PAN ABCPE1234F, car MH 12 AB 1234, pay ravi@okaxis`;
    expect(detectPii(text).map((m) => m.kind)).toEqual(["phone", "phone", "email", "aadhaar", "pan", "vehicle", "upi"]);
  });

  it("leaves ordinary civic numbers alone", () => {
    const text =
      "Ward 14 has 1200 residents; the road (NH 48) was resurfaced in 2019 for Rs 4500000. Since 12-03-2024 the light at pole 334 is off. Complaint no. 202403150012.";
    expect(detectPii(text)).toEqual([]);
  });

  it("requires a valid Verhoeff checksum for 12-digit numbers", () => {
    expect(detectPii(`id ${aadhaar}`).map((m) => m.kind)).toEqual(["aadhaar"]);
    expect(detectPii(`id ${invalidAadhaar}`)).toEqual([]);
  });

  it("does not treat landline-length or short numbers as mobiles", () => {
    expect(detectPii("Helpline 1800 233 4455 and 112")).toEqual([]);
    expect(detectPii("pin code 400001")).toEqual([]);
  });
});

describe("maskPii", () => {
  it("replaces each identifier with a label and keeps the rest", () => {
    expect(maskPii("Contact 9876543210 about the drain")).toBe("Contact [phone number removed] about the drain");
    expect(maskPii("No personal data here")).toBe("No personal data here");
  });
});
