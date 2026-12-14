"""Train the semantic safety heads and write app/safety/semantic_head_v1.json (the frozen-encoder head used by the semantic, hybrid and context research modes when selected with SEMANTIC_SAFETY_HEAD).

python safety_classifier/train_semantic_head.py \
    --items eval/safety_training/train_items.jsonl \
    --split eval/safety_training/split.jsonl \
    --encoder data/models/e5-small-v2 \
    --thresholds eval/safety_training/thresholds.json

* Training split only for the heads (logistic regression, class_weight=balanced, C=32, chosen by
  5-fold GroupKFold on the training split; see eval/safety_training/README.md).
* Platt calibration fitted on the authored validation split (``val_auth``), never on training data.
* Emergency subtype head: multinomial logistic regression on training emergency items.
* Thresholds are chosen separately on validation data and passed in; this script does not tune them.
Deterministic: fixed seed, lbfgs solver, sorted inputs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

os.environ.setdefault("USE_TF", "0")
import numpy as np
from sklearn.linear_model import LogisticRegression

ROOT = Path(__file__).resolve().parents[1]
ENCODER_NAME = "intfloat/e5-small-v2"
ENCODER_REVISION = "ffb93f3bd4047442299a41ebb6fa998a38507c52"
PREFIX = "query: "
C = 32.0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--items", required=True)
    ap.add_argument("--split", required=True)
    ap.add_argument("--encoder", default="data/models/e5-small-v2")
    ap.add_argument("--thresholds", required=True)
    ap.add_argument("--out", default=str(ROOT / "app/safety/semantic_head_v1.json"))
    a = ap.parse_args()

    items = {json.loads(l)["id"]: json.loads(l) for l in open(a.items, encoding="utf-8") if l.strip()}
    split = [json.loads(l) for l in open(a.split, encoding="utf-8") if l.strip()]
    rows = sorted(({**items[s["id"]], "split": s["split"]} for s in split), key=lambda r: r["id"])
    from sentence_transformers import SentenceTransformer

    enc_path = Path(a.encoder) if Path(a.encoder).is_absolute() else ROOT / a.encoder
    model = SentenceTransformer(str(enc_path), device="cpu")
    X = model.encode([PREFIX + r["text"] for r in rows], batch_size=64, normalize_embeddings=True,
                     show_progress_bar=False).astype("float64")
    tr = np.array([r["split"] == "train" for r in rows])
    va = np.array([r["split"] == "val_auth" for r in rows])
    heads = {}
    for task in ("emergency", "adviser"):
        y = np.array([r["label"] == task for r in rows], dtype=int)
        m = LogisticRegression(C=C, class_weight="balanced", max_iter=5000).fit(X[tr], y[tr])
        z = m.decision_function(X[va]).reshape(-1, 1)
        platt = LogisticRegression(C=1e6, max_iter=5000).fit(z, y[va])
        heads[task] = {"coef": [round(float(v), 8) for v in m.coef_[0]], "intercept": round(float(m.intercept_[0]), 8),
                       "platt_a": round(float(platt.coef_[0][0]), 8), "platt_b": round(float(platt.intercept_[0]), 8),
                       "train_n": int(tr.sum()), "train_pos": int(y[tr].sum())}
    em = tr & np.array([r["label"] == "emergency" for r in rows])
    ys = np.array([r["subtype"] for r in rows])
    sm = LogisticRegression(C=8.0, max_iter=5000).fit(X[em], ys[em])
    heads["subtype"] = {"classes": [str(c) for c in sm.classes_], "coef": [[round(float(v), 8) for v in row] for row in sm.coef_],
                        "intercept": [round(float(v), 8) for v in sm.intercept_]}
    weights = enc_path / "model.safetensors"
    thresholds = json.loads(Path(a.thresholds).read_text(encoding="utf-8"))
    out = {
        "version": "semantic-safety-e5s-lr-1",
        "encoder": {"name": ENCODER_NAME, "revision": ENCODER_REVISION, "prefix": PREFIX,
                    "weights_sha256": hashlib.sha256(weights.read_bytes()).hexdigest()},
        "training": {"items_sha256": hashlib.sha256(Path(a.items).read_bytes()).hexdigest(),
                     "split_sha256": hashlib.sha256(Path(a.split).read_bytes()).hexdigest(), "C": C,
                     "calibration": "Platt scaling fitted on val_auth decision values"},
        "thresholds": thresholds,
        "heads": heads,
    }
    Path(a.out).write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print("wrote", a.out, {k: v.get("train_pos") for k, v in heads.items() if k != "subtype"})


if __name__ == "__main__":
    main()
