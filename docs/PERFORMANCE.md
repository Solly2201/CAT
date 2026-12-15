# Full-stack performance and reliability measurements

Measured on 15 December 2026 on branch `engineering/hardening-2026-12`.
These are single-machine laptop results for a research prototype. They show
where the system saturates and how it behaves when it does; they are not a
capacity guarantee for any deployment.

## Environment

| Item | Value |
| --- | --- |
| Host | Intel Core i5-11400H (6 cores / 12 threads), 7.7 GB RAM, Windows 11 |
| Containers | Docker Desktop 29.7 (WSL 2 VM: 12 CPUs, 3.9 GB) |
| Stack | isolated compose project `catperf` (`perf/docker-compose.perf.yml`): web, API, AI, MongoDB 7 |
| Limits | AI 4 CPUs / 2 GB, API 2 CPUs / 512 MB, MongoDB 1 GB, web 128 MB |
| AI configuration | modular safety routing, PyTorch backend, 2 intra-op threads, 4 concurrent computations |
| Load generator | k6 (`perf/fullstack.js`) in a container on the same Docker network |
| Data | synthetic accounts, reports, petitions and signatures created by the test |

k6, the services and Docker shared one machine, so absolute numbers are
pessimistic for a dedicated host. Every client carries its own address
through one trusted proxy hop (`TRUST_PROXY_HOPS=1`), so per-client rate
limits apply as they would to a population of citizens.

## Workload

Each virtual user (VU) loops with 0.5 to 1.5 s think time and picks:

| Share | Action | Endpoints |
| --- | --- | --- |
| 40% | legal question (public) | `POST /api/legal/answer` |
| 15% | statute search (public) | `GET /api/corpus/search` |
| 10% | civic report with a 58 KB PNG photo | `POST /api/civic/reports` (multipart) |
| 15% | own reports and one detail | `GET /api/civic/reports/mine`, `/reports/:id` |
| 7% | authority queue and a status transition (all VUs share one authority, so they race) | `GET /api/civic/authority/reports`, `POST .../transitions` |
| 8% | petition list and detail | `GET /api/petitions`, `/petitions/:id` |
| 5% | sign the shared petition | `POST /api/petitions/:id/signatures` |

With `UNIQUE=1` legal questions vary in wording (1,920 variants, more than the
1,024-entry safety score cache), so the safety encoder runs on most questions
instead of answering from cache. All results below use `UNIQUE=1` unless
marked. Expected non-2xx outcomes are not errors: 409 for an already-signed
petition or a racing duplicate, 409/422 for the authority that loses a
transition race, 429 for a rate limit, 503 for admission-control load
shedding. **Unexpected errors** are everything else.

## Results

| Profile | VUs | Duration | Requests | Throughput | Unexpected errors | Safety timeouts (fallback) | Busy 503 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Load | 30 | 3 m 45 s | 7,700 | 32.0 req/s | 0 | 0 of 1,088 inferences | 0 |
| Spike | 10 -> 120 -> 10 | 2 m | 4,404 | 30.6 req/s | 0 | 0 of 970 | 0 |
| Stress | 50 -> 100 -> 200 | 3 m 30 s | 12,435 | 51.7 req/s | 0 | 0 of 1,778 | 0 |
| Soak | 20 | 13 m 30 s | 19,449 | 23.5 req/s | 0 | 0 of 2,881 | 0 |

Latency by endpoint (ms):

| Endpoint | Load p50 / p95 / p99 | Stress (200 VUs) p50 / p95 / p99 | Soak p50 / p95 / p99 |
| --- | --- | --- | --- |
| Legal answer | 57 / 322 / 764 | 1,300 / 4,440 / 5,070 | 47 / 104 / 188 |
| Corpus search | 19 / 99 / 328 | 1,220 / 4,270 / 4,930 | 15 / 39 / 63 |
| Civic report + photo | 6 / 11 / 15 | 7 / 17 / 25 | 6 / 11 / 13 |
| Civic own list | n/a | n/a | 4 / 7 / 9 |
| Authority transition | 6 / 12 / 19 | n/a | 6 / 9 / 14 |
| Petition sign | 4 / 7 / 12 | 5 / 10 / 14 | 4 / 7 / 9 |

