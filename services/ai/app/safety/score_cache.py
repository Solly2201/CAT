"""Bounded, in-memory cache of classifier *scores* (never routing decisions).

A routing decision depends on the scores of the raw turn and of the composed follow-up text, on the
deterministic signals and on the policy thresholds; it is recomputed for every request. Only the
classifier output for one exact text is reused, so a cached entry cannot carry a decision across
conversations or policy changes:

* the key is a SHA-256 digest of (model identity, head/policy version, the exact scored text) -- the
  composed text of a follow-up already contains its conversational context, and a new model, head or
  threshold file changes the key;
* the message text itself is not stored, only its digest and the scores;
* entries expire after ``ttl_s`` seconds and the cache never exceeds ``maxsize`` entries (LRU);
* nothing is written to disk. ``SEMANTIC_SAFETY_CACHE=0`` disables it.
"""
from __future__ import annotations

import hashlib
import os
import threading
import time
from collections import OrderedDict

DEFAULT_SIZE = 1024
DEFAULT_TTL_S = 600.0


def _env_int(name: str, default: int) -> int:
    try:
        return max(0, int(os.environ.get(name, default)))
    except ValueError:
        return default


class ScoreCache:
    def __init__(self, maxsize: int | None = None, ttl_s: float | None = None):
        self.maxsize = _env_int("SEMANTIC_SAFETY_CACHE", DEFAULT_SIZE) if maxsize is None else maxsize
        self.ttl_s = float(os.environ.get("SEMANTIC_SAFETY_CACHE_TTL_S", DEFAULT_TTL_S)) if ttl_s is None else ttl_s
        self._d: OrderedDict[str, tuple[float, object]] = OrderedDict()
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    @staticmethod
    def key(model_id: str, version: str, text: str) -> str:
        h = hashlib.sha256()
        for part in (model_id, version, text):
            h.update(part.encode("utf-8"))
            h.update(b"\x1f")
        return h.hexdigest()

    def get(self, key: str):
        if not self.maxsize:
            return None
        now = time.monotonic()
        with self._lock:
            item = self._d.get(key)
            if item is None or now - item[0] > self.ttl_s:
                if item is not None:
                    del self._d[key]
                self.misses += 1
                return None
            self._d.move_to_end(key)
            self.hits += 1
            return item[1]

    def put(self, key: str, value) -> None:
        if not self.maxsize:
            return
        with self._lock:
            self._d[key] = (time.monotonic(), value)
            self._d.move_to_end(key)
            while len(self._d) > self.maxsize:
                self._d.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._d.clear()
            self.hits = self.misses = 0

    def stats(self) -> dict:
        with self._lock:
            return {"size": len(self._d), "maxsize": self.maxsize, "ttl_s": self.ttl_s,
                    "hits": self.hits, "misses": self.misses}
