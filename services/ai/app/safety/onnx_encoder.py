"""ONNX Runtime sentence encoder (mean pooling, unit normalisation) for the safety classifier.

Produces the same embedding as the PyTorch/sentence-transformers encoder it was exported from (checked by
``safety_classifier/export_onnx.py``, which records the maximum absolute difference on a probe set). The
int8 variant uses ONNX Runtime dynamic quantisation; its effect on scores is measured before it may be used.

Threads: ``SEMANTIC_SAFETY_THREADS`` (intra-op, default 2) so concurrent requests share the CPU predictably.
"""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np


class OnnxEncoder:
    def __init__(self, model_dir: Path, onnx_file: str = "model.onnx", max_length: int = 128):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.path = Path(model_dir) / "onnx" / onnx_file
        self.tok = Tokenizer.from_file(str(Path(model_dir) / "tokenizer.json"))
        self.tok.enable_truncation(max_length=max_length)
        pad_id = self.tok.token_to_id("[PAD]")
        if pad_id is None:
            pad_id = self.tok.token_to_id("<pad>") or 0
        self.tok.enable_padding(pad_id=pad_id)
        so = ort.SessionOptions()
        so.intra_op_num_threads = int(os.environ.get("SEMANTIC_SAFETY_THREADS", "2"))
        so.inter_op_num_threads = 1
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self.sess = ort.InferenceSession(str(self.path), so, providers=["CPUExecutionProvider"])
        self.inputs = {i.name for i in self.sess.get_inputs()}

    def encode(self, texts: list[str]) -> np.ndarray:
        enc = self.tok.encode_batch(texts)
        ids = np.array([e.ids for e in enc], dtype=np.int64)
        mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
        feed = {"input_ids": ids, "attention_mask": mask}
        if "token_type_ids" in self.inputs:
            feed["token_type_ids"] = np.zeros_like(ids)
        hidden = self.sess.run(None, feed)[0]
        m = mask[..., None].astype(np.float32)
        v = (hidden * m).sum(1) / np.clip(m.sum(1), 1e-9, None)
        return (v / np.clip(np.linalg.norm(v, axis=1, keepdims=True), 1e-12, None)).astype(np.float64)
