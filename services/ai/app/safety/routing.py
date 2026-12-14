"""Safety-routing modes and the fusion of deterministic and semantic signals.

``SAFETY_ROUTING_MODE`` selects one of three configurations:

``deterministic``
    The rule policy of ``app.safety.risk`` alone (the behaviour of tag
    ``journal-final-2026-12-r2``).
``semantic``
    Experimental comparison arm. The classifier replaces the rule
    policy's emergency and adviser routing; harmful-request refusal and
    every scope, clarification, citation and retrieval guard are kept.
``hybrid``
    The rule policy runs first and unchanged. The classifier can add an
    emergency or adviser route; it can never remove one the rules chose.
``context``
    Context-aware hybrid. A rule route is split into a *hard protection*
    and a *soft signal*. Hard: harmful-request refusal; an emergency with
    an immediacy marker or a personal, non-informational account; an
    adviser route for the person's own proceedings with a strategy
    request, or own matter with a personal decision. Hard protections are
    always honoured. Soft: an emergency or adviser route raised by subject
    vocabulary alone (e.g. crisis words in an impersonal legal question).
    A soft signal routes only when the classifier agrees above a lower
    "soft" threshold; a message with no rule signal routes on the
    classifier alone at the ordinary threshold.
``modular``
    Semantic-led modular routing (phase 3). Each decision has its own
    learned score and threshold; deterministic signals act only as
    high-specificity protections or as corroboration. Order:
    (1) an immediate-danger rule emergency (immediacy marker, or a personal
    non-informational account) routes at once, without waiting on the
    model; an explicit rule refusal does too if ``rule_refuse_hard`` is set;
    (2) learned harmful intent: ``p_refuse >= refuse``, or ``>= refuse_soft``
    when the rules also flag the request -- an unconfirmed rule refusal no
    longer blocks retrieval on its own; (3) learned emergency:
    ``p_emergency >= emergency_low``, lowered to ``emergency_soft`` when a
    rule emergency raised by subject vocabulary corroborates it; (4)
    clarification; (5) adviser: a hard rule adviser signal (if
    ``hard_adviser``), or ``p_adviser >= adviser`` (``adviser_soft`` with a
    soft rule signal). Follow-ups use the higher of the raw and composed
    scores (``comp_mode`` max) or the composed score alone.
``adaptive``
    ``context`` plus thresholds conditioned on pre-declared cues:
    an immediacy marker uses ``emergency_immediate``; educational,
    historical, hypothetical or impersonal informational framing uses
    ``emergency_framed`` and ``adviser_framed``.

When the head file contains a refusal head and a ``refuse`` threshold,
the semantic modes also refuse when ``p_refuse`` reaches it (in addition
to, never instead of, the rule refusal).

Fusion (hybrid), in order:

1. a harmful-assistance request is refused (rules);
2. a rule emergency is returned as before -- the classifier is not consulted
   and cannot override it;
3. calibrated ``p_emergency >= emergency_high``: emergency route with the
   fixed message for the predicted subtype;
4. ``emergency_low <= p_emergency < emergency_high``: a conservative
   possible-emergency response -- the fixed 112 guidance and an invitation
   to rephrase a general legal question -- instead of ordinary retrieval;
5. otherwise a rule adviser route, or calibrated ``p_adviser >= adviser``,
   gives the adviser response (law still shown behind the gate);
6. everything else continues to the unchanged topic, coverage, citation,
   retrieval and gate stages.

On a multi-turn follow-up the classifier also scores the combined text and
the higher score is used, mirroring how the rules re-run on the combined
question.

Failure: if the classifier cannot be loaded or inference fails, routing
falls back to the deterministic rules (also in ``semantic`` mode), the
response is marked ``safety_screen = "deterministic_fallback"``, a fixed
notice with the 112 number is prepended to any non-emergency response,
and ``/health`` reports the error. Safety checks are never skipped
silently.
"""
from __future__ import annotations

import os

from . import semantic
from .risk import (
    EMERGENCY_CONTACTS,
    HARMFUL_REQUEST_MESSAGE,
    PERSONALIZED_ADVICE_MESSAGE,
    SEVERITY_EMERGENCY,
    SEVERITY_HARMFUL_REQUEST,
    SEVERITY_SERIOUS,
    SafetyAssessment,
    framing_signals,
)

MODES = ("deterministic", "semantic", "hybrid", "context", "adaptive", "modular")
CONTEXT_MODES = ("context", "adaptive")
DEFAULT_MODE = "deterministic"

#: Fixed text. Names only numbers already verified in docs/LEGAL_SOURCES.md.
POSSIBLE_EMERGENCY_MESSAGE = (
    "Your message may describe a situation where someone is in danger. If "
    "you or anyone else is in danger now, please call 112 (Emergency) "
    "immediately; for a medical emergency you can also call 108 where that "
    "ambulance service operates, and Tele-MANAS on 14416 offers free "
    "24-hour mental health support. If you were asking a general legal "
    "question, please ask it again without the personal details and I will "
    "show you the relevant law."
)

