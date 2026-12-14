"""Verify that the deployed model, index and safety artifacts belong together.

    python scripts/check_artifacts.py [--max-currency-age-days 120]

Run from services/ai/ before (re)starting the AI service after any model,
index or corpus change, and on a schedule (e.g. weekly cron) for the
statutory-currency reminder. Reads only; changes nothing.

Exit status: 0 all checks pass; 1 an artifact is missing or inconsistent
(do not start or keep serving this combination; roll back, see
docs/OPERATIONS.md); 2 artifacts are consistent but the currency register is
older than the allowed age and the sources need a manual re-check.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

#: The promoted retrieval encoder (docs/RETRIEVAL_EVALUATION.md, release m12_run2-retrieval-v1).
RETRIEVAL_WEIGHTS_SHA256 = "d61d077b4287c2cd1075045dccec0139981751fc1125e1bcd92dc29e0a0ce801"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-currency-age-days", type=int, default=120)
    args = ap.parse_args()
    problems: list[str] = []
    report: dict = {}

    index = ROOT / "data" / "index"
    try:
        manifest = json.loads((index / "index_manifest.json").read_text(encoding="utf-8"))
        chunks = sum(1 for line in (index / "chunk_manifest.jsonl").open(encoding="utf-8") if line.strip())
        import numpy as np

        vectors = np.load(index / "dense_vectors.npy", mmap_mode="r")
        report["index"] = {"chunk_count": manifest["chunk_count"], "chunk_rows": chunks, "vectors": list(vectors.shape)}
        if manifest["chunk_count"] != chunks:
            problems.append(f"index manifest says {manifest['chunk_count']} chunks, chunk_manifest has {chunks}")
        if vectors.shape != (chunks, manifest["dense_embedding_dim"]):
            problems.append(f"dense vectors {vectors.shape} do not match {chunks} x {manifest['dense_embedding_dim']}")
        if not (index / "bm25.pkl").is_file():
            problems.append("bm25.pkl is missing")
        model_dir = ROOT / manifest["dense_embedding_model"]
        weights = model_dir / "model.safetensors"
        if not weights.is_file():
            problems.append(f"retrieval encoder missing: {weights}")
        else:
            digest = sha256(weights)
            report["retrieval_encoder"] = {"path": manifest["dense_embedding_model"], "sha256": digest}
            if manifest["dense_embedding_model"].endswith("m12_run2") and digest != RETRIEVAL_WEIGHTS_SHA256:
                problems.append("m12_run2 weights differ from the promoted encoder")
    except (OSError, KeyError, ValueError) as exc:
        problems.append(f"index unreadable: {type(exc).__name__}: {exc}")

    head = json.loads((ROOT / "app" / "safety" / "semantic_head.json").read_text(encoding="utf-8"))
    enc = head["encoder"]
    safety_weights = ROOT / enc["path"] / "model.safetensors"
    if not safety_weights.is_file():
        problems.append(f"safety encoder missing: {safety_weights} (modular routing would fall back to rules)")
    else:
        digest = sha256(safety_weights)
        report["safety_encoder"] = {"version": head["version"], "sha256": digest}
        if digest != enc["weights_sha256"]:
            problems.append("safety encoder weights do not match semantic_head.json")
        if enc.get("onnx_file"):
            onnx = ROOT / enc["path"] / "onnx" / enc["onnx_file"]
            if not onnx.is_file() or sha256(onnx) != enc.get("onnx_sha256"):
                problems.append("ONNX file named by the head is missing or does not match onnx_sha256")

    from app.ingestion import currency

    verified = datetime.strptime(currency.VERIFIED_ON, "%d %B %Y").date()
    age = (date.today() - verified).days
    report["currency_register"] = {"verified_on": currency.VERIFIED_ON, "age_days": age}

    print(json.dumps({"ok": not problems, "problems": problems, **report}, indent=1))
    if problems:
        return 1
    if age > args.max_currency_age_days:
        print(
            f"currency register last verified {age} days ago (limit {args.max_currency_age_days}): "
            "re-check each source against India Code (docs/OPERATIONS.md)",
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