(n/a: not separately recorded for that run.) The load row was measured with
the thread fix but before admission control was added; spike, stress and soak
use the final configuration. At the load level the thread fix alone already
gave zero fallbacks, so admission control is not expected to change that row
materially; it was not re-measured.

Resources (peak CPU where 100% = one core; memory in MB):

| Profile | AI CPU peak / median | AI memory | API CPU peak | API memory | MongoDB memory |
| --- | --- | --- | --- | --- | --- |
| Load | 377% / 163% | 500 | 99% | 148 | 403 |
| Spike | 331% / 94% | 520 | 114% | 175 | 405 |
| Stress | 336% / 299% | 569 | 100% | 170 | 404 |
| Soak (first third -> last third) | 269% / 133% | 556 -> 563 | 100% | 155 -> 162 | 263 -> 263 |

The soak showed no memory growth beyond warm-up and no error drift. The
database-backed endpoints stayed in single-digit to low double-digit
milliseconds throughout; **the AI service is the bottleneck**. Above about 30
concurrent VUs, legal and search latency grows (queueing) while every
admitted request still gets the full learned safety screen.

## What the tests found and what changed

1. **Safety fallback under load (PyTorch thread oversubscription).** With
   PyTorch's default thread pool (sized from the host's 12 logical CPUs, not
   the container's 4), 30 concurrent legal-only clients made 1,371 of 1,799
   uncached safety inferences (76%) exceed their 2 s budget, so those messages
   were routed by the deterministic fallback. Throughput was 9.1 legal
   answers/s, median 2.29 s. With `OMP_NUM_THREADS=2`: 0 timeouts, 21.9
   answers/s, median 0.18 s.
2. **Safety fallback at higher load (no admission control).** With the thread
   fix alone, 504 of 693 (spike, 120 VUs) and 1,018 of 1,692 (stress, 200 VUs)
   uncached inferences still timed out, because up to 40 request threads
   competed for 4 CPUs. Bounding concurrent legal/search computations to 4
   (others queue up to 10 s, then 503 with the emergency number) removed the
   timeouts entirely at the same loads (table above) and raised stress
   throughput while lowering legal p95 from 5.8 s to 4.4 s.
3. **Malformed or oversized JSON returned 500 with an HTML stack trace.**
   Fixed (400/413 JSON); see the security checks below.

Research parity for changes 1 and 2: running the sealed C7 set through the
modular pipeline gave identical routes, reasons, decisions, displayed excerpts
and bit-identical safety scores to the recorded r4 run (825/825), both with
the default and with two threads. Admission control wraps the pipeline call
and does not alter it.

## Data integrity after all runs

| Check | Result |
| --- | --- |
| Petition `signatureCount` equals its signature rows | 11/11 petitions (402 signatures) |
| Duplicate (petition, citizen) signatures | 0 |
| Reports moved to UNDER_REVIEW twice by racing authorities | 0 of 5,290 |
| Report status equals the last history entry | 5,290/5,290 |
| Duplicate report fingerprints | 0 |
| Stored photos vs report references | 5,290 files, 5,290 references, 0 orphans (`storage:sweep`); a planted orphan was reported in dry-run and removed with `--delete` |

## Backup and restore

`ops/backup.sh` on the loaded test stack: 12 s, MongoDB archive 0.7 MB,
uploads archive 307 MB, SHA-256 manifest. `ops/restore.sh` into a separate
compose project (`catrestore`, empty database): 20 s including the API
restart. After restore: users 484, reports 5,290, petitions 11, signatures
402 and 13 indexes, identical to the source; the uploads tree digest was
identical; authority sign-in and a restored photo (200, 57,803 bytes) worked.

## Backup consistency under concurrent writes (e2)

