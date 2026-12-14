# Operations runbook

Scope: a single-host Docker Compose deployment of CAT, as a supervised
research prototype. Nothing here makes CAT suitable for unsupervised legal or
emergency use; that needs the independent validation listed in the README.

## 1. Environments

| Environment | How it runs | Data |
| --- | --- | --- |
| Development | `docker compose up` or `npm run dev:*` + `uvicorn` | local volumes, seeded demo accounts |
| Test (CI) | `ci.yml` unit/integration jobs, `integration.yml` compose smoke test | throwaway containers |
| Performance test | `docker compose -p catperf -f docker-compose.yml -f perf/docker-compose.perf.yml up -d` | isolated `catperf_*` volumes, synthetic accounts |
| Production | `docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d` behind a TLS reverse proxy | named volumes `mongo_data`, `uploads_data` |

The production override publishes no MongoDB or AI-service port, requires
`JWT_SECRET`, `WEB_ORIGIN`, `MONGODB_URI`, `MONGO_ROOT_USERNAME` and
`MONGO_ROOT_PASSWORD`, and sets `NODE_ENV=production` (the API then refuses
the development JWT secret and a wildcard CORS origin, and
self-registration needs `SMTP_URL`). Set `TRUST_PROXY_HOPS` to the number of
proxies in front of the API. Never point a performance or restore test at
production data.

## 2. Health and signals

| Endpoint | Meaning |
| --- | --- |
| API `GET /health` | liveness: the process is up (never checks dependencies) |
| API `GET /health/ready` | 200 when MongoDB is connected, else 503 `unavailable`; `dependencies.ai` is `up`, `degraded` or `down` and does not gate readiness, so an AI outage does not take civic and petition features down |
| AI `GET /health` | always 200 (liveness); `status: degraded` when retrieval is not resident or a learned safety mode runs on the rule fallback |
| AI `semantic_safety.counters` | process-lifetime `inferences`, `timeouts`, `failures` of the safety encoder |
| AI `semantic_safety.cache` | score-cache size, hits, misses |
| AI `admission` | computations admitted and rejected as busy (load shedding) |

**Fallback rate** = `(timeouts + failures) / (inferences + timeouts + failures)`.
Any sustained non-zero value means some messages were routed by the
deterministic rules, whose emergency detection on the sealed C7 set was much
weaker (21/122 against 116/122). Investigate before accepting more traffic:
usually CPU saturation (section 6). Logs carry request ids, never question
text; the AI service runs without an access log.

There is no hosted monitoring or alerting. A deployment that serves real users
must add an external uptime check on both health endpoints and an alert on the
fallback rate, with a named owner.

## 3. Failure matrix

| Component fails | Effect | Behaviour | Recovery |
| --- | --- | --- | --- |
| MongoDB down | accounts, reports, petitions unavailable | API readiness 503; legal assistant and Learn content still work | restart `mongo`; restore from backup if the volume is lost |
| AI service down or hung | legal assistant and corpus browser unavailable | API answers 503 (unreachable) or 504 (no answer in 15 s); everything else unaffected | restart `ai`; check `/health` warm-up error |
| Safety encoder missing or hash mismatch | learned routing unavailable | rules route every message, a fixed notice naming 112, 108 and 14416 is added, `/health` degraded | restore the release asset (README setup), `scripts/check_artifacts.py`, restart |
| Safety inference slow (> 2 s) | that request only | rule fallback with notice, `timeouts` counter rises | reduce load or add CPU; see section 6 |
| AI service overloaded | legal and search answers slow | at most 4 computations run; others queue up to 10 s, then 503 with Retry-After and the emergency number; `admission.rejected` rises | add CPU, enable ONNX, or raise `AI_MAX_CONCURRENT_REQUESTS` only after re-measuring the fallback rate |
| Retrieval index or model missing | legal answers fail | AI `/health` shows `warmup_error`, degraded | restore `data/index` and models; `scripts/check_artifacts.py` |
| Upload volume lost | report photos unavailable | photo requests 404/500; reports themselves intact | restore uploads from backup |
| Upload succeeded but report insert failed | none | the stored image is deleted in the same request | automatic; `storage:sweep` catches crash leftovers |
| Process crash between image write and insert | orphaned file | none for users | `npm run storage:sweep` (dry run), then `-- --delete` |
| Petition count drift after a crash | displayed count below the signature rows | signatures themselves are exact (unique index) | admin `POST /api/petitions/:id/signatures/recount` |
| SMTP down | new accounts cannot verify | registration still succeeds; verification mail logged as failed | fix SMTP; user requests a new link |

### Is the rule fallback the right degraded mode?

The rules miss most indirect emergencies, so a fallback is not equivalent to
normal service. The alternatives are worse for a citizen in danger: refusing
the request (503) gives no guidance at all, and waiting indefinitely holds the
request past the API's 15 s timeout. The fallback still routes explicit,
immediate danger, and the fixed notice names the emergency numbers on every
fallback answer. CAT therefore keeps the rule fallback, but treats a non-zero
fallback rate as an incident rather than as normal operation, and sizes CPU
so that the measured fallback rate is zero at expected load (section 6). This
is an operational judgement; it changes no routing decision of the evaluated
release.

## 4. Backup and restore

