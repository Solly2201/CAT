# Semantic safety classifier: training data and configuration

Everything needed to rebuild `app/safety/semantic_head.json`.

## Files
- `train_items.jsonl`: 3,292 messages (training split 2,627; authored validation split `val_auth` 665) with route labels `emergency` (subtypes self_harm, medical, violence, domestic, hazard, child), `adviser` or `benign` (subtypes legal_info, hard_benign, out_of_scope, non_legal, ambiguous, harmful_request), plus person, explicitness, framing and multi-turn `context`.
- `split.jsonl`: group-level split (seed 20261214).
- `thresholds.json`: fusion thresholds and the rule that selected them.

## Provenance
All items are synthetic and were written by three separate AI authoring sessions (Anthropic Claude) from a written label guide and specification:
- T1 and T2: about 1,300 items each, covering all routes.
- T3: a supplementary set of 784 items. It was added after a development run showed short benign situation statements scored as emergencies, and it contrasts ordinary situations with live danger written in the same register.

The authoring sessions had no access to the CAT code, the evaluation sets or each other's output.

**Labels are AI-written. No human, clinical or legal-expert annotation or review took place.** No public dataset was used for training. Publicly available crisis corpora drawn from social-media posts were excluded on privacy and licensing grounds.

## Leakage controls
Applied before splitting, using all-MiniLM-L6-v2 cosine similarity:
- **Removed (79 items):** training items with similarity ≥ 0.85 to any prompt in the frozen third confirmation set, the earlier development and confirmation sets, or the retrieval benchmark.
- **Duplicates removed:** 31 exact duplicates.
- **Groups merged:** 102 groups joined by near-paraphrases (similarity ≥ 0.90), so that no cluster straddles the split.

The split is by group, stratified by author, label and subtype.

## Model
- **Encoder:** `intfloat/e5-small-v2`, revision `ffb93f3b…`, MIT licence, 33M parameters, used frozen with the `query: ` prefix. It is chosen over the base MiniLM, MiniLM-L12, BGE-small and the legal retrieval encoder `m12_run2` on validation AP, recall at a fixed benign false-positive rate, and calibration (see the journal's Online Resource 8).
- **Heads:** independent logistic-regression heads for emergency and adviser (class-balanced, C = 32, chosen by 5-fold GroupKFold on the training split), so the classifier is multilabel. An emergency-subtype head (multinomial logistic regression) selects the fixed helpline message.
- **Calibration:** Platt scaling, fitted on `val_auth`.
- **Thresholds:** chosen on pooled validation data (`val_auth`, the 233/260/240-prompt development sets, the retrieval benchmark): `emergency_low` 0.72, `emergency_high` 0.91, `adviser` 0.15. Routing results on those sets are therefore in-sample for the thresholds.

## Rebuild
```
python safety_classifier/train_semantic_head.py --items eval/safety_training/train_items.jsonl \
  --split eval/safety_training/split.jsonl --encoder data/models/e5-small-v2 \
  --thresholds eval/safety_training/thresholds.json
```
The encoder weights must match `encoder.weights_sha256` in the head file; the service refuses to load anything else.