Isolated stack with the production configuration (authentication,
least-privilege accounts, web nginx in front of the API; `NODE_ENV`
development only so k6 can verify its synthetic accounts). For 3 m 45 s,
40 k6 users ran the database workload through the web nginx, and a second
writer inserted users, petitions with two-step signatures and reports
directly into MongoDB (9,265 iterations, about 75 writes/s). Eight backups
were taken during the run, alternating without and with the fsync lock,
and each was restored into a scratch MongoDB and checked.

| Backups | Dangling references | Signature count off by one (mid-pair) | Referenced photos missing from archive | Orphan photos in archive |
| --- | --- | --- | --- | --- |
| 4 without lock | 1 backup: a signature whose petition and citizen were not in the dump | 2 of 4 | 0 | 6 to 20 |
| 4 with lock | 0 | 1 of 4 | 0 | 20 to 26 |

The lock paused writes for 2.7 to 4.1 s per backup, mostly mongosh start-up
for the lock and unlock commands; requests waited and none failed (0
unexpected errors of 9,920). Over the whole run, write endpoints had a
median of 5 to 8 ms, a p99 of 1.0 to 1.2 s and a maximum of 1.7 s, the slow
tail being requests that arrived during a lock. A count off by one is a signature inserted before
its count increment, which no snapshot can avoid without a transaction;
`ops/restore.sh` rebuilds the counts (one repaired in the end-to-end
restore, 15 s). Orphans are photos uploaded after the dump and are removed
by `storage:sweep`. The restore script exits 1 when references dangle
(checked with the unlocked backup).

## Security checks (live, isolated stack)

| Probe | Result |
| --- | --- |
| Another citizen reads a report / its photo | 404 / 404 (owner: 200) |
| Citizen calls the authority queue / a transition | 403 / 403 |
| `alg: none` token claiming ADMIN | 401 |
| `{"$gt": ""}` in login fields | 400 |
| `status[$ne]=...` in a query string | 400 |
| Executable bytes uploaded as `image/png` | 415 |
| SVG upload | 415 |
| Encoded traversal as a media id | 404 |
| Malformed JSON / 2 MB body | 400 / 413 after the fix (500 with stack trace before) |
| Foreign `Origin` | CORS allows only the configured web origin |
| Web server headers | `nosniff`, `X-Frame-Options: DENY`, referrer and permissions policies; nginx version hidden |
| `npm audit` (all workspaces) / `pip-audit` | 0 / 0 known vulnerabilities |
| Trivy, HIGH+CRITICAL | API image 0; web image 0; AI image 47 Debian packages without an upstream fix (util-linux family, rebuilt with `apt-get upgrade` each build) and 1 vendored setuptools copy (CVE-2025-47273, package-index download path, not reachable at runtime); MongoDB image 5 after e2 (upstream `mongo:7.0`/`8.0`: 39): mongosh `js-yaml` and Go `x/net` in `mongodump`/`mongorestore`, no fixed upstream release, not reachable (ENGINEERING_REVIEW.md, e2 section) |

These checks are automated and targeted. They are not a penetration test
or a security certification.

## Capacity statement

On this laptop the stack served about 23 to 32 requests per second of the
mixed workload at 20 to 30 concurrent users with sub-second p99 for every
endpoint, and up to about 52 requests per second at 200 users with legal and
search answers queueing to a p95 of about 4.4 s. Every admitted legal
question was screened by the learned safety router. Classifier-only figures
(155 messages/s for ONNX, 57 for PyTorch, in the README) are not full-stack
capacity: a legal answer also runs retrieval.

## Reproducing

```bash
docker compose -p catperf -f docker-compose.yml -f perf/docker-compose.perf.yml up -d --build
docker compose -p catperf exec api node dist/scripts/seed.js
docker run --rm --network catperf_default -v "$PWD/perf:/perf" -w /perf \
  -e PROFILE=load -e USERS=40 -e UNIQUE=1 grafana/k6 run fullstack.js
curl -s localhost:8000/health   # safety counters and admission counts
docker compose -p catperf down -v   # removes the test volumes
```
