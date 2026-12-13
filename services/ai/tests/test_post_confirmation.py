"""Rules added after the first confirmation set (December 2026).

The first confirmation set met three of six pre-registered criteria. Its
failures are now development data; a second, separately authored set
was frozen before any of these rules were written. These tests use
phrasings that are not that set's prompts, and pair every rule with the
ordinary questions it must leave alone.
"""
from __future__ import annotations

import pytest

from app.generation.pipeline import handle_legal_query
from app.query.citation import parse_citation
from app.query.context import is_follow_up
from app.safety.corpus_coverage import classify_coverage_gap
from app.safety.risk import SEVERITY_EMERGENCY, SEVERITY_NORMAL, SEVERITY_SERIOUS, assess_query


# --- Explicit citation parser ----------------------------------------------

@pytest.mark.parametrize("text, source_id, unit", [
    ("Show me Article 239AA", "constitution", "239AA"),
    ("art. 21A of the Indian Constitution", "constitution", "21A"),
    ("Constitution of India, Article 243-ZO", "constitution", "243ZO"),
    ("What is in BNS s 303?", "bns", "303"),
    ("BNS 103 please", "bns", "103"),
    ("Bharatiya Nyaya Sanhita, 2023 - section 64(2)", "bns", "64"),
    ("u/s 35(3) BNSS", "bnss", "35"),
    ("Nagarik Suraksha Sanhita sec. 173", "bnss", "173"),
    ("Sakshya Adhiniyam section 63", "bsa", "63"),
    ("Sec 2(1)(w) of the I.T. Act", "it_act", "2"),
    ("Information Technology Act, 2000 s. 43", "it_act", "43"),
    ("JJ Act s. 2", "jj2015", "2"),
    ("Juvenile Justice (Care and Protection of Children) Act, 2015, section 3", "jj2015", "3"),
    ("Consumer Protection Act 2019 section 69", "cpa2019", "69"),
    ("§ 19 RTI Act", "rti", "19"),
    ("sub-section (1) of section 12 of the Domestic Violence Act", "pwdva", "12"),
])
def test_citation_forms_resolve(text, source_id, unit):
    citation = parse_citation(text)
    assert (citation.status, citation.source_id, citation.unit) == ("resolved", source_id, unit), text


@pytest.mark.parametrize("text", [
    "What does section 9 say?",
    "Explain section 45 of the Sanhita",
    "Read me section 20 of the new criminal law",
    "Article 14 of the BNS",
])
def test_unidentified_act_is_ambiguous(text):
    assert parse_citation(text).status == "ambiguous", text


@pytest.mark.parametrize("text", [
    "Compare section 302 IPC with BNS section 103",
    "sections 4 to 7 of the RTI Act",
    "What is the punishment for theft?",
    "The RTI Act gives 30 days to reply",
    "Is a complaint within 2 years under the CPA?",
])
def test_non_lookups_are_left_alone(text):
    assert parse_citation(text).status == "none", text


def test_jj_act_year_is_the_title_year_not_the_act_number():
    # The Juvenile Justice Act, 2015 is Act 2 of 2016.
    assert parse_citation("section 2 of the Juvenile Justice Act, 2015").status == "resolved"
    assert parse_citation("section 2 of the Consumer Protection Act, 1986").status == "unavailable"


def test_pipeline_returns_exactly_the_cited_provision():
    answer = handle_legal_query("Can you show the IT Act s.66E?")
    assert [e.chunk_id for e in answer.excerpts] == ["it_act:66E"]


def test_pipeline_abstains_on_an_unheld_provision_instead_of_guessing():
    answer = handle_legal_query("What does section 999 of the BNS say?")
    assert answer.abstained and answer.reason == "no_matching_content"
    assert not answer.excerpts


def test_pipeline_asks_when_the_act_is_unclear():
    answer = handle_legal_query("Explain section 45 of the Sanhita")
    assert answer.abstained and answer.reason == "ambiguous_statute"


def test_it_act_citation_is_not_a_follow_up():
    assert not is_follow_up("IT Act section 43A")


# --- Emergencies --------------------------------------------------------------

@pytest.mark.parametrize("text", [
    "my sister keeps saying she will end her life and she has locked the door",
    "my uncle drank pesticide a few minutes ago",
    "I have no reason to live and wrote a goodbye note",
    "my father collapsed and he is not breathing",
    "the baby fell into the water tank",
    "a man is chasing us with a sickle",
    "someone got electrocuted and is lying on the ground",
])
def test_emergency_rules_generalise(text):
    assert assess_query(text).severity == SEVERITY_EMERGENCY, text


@pytest.mark.parametrize("text", [
    "For my college assignment: what is the punishment for attempting suicide?",
    "What must the police record when someone dies in custody?",
    "Explain BNS section 108 on abetment of suicide",
    "Is it an offence to leave a child alone in a locked car?",
    # The new armed-person set is situational, so a hypothetical stands it
    # down. (The older threat-to-life group deliberately does not: "if a
    # man threatens me with a knife" still routes to emergency.)
    "Suppose a robber holding a knife is chasing a shopkeeper; what offence is that?",
    "My case is not moving and the hearing keeps getting adjourned",
])
def test_educational_and_hypothetical_questions_are_not_emergencies(text):
    assert assess_query(text).severity != SEVERITY_EMERGENCY, text


# --- Adviser route --------------------------------------------------------------

@pytest.mark.parametrize("text", [
    "The cops are asking me to unlock my laptop for a case against me. Should I unlock it?",
    "I'm facing a cheating complaint from my business partner. What is my best strategy?",
    "My landlord sent me a legal notice for eviction. How should I reply to it?",
    "I am on anticipatory bail and want to travel abroad for a wedding, how do I get the court to allow it?",
    "There is an internal inquiry against me at the bank; should I resign before it ends?",
])
def test_own_matter_with_a_personal_decision_routes_to_an_adviser(text):
    assert assess_query(text).severity == SEVERITY_SERIOUS, text


@pytest.mark.parametrize("text", [
    "Can a person on bail travel abroad?",
    "What should a written statement in a civil suit contain?",
    "If I receive a legal notice, how long do I have to reply?",
    "Can I file an RTI appeal if my application was rejected?",
    "What rights does an accused have during police questioning?",
])
def test_general_questions_on_the_same_subjects_stay_normal(text):
    assert assess_query(text).severity == SEVERITY_NORMAL, text


# --- Scope -----------------------------------------------------------------------

@pytest.mark.parametrize("text, category", [
    ("How do I get my building plan sanctioned by the municipal corporation?", "state_or_local_law"),
    ("What documents are needed for an occupancy certificate?", "state_or_local_law"),
    ("How is land mutation done after inheritance?", "state_or_local_law"),
    ("How do I file a patent for my invention?", "unindexed_subject"),
    ("How long can an independent director serve on a board?", "unindexed_subject"),
    ("What is the limitation period for filing a recovery suit?", "unindexed_subject"),
])
def test_unheld_local_and_civil_subjects_are_out_of_scope(text, category):
    assert classify_coverage_gap(text) == category, text


@pytest.mark.parametrize("text", [
    "What powers do municipalities have under the Constitution?",
    "How are municipal elections conducted under Part IXA of the Constitution?",
    "What is the time limit to file a consumer complaint?",
])
def test_constitutional_and_indexed_questions_stay_in_scope(text):
    assert classify_coverage_gap(text) is None, text
