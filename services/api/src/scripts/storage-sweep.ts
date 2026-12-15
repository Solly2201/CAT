/**
 * Finds stored civic images that no report references.
 *
 * A failed insert already removes its own image (routes/civic.ts). What can
 * still leave an orphan is a process that dies between writing the file and
 * inserting the report. This sweep compares the files in each storage scope
 * with the stored names recorded on civic reports.
 *
 * It also counts the opposite fault, a referenced file that does not exist
 * ("missing"), which after a restore means the backup was inconsistent.
 *
 * Dry run by default: it prints what it would delete. Pass --delete to
 * remove orphans. Files younger than the grace period (default 60 minutes,
 * --grace-minutes N) are never touched, so an upload whose report is being
 * inserted right now cannot be removed underneath it.
 *
 *   npm run storage:sweep -w @cap/api                 # report only
 *   npm run storage:sweep -w @cap/api -- --delete     # remove orphans
 */
import { stat } from "node:fs/promises";
import { join, resolve } from "node:path";
import mongoose from "mongoose";
import { env } from "../config/env.js";
import { CivicReport } from "../models/civic-report.js";
import { LocalFileStorage, type StorageScope } from "../services/local-file-storage.js";

const SCOPES: StorageScope[] = ["originals", "masked", "documents"];

const argValue = (name: string): string | undefined => {
  const index = process.argv.indexOf(name);
  return index >= 0 ? process.argv[index + 1] : undefined;
};

async function main() {
  const remove = process.argv.includes("--delete");
  const graceMinutes = Number(argValue("--grace-minutes") ?? 60);
  if (!Number.isFinite(graceMinutes) || graceMinutes < 0) throw new Error("--grace-minutes must be >= 0");
  const cutoff = Date.now() - graceMinutes * 60_000;

  await mongoose.connect(env.MONGODB_URI);
  const referenced = new Set<string>();
  for await (const report of CivicReport.find({}, { media: 1 }).lean().cursor()) {
    for (const entry of report.media ?? []) referenced.add(`${entry.scope}/${entry.storedName}`);
  }

  const storage = new LocalFileStorage();
  const root = resolve(process.cwd(), env.LOCAL_STORAGE_ROOT);
  let orphans = 0;
  let removed = 0;
  const present = new Set<string>();
  for (const scope of SCOPES) {
    for (const name of await storage.list(scope)) {
      present.add(`${scope}/${name}`);
      if (referenced.has(`${scope}/${name}`)) continue;
      const { mtimeMs } = await stat(join(root, scope, name));
      if (mtimeMs > cutoff) continue;
      orphans += 1;
      console.log(`${remove ? "removing" : "orphan"} ${scope}/${name}`);
      if (remove) {
        await storage.remove(scope, name);
        removed += 1;
      }
    }
  }
  let missing = 0;
  for (const key of referenced) {
    if (present.has(key)) continue;
    missing += 1;
    console.log(`missing ${key}`);
  }
  console.log(JSON.stringify({ referenced: referenced.size, missing, orphans, removed, graceMinutes }));
  await mongoose.disconnect();
}

main().catch(async (error) => {
  console.error(error);
  await mongoose.disconnect().catch(() => undefined);
  process.exit(1);
});
