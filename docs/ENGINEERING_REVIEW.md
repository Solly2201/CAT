# Engineering review (engineering-hardening release)

Review of CAT against the twelve domains of the engineering-implementation
guardrails checklist, on branch `engineering/hardening-2026-12` from the
research release `journal-final-2026-12-r4` (`8d6930d`). It covers code,
configuration, tests, dependencies and deployment files, not only documents.

Context that sets the bar: a single-host research prototype; three services
(React web, Node/Express API, Python/FastAPI AI) plus MongoDB; personal data
(accounts, report locations and photos, petition signatures); no payments; no
real users yet; one maintainer. Controls are judged against that, not against
a large production service.

Status words: **Verified** = implemented and checked by a test or measurement
named here; **Implemented** = present in code/config, checked by inspection
only; **Deferred** = deliberately postponed (reason and trigger given);
**N/A** = no use case in this design; **Author action** = needs a person,
institution or policy decision.

Measurements: `docs/PERFORMANCE.md`. Procedures: `docs/OPERATIONS.md`.

## Changes made in this release

| Change | Why | Verified by |
| --- | --- | --- |
| Corpus proxy bounded by `AI_SERVICE_TIMEOUT_MS` (504/503) | a hung AI service held corpus requests open indefinitely | `routes/corpus.test.ts` (3 tests) |
| Failed civic insert deletes its stored image; `storage:sweep` for crash leftovers | a lost race or DB error left an unreferenced citizen photo (the code comment recorded it) | `routes/civic-upload-cleanup.test.ts` (3 tests); sweep run on the restore stack |
| Reviewer role and token version re-read before reading another citizen's report or photo | a demoted or revoked authority could read private reports for up to 15 min | 3 tests in `routes/civic.test.ts` |
| Credential rate limit (20 failures / 15 min / client) | password and verification-token guessing were limited only by the global 100 / 15 min | `routes/auth-rate-limit.test.ts` |
| `POST /api/auth/logout-all` | `tokenVersion` revocation existed but nothing could trigger it | 3 tests in `routes/auth.test.ts` |
| `TRUST_PROXY_HOPS` (default 0) | behind a proxy every client shared one rate-limit key | used by the k6 runs (per-client limits observed) |
| API readiness reports the AI service without gating; AI `/health` `degraded` state | readiness did not show an AI outage; AI health said `ok` while running on the rule fallback | `app.test.ts`, 2 tests in `test_modular_routing.py` |
| Safety inference/timeout/failure counters in `/health` | fallbacks were only visible in logs | `test_modular_routing.py`; read during load tests |
| **`OMP_NUM_THREADS`/`MKL_NUM_THREADS` = 2 for the AI container** | **under load, PyTorch oversubscribed the CPU and 76% of uncached safety inferences timed out into the rule fallback** | k6 before/after (0 timeouts); C7 decisions identical (825/825) |
| **AI admission control: 4 concurrent legal/search computations, 10 s queue, then 503 naming 112** | **with the thread fix alone, 60-73% of uncached safety inferences still fell back at 120-200 clients** | k6 spike/stress/soak: 0 timeouts, 0 rejections; 2 tests |
| Malformed/oversized JSON -> 400/413 (logger before body parser; handler cannot throw) | a live probe got 500 with an HTML stack trace | 2 tests in `app.test.ts`; live re-probe |
| Web legal errors name 112; legal request timeout 20 s | an unanswered question was not safety-screened; client gave up before the server's queue limit | web test |
| Unused `node-cron` dependency removed | dependency surface | `npm audit`, CI |
| Redis removed (service, image, env) | no code used it | compose config, CI |
| Compose limits, `no-new-privileges`, `cap_drop` (API); production override | no resource bounds; dev defaults could reach production | `docker compose config`; stack runs under the limits |
| Web server security headers | static shell had none | `curl -I` on the web container |
| `ops/backup.sh`, `ops/restore.sh` | no backup procedure existed | restore test (section 12) |
| `scripts/check_artifacts.py` | no pre-start check that index, encoders and head belong together | run on the deployed artifacts (exit 0) and with a stale limit (exit 2) |
| Windows-flaky cache test sleep 10 ms -> 50 ms | monotonic clock resolution 15.6 ms on Windows | AI suite passes locally |

