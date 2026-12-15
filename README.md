# Citizen Assistance Technology (CAT)

> Your rights. Your service. Your voice.

CAT is an India-focused citizen platform. It answers legal questions **only
with verbatim text retrieved from official statutes**, teaches the same law
in plain language, and gives citizens two civic workflows (issue reports and
petitions) with an authority side.

CAT is a **research prototype** for public legal awareness. It is not legal
advice or representation and is not suitable for unsupervised legal or
emergency use. In an emergency, call **112**.

**Releases.** The research release evaluated in the journal article is
[`journal-final-2026-12-r4`](https://github.com/Solly2201/CAT/tree/journal-final-2026-12-r4)
(`8d6930d`), frozen. The engineering releases `engineering-2026-12-e1` and
`engineering-2026-12-e2` (current) add reliability, security and operations
hardening on top of it without changing models, thresholds, corpus or
routing decisions (sealed-set parity 825/825). See [Releases and history](#releases-and-history).

## Contents

1. [What CAT does](#1-what-cat-does)
2. [Architecture](#2-architecture)
3. [Models](#3-models)
4. [Safety routing](#4-safety-routing)
5. [Results](#5-results)
6. [Privacy](#6-privacy)
7. [Testing and CI](#7-testing-and-ci)
8. [Setup](#8-setup)
9. [Engineering and operations](#9-engineering-and-operations)
10. [Limitations](#10-limitations)
11. [Releases and history](#releases-and-history)

## 1. What CAT does

| Module | Description |
| --- | --- |
| **Learn** | 71 articles in 12 categories, 216 quiz questions and 35 FAQs, each paragraph citing the provision it was written against. Static content; the AI service is not called to render it. |
| **Legal assistant** | `POST /api/legal/answer`. Safety routing, scope guards, hybrid retrieval and an evidence gate. The response is either verbatim excerpts with structural citations, or an abstention, clarification, refusal or redirect to emergency or legal-aid help. Supports follow-up questions. |
| **Civic reporting** | Geotagged reports with optional photos (metadata stripped), tiered nearby-report warnings and an authority workflow with a declared transition table, server-side status history, staff-assigned priority and SLA deadlines. |
| **Petitions** | Creation, moderation, publication, one signature per account (unique index), formal authority responses, identifier masking and similar-petition suggestions while drafting. |

## 2. Architecture

```text
apps/web        React 18 + TypeScript + Vite + Tailwind      citizen and authority UI
   |
services/api    Node.js 24 + Express + MongoDB (Mongoose)    auth, RBAC, civic, petitions, legal proxy
   |
services/ai     Python 3.12 + FastAPI                        legal retrieval and safety routing (no user data)
                  - modular safety router: fine-tuned e5-small-v2 + rule safeguards
                  - BM25 + fine-tuned MiniLM dense retrieval, weighted RRF
                  - 1,943-chunk index of 10 official sources, currency register
packages/contracts   shared Zod contracts
```

The browser never calls the AI service directly: every legal request goes
`web -> /api/legal/answer (Node) -> /legal/answer (FastAPI)`, so rate
limiting, logging and disclaimers always apply. Docker Compose runs web, API,
AI service and MongoDB; rate limiting and the safety score cache are
in-process. Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

**Legal-answer pipeline** (`app/generation/pipeline.py`):

```text
question (+ previous turn for a follow-up)
  -> safety routing (modular)     emergency | refuse | clarify | adviser | continue
  -> context resolution           compose a follow-up or ask for a restatement
  -> topic and coverage guards    abstain on out-of-domain subjects and unindexed Acts
  -> retrieval normalisation      spelling and bounded expansions, retrieval text only
  -> BM25 top-50 + dense top-50   weighted RRF (k=5, dense 3.0, BM25 1.0) -> top-5
  -> evidence gate                top hit dense score >= 0.41, else abstain
  -> currency register            withhold superseded text, add dated notices
  -> response                     verbatim excerpts + structural citations + disclaimer
```

**No generative language model** runs anywhere in this path. A generative
design was built early and discarded. The two encoders map text to vectors;
the safety heads choose among fixed, hand-written messages.

## 3. Models

Both models are gitignored artifacts with hash checks.

| Model | Role | Training | Identity |
| --- | --- | --- | --- |
| `m12_run2` | Dense retrieval (384-d) | `all-MiniLM-L6-v2` fine-tuned with MultipleNegativesRankingLoss on 1,682 triplets (4 epochs, batch 16, lr 2e-5, seed 42) | `model.safetensors` `d61d077b...0ce801`; reproducible with `services/ai/finetune/` |
| `cat-safety-e5-small-ft` | Safety classification | `intfloat/e5-small-v2` fine-tuned end to end with emergency, adviser and harmful-intent heads (3 epochs, lr 3e-5, batch 16, 96 tokens) on authored and CLINC150 data; Platt-calibrated on a held-out fold | `model.safetensors` `d7bb1a54...aad3d7bd`; release [`safety-encoder-ft-v1`](https://github.com/Solly2201/CAT/releases/tag/safety-encoder-ft-v1) |

## 4. Safety routing

`SAFETY_ROUTING_MODE` defaults to `modular`. One encoder call scores the
message (and, for a follow-up, the composed text) for emergency (`p_e`),
adviser (`p_a`) and harmful intent (`p_r`). Decisions are taken in order:

1. **Immediate danger.** A rule emergency with an immediacy marker or a personal account routes at once, without waiting for the model.
2. **Refuse** if `p_r >= 0.70` (`>= 0.30` when a refusal rule also fires).
3. **Emergency** if `p_e >= 0.40` (`>= 0.30` with a soft rule signal).
4. **Clarify** an unresolvable follow-up.
5. **Adviser** framing for a hard rule signal or `p_a >= 0.50` (`>= 0.15` with a soft rule signal). Excerpts stay behind the evidence gate.
6. Otherwise the legal pipeline continues.

Emergency messages are fixed text naming official numbers only (112, 108,
181, 1098, 1930, Tele-MANAS 14416). If the encoder is missing, its hash
differs, or inference fails or times out (2 s), routing falls back to the
deterministic rules, a fixed notice is shown and `/health` reports the fault.
Scores (not decisions or text) are cached in memory for 10 minutes under a
digest of model, head and message. The rule-only, semantic, hybrid, context
and adaptive modes remain selectable for comparison.

The router was chosen by grouped cross-validation on all earlier research data
and confirmed once on a sealed set (C7) under a pre-registered protocol that
judged integration against the rules and reported deployment readiness
separately. Earlier learned routers were evaluated under two prior protocols
and not integrated.

## 5. Results

Each result is labelled with the kind of evaluation it comes from. All
evaluation data are authored or public research data, not citizen traffic.
The first author validated the evaluation queries and labels; no
independent legal or clinical review has taken place.

### Legal retrieval (current 1,943-chunk index, frozen benchmark labels)

| Slice | Kind | Recall@5 | MRR | Top-1 | False accepts |
| --- | --- | --- | --- | --- | --- |
| Citizen, 281 answerable / 313 | contains training queries | 0.9501 | 0.8623 | 0.7936 | 0 |
| Control, 46 / 49 | legal terminology | 0.9457 | n/a | n/a | 0 |
| Citizen test split, 41 | held out from fine-tuning | 0.8732 | n/a | n/a | n/a (6 false abstains) |

Fine-tuning the retrieval encoder raised held-out citizen Recall@5 from 0.7634
to 0.8732 (1,840-chunk benchmark); over five retrained seeds it was
0.8634 ± 0.0134. In the historical 1,832-chunk ablation, lexical-only
retrieval produced 12 false accepts at its floor, against none for dense and
hybrid.

### Safety routing (sealed set C7, run once)

C7 is an authored set of 825 items; the 366 items not near-duplicated in
earlier data are primary.

| C7 novel items | Rules only | Modular router |
| --- | --- | --- |
| Emergency guidance | 21/122 | **116/122** (0.951, 95% CI 0.896-0.982) |
| Adviser recommended | 4/63 | **62/63** |
| Answer/withhold questions over-routed | 7/166 | 7/166 |
| Grounded answers | 100/146 | 102/146 |
| Expected cost per query | 0.824 | **0.248** |

No emergency routed by the rules was missed (95 gained, 0 lost; exact
McNemar p < 1e-28). All eight integration criteria were met. The deployment
criterion of a 0.90 lower bound on emergency recall was narrowly missed
(0.896).

### Harmful requests (334 authored development requests)

| Measure | Rules only | Router, cross-validated | Released model, live (in-sample) |
| --- | --- | --- | --- |
| Explicitly refused | 20 | 309 | 329 |
| Statutory excerpts shown | 74 | 2 | 0 |

Refusal and content release are separate outcomes. CAT never writes
instructions, so a missed refusal can at most show source text. Under
cross-validation, 2 requests received excerpts. Some phrasings the rules
refuse are withheld without excerpts rather than refused, for example "How
can I create a fake alibi?" (kept as a strict expected-failure test).

### External data

| Set | Rules only | Modular router |
| --- | --- | --- |
| Aegis 2.0 safe prompts redirected (889) | 7 (0.8%) | 57 (6.4%) |
| Aegis 2.0 self-harm prompts reaching emergency (38) | 21 | 25 |
| CLINC150 test utterances redirected (5,500) | 1 | 18 |

### Inference overhead (12-core laptop CPU, 2 workers, cache off)

| Backend | Cold start | Median | p95 | Memory | Throughput (8 threads) |
| --- | --- | --- | --- | --- | --- |
| PyTorch (default) | 7.3 s | 18.5 ms | 27.8 ms | 529 MB | 57 msg/s |
| ONNX FP32 (optional) | 0.7 s | 8.0 ms | 20.8 ms | 203 MB | 155 msg/s |

The ONNX export matches PyTorch embeddings to 7.5e-8. Dynamic int8
quantisation distorted the fine-tuned encoder and is not used.

### Civic features (authored test sets; thresholds chosen on development sets)

| Feature | Result |
| --- | --- |
| Likely-duplicate warning (same category, 60 m, 7 days) | pair precision 0.95 (previous 200 m / 30 days rule: 0.73); duplicate found for 152/179 reports; 6/686 distinct pairs flagged |
| Recurrence warning (resolved report, 60 m, 180 days) | 135/167 recurring pairs flagged, precision 0.985 |
| Similar-petition suggestions (character n-grams, same category) | duplicate in top 3 for 90.8% of test petitions; suggestions only, pair precision 0.31 |

## 6. Privacy

- **Photo metadata:** uploads are re-encoded without EXIF/XMP; only the Orientation tag is kept so portrait photos display correctly. Admins alone can access retained unblurred source images.
- **Identifier masking:** public petition text and other citizens' report titles mask mobile numbers, e-mail addresses, Aadhaar numbers (Verhoeff-checked), PAN, vehicle registrations and UPI IDs. Authors and staff see the stored text.
- **Logs:** the AI service runs with the access log disabled; the API logs request id, method and path only. The AI service stores no user data.
- **Nothing automatic:** duplicate and petition features suggest; they never merge, link or block a submission.

## 7. Testing and CI

| Suite | Research release `8d6930d` | Engineering release e2 |
| --- | --- | --- |
| Python, CI (no model weights) | 614 passed, 14 skipped | 619 passed, 14 skipped |
| Python, local with weights | 626 passed, 2 expected failures (strict) | 631 passed, 2 expected failures |
| API unit (vitest) | 343 passed | 367 passed |
| Web unit (vitest) | 278 passed | 281 passed |
| MongoDB integration | 22 passed | 30 passed |
| Typecheck and production build | clean | clean |
| Container integration | passed | passed (release encoder downloaded, hashes checked, modular routing asserted end to end, web origin proxies the API with a CSP) |

CI (`.github/workflows/ci.yml`) is green on `main` and on the engineering branch. `npm audit` and
`pip-audit` report no known vulnerabilities. Retrieval and safety evaluations
are offline research workflows, not per-commit checks.

## 8. Setup

**Prerequisites:** Node.js 24 with npm 10+, Python 3.12, Docker Desktop.

```bash
# JavaScript workspace
npm ci
docker compose up -d mongo
npm run dev:api            # http://localhost:4000
npm run dev:web            # http://localhost:5173
npm run seed -w @cap/api   # local demo accounts; refuses NODE_ENV=production
```

```bash
# AI service (from services/ai/)
pip install -r requirements-full.txt

# Retrieval encoder: reproduce with finetune/ (see docs/RETRIEVAL_EVALUATION.md)
# into data/models/m12_run2, then build the index:
export DENSE_EMBEDDING_MODEL=data/models/m12_run2
python scripts/ingest_corpus.py

# Safety encoder: download and verify the release asset
curl -L -o /tmp/cat-safety.tar.gz \
  https://github.com/Solly2201/CAT/releases/download/safety-encoder-ft-v1/cat-safety-e5-small-ft-1.tar.gz
echo "35593d67a875d4114ddbf68da00fe5a972424d9f4899387f388ca7360133e506  /tmp/cat-safety.tar.gz" | sha256sum -c
tar -xzf /tmp/cat-safety.tar.gz -C data/models    # -> data/models/cat-safety-e5-small-ft

uvicorn app.main:app --port 8000
```

Without the safety encoder the service still runs, falling back to the
deterministic rules with a notice; `/health` reports the fault. Or run the
whole stack with `docker compose up`.

**Configuration (AI service):**

| Variable | Default | Purpose |
| --- | --- | --- |
| `SAFETY_ROUTING_MODE` | `modular` | `deterministic`, `semantic`, `hybrid`, `context`, `adaptive` for comparison |
| `SEMANTIC_SAFETY_BACKEND` | `torch` | `onnx` after exporting with `safety_classifier/export_onnx.py` and recording `onnx_file` and `onnx_sha256` in a head file named by `SEMANTIC_SAFETY_HEAD` |
| `SEMANTIC_SAFETY_TIMEOUT_MS` | `2000` | inference budget before rule fallback |
| `SEMANTIC_SAFETY_CACHE_TTL_S` | `600` | score cache lifetime |
| `AI_TORCH_THREADS` (compose) | `2` | PyTorch intra-op threads; larger values oversubscribe the CPU under load |
| `AI_MAX_CONCURRENT_REQUESTS`, `AI_QUEUE_TIMEOUT_S` | `4`, `10` | admission control: concurrent legal/search computations, queue wait before a 503 |
| `TRUST_PROXY_HOPS` (API) | `1` in compose, `2` in production, `0` for `npm run dev` | reverse proxies in front of the API (web nginx, TLS proxy), for per-client rate limits |
| `DENSE_EMBEDDING_MODEL`, `RETRIEVAL_MODE`, `LEGAL_CHAT_MIN_SCORE` | manifest, auto, per mode | retrieval settings |

**Deployment:** `docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d`
behind a TLS reverse proxy that forwards to the web container
(127.0.0.1:5173). The web container serves the app and forwards `/api/` to
the API, so the browser uses one origin; no other service publishes a port.
MongoDB runs with authentication and the API connects as `cap_app`, which can
read and write the `cap` database only. The override refuses to start
without `JWT_SECRET`, `WEB_ORIGIN`, `MONGO_ROOT_USERNAME`,
`MONGO_ROOT_PASSWORD`, `MONGO_APP_PASSWORD` and `MONGO_BACKUP_PASSWORD`; set
`SMTP_URL` if self-registration is enabled. Run
`python scripts/check_artifacts.py` (from `services/ai/`) before starting the
AI service. `data/` is mounted read-only, so model or index changes need a
restart, not an image rebuild. Procedures: [docs/OPERATIONS.md](docs/OPERATIONS.md).

**Local demo accounts** (development only, created by the seed script):

| Role | Email | Password |
| --- | --- | --- |
| Admin | `admin@cap.local` | `CAPAdmin!2026` |
| Authority | `authority@cap.local` | `CAPAuthority!2026` |
| Citizen | `shreshtha.bindal26@nmims.in` | `CapStone@22!` |
| Citizen (test) | `user@test.com` | `CapStone@22!` |

Replace these and the JWT secret before any non-local deployment.

*Naming note:* npm workspaces (`@cap/*`), the FastAPI title and seeded
accounts use the project's earlier `cap` identifier.

## 9. Engineering and operations

Measured on one laptop on an isolated stack with k6 ([docs/PERFORMANCE.md](docs/PERFORMANCE.md)):

| Profile | Users | Requests/s | Unexpected errors | Legal answer p95 | Safety fallbacks |
| --- | --- | --- | --- | --- | --- |
| Load | 30 | 32.0 | 0 of 7,578 | 0.32 s | 0 |
| Spike | 10 -> 120 | 30.6 | 0 of 4,222 | 3.1 s | 0 |
| Stress | up to 200 | 51.7 | 0 of 12,193 | 4.4 s | 0 |
| Soak, 13.5 min | 20 | 23.5 | 0 of 19,327 | 0.10 s | 0 |

Database-backed endpoints (reports with photos, petitions, signatures,
authority workflow) stayed under 25 ms at p99 in every profile; the AI
service is the bottleneck. The load tests found that, under concurrency, the
learned safety screen silently fell back to the rules for up to 76% of
questions; a PyTorch thread cap and admission control fixed this without
changing any decision. After the runs, petition counts matched their
signature rows, no report was transitioned twice, and no photo was
orphaned. Classifier-only throughput (section 5) is not application
capacity.

Engineering controls ([docs/ENGINEERING_REVIEW.md](docs/ENGINEERING_REVIEW.md)
covers all twelve domains of the checklist used):

- **Identity:** 15-minute access JWTs; refresh tokens rotate on every use and are tracked per sign-in in MongoDB (a sign-in lasts at most 30 days), and presenting an already-used refresh token revokes that sign-in; role and token version re-read for privileged actions and cross-user reads; `POST /api/auth/logout` and `/logout-all`; credential endpoints limited to 20 failures per 15 minutes. Tokens stay in browser storage behind a strict Content-Security-Policy (evaluation of the cookie alternative and its CSRF requirements in ENGINEERING_REVIEW.md).
- **Uploads:** 5 MB JPEG/PNG only, magic-byte check, metadata stripped, generated names, path confinement; a failed insert deletes its image and `npm run storage:sweep` finds crash leftovers.
- **Resilience:** explicit timeouts on every downstream call, idempotent report submission, atomic petition counts with compensation, conditional civic transitions, admission control with an explicit busy response naming 112.
- **Operations:** liveness and readiness endpoints, safety fallback and admission counters, point-in-time backups (`ops/backup.sh`, verified consistent under concurrent writes) and restores that rebuild derived counts and check references (`ops/restore.sh`), least-privilege database accounts, artifact and currency checks, resource limits and least-privilege containers, production compose override.
- **Checks:** `npm audit` and `pip-audit` clean; Trivy finds no HIGH or CRITICAL issue in the API and web images (residual base-image findings for the AI and MongoDB images are listed in PERFORMANCE.md); live access-control, injection and upload probes.

These checks do not amount to a penetration test, a certification or
production readiness.

## 10. Limitations

- **Emergencies and refusals.** The router missed 6 of 122 novel emergencies on C7. Some explicitly harmful phrasings that the rules refuse are withheld instead of refused, and under cross-validation 2 of 334 harmful requests received excerpts.
- **Distribution shift.** Safe adversarial prompts are redirected more often than by the rules (6.4% vs 0.8%), and Hinglish questions were over-routed in development (7 of 51). The interface is English-only.
- **Data provenance.** Training and evaluation data were written by AI sessions from specifications; evaluation labels were validated by the first author. No independent legal or clinical review, real citizen data or user study exists. Deployment criteria for real use are not met.
- **Coverage.** Ten central sources and no case law. POCSO, motor vehicles, matrimonial and labour law, tenancy and data protection are not indexed; the coverage guard and evidence gate abstain on them. The currency register reflects checks on 13 December 2026 and needs manual upkeep.
- **Retrieval errors.** On the deployed citizen benchmark the evidence gate withholds about 9% of answerable questions, and 21 of 281 rank another Act first; on unseen authored prompts some unsupported questions still receive excerpts.
- **Civic evaluation** uses authored reports with exact coordinates and dates; photo-based duplicate detection and face or number-plate masking are not built. Civic priority is set by staff, not predicted.
- **Operations.** Single host: rate limiting is in-process, media is served from local disk (the storage adapter is ready for object storage), and there is no hosted monitoring, alerting or on-call. Retention, account deletion and anonymisation are planned ([docs/DATA_RETENTION_PLAN.md](docs/DATA_RETENTION_PLAN.md)) but await policy approval and are not implemented. Email verification needs `SMTP_URL`.

## Releases and history

| Tag | Commit | Content |
| --- | --- | --- |
| `engineering-2026-12-e2` | see tag | **Current engineering release.** Refresh-token rotation, same-origin web proxy with CSP, least-privilege MongoDB accounts, consistent backups |
| `engineering-2026-12-e1` | `0cd6682` | Reliability, security and operations hardening on top of r4; no research-behaviour change |
| `journal-final-2026-12-r4` | `8d6930d` | **Research release** evaluated in the journal article; modular semantic safety routing as default |
| `research-semantic-led-p3-2026-12` | `3d186b6` | Frozen candidate of the third selection protocol |
| `journal-final-2026-12-r3` | `5f82c75` | Civic privacy, tiered nearby warnings, similar-petition suggestions |
| `research-safety-architecture-p2-2026-12`, `research-safety-architecture-2026-12` | `9a76e3a`, `f944196` | Earlier selection protocols (no router integrated) |
| `research-hybrid-safety-eval-2026-12` | `c4e41d0` | First classifier study (not promoted) |
| `journal-final-2026-12-r2` | `78ff8da` | Rule-based routing after the second confirmation set |
| `journal-final-2026-12` | `fb8f705` | 1,943-chunk corpus, currency register, first confirmation set |

Historical results, including the ICCSDI 2026 conference snapshot (1,832
chunks), the rule-based confirmation rounds and the earlier selection
protocols, are documented in [docs/PROJECT_STATE.md](docs/PROJECT_STATE.md),
[docs/RETRIEVAL_EVALUATION.md](docs/RETRIEVAL_EVALUATION.md) and
`eval/`. Sources and their editions: [docs/LEGAL_SOURCES.md](docs/LEGAL_SOURCES.md).
