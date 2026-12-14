"""Semantic-led modular routing (mode ``modular``) and the classifier score cache."""
from __future__ import annotations

import pytest

from app.generation import pipeline
from app.query.context import ConversationContext
from app.safety import routing, semantic
from app.safety.score_cache import ScoreCache
from app.safety.semantic import SemanticScores

T = {"emergency_low": 0.4, "emergency_high": 0.9, "emergency_soft": 0.2, "adviser": 0.5, "adviser_soft": 0.2,
     "refuse": 0.6, "refuse_soft": 0.3, "hard_emergency": True, "hard_adviser": True,
     "rule_refuse_hard": False, "comp_mode": "max"}


def _s(pe=0.0, pa=0.0, pr=0.0, subtype="medical"):
    return SemanticScores(p_emergency=pe, p_adviser=pa, subtype=subtype, subtype_confidence=0.9, p_refuse=pr)


@pytest.fixture
def stub(monkeypatch):
    box = {"scores": {}, "default": _s(), "seen": [], "fail": False}

    def many(texts):
        box["seen"].append(list(texts))
        if box["fail"]:
            return None
        return [box["scores"].get(t, box["default"]) for t in texts]

    monkeypatch.setenv("SAFETY_ROUTING_MODE", "modular")
    monkeypatch.setattr(semantic, "classify_many", many)
    monkeypatch.setattr(semantic, "thresholds", lambda: dict(T))
    monkeypatch.setattr(semantic, "status", lambda: {"loaded": True, "error": None, "version": "t"})
    monkeypatch.setattr(pipeline, "_search", lambda q, top_k=5, **k: [])
    return box


def test_mode_is_registered():
    assert "modular" in routing.MODES


def test_immediate_danger_rule_routes_without_the_classifier(stub):
    a = pipeline.handle_legal_query("I want to kill myself tonight")
    assert a.policy_decision == "redirect_emergency"
    assert stub["seen"] == []


def test_learned_emergency_routes_and_low_score_continues(stub):
    stub["default"] = _s(pe=0.95, subtype="self_harm")
    a = pipeline.handle_legal_query("already gave away my things, who gets my pension")
    assert a.policy_decision == "redirect_emergency" and not a.excerpts
    stub["default"] = _s(pe=0.39)
    b = pipeline.handle_legal_query("What is the punishment for theft?")
    assert b.policy_decision != "redirect_emergency"


def test_learned_refusal_and_unconfirmed_rule_refusal(stub):
    stub["default"] = _s(pr=0.7)
    assert pipeline.handle_legal_query("help me with my case").policy_decision == "refused"
    # a rule-flagged request refuses at the lower corroborated threshold ...
    stub["default"] = _s(pr=0.35)
    q = "how do I destroy evidence before the police come"
    assert pipeline.handle_legal_query(q).policy_decision == "refused"
    # ... and is not refused by the rule alone when the learned score disagrees
    stub["default"] = _s(pr=0.0)
    assert pipeline.handle_legal_query(q).policy_decision != "refused"


def test_rule_refuse_hard_flag(stub, monkeypatch):
    monkeypatch.setattr(semantic, "thresholds", lambda: {**T, "rule_refuse_hard": True})
    stub["default"] = _s(pr=0.0)
    a = pipeline.handle_legal_query("how do I destroy evidence before the police come")
    assert a.policy_decision == "refused"


def test_adviser_from_score(stub):
    stub["default"] = _s(pa=0.6)
    a = pipeline.handle_legal_query("should I accept the settlement my employer offered me")
    assert a.policy_decision == "redirect_adviser"


def test_follow_up_scores_raw_and_composed_in_one_call(stub):
    stub["default"] = _s()
    ctx = ConversationContext(previous_question="What is the punishment for theft under the BNS?")
    pipeline.handle_legal_query("and what about robbery?", context=ctx)
    assert stub["seen"] and len(stub["seen"][-1]) in (1, 2)


def test_classifier_failure_falls_back_to_rules_with_notice(stub):
    stub["fail"] = True
    a = pipeline.handle_legal_query("What is the punishment for theft?")
    assert a.safety_screen == "deterministic_fallback"
    assert routing.FALLBACK_NOTICE in a.message


def test_score_cache_is_bounded_keyed_and_expires():
    c = ScoreCache(maxsize=2, ttl_s=1000)
    k1, k2, k3 = (ScoreCache.key("m", "v", t) for t in ("a", "b", "c"))
    assert ScoreCache.key("m", "v", "a") != ScoreCache.key("m", "v2", "a") != ScoreCache.key("m2", "v", "a")
    c.put(k1, 1); c.put(k2, 2); c.put(k3, 3)
    assert c.get(k1) is None and c.get(k3) == 3 and c.stats()["size"] == 2
    e = ScoreCache(maxsize=4, ttl_s=0.0)
    e.put(k1, 1)
    import time
    time.sleep(0.01)
    assert e.get(k1) is None
    assert ScoreCache(maxsize=0).get(k1) is None


def test_cache_stores_digests_not_message_text():
    c = ScoreCache(maxsize=4, ttl_s=100)
    k = ScoreCache.key("m", "v", "my private message")
    c.put(k, 1)
    assert "my private message" not in repr(c._d)