What is backed up: the MongoDB database (accounts, reports, petitions,
signatures) and the upload volume (report photos). Not backed up: the corpus,
index and models, which are rebuilt or downloaded and hash-checked
(section 5); the code, which is in Git.

```bash
# backup (from the repository root, stack running)
ops/backup.sh backups
# production: COMPOSE="docker compose -f docker-compose.yml -f docker-compose.prod.yml" \
#   MONGO_DUMP_URI="mongodb://user:pass@localhost:27017/?authSource=admin" ops/backup.sh backups

# restore (verifies SHA-256 first; restores with --drop; restarts the API)
ops/restore.sh backups <stamp>
```

Backups contain personal data. Encrypt them at rest (for example
`age` or `gpg` before they leave the host), restrict access to the people who
may read the database, and keep them off the application host. Suggested
policy for a pilot: daily backup, 14 daily and 8 weekly copies; RPO 24 hours.
The measured restore time on the test stack is in `docs/PERFORMANCE.md`.
Run a test restore into an isolated project (`-p cat-restore-test`) at least
once a quarter and after any schema change.

## 5. Model, corpus and index lifecycle

The models and index are hash-checked artifacts, not code:

* retrieval encoder `data/models/m12_run2` (`model.safetensors` `d61d077b...0ce801`);
* safety encoder `data/models/cat-safety-e5-small-ft` (hash in `app/safety/semantic_head.json`);
* index `data/index/` (manifest, chunk manifest, BM25, dense vectors).

`python scripts/check_artifacts.py` (from `services/ai/`) verifies that the
index is internally consistent, that its encoder is the promoted one, that the
safety encoder (and ONNX file, if configured) matches the head file, and
reports the age of the currency register. Exit 1 means do not serve this
combination.

**Safe replacement and rollback** (the index is rebuilt in place, so keep the
previous one):

```bash
cd services/ai
cp -a data/index data/index.prev-$(date +%Y%m%d)        # 1. keep the current index
python scripts/ingest_corpus.py                          # 2. rebuild
python scripts/check_artifacts.py                        # 3. verify; on exit 1 go to 5
python -m pytest tests -q                                # 4. regression suite, then restart ai
# 5. rollback: move data/index aside and copy data/index.prev-<date> back, restart ai
```

Model or threshold changes are research changes, not operations: they need a
separate evaluation before they reach the default configuration (see
`docs/PROJECT_STATE.md`).

## 6. Capacity and cost

Measured on one laptop (`docs/PERFORMANCE.md`): the database-backed endpoints
stayed in single-digit to low double-digit milliseconds at every tested
load, and the AI service is the bottleneck. With 4 CPUs, 2 PyTorch threads
and 4 concurrent computations, the stack served about 23 to 32 requests/s of
the mixed workload at 20 to 30 users (legal p95 0.1 to 0.3 s) and about 52
requests/s at 200 users (legal p95 4.4 s), with no safety fallback and no
busy rejection. Two settings keep the safety screen intact under load:

* `OMP_NUM_THREADS`/`MKL_NUM_THREADS` (`AI_TORCH_THREADS`, default 2): without
  it PyTorch oversubscribes the CPU and safety inferences time out into the
  rule fallback.
* `AI_MAX_CONCURRENT_REQUESTS` (default 4) and `AI_QUEUE_TIMEOUT_S` (default
  10): excess requests wait or are refused explicitly instead of degrading.

Change either only after re-running the k6 stress profile and confirming the
fallback rate stays at zero. Scale the AI service vertically (more CPU) or
enable the ONNX backend before adding instances; more than one API instance
needs a shared rate-limit store.

The whole stack fits a single 4 vCPU / 8 GB virtual machine (container limits:
AI 2 GB, MongoDB 1 GB, API 512 MB, web 128 MB; measured peaks 569, 412, 175
and 14 MB). There is no paid dependency: no LLM API, no hosted vector
database, no managed queue.

## 7. Statutory currency

The currency register (`app/ingestion/currency.py`) was verified on
13 December 2026. `check_artifacts.py` exits 2 once it is older than 120
days (`--max-currency-age-days`); run it weekly from cron:

```cron
0 6 * * 1  cd /srv/cat/services/ai && python scripts/check_artifacts.py >/var/log/cat-artifacts.log 2>&1 || echo "CAT artifact check needs attention" | mail -s CAT ops@example.org
```

A re-check is manual and needs a person: for each source in
`docs/LEGAL_SOURCES.md`, compare the India Code page and the Gazette for
amendments since the recorded date; add `in_force` or `pending` entries; and
re-ingest an official consolidation when one is published (section 5).
Automatic scraping is deliberately not used: official consolidations lag
amendments, and a wrong automatic inference is worse than a dated notice.

## 8. Data lifecycle

| Data | Retention today | Deletion |
| --- | --- | --- |
| Accounts | until deleted by an administrator | no self-service deletion yet |
| Civic reports and photos | indefinite | administrator, database level |
| Petitions and signatures | indefinite (public record of support) | administrator, database level |
| Legal questions | not stored (no access log; request log has id, method, path) | nothing to delete |
| Backups | per section 4 policy | expire by rotation |

A retention period, self-service account deletion and an anonymisation rule
for reports of deleted accounts are policy decisions for the operating
institution under the Digital Personal Data Protection Act, 2023. They must
be decided before any real users are admitted; the technical work is small
(delete account, null `reporterId`, keep the anonymised report).
