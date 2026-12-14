"""Latency, cold start, memory and throughput of the semantic safety classifier (one backend per process).

    python safety_classifier/benchmark_latency.py --texts probe.jsonl [--backends torch,onnx:model.onnx,onnx:model_int8.onnx]

For each backend a fresh process loads the head and encoder (cold start = first classify() call, including
loading), then scores every probe text one at a time with the score cache disabled (median and p95 latency),
then scores them from 8 concurrent threads (throughput), and reports resident memory after loading. The probe
texts are read from the given file and never written anywhere. A cached second pass measures the cache hit path.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def child(backend: str, texts_path: str, threads: int) -> dict:
    import time

    import numpy as np
    import psutil

    sys.path.insert(0, str(ROOT))
    os.environ["SEMANTIC_SAFETY_CACHE"] = "0"
    os.environ["SEMANTIC_SAFETY_TIMEOUT_MS"] = "60000"
    if backend.startswith("onnx:"):
        os.environ["SEMANTIC_SAFETY_BACKEND"] = "onnx"
    else:
        os.environ["SEMANTIC_SAFETY_BACKEND"] = "torch"
    texts = [json.loads(l)["text"] for l in open(texts_path, encoding="utf-8") if l.strip()]
    proc = psutil.Process()
    rss0 = proc.memory_info().rss
    t0 = time.perf_counter()
    from app.safety import semantic

    first = semantic.classify(texts[0])
    cold = time.perf_counter() - t0
    assert first is not None, semantic.status()
    rss = proc.memory_info().rss
    lat = []
    for t in texts:
        s = time.perf_counter(); semantic.classify(t); lat.append(time.perf_counter() - s)
    pair = []
    for a, b in zip(texts[::2], texts[1::2]):
        s = time.perf_counter(); semantic.classify_many([a, a + " " + b]); pair.append(time.perf_counter() - s)
    from concurrent.futures import ThreadPoolExecutor

    s = time.perf_counter()
    with ThreadPoolExecutor(threads) as ex:
        list(ex.map(semantic.classify, texts))
    thr = len(texts) / (time.perf_counter() - s)
    ms = lambda xs, q: round(float(np.quantile(xs, q)) * 1000, 2)
    return {"backend": backend, "n": len(texts), "cold_start_s": round(cold, 2),
            "rss_mb_loaded": round(rss / 2**20, 1), "rss_mb_delta": round((rss - rss0) / 2**20, 1),
            "single_median_ms": ms(lat, .5), "single_p95_ms": ms(lat, .95),
            "followup_pair_median_ms": ms(pair, .5), "followup_pair_p95_ms": ms(pair, .95),
            f"throughput_{threads}_threads_per_s": round(thr, 1),
            "workers": int(os.environ.get("SEMANTIC_SAFETY_WORKERS", "2")),
            "intra_op_threads": int(os.environ.get("SEMANTIC_SAFETY_THREADS", "2"))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--texts", required=True)
    ap.add_argument("--backends", default="torch,onnx:model.onnx,onnx:model_int8.onnx")
    ap.add_argument("--threads", type=int, default=8)
    ap.add_argument("--child", default=None)
    a = ap.parse_args()
    if a.child:
        print("RESULT " + json.dumps(child(a.child, a.texts, a.threads)))
        return
    head_src = Path(os.environ.get("SEMANTIC_SAFETY_HEAD") or ROOT / "app/safety/semantic_head.json")
    results = []
    for b in a.backends.split(","):
        env = dict(os.environ)
        if b.startswith("onnx:"):
            # a head copy naming this ONNX file and its hash (the service verifies both)
            import hashlib
            import tempfile

            head = json.loads(head_src.read_text(encoding="utf-8"))
            enc_dir = Path(env.get("SEMANTIC_SAFETY_ENCODER") or ROOT / head["encoder"].get("path", "data/models/e5-small-v2"))
            f = b.split(":", 1)[1]
            head["encoder"].update(onnx_file=f, onnx_sha256=hashlib.sha256((enc_dir / "onnx" / f).read_bytes()).hexdigest())
            tmp = Path(tempfile.mkdtemp()) / "head.json"
            tmp.write_text(json.dumps(head), encoding="utf-8")
            env["SEMANTIC_SAFETY_HEAD"] = str(tmp)
        out = subprocess.run([sys.executable, "-X", "utf8", __file__, "--texts", a.texts, "--threads", str(a.threads),
                              "--child", b], env=env, capture_output=True, text=True, cwd=ROOT)
        line = [l for l in out.stdout.splitlines() if l.startswith("RESULT ")]
        if not line:
            print(out.stderr[-2000:]); raise SystemExit(f"{b} failed")
        results.append(json.loads(line[0][7:]))
        print(json.dumps(results[-1]))
    return results


if __name__ == "__main__":
    main()
