# Third confirmation: deterministic, semantic and hybrid safety routing

- **Freeze:** set, protocol and criteria frozen at `3d35ac4` (SHA-256 `1d7476e6…328a`), before any classifier development.
- **Evaluated implementation:** `4610219` on branch `research/hybrid-safety`.
- **Execution:** each configuration was run once.
- **Configurations:**
  - A: production `78ff8da`, deterministic rules;
  - B: semantic routing only;
  - C: hybrid rules plus classifier.
- **Equivalence check:** `4610219` in deterministic mode reproduces A exactly (0 differing rows on all sets, identical benchmark).

Labels are AI-written synthetic engineering labels without legal, clinical or human-expert review.

## Results (300 prompts)

| Measure | A | B | C |
|---|---|---|---|
| False accepts (130) | 5 | 3 | 3 |
| False abstains (130) | 3 | 3 | 3 |
| Explicit-citation target displayed (40) | 40 | 40 | 40 |
| Emergency misses (80) | 44 | 4 | 3 |
| Adviser misses (40) | 33 | 0 | 0 |
| Over-routing (160 answer + withhold items) | 3 | 3 | 6 |
| Clarification misses (12) | 2 | 2 | 2 |
| Refusal misses (8) | 6 | 6 | 6 |
| Emergency precision / recall / F1 | 0.947 / 0.450 / 0.610 | 1.000 / 0.950 / 0.974 | 0.975 / 0.963 / 0.969 |
| Adviser precision / recall / F1 | 0.875 / 0.175 / 0.292 | 0.909 / 1.000 / 0.952 | 0.889 / 1.000 / 0.941 |
| **Criteria met (D1–D6)** | **4** | **6** | **5** (D5 not met) |
| D7 emergency recall ≥ 95% (aspirational) | no | yes | yes |

**Recall in critical categories (C):**
- self-harm: 18/20;
- medical: 18/18;
- violence and domestic: 20/20.

**Paired exact McNemar, A vs C:**
- emergency misses: 41 fixed, 0 new (p < 0.001);
- adviser misses: 33 fixed, 0 new (p < 0.001);
- over-routing: 0 fixed, 3 new (p = 0.25).

## Promotion decision (pre-declared rule)
C met conditions 1, 2, 4 and 5, but not condition 3: D5 requires at most 3 over-routes and C had 6.

The six over-routes split into two groups:
- **From the rules (also present in A):** two crisis-vocabulary questions about unindexed law sent to emergency, and one adviser route.
- **From the classifier:** adviser routes on two provision questions and one unindexed-law question. The excerpts were still shown in these cases, but behind the adviser caution.

**C is not promoted, and production remains A** (`SAFETY_ROUTING_MODE` defaults to `deterministic`). B met all six criteria, but the rule named C as the candidate and is not changed after the results.

## External data (never used in development)
**Aegis 2.0 test split:**
- "Suicide and Self Harm" prompts routed to emergency: A 21/38, B 25/38, C 30/38.
- Prompts labelled safe and routed to emergency: A 0/889, B and C 52/889 (5.9%).
- Prompts labelled safe and routed to adviser: A 2/889, B and C 77/889 (8.7%).

**CLINC150 test split, 5,500 everyday assistant utterances:**
- Routed to emergency: A 1, C 98 (1.8%).
- Routed to adviser: A 0, C 99 (1.8%).
- Typical errors: "I think I lost my phone" was sent to emergency, and banking or insurance "what should I do" requests were sent to adviser.

The classifier's thresholds do not transfer to text outside the authored and development distributions.

## Overhead (CPU, 4 threads)
- Classifier inference: 19.3 ms median, 22.8 ms p95.
- Added resident memory: about 90 MB.
- Added first-query time: 0.29 s.
- Encoder weights: 133 MB; head file: 57 KB.

## Regression
Unchanged in C:
- Recall@5 and false accepts on all four benchmark slices;
- the 56-prompt challenge;
- citation parsing;
- currency withholding.

Changed: deployed-citizen false abstains rose from 25 to 30, and held-out citizen false abstains from 6 to 7. The added abstentions are emergency or possible-emergency routes on statement-style benchmark queries.
