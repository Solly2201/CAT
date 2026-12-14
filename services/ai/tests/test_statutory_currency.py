"""Statutory currency: corpus editions, amendment text and the currency register.

These pin the December 2026 corrections: the Consumer Protection Act
consolidation as on 1 September 2026 (Tribunals Reforms Act, 2026), the
Constitution consolidation as on 10 September 2026, and the register of
verified events that postdate those texts (app.ingestion.currency).
"""
from __future__ import annotations

import pytest

from app.generation.pipeline import handle_legal_query
from app.ingestion.currency import CURRENCY_REGISTER, IN_FORCE, PENDING
from app.ingestion.pipeline import load_chunks
from app.ingestion.sources import APPROVED_SOURCES
from app.retrieval.search import get_section


def _units(source_id: str) -> dict:
    return {c.unit_number: c for c in load_chunks(source_id)}


# --- Consumer Protection Act, section 55(1A) -----------------------------

def test_cpa_55_1a_carries_the_2026_substitution():
    text = _units("cpa2019")["55"].text
    assert "Tribunals Reforms Act, 2026" in text
    assert "manner of selection" in text
    # The superseded 2021 wording is gone.
    assert "after the commencement of the Tribunal Reforms Act, 2021" not in text


def test_cpa_edition_and_boundaries():
    units = _units("cpa2019")
    assert len(units) == 107
    assert "As on 1 September 2026" in APPROVED_SOURCES["cpa2019"].as_on_date
    # Page watermark and end matter stay out of the statutory text.
    assert not [u for u, c in units.items() if "IndiaCode" in c.text]
    assert "STATEMENT OF OBJECTS AND REASONS" not in units["107"].text


def test_cpa_55_explicit_request_returns_current_text():
    answer = handle_legal_query("Show section 55 of the Consumer Protection Act.")
    assert [e.chunk_id for e in answer.excerpts] == ["cpa2019:55"]
    assert "Tribunals Reforms Act, 2026" in answer.excerpts[0].text


# --- Constitution, consolidation as on 10 September 2026 ----------------

def test_constitution_edition_restores_previously_missing_articles():
    units = _units("constitution")
    assert len(units) == 471
    # Absent from the 2020-derived extraction: amended articles whose
    # header begins with an amendment marker, and the 106th Amendment.
    for article in ("81", "170", "239AA", "330A", "332A", "39A", "350A"):
        assert article in units, article
    assert units["81"].title == "Composition of the House of the People"
    assert "Reservation of seats for women" in units["330A"].title


def test_constitution_text_is_free_of_page_furniture():
    for chunk in load_chunks("constitution"):
        assert "THE CONSTITUTION OF INDIA" not in chunk.text, chunk.chunk_id
        assert "Subs. by the Constitution" not in chunk.text, chunk.chunk_id
        assert "Ins. by the Constitution" not in chunk.text, chunk.chunk_id


def test_omitted_articles_are_not_indexed():
    units = _units("constitution")
    for article in ("31", "2A", "242", "259"):
        assert article not in units, article


# --- Currency register ---------------------------------------------------

def test_every_register_entry_names_an_indexed_provision():
    for chunk_id in CURRENCY_REGISTER:
        source_id, unit = chunk_id.split(":")
        assert unit in _units(source_id), chunk_id


def test_register_covers_every_article_of_the_107th_amendment():
    amended = {k for k, v in CURRENCY_REGISTER.items()
               if v.instrument.startswith("Constitution (One Hundred and Seventh")}
    assert amended == {f"constitution:{a}" for a in ("54", "55", "81", "82", "170", "330", "332", "334A")}
    assert all(CURRENCY_REGISTER[k].status == IN_FORCE for k in amended)


@pytest.mark.parametrize("question", [
    "Show Article 81 of the Constitution.",
    "What does Article 334A of the Constitution say?",
])
def test_superseded_article_is_withheld_with_the_amending_act(question):
    answer = handle_legal_query(question)
    assert answer.excerpts == []
    assert answer.reason == "superseded_text"
    assert "One Hundred and Seventh" in answer.message


def test_pending_change_is_released_with_a_dated_notice():
    answer = handle_legal_query("Show section 43A of the Information Technology Act.")
    assert [e.chunk_id for e in answer.excerpts] == ["it_act:43A"]
    assert "13 May 2027" in answer.excerpts[0].coverage_note
    assert CURRENCY_REGISTER["it_act:43A"].status == PENDING


def test_bns_106_notes_uncommenced_subsection():
    answer = handle_legal_query("Show section 106 of the Bharatiya Nyaya Sanhita.")
    assert [e.chunk_id for e in answer.excerpts] == ["bns:106"]
    assert "Sub-section (2)" in answer.excerpts[0].coverage_note


def test_document_browser_shows_currency_notice():
    section = get_section("constitution", "81")
    assert "One Hundred and Seventh" in section["coverage_note"]
    assert "Currency notice" not in get_section("constitution", "21")["coverage_note"]


@pytest.mark.usefixtures("deterministic_routing")
def test_unaffected_citation_is_unchanged():
    answer = handle_legal_query("Show Article 21A of the Constitution.")
    assert [e.chunk_id for e in answer.excerpts] == ["constitution:21A"]
    assert answer.message is None
    assert answer.excerpts[0].citation["unit"] == "Article 21A"
