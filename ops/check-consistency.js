// Cross-collection consistency of a CAT database (mongosh script).
//
//   mongosh cap ops/check-consistency.js            # report
//   RECOUNT=1 mongosh cap ops/check-consistency.js  # also repair counts
//
// Used after a restore (ops/restore.sh) and in restore drills. References
// that point at nothing mean the backup was not a consistent snapshot.
// Petition.signatureCount is a cache of the signature rows written in two
// steps without a transaction, so any snapshot can catch a signature
// whose increment had not happened yet; RECOUNT=1 rebuilds every count
// from the rows, which are the source of truth. Exits 1 on any dangling
// reference, or on a count mismatch left unrepaired.
const recount = (typeof process !== "undefined" && process.env.RECOUNT === "1");

const missing = (from, localField, to) =>
  db.getCollection(from).aggregate([
    { $lookup: { from: to, localField, foreignField: "_id", as: "ref" } },
    { $match: { ref: { $size: 0 } } },
    { $count: "n" }
  ]).toArray()[0]?.n ?? 0;

const countMismatches = () =>
  db.petitions.aggregate([
    { $lookup: { from: "signatures", localField: "_id", foreignField: "petitionId", as: "s" } },
    { $project: { stored: "$signatureCount", rows: { $size: "$s" } } },
    { $match: { $expr: { $ne: ["$stored", "$rows"] } } }
  ]).toArray();

const before = countMismatches();
let repaired = 0;
if (recount) {
  for (const p of before) {
    db.petitions.updateOne({ _id: p._id }, { $set: { signatureCount: p.rows } });
    repaired += 1;
  }
}

const result = {
  users: db.users.countDocuments(),
  reports: db.civicreports.countDocuments(),
  petitions: db.petitions.countDocuments(),
  signatures: db.signatures.countDocuments(),
  signaturesWithoutPetition: missing("signatures", "petitionId", "petitions"),
  signaturesWithoutCitizen: missing("signatures", "citizenId", "users"),
  reportsWithoutReporter: missing("civicreports", "reporterId", "users"),
  petitionsWithoutCreator: missing("petitions", "creatorId", "users"),
  signatureCountMismatches: before.length,
  signatureCountsRepaired: repaired
};
print(JSON.stringify(result));

const dangling = result.signaturesWithoutPetition + result.signaturesWithoutCitizen +
  result.reportsWithoutReporter + result.petitionsWithoutCreator;
if (dangling > 0 || before.length > repaired) quit(1);
