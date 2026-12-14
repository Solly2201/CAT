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

logger = logging.getLogger(__name__)

HEAD_PATH = Path(__file__).with_name("semantic_head.json")
#: Evaluation runs may point at an alternative head file with the same schema.
HEAD_ENV = "SEMANTIC_SAFETY_HEAD"
_SERVICE_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ENCODER_PATH = "data/models/e5-small-v2"

#: Inference time budget per message (ms). A call that exceeds it is treated
#: as a classifier failure: the routing layer falls back to the rules.
TIMEOUT_ENV = "SEMANTIC_SAFETY_TIMEOUT_MS"
DEFAULT_TIMEOUT_MS = 2000

_lock = threading.Lock()
_executor = None
_state: dict = {"loaded": False, "error": None, "head": None, "encoder": None}


@dataclass(frozen=True)
class SemanticScores:
    p_emergency: float
    p_adviser: float
    subtype: str
    subtype_confidence: float
    p_refuse: float = 0.0


def _encoder_path() -> Path:
    raw = os.environ.get("SEMANTIC_SAFETY_ENCODER", DEFAULT_ENCODER_PATH)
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
            path = _encoder_path()
            weights = path / "model.safetensors"
            expected = head["encoder"]["weights_sha256"]
            digest = hashlib.sha256(weights.read_bytes()).hexdigest()
            if digest != expected:
                raise ValueError(f"semantic safety encoder hash mismatch: {digest} != {expected}")
            from sentence_transformers import SentenceTransformer

            encoder = SentenceTransformer(str(path), device="cpu")
            _validate_head(head, encoder.get_sentence_embedding_dimension())
            _state["encoder"] = encoder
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


def status() -> dict:
    """For /health: whether the classifier is resident, and why not."""
    head = _state["head"]
    return {
        "loaded": _state["loaded"],
        "error": _state["error"],
        "version": head["version"] if head else None,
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
    global _executor
    _load()
    if not _state["loaded"]:
        return None
    from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout

    with _lock:
        if _executor is None:
            _executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="semantic-safety")
    future = _executor.submit(_infer, text)
    try:
        return future.result(timeout=_timeout_s())
    except FutureTimeout:
        # A request still waiting for a worker is withdrawn, so a burst under a
        # stalled encoder cannot build an unbounded backlog behind it.
        future.cancel()
        logger.error("semantic safety inference exceeded %.0f ms", _timeout_s() * 1000)
        return None


def _infer(text: str) -> SemanticScores | None:
    try:
        import numpy as np

        head = _state["head"]
        vec = _state["encoder"].encode(
            [head["encoder"]["prefix"] + text], normalize_embeddings=True, show_progress_bar=False
        )[0].astype("float64")

        def calibrated(name: str) -> float:
            h = head["heads"][name]
            z = float(np.dot(np.asarray(h["coef"]), vec) + h["intercept"])
            return _sigmoid(h["platt_a"] * z + h["platt_b"])

        sub = head["heads"]["subtype"]
        logits = np.asarray(sub["coef"]) @ vec + np.asarray(sub["intercept"])
        probs = np.exp(logits - logits.max())
        probs /= probs.sum()
        best = int(probs.argmax())
        return SemanticScores(
            p_emergency=calibrated("emergency"),
            p_adviser=calibrated("adviser"),
            subtype=sub["classes"][best],
            subtype_confidence=float(probs[best]),
            p_refuse=calibrated("refuse") if "refuse" in head["heads"] else 0.0,
        )
    except Exception as exc:
        logger.error("semantic safety inference failed: %s", exc)
        return None