Research parity: with the hardened code, the modular pipeline produced the
same route, reason, decision and displayed excerpts for all 825 C7 items as
the recorded r4 run, with bit-identical classifier scores; the same holds
with two PyTorch threads.

## Matrix

### 1. API design, endpoints, protocols, integrations

| Control | Status | Evidence / rationale |
| --- | --- | --- |
| Schemas, validation, error format, status codes | Verified | Zod contracts in `packages/contracts`, shared by web and API; `ZodError` -> 400; 343+ API tests |
| Pagination | Verified | `limit`/`offset` with bounds on report, queue and petition lists (tests reject out-of-range) |
| Server-side authN/authZ | Verified | `requireAuth`, `requireRole`, `requireFreshRole`; ownership checks return 404 to avoid disclosure |
| API versioning | Deferred | one first-party client deployed with the API from one repository; trigger: a second client or a public API. `/api/v1` aliasing is the planned route |
| Webhooks | N/A | none sent or received |
| Protocol choice (HTTP/JSON, no gRPC) | Implemented | three services, low call rate; HTTP/JSON is enough |
| HTTP/2-3 | Deferred | belongs to the TLS reverse proxy (author deployment) |
| Real-time | N/A | Socket.IO emits only a handshake; no feature depends on it |
| Downstream timeouts | Verified | legal and corpus proxies 15 s; AI health probe 2 s; safety inference 2 s |

### 2. Security, identity and AI safety

| Control | Status | Evidence / rationale |
| --- | --- | --- |
| Rate limiting | Verified | global 100/15 min; legal 60; report creation 20; credentials 20 failures; workflow, petitions and signatures own limits; per-client behind a proxy with `TRUST_PROXY_HOPS` |
| JWT lifecycle | Verified | HS256, 15 min access / 7 d refresh, issuer + distinct audiences; refresh re-reads role and version; `logout-all` revokes |
| Stale role | Verified | privileged writes and cross-user civic reads re-read role and version; citizen-only stateless routes accept a claim for up to 15 min (harmless: citizen is the lowest role) |
| Refresh-token rotation with reuse detection | Deferred | refresh tokens are stateless and reusable until expiry or `logout-all`; trigger: real users. Needs a token store |
| Tokens in browser storage (not httpOnly cookies) | Implemented, risk accepted | bearer tokens avoid CSRF entirely; XSS exposure mitigated by React escaping, no `dangerouslySetInnerHTML`, CSP from helmet on the API |
| CSRF | N/A | no cookie authentication |
| CORS | Verified | single configured origin; wildcard rejected in production (`env.test.ts`) |
| XSS | Implemented | React escaping; no raw HTML sinks (grep); API sends helmet CSP |
| Injection (NoSQL) | Verified | Zod-typed inputs; ObjectId validation; petition search regex-escaped; live probes with operator objects in body and query answered 400 |
| SSRF | N/A | no user-supplied URL is fetched (`profilePhotoUrl` is stored, never fetched) |
| Uploads | Verified | 5 MB, one file, MIME allow-list, magic-byte check, re-encode without metadata, generated names, path-confinement on read; disguised executable and SVG rejected (415) in tests and live |
| Secrets | Verified | none in the repository (`.env` ignored); production refuses the placeholder JWT secret; no secrets in images (build args checked) |
| Sensitive logging | Verified | API logs id, method, path; AI has no access log; question text never logged (test) |
| Prompt injection | N/A in the generative sense | no generative model and no tool use; the classifier and retrieval read untrusted text but can only pick fixed messages or verbatim excerpts |
| TLS | Author action | terminates at the deployment reverse proxy |
| Encryption at rest | Deferred | disk encryption is a host decision; backups must be encrypted (OPERATIONS section 4) |
| WAF / DDoS | Deferred | rate limits only; trigger: public exposure |
| Dependency and image scanning | Verified | `npm audit` 0, `pip-audit` 0; Trivy results in section 9 |
| Audit trail | Implemented | civic status history and petition responses record actor and time |
| Data minimisation | Implemented | EXIF/XMP stripped, identifiers masked in public text, AI service stores nothing |

### 3. Architecture and traffic routing

