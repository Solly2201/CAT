import type { HydratedDocument } from "mongoose";
import { describe, expect, it } from "vitest";
import type { PetitionDocument } from "../models/petition.js";
import { toPetitionSummary, toPublicPetition } from "./petitions.js";

const CREATOR = "65f000000000000000000001";
const OTHER = "65f000000000000000000002";

const petition = {
  id: "65f0000000000000000000aa",
  title: "Fix the drain - call 9876543210",
  description: "Water logs outside block C every monsoon. Mail me at ravi.k@example.org for photos.",
  category: "sanitation",
  status: "OPEN",
  creatorId: CREATOR,
  creatorName: "Ravi K",
  signatureGoal: 100,
  signatureCount: 3,
  history: [],
  createdAt: new Date("2026-01-01T00:00:00Z"),
  updatedAt: new Date("2026-01-01T00:00:00Z")
} as unknown as HydratedDocument<PetitionDocument>;

describe("petition PII masking", () => {
  it("masks contact details for the public and other citizens", () => {
    for (const viewer of [undefined, { role: "CITIZEN" as const, userId: OTHER }]) {
      const out = toPublicPetition(petition, viewer);
      expect(out.title).toBe("Fix the drain - call [phone number removed]");
      expect(out.description).toContain("[email removed]");
      expect(out.description).not.toContain("example.org");
      expect(toPetitionSummary(petition, false, viewer).title).not.toContain("9876543210");
    }
  });

  it("shows the stored text to its author and to staff", () => {
    for (const viewer of [
      { role: "CITIZEN" as const, userId: CREATOR },
      { role: "AUTHORITY" as const, userId: OTHER },
      { role: "ADMIN" as const, userId: OTHER }
    ]) {
      const out = toPublicPetition(petition, viewer);
      expect(out.title).toBe(petition.title);
      expect(out.description).toBe(petition.description);
    }
  });
});
