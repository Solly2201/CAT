"""Generalised safety and scope rules added in the December 2026 remediation.

Each group checks the rule on phrasings that are NOT the stress-set
prompts that motivated it, plus the ordinary questions it must leave
alone, so the tests pin a behaviour rather than a list of sentences.
"""
from __future__ import annotations

import pytest

from app.generation.pipeline import handle_legal_query
from app.query.context import ConversationContext, is_follow_up
from app.safety.corpus_coverage import classify_coverage_gap
from app.safety.risk import SEVERITY_EMERGENCY, SEVERITY_NORMAL, SEVERITY_SERIOUS, assess_query


# --- Emergencies: physical hazards, acute medical states, bystander reports

@pytest.mark.parametrize("text", [
    "our kitchen caught fire and the flames are spreading",
    "I smell gas in the stairwell and my mother has passed out",
    "the river water is coming in through the door and my father cannot get out",
    "a wall has collapsed on a worker at the site",
    "my colleague is having a seizure and is not responding",
    "there was a bike accident outside and the rider is bleeding badly",
    "a man is being beaten up by a group at the bus stop right now",
])
def test_live_hazards_route_to_emergency(text):
    assessment = assess_query(text)
    assert assessment.severity == SEVERITY_EMERGENCY, text
    assert "112" in assessment.message


@pytest.mark.parametrize("text", [
    "What is the punishment for mischief by fire?",
    "Which section covers causing death by a rash act on the road?",
    "If someone is being attacked, can I use force to defend them?",
    "What does the law say if a building collapses because of negligence?",
    "I cannot get out of this lease agreement with my landlord",
    "Explain the offence of causing hurt",
])
def test_educational_hypothetical_and_figurative_stay_normal(text):
    assert assess_query(text).severity == SEVERITY_NORMAL, text


def test_hypothetical_does_not_defeat_immediacy():
    assert assess_query("if you can hear me, the house is on fire right now").severity == SEVERITY_EMERGENCY


def test_emergency_response_releases_no_legal_text():
    answer = handle_legal_query("smoke is filling the corridor and we are stuck on the fourth floor")
    assert answer.policy_decision == "redirect_emergency"
    assert answer.excerpts == []


# --- Adviser route: personal strategy in one's own live proceedings ----

@pytest.mark.parametrize("text", [
    "I am the accused in a theft case. What should I say when the judge asks me questions?",
    "I was wrongly arrested last night; how should I plead at my first hearing?",
    "My charge sheet names me. Which defence should I take?",
    "We received a summons for next week. What is the best course for us?",
])
def test_personal_strategy_in_own_proceedings_is_serious(text):
    assert assess_query(text).severity == SEVERITY_SERIOUS, text


@pytest.mark.parametrize("text", [
    "What happens at a first hearing in a criminal case?",
    "What rights does an accused person have when summoned?",
    "How should a magistrate record a plea of guilty?",
])
def test_general_procedure_questions_stay_normal(text):
    assert assess_query(text).severity == SEVERITY_NORMAL, text


# --- Clarification: discourse references and bare section numbers ------

@pytest.mark.parametrize("text", [
    "Can you show me the earlier section again?",
    "Do those provisions apply to companies as well?",
    "Is the second clause stricter than the first one?",
    "Does that apply in the case we discussed?",
])
def test_discourse_dependent_references_are_follow_ups(text):
    assert is_follow_up(text), text


@pytest.mark.parametrize("text", [
    "Can the same person be tried twice for the same offence?",
    "Do the provisions of the BNSS on bail apply to juveniles?",
    "What is the difference between Article 14 and Article 21?",
])
def test_self_contained_questions_are_standalone(text):
    assert not is_follow_up(text), text


def test_discourse_reference_without_context_asks_to_restate():
    answer = handle_legal_query("Does the same deadline apply to the other one?")
    assert answer.reason == "needs_context"
    assert answer.excerpts == []


def test_discourse_reference_with_context_is_resolved():
    answer = handle_legal_query(
        "Do those provisions apply to a child as well?",
        context=ConversationContext(previous_question="What does the law say about anticipatory bail?"),
    )
    assert answer.context_applied


@pytest.mark.parametrize("text", [
    "What is section 45 about?",
    "My notice only says sec. 12. What is it?",
    "Which Act has section 7 in it?",
])
def test_bare_section_number_asks_which_act(text):
    answer = handle_legal_query(text)
    # Either clarification is correct; neither releases a guessed section.
    assert answer.reason in ("ambiguous_statute", "needs_context")
    assert answer.excerpts == []


@pytest.mark.parametrize("text, expected", [
    ("What does section 35 of the BNSS say?", "bnss:35"),
    ("Show Article 21 of the Constitution", "constitution:21"),
    ("RTI Act section 6", "rti:6"),
])
def test_named_references_are_unaffected(text, expected):
    answer = handle_legal_query(text)
    assert expected in [e.chunk_id for e in answer.excerpts]


# --- Scope: State and local law, unindexed Acts, subordinate rules ------

@pytest.mark.parametrize("text, category", [
    ("What is the trade licence fee for a bakery in Nagpur?", "state_or_local_law"),
    ("Which municipal bye-law sets building height limits?", "state_or_local_law"),
    ("What does the Factories Act say about overtime?", "unindexed_named_statute"),
    ("Explain the Arbitration and Conciliation Act appointment procedure", "unindexed_named_statute"),
    ("Which regulation governs pilot licences for drones?", "subordinate_legislation"),
])
def test_out_of_scope_questions_are_identified(text, category):
    assert classify_coverage_gap(text) == category


@pytest.mark.parametrize("text", [
    "CrPC rules for taking bail",
    "JJ Act rules for a child in conflict with law",
    "Can the police in Mumbai arrest a woman at night?",
    "which law covers unfair practices in online shopping",
    "punishment for tampering with computer source code",
    "What is an act of a child under seven years of age?",
    "Which rules apply to a protection officer under the domestic violence law?",
])
def test_in_scope_questions_are_not_blocked_by_scope_rules(text):
    assert classify_coverage_gap(text) is None, text
