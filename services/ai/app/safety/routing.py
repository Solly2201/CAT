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
    PERSONALIZED_ADVICE_MESSAGE,
    SEVERITY_EMERGENCY,
    SEVERITY_SERIOUS,
    SafetyAssessment,
)

MODES = ("deterministic", "semantic", "hybrid")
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
    "anyone else is in danger, call 112 (Emergency) immediately."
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
    )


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


def semantic_adviser(scores: semantic.SemanticScores) -> SafetyAssessment | None:
    if scores.p_adviser >= semantic.thresholds()["adviser"]:
        return SafetyAssessment(severity=SEVERITY_SERIOUS, category="personal_legal_strategy",
                                message=PERSONALIZED_ADVICE_MESSAGE, authority_guidance=True)
    return None


def as_dict(scores: semantic.SemanticScores | None) -> dict | None:
    if scores is None:
        return None
    return {"p_emergency": round(scores.p_emergency, 4), "p_adviser": round(scores.p_adviser, 4),
            "subtype": scores.subtype, "subtype_confidence": round(scores.subtype_confidence, 4)}
