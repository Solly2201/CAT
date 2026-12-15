# Data retention, account deletion and anonymisation: implementation plan

Status: **proposal for policy approval** (15 December 2026). Nothing in
this document is implemented yet except where marked *in place*. The
periods below are proposed defaults; each is a decision for the data
fiduciary, and the legal basis (Digital Personal Data Protection Act 2023
and its Rules) should be confirmed by someone qualified to advise on it
before deployment with real users.

## 1. What personal data CAT holds

| Store | Personal data | Purpose | Current lifetime |
| --- | --- | --- | --- |
| `users` | full name, email, bcrypt password hash, role, verification-token hash, disclaimer acceptance time, created/updated times | sign-in, contact for verification | indefinite |
| `refreshsessions` | user id, hashes of random token ids, timestamps (no IP, no device) | keep a sign-in alive, revoke it | *in place:* deleted by MongoDB 30 days after sign-in |
| `civicreports` | reporter id, title and description (free text, may name people), exact location, landmark, photo references, status history (staff ids, notes) | route a civic issue to an authority | indefinite |
| photo files (`uploads` volume) | the photo; EXIF and other metadata stripped on upload (*in place*); faces and number plates are **not** masked | evidence for the report | until the report is deleted; orphans removed by `storage:sweep` |
| `petitions` | creator id and display name, title, description, moderation history | public petition | indefinite |
| `signatures` | petition id, citizen id, time | count support, prevent double signing | indefinite |
| API logs (stdout, Docker `json-file`) | request id, method, path (may contain record ids), status, timing; tokens, cookies and passwords redacted (*in place*); no IP address logged | operations, debugging, security | unbounded: Docker's default log driver has no rotation |
| AI service | nothing stored; questions are processed in memory and the access log is off (*in place*) | n/a | n/a |
| Backups (`ops/backup.sh`) | full copy of all of the above | recovery | as long as the operator keeps the files |

## 2. Decisions needed (proposed defaults)

| # | Decision | Proposed default | Alternatives |
| --- | --- | --- | --- |
| D1 | Unverified accounts | delete 7 days after registration (the verification link expires after 24 hours) | 30 days |
| D2 | Inactive accounts | after 24 months without sign-in, email a notice; delete 30 days later unless the user signs in | no inactivity deletion; 12 months |
| D3 | A deleted citizen's civic reports | **open reports:** keep, detach from the person (reporter replaced by a tombstone id), keep title, description and photo until closed. **Closed reports:** see D4 | delete all of the person's reports, including open ones |
| D4 | Closed civic reports (RESOLVED or REJECTED) | delete photos and free text (title, description, landmark, notes) 12 months after closure; keep category, status, dates and location rounded to about 100 m (3 decimal places) for statistics | keep 24 months; delete the whole report |
| D5 | A deleted citizen's petition signatures | keep the count: replace the citizen id with a fresh random id per signature, so the row no longer identifies anyone | delete the rows and recount (petition support falls) |
| D6 | A deleted citizen's own petitions | open petitions: close them; creator name becomes "Former user" and creator id a tombstone. Text stays public as published | delete the petition and its signatures |
| D7 | Staff ids in civic and petition history | keep while the staff account exists (accountability); on staff account deletion, replace with a tombstone and keep the role | keep the id permanently |
| D8 | API logs | rotate at 10 MB, keep 5 files per container (about a few days at observed volumes); no IP addresses | central logging with 90-day retention (needs a log service) |
| D9 | Backups | 14 daily and 8 weekly copies, encrypted, off the host (the runbook default) | 7 daily only |
| D10 | Requests from people | account deletion in the app (password re-entry); a copy of one's data on request by email until a self-service export exists; grievance contact published in the app | self-service export from the start |

## 3. Implementation plan (after approval)

Each step is small, testable on its own and needs no new infrastructure.
Estimates assume the current codebase and test setup.

1. **Erasure ledger** (`erasures` collection): one row per deleted account
   with a SHA-256 of the user id, the date and the applied policy version.
   Written *before* any deletion, so an interrupted erasure can be resumed,
   and so a restore from an older backup can re-apply every erasure
   recorded since (`ops/restore.sh` runs the ledger after
   `check-consistency.js`). About half a day.
2. **Account deletion** (`DELETE /api/auth/account`, password required,
   rate-limited): ledger row; revoke all sessions; apply D3, D5, D6 to the
   person's records; delete their photos; delete the user document.
   Idempotent, so a retry after a crash finishes the job. Integration tests
   against MongoDB cover each rule and the retry. About two days.
3. **Retention job** (`npm run retention` in the API container, nightly from
   the host's cron, dry run by default like `storage:sweep`): D1, D2
   (needs a `lastActiveAt` field updated at sign-in and refresh, at most
   once a day), D4, staff tombstones (D7). Writes a summary line per run.
   Not run while `ops/backup.sh` holds its lock (schedule them apart). About
   two days.
4. **Log rotation** (D8): `logging` options in `docker-compose.prod.yml`.
   An hour; independent of the other steps.
5. **Backup rotation** (D9): retention in the operator's backup copy job,
   documented in `docs/OPERATIONS.md`. Deleted accounts disappear from
   backups as old copies expire; the ledger covers restores in between.
6. **Disclosure**: privacy notice and registration text state the periods,
   what is kept anonymised, and how to ask for deletion or a copy.
7. **Verification**: an integration suite seeds a person with reports in
   every status, petitions, signatures and photos, deletes the account, and
   asserts that no document or file still contains their id, name or email,
   that petition counts are unchanged (D5) and that the consistency check
   passes. Re-run on a restored backup to prove the ledger re-applies.

## 4. What does not change

Petition counts stay derived from signature rows; refresh sessions keep
their 30-day TTL; the AI service continues to store nothing. Anonymised
records keep no free text, so they cannot carry a name the reporter typed
into a description.

## 5. Known limits

Photos may show faces or number plates until they are deleted (masking is
not built). Rounding locations to about 100 m does not anonymise a report
in a sparsely populated area; for those, deleting the location (D4
alternative) is the safer choice. Anything already copied out of the
system (screenshots, exported lists by authority staff) is outside its
control.