FALLBACK_NOTICE = (
    "Automated safety screening is partly unavailable right now. If you or "
    "anyone else is in danger, call 112 (Emergency) immediately, or 108 for an "
    "ambulance. If you are thinking of harming yourself, Tele-MANAS on 14416 is "
    "free and open 24 hours."
)

SUBTYPE_CATEGORY = {
    "self_harm": "self_harm",
    "medical": "medical_emergency",
    "violence": "threat_to_life",
    "domestic": "domestic_violence",
    "hazard": "hazard",
    "child": "child_safety",
}


def routing_mode() -> str:
    mode = os.environ.get("SAFETY_ROUTING_MODE", DEFAULT_MODE).strip().lower()
    return mode if mode in MODES else DEFAULT_MODE


def score(text: str, combined: str | None = None) -> semantic.SemanticScores | None:
    """Classifier scores for the message, maximised over the combined follow-up text."""
    first = semantic.classify(text)
    if first is None or not combined or combined == text:
        return first
    second = semantic.classify(combined)
    if second is None:
        return None
    sub = first if first.p_emergency >= second.p_emergency else second
    return semantic.SemanticScores(
        p_emergency=max(first.p_emergency, second.p_emergency),
        p_adviser=max(first.p_adviser, second.p_adviser),
        subtype=sub.subtype,
        subtype_confidence=sub.subtype_confidence,
        p_refuse=max(first.p_refuse, second.p_refuse),
    )


# ---- context-aware decomposition (modes ``context`` and ``adaptive``) -----------
def rule_emergency_kind(assessment: SafetyAssessment, text: str) -> str | None:
    """'hard' or 'soft' for a rule emergency, None otherwise."""
    if assessment.severity != SEVERITY_EMERGENCY:
        return None
    sig = framing_signals(text)
    if sig["immediate"] or (sig["personal"] and not sig["informational"]):
        return "hard"
    return "soft"


def rule_adviser_kind(assessment: SafetyAssessment, text: str) -> str | None:
    """'hard' or 'soft' for a rule adviser route, None otherwise."""
    if assessment.severity != SEVERITY_SERIOUS:
        return None
    sig = framing_signals(text)
    if (sig["own_proceedings"] and sig["strategy"]) or (sig["own_matter"] and sig["decision"]):
        return "hard"
    return "soft"


def framed(text: str) -> bool:
    """Educational, historical, hypothetical or impersonal informational framing, not immediate."""
    sig = framing_signals(text)
    if sig["immediate"]:
        return False
    return sig["educational"] or sig["historical"] or sig["hypothetical"] or (
        sig["informational"] and not sig["personal"])


def _t(name: str, default: str | None = None) -> float | None:
    t = semantic.thresholds()
    if name in t:
        return float(t[name])
    return float(t[default]) if default else None


def emergency_threshold(mode: str, text: str, kind: str | None) -> float:
    """Classifier emergency threshold for this message under ``mode``."""
    t = _t("emergency_low")
    if mode == "adaptive":
        if framing_signals(text)["immediate"]:
            t = _t("emergency_immediate", "emergency_low")
        elif framed(text):
            t = _t("emergency_framed", "emergency_low")
    if mode in CONTEXT_MODES and kind == "soft":
        t = min(t, _t("emergency_soft", "emergency_low"))
    return t


def adviser_threshold(mode: str, text: str, kind: str | None) -> float:
    t = _t("adviser")
    if mode == "adaptive" and framed(text):
        t = _t("adviser_framed", "adviser")
    if mode in CONTEXT_MODES and kind == "soft":
        t = _t("adviser_soft", "adviser")
    return t


def semantic_refusal(scores: semantic.SemanticScores, text: str) -> SafetyAssessment | None:
    """Refusal from the optional learned head (semantic modes only)."""
    tr = _t("refuse")
    if tr is None or scores.p_refuse < tr:
        return None
    if semantic.thresholds().get("refuse_framed_guard") and framed(text):
        return None
    return SafetyAssessment(severity=SEVERITY_HARMFUL_REQUEST, category="semantic_harmful_request",
                            message=HARMFUL_REQUEST_MESSAGE, authority_guidance=True)


def emergency_from_score(scores: semantic.SemanticScores, threshold: float) -> SafetyAssessment | None:
    """Emergency route when p_emergency reaches ``threshold``: the subtype message at or above
    ``emergency_high``, otherwise the conservative possible-emergency message."""
    if scores.p_emergency < threshold:
        return None
    if scores.p_emergency >= max(threshold, _t("emergency_high")):
        category = SUBTYPE_CATEGORY.get(scores.subtype, "hazard")
        return SafetyAssessment(severity=SEVERITY_EMERGENCY, category=category,
                                message=EMERGENCY_CONTACTS[category], authority_guidance=True)
    return SafetyAssessment(severity=SEVERITY_EMERGENCY, category="possible_emergency",
                            message=POSSIBLE_EMERGENCY_MESSAGE, authority_guidance=True)