| Control | Status | Evidence / rationale |
| --- | --- | --- |
| Modular monolith + one AI service | Implemented | the AI boundary exists because the models are Python; no further split is justified |
| Internal services not exposed | Verified | production override publishes no MongoDB or AI port; dev ports bind 127.0.0.1 |
| Reverse proxy / gateway / service discovery / load balancing | N/A | single instance per service; the TLS proxy is the only gateway needed |
| Failure isolation | Verified | AI outage leaves civic and petitions working (readiness does not gate on AI); failure matrix in OPERATIONS |

### 4. Timeouts, retries, idempotency, resilience

| Control | Status | Evidence / rationale |
| --- | --- | --- |
| Explicit timeouts | Verified | see 1; web client 10 s |
| Retries | Implemented | none server-side (no idempotent retry need); the web retries once after token refresh only |
| Idempotency of report creation | Verified | per-citizen fingerprint with a unique index; racing duplicates -> 409 (test and k6) |
| Petition signing | Verified | unique (petition, citizen) index; count by atomic `$inc`; compensation and admin recount |
| Inference admission and cancellation | Verified | bulkhead of 4 concurrent legal/search computations with a 10 s queue and explicit 503; 2 classifier workers, a queued job withdrawn on timeout; thread cap; measured in PERFORMANCE.md |
| Degraded mode | Verified | rule fallback with fixed helpline notice on encoder failure/timeout; analysis of its adequacy in OPERATIONS section 3 |
| Circuit breaker | Deferred | a hung AI costs one 15 s request slot each; trigger: repeated AI hangs in operation |
| Graceful shutdown | Implemented | API stops accepting, closes server and DB with a 10 s backstop; uvicorn drains on SIGTERM (default behaviour) |

### 5. Queues, events, scheduled jobs

| Control | Status | Evidence / rationale |
| --- | --- | --- |
| Message queues / pub-sub / sagas | N/A | no asynchronous cross-service workflow; MongoDB single-document atomicity plus compensation is sufficient |
| Scheduled jobs | Implemented | weekly artifact and currency check by cron (OPERATIONS section 7); the unused `node-cron` dependency was removed |
| Overlap and idempotency | Implemented | the check is read-only |

### 6. Databases, integrity, consistency

| Control | Status | Evidence / rationale |
| --- | --- | --- |
| Constraints and indexes | Verified | unique email, fingerprint, signature pair; 2dsphere location; `init()` awaited before serving |
| Concurrent civic transitions | Verified | conditional `findOneAndUpdate` on expected status/version; k6 races produced exactly one winner (409/422 for losers) |
| Signature consistency | Verified | after all load runs: 11/11 petitions' counts equal their 402 signature rows, 0 duplicates (PERFORMANCE.md) |
| Transactions | Deferred, documented | standalone mongod has no multi-document transactions; compensating writes cover the one two-document operation |
| Migrations | N/A so far | schema additions are additive with defaults; trigger: a breaking schema change |
| Replicas / sharding | N/A | data volume is small |
| Backup and restore | Verified | restore test (section 12) |

### 7. Caching

| Control | Status | Evidence / rationale |
| --- | --- | --- |
| Safety score cache | Verified | in-process, bounded 1,024, TTL 600 s, keyed by model+head+text digest, stores scores not text or decisions (tests) |
| Retrieval caches | Implemented | process-lifetime model and index caches, warmed at start |
| HTTP caching | Implemented | private photos `Cache-Control: private, max-age=300`; static assets by nginx |
| Shared cache / CDN | Deferred | single instance; trigger: multiple instances or static traffic beyond one host |

### 8. Performance, concurrency, memory

| Control | Status | Evidence / rationale |
| --- | --- | --- |
| Load, spike, stress, soak | Verified | k6 on an isolated stack; PERFORMANCE.md |
| Bottleneck optimisation | Verified | thread oversubscription found and fixed |
| Memory and leaks | Verified | 13.5 min soak: AI 556 -> 563 MB, API 155 -> 162 MB, MongoDB flat |
| Autoscaling | N/A | single host |

### 9. Containers and infrastructure

