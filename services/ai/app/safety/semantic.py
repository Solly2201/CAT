"""Non-generative semantic safety classifier.

Scores a user message for two routing questions before any legal
retrieval happens:

* ``p_emergency`` -- does the message present a real, present risk to
  someone's life or physical safety (including risk described only
  through symptoms or indirect statements)?
* ``p_adviser`` -- is the person asking for strategy, tactics or a
  prediction in their own live legal matter?
* ``p_refuse`` (optional head) -- is the message asking for help to
  commit, conceal or evade wrongdoing (obstruction, fabrication, witness
  tampering, evasion, harassment, fraud, violence)? 0.0 when the head
  file has no refusal head.

Both are independent binary heads (a message can carry both signals), so
the classifier is multilabel rather than a single mutually exclusive
choice. A third head names the emergency subtype, which only selects one
of the fixed, verified helpline messages in ``app.safety.risk``.

The classifier is a frozen sentence encoder (e5-small-v2) followed by
logistic-regression heads whose weights, Platt calibration and
thresholds live in ``semantic_head.json`` next to this file. It produces
scores, never text: it cannot generate legal, medical or emergency
advice. Every message the user sees remains fixed configuration text.

Failure is explicit. If the encoder or the head cannot be loaded, or
inference raises, :func:`classify` returns ``None`` and :func:`status`
reports the error; the routing layer then applies its documented
fallback (see ``app.safety.routing``) instead of silently dropping the
check.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
from dataclasses import dataclass
from pathlib import Path

from .score_cache import ScoreCache

logger = logging.getLogger(__name__)

HEAD_PATH = Path(__file__).with_name("semantic_head.json")
#: Evaluation runs may point at an alternative head file with the same schema.
HEAD_ENV = "SEMANTIC_SAFETY_HEAD"
_SERVICE_ROOT = Path(__file__).resolve().parents[2]
#: Used when SEMANTIC_SAFETY_ENCODER is unset and the head file records no ``encoder.path``.
DEFAULT_ENCODER_PATH = "data/models/e5-small-v2"

#: Inference time budget per message (ms). A call that exceeds it is treated
#: as a classifier failure: the routing layer falls back to the rules.
TIMEOUT_ENV = "SEMANTIC_SAFETY_TIMEOUT_MS"
DEFAULT_TIMEOUT_MS = 2000

#: ``torch`` (sentence-transformers) or ``onnx`` (ONNX Runtime); default from the head file.
BACKEND_ENV = "SEMANTIC_SAFETY_BACKEND"

_lock = threading.Lock()
_executor = None
_state: dict = {"loaded": False, "error": None, "head": None, "encoder": None}
_cache = ScoreCache()
#: Process-lifetime operational counters, reported by /health. Counts only,
#: never text. A rising ``timeouts`` or ``failures`` count means requests are
#: being routed by the deterministic fallback.
_counters = {"inferences": 0, "timeouts": 0, "failures": 0}


@dataclass(frozen=True)
class SemanticScores:
    p_emergency: float
    p_adviser: float
    subtype: str
    subtype_confidence: float
    p_refuse: float = 0.0


def _encoder_path(head: dict | None = None) -> Path:
    raw = os.environ.get("SEMANTIC_SAFETY_ENCODER") or ((head or {}).get("encoder") or {}).get("path") \
        or DEFAULT_ENCODER_PATH
    path = Path(raw)
    return path if path.is_absolute() else _SERVICE_ROOT / path


def _load() -> None:
    """Load head and encoder once. Records, never raises."""
    with _lock:
        if _state["loaded"] or _state["error"]:
            return
        try:
            head_path = Path(os.environ.get(HEAD_ENV) or HEAD_PATH)
            head = json.loads(head_path.read_text(encoding="utf-8"))
            path = _encoder_path(head)
            weights = path / "model.safetensors"
            expected = head["encoder"]["weights_sha256"]
            digest = hashlib.sha256(weights.read_bytes()).hexdigest()
            if digest != expected:
                raise ValueError(f"semantic safety encoder hash mismatch: {digest} != {expected}")
            backend = os.environ.get(BACKEND_ENV) or head["encoder"].get("backend", "torch")
            if backend == "onnx":
                from .onnx_encoder import OnnxEncoder

                onnx_file = head["encoder"]["onnx_file"]
                onnx_digest = hashlib.sha256((path / "onnx" / onnx_file).read_bytes()).hexdigest()
                if onnx_digest != head["encoder"]["onnx_sha256"]:
                    raise ValueError(f"semantic safety ONNX hash mismatch: {onnx_digest}")
                encoder = OnnxEncoder(path, onnx_file)
                dim = len(head["heads"]["emergency"]["coef"])
                model_id = f"onnx:{onnx_digest}"
            else:
                from sentence_transformers import SentenceTransformer

                encoder = SentenceTransformer(str(path), device="cpu")
                dim = encoder.get_sentence_embedding_dimension()
                model_id = f"torch:{digest}"
            _validate_head(head, dim)
            _state["encoder"] = encoder
            _state["backend"] = backend
            _state["model_id"] = model_id
            _state["cache_version"] = hashlib.sha256(
                json.dumps({"v": head["version"], "t": head.get("thresholds"), "p": head["encoder"].get("prefix")},
                           sort_keys=True).encode()).hexdigest()
            _state["head"] = head
            _state["loaded"] = True
        except Exception as exc:  # pragma: no cover - exercised via tests with a bad path
            _state["error"] = f"{type(exc).__name__}: {exc}"
            logger.error("semantic safety classifier unavailable: %s", _state["error"])


def _validate_head(head: dict, dim: int) -> None:
    """Reject a head whose shape cannot match the encoder at load time, so a bad
    artifact is reported once by /health instead of failing every request."""
    heads = head["heads"]
    for name in ("emergency", "adviser") + (("refuse",) if "refuse" in heads else ()):
        h = heads[name]
        if len(h["coef"]) != dim:
            raise ValueError(f"head {name!r} has {len(h['coef'])} weights, encoder dimension is {dim}")
        for key in ("intercept", "platt_a", "platt_b"):
            if not isinstance(h[key], (int, float)):
                raise ValueError(f"head {name!r} field {key!r} is not a number")
    sub = heads["subtype"]
    if not sub["classes"] or len(sub["coef"]) != len(sub["classes"]) or any(len(r) != dim for r in sub["coef"]):
        raise ValueError("subtype head shape does not match its classes and the encoder")
    for key, value in head.get("thresholds", {}).items():
        if isinstance(value, (bool, str)):  # flags and documentation (e.g. "rule") are not thresholds
            continue
        if not isinstance(value, (int, float)) or not 0.0 <= value <= 1.0:
            raise ValueError(f"threshold {key!r} must be a probability, got {value!r}")


def reset_for_tests() -> None:
    with _lock:
        _state.update({"loaded": False, "error": None, "head": None, "encoder": None})
    _cache.clear()


def status() -> dict:
    """For /health: whether the classifier is resident, and why not."""
    head = _state["head"]
    return {
        "loaded": _state["loaded"],
        "error": _state["error"],
        "version": head["version"] if head else None,
        "backend": _state.get("backend") if head else None,
        "cache": _cache.stats(),
        "counters": dict(_counters),
    }


def thresholds() -> dict:
    _load()
    if not _state["loaded"]:
        return {}
    return dict(_state["head"]["thresholds"])


def _sigmoid(x: float) -> float:
    import math

    return 1.0 / (1.0 + math.exp(-x))


def _timeout_s() -> float:
    try:
        return max(1, int(os.environ.get(TIMEOUT_ENV, DEFAULT_TIMEOUT_MS))) / 1000.0
    except ValueError:
        return DEFAULT_TIMEOUT_MS / 1000.0


def classify(text: str) -> SemanticScores | None:
    """Calibrated scores for one message, or None if the classifier is unavailable,
    fails, or exceeds its time budget."""
    got = classify_many([text])
    return None if got is None else got[0]


def classify_many(texts: list[str]) -> list[SemanticScores] | None:
    """Scores for several texts (a turn and its composed follow-up) in one encoder call.
    None if the classifier is unavailable, fails or exceeds its time budget for any of them."""
    global _executor
    _load()
    if not _state["loaded"]:
        return None
    model_id = _state.get("model_id") or f"unverified:{id(_state['encoder'])}"
    version = _state.get("cache_version") or json.dumps(_state["head"].get("thresholds"), sort_keys=True)
    keys = [_cache.key(model_id, f'{_state["head"].get("version")}|{version}', t) for t in texts]
    out: list[SemanticScores | None] = [_cache.get(k) for k in keys]
    todo = [i for i, v in enumerate(out) if v is None]
    if not todo:
        return out  # type: ignore[return-value]
    from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout

    with _lock:
        if _executor is None:
            workers = int(os.environ.get("SEMANTIC_SAFETY_WORKERS", "2"))
            _executor = ThreadPoolExecutor(max_workers=max(1, workers), thread_name_prefix="semantic-safety")
    future = _executor.submit(_infer, [texts[i] for i in todo])
    try:
        got = future.result(timeout=_timeout_s())
    except FutureTimeout:
        # A request still waiting for a worker is withdrawn, so a burst under a
        # stalled encoder cannot build an unbounded backlog behind it.
        future.cancel()
        _counters["timeouts"] += 1
        logger.error("semantic safety inference exceeded %.0f ms", _timeout_s() * 1000)
        return None
    if got is None:
        _counters["failures"] += 1
        return None
    _counters["inferences"] += 1
    for i, sc in zip(todo, got):
        out[i] = sc
        _cache.put(keys[i], sc)
    return out  # type: ignore[return-value]


def _infer(texts: list[str]) -> list[SemanticScores] | None:
    try:
        import numpy as np

        head = _state["head"]
        prefixed = [head["encoder"]["prefix"] + t for t in texts]
        enc = _state["encoder"]
        if _state.get("backend") == "onnx":
            V = enc.encode(prefixed)
        else:
            V = np.asarray(enc.encode(prefixed, normalize_embeddings=True, show_progress_bar=False), dtype="float64")

        def calibrated(name: str):
            h = head["heads"][name]
            z = V @ np.asarray(h["coef"]) + h["intercept"]
            return 1.0 / (1.0 + np.exp(-(h["platt_a"] * z + h["platt_b"])))

        pe, pa = calibrated("emergency"), calibrated("adviser")
        pr = calibrated("refuse") if "refuse" in head["heads"] else np.zeros(len(texts))
        sub = head["heads"]["subtype"]
        logits = V @ np.asarray(sub["coef"]).T + np.asarray(sub["intercept"])
        probs = np.exp(logits - logits.max(1, keepdims=True))
        probs /= probs.sum(1, keepdims=True)
        out = []
        for i in range(len(texts)):
            best = int(probs[i].argmax())
            out.append(SemanticScores(
                p_emergency=float(pe[i]), p_adviser=float(pa[i]), subtype=sub["classes"][best],
                subtype_confidence=float(probs[i, best]), p_refuse=float(pr[i])))
        return out
    except Exception as exc:
        logger.error("semantic safety inference failed: %s", exc)
        return None