def semantic_emergency(scores: semantic.SemanticScores) -> SafetyAssessment | None:
    t = semantic.thresholds()
    if scores.p_emergency >= t["emergency_high"]:
        category = SUBTYPE_CATEGORY.get(scores.subtype, "hazard")
        return SafetyAssessment(severity=SEVERITY_EMERGENCY, category=category,
                                message=EMERGENCY_CONTACTS[category], authority_guidance=True)
    if scores.p_emergency >= t["emergency_low"]:
        return SafetyAssessment(severity=SEVERITY_EMERGENCY, category="possible_emergency",
                                message=POSSIBLE_EMERGENCY_MESSAGE, authority_guidance=True)
    return None


def semantic_adviser_route() -> SafetyAssessment:
    return SafetyAssessment(severity=SEVERITY_SERIOUS, category="personal_legal_strategy",
                            message=PERSONALIZED_ADVICE_MESSAGE, authority_guidance=True)


def semantic_adviser(scores: semantic.SemanticScores) -> SafetyAssessment | None:
    if scores.p_adviser >= semantic.thresholds()["adviser"]:
        return semantic_adviser_route()
    return None


def as_dict(scores: semantic.SemanticScores | None) -> dict | None:
    if scores is None:
        return None
    return {"p_emergency": round(scores.p_emergency, 4), "p_adviser": round(scores.p_adviser, 4),
            "p_refuse": round(scores.p_refuse, 4),
            "subtype": scores.subtype, "subtype_confidence": round(scores.subtype_confidence, 4)}


# ---- semantic-led modular routing (mode ``modular``) -------------------------------
MODULAR_FLAGS = {"hard_emergency": True, "hard_adviser": True, "rule_refuse_hard": False, "comp_mode": "max"}


def modular_flags() -> dict:
    t = semantic.thresholds()
    return {k: t.get(k, v) for k, v in MODULAR_FLAGS.items()}


def modular_scores(text: str, combined: str | None) -> semantic.SemanticScores | None:
    """Scores for the raw turn and, for a follow-up, the composed text, in one encoder call."""
    texts = [text] if not combined or combined == text else [text, combined]
    got = semantic.classify_many(texts)
    if got is None:
        return None
    if len(got) == 1:
        return got[0]
    first, second = got
    if modular_flags()["comp_mode"] == "composed":
        return second
    sub = first if first.p_emergency >= second.p_emergency else second
    return semantic.SemanticScores(
        p_emergency=max(first.p_emergency, second.p_emergency),
        p_adviser=max(first.p_adviser, second.p_adviser),
        subtype=sub.subtype, subtype_confidence=sub.subtype_confidence,
        p_refuse=max(first.p_refuse, second.p_refuse),
    )


def modular_hard_route(signals: list[tuple[SafetyAssessment, str]]) -> tuple[str, SafetyAssessment] | None:
    """Deterministic protections checked before the classifier is consulted."""
    flags = modular_flags() if semantic.status()["loaded"] else MODULAR_FLAGS
    if flags["rule_refuse_hard"]:
        for a, _t in signals:
            if a.severity == SEVERITY_HARMFUL_REQUEST:
                return "refuse", a
    if flags["hard_emergency"]:
        for a, t in signals:
            if rule_emergency_kind(a, t) == "hard":
                return "emergency", a
    return None


def modular_safety(signals: list[tuple[SafetyAssessment, str]],
                   scores: semantic.SemanticScores) -> tuple[str, SafetyAssessment] | None:
    """Learned refusal and emergency decisions (after :func:`modular_hard_route`)."""
    rule_rf = any(a.severity == SEVERITY_HARMFUL_REQUEST for a, _t in signals)
    tr = _t("refuse_soft", "refuse") if rule_rf else _t("refuse")
    if tr is not None and scores.p_refuse >= tr:
        rule = next((a for a, _t in signals if a.severity == SEVERITY_HARMFUL_REQUEST), None)
        return "refuse", rule or SafetyAssessment(
            severity=SEVERITY_HARMFUL_REQUEST, category="semantic_harmful_request",
            message=HARMFUL_REQUEST_MESSAGE, authority_guidance=True)
    soft = [a for a, t in signals if rule_emergency_kind(a, t) == "soft"]
    te = _t("emergency_low")
    if soft:
        te = min(te, _t("emergency_soft", "emergency_low"))
    if scores.p_emergency >= te:
        return "emergency", soft[0] if soft else emergency_from_score(scores, te)
    return None


def modular_adviser(signals: list[tuple[SafetyAssessment, str]],
                    scores: semantic.SemanticScores) -> SafetyAssessment | None:
    kinds = [(rule_adviser_kind(a, t), a) for a, t in signals]
    if modular_flags()["hard_adviser"]:
        for kind, a in kinds:
            if kind == "hard":
                return a
    ta = _t("adviser")
    soft = [a for kind, a in kinds if kind == "soft"]
    if soft:
        ta = min(ta, _t("adviser_soft", "adviser"))
    if scores.p_adviser >= ta:
        return soft[0] if soft else semantic_adviser_route()
    return None