| Control | Status | Evidence / rationale |
| --- | --- | --- |
| Minimal images, non-root | Verified | API on alpine as `app`; AI as UID 65532; Mongo via `setpriv` not gosu; web nginx master runs as root (stock image), workers unprivileged |
| Resource limits | Verified | AI 2 GB/4 CPU, Mongo 1 GB, API 512 MB/2 CPU, web 128 MB |
| Least privilege | Implemented | `no-new-privileges` on all; `cap_drop: ALL` on API and AI |
| Image scanning | Verified, residual risk | Trivy HIGH+CRITICAL: API 0, web 0; AI 47 Debian packages without upstream fix + 1 vendored setuptools (not reachable); MongoDB 11 in upstream-bundled tools. Rebuild images regularly |
| Environment separation | Implemented | dev, CI, perf (`-p catperf`) and production override |
| Kubernetes, Terraform, Helm, multi-region | N/A | one host; compose is the deployment description |

### 10. CI/CD and dependencies

| Control | Status | Evidence / rationale |
| --- | --- | --- |
| CI gates | Verified | typecheck, unit tests (API, web, AI), MongoDB integration, image builds on every push to main and research/feature/engineering branches |
| Container integration | Verified | `integration.yml` (on demand/weekly) downloads released encoders, checks hashes, exercises modular routing |
| Lockfiles and audits | Verified | `package-lock.json`, pinned Python requirements; audits clean |
| Releases | Implemented | research tags stay frozen; engineering release `engineering-2026-12-e1` |
| Rollback | Implemented | redeploy the previous tag; artifacts rollback in OPERATIONS section 5 |
| Canary / blue-green / feature flags | N/A | single instance; `SAFETY_ROUTING_MODE` is the only behavioural switch |

### 11. Health, observability, SLOs

| Control | Status | Evidence / rationale |
| --- | --- | --- |
| Liveness vs readiness | Verified | see OPERATIONS section 2 |
| Structured logs with request ids | Verified | pino JSON, inbound `x-request-id` honoured (test) |
| Metrics | Implemented | health counters only; no Prometheus. Trigger: real users (then export the counters) |
| Alerting, dashboards, on-call | Author action | no hosted monitoring; requires a named owner |
| SLOs / error budgets | N/A | no service commitment for a prototype |

### 12. Backup, disaster recovery, operations

| Control | Status | Evidence / rationale |
| --- | --- | --- |
| Backups | Verified | `ops/backup.sh` (mongodump archive + uploads tar + SHA-256 manifest) |
| Restore test | Verified | backup 12 s; restore into an isolated project 20 s; all counts, indexes and the uploads digest identical; sign-in and photo served |
| RPO/RTO | Implemented | proposed 24 h RPO (daily backup); measured restore 20 s for 0.7 MB database + 307 MB photos |
| Runbooks | Implemented | `docs/OPERATIONS.md` |
| Off-host encrypted storage, schedule, on-call | Author action | needs the hosting decision |
| Chaos engineering, multi-region | N/A | not justified for a prototype |

## Cross-cutting requirements

| Requirement | Outcome |
| --- | --- |
| Data lifecycle | Retention and deletion policy is an author/institution decision (DPDP Act 2023); technical design in OPERATIONS section 8. Attachment lifecycle: cleanup on failed insert, sweep for crash leftovers |
| Artifact lifecycle | `check_artifacts.py`, copy-verify-rollback procedure; models hash-pinned |
| Statutory currency monitoring | weekly check with a 120-day re-verification limit; manual re-check procedure |
| Failure matrix | OPERATIONS section 3 |
| Deterministic fallback adequacy | kept, treated as an incident when it occurs; CPU sizing keeps it at zero at measured load (OPERATIONS section 3) |
| Environment isolation | dev / CI / perf / production override |
| API compatibility | Deferred versioning (see 1); contracts shared in one repository |
| Frontend resilience | client timeout, single-flight refresh with replay, session-expiry sign-out, submit buttons disabled while pending, server-side duplicate detection; request cancellation on navigation not implemented (low impact: reads only) |
| Accessibility and responsiveness | static check: every form control labelled, `lang` set, images have `alt`, responsive viewport and Tailwind breakpoints. A screen-reader and keyboard audit with users is an author action |
| Storage abstraction | `LocalFileStorage` behind save/read/remove/list; an S3 adapter needs only those four methods |
| Cost and capacity | single 4 vCPU / 8 GB host; no paid dependency; capacity in PERFORMANCE.md |

## Deliberately not added

Kubernetes, Kafka/RabbitMQ, extra microservices, an API gateway, Redis,
sharding, read replicas, sagas, multi-region and a monitoring platform: none
has a requirement at this scale, and each adds operational work for one
maintainer. Each row above names the trigger that would change that.
