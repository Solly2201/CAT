import { Schema, model, type Types } from "mongoose";

// One sign-in on one device: a refresh-token *family*.
//
// Each refresh rotates the family's token: the presented token's id must
// match `tokenHash`, and is replaced by a new one in a single conditional
// update. A token that no longer matches was already used, so presenting
// it again means a copy exists somewhere else (theft or replay) and the
// whole family is revoked. The one exception is `previousTokenHash`
// within a short grace window, which is two browser tabs refreshing at
// the same moment, not an attack (see services/refresh-sessions.ts).
//
// Only SHA-256 hashes of random token ids are stored, never a usable
// token, and no IP address or user agent: the collection holds the
// minimum needed to rotate and revoke. MongoDB's TTL monitor deletes a
// family once its absolute lifetime ends, revoked or not.

export const refreshSessionRevocationReasons = ["logout", "logout_all", "reuse", "account"] as const;
export type RefreshSessionRevocationReason = (typeof refreshSessionRevocationReasons)[number];

export type RefreshSessionDocument = {
  _id: Types.ObjectId;
  userId: Types.ObjectId;
  tokenHash: string;
  previousTokenHash?: string;
  rotatedAt?: Date;
  /** Absolute end of the session; refresh never extends it. */
  expiresAt: Date;
  revokedAt?: Date;
  revokedReason?: RefreshSessionRevocationReason;
  createdAt: Date;
  updatedAt: Date;
};

const refreshSessionSchema = new Schema<RefreshSessionDocument>(
  {
    userId: { type: Schema.Types.ObjectId, ref: "User", required: true, index: true },
    tokenHash: { type: String, required: true },
    previousTokenHash: { type: String },
    rotatedAt: { type: Date },
    expiresAt: { type: Date, required: true },
    revokedAt: { type: Date },
    revokedReason: { type: String, enum: [...refreshSessionRevocationReasons] }
  },
  { timestamps: true }
);

refreshSessionSchema.index({ expiresAt: 1 }, { expireAfterSeconds: 0 });

export const RefreshSession = model<RefreshSessionDocument>("RefreshSession", refreshSessionSchema);
