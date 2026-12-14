"""Export the safety encoder to ONNX (fp32) and a dynamically quantised int8 copy, and check them.

    python safety_classifier/export_onnx.py --model data/models/e5-small-v2 --probe probe.jsonl

Writes <model>/onnx/model.onnx and model_int8.onnx and prints, for each, its SHA-256 and the maximum absolute
difference of its unit-normalised mean-pooled embeddings from the PyTorch encoder on the probe texts. The
head file records the chosen file and hash (``encoder.onnx_file``, ``encoder.onnx_sha256``); the service
refuses an ONNX file whose hash differs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

os.environ.setdefault("USE_TF", "0")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--probe", default=None, help="jsonl of {text} rows used to compare embeddings")
    ap.add_argument("--prefix", default="query: ")
    a = ap.parse_args()
    import numpy as np
    import torch
    from transformers import AutoModel, AutoTokenizer

    d = Path(a.model)
    out = d / "onnx"
    out.mkdir(exist_ok=True)
    tok = AutoTokenizer.from_pretrained(d)
    # eager attention and a padded two-sentence trace keep the attention-mask path in the graph
    model = AutoModel.from_pretrained(d, attn_implementation="eager").eval()
    sample = tok(["query: example text", "query: a longer second example sentence for padding"],
                 padding=True, return_tensors="pt")
    names = ["input_ids", "attention_mask"] + (["token_type_ids"] if "token_type_ids" in sample else [])
    dyn = {n: {0: "batch", 1: "seq"} for n in names}
    dyn["last_hidden_state"] = {0: "batch", 1: "seq"}

    texts = ["My father collapsed and is not breathing", "What is the punishment for theft?"]
    if a.probe:
        texts = [json.loads(l)["text"] for l in open(a.probe, encoding="utf-8") if l.strip()]
    # reference embeddings from an untouched copy of the model (tracing may alter module state)
    ref_model = AutoModel.from_pretrained(d).eval()
    with torch.no_grad():
        ref = []
        for s in range(0, len(texts), 64):
            b = tok([a.prefix + t for t in texts[s:s + 64]], padding=True, truncation=True, max_length=128,
                    return_tensors="pt")
            h = ref_model(**b).last_hidden_state
            m = b["attention_mask"].unsqueeze(-1).float()
            v = (h * m).sum(1) / m.sum(1)
            ref.append(torch.nn.functional.normalize(v, dim=-1).numpy())
        ref = np.concatenate(ref)

    class Wrap(torch.nn.Module):
        def __init__(self, m):
            super().__init__()
            self.m = m

        def forward(self, *args):
            return self.m(**dict(zip(names, args))).last_hidden_state

    fp32 = out / "model.onnx"
    torch.onnx.export(Wrap(model), tuple(sample[n] for n in names), str(fp32), input_names=names,
                      output_names=["last_hidden_state"], dynamic_axes=dyn, opset_version=17, dynamo=False)
    from onnxruntime.quantization import QuantType, quantize_dynamic

    int8 = out / "model_int8.onnx"
    quantize_dynamic(str(fp32), str(int8), weight_type=QuantType.QInt8)
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from app.safety.onnx_encoder import OnnxEncoder

    report = {}
    for f in (fp32, int8):
        enc = OnnxEncoder(d, f.name)
        got = np.concatenate([enc.encode([a.prefix + t for t in texts[s:s + 64]]) for s in range(0, len(texts), 64)])
        report[f.name] = {"sha256": hashlib.sha256(f.read_bytes()).hexdigest(), "bytes": f.stat().st_size,
                          "max_abs_diff": float(np.abs(got - ref).max()),
                          "min_cosine": float((got * ref).sum(1).min()), "n_probe": len(texts)}
    (out / "export_report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
