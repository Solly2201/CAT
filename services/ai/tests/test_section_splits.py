"""Verify distinct statutory boundaries and source citations after ingestion."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.ingestion.pipeline import ingest_source, load_chunks  # noqa: E402
from app.ingestion.sources import get_source  # noqa: E402


def _by_unit(source_id):
    return {c.unit_number: c for c in load_chunks(source_id)}


def test_bns_217_is_its_own_chunk():
    chunks = _by_unit("bns")
    assert "217" in chunks
    c = chunks["217"]
    assert c.title.startswith("False information, with intent")
    assert "Whoever gives to any public servant any information" in c.text
    # The section's illustrations travelled with it, not with s.216.
    assert "falsely informs a policeman" in c.text


def test_bns_255_is_its_own_chunk():
    chunks = _by_unit("bns")
    assert "255" in chunks
    c = chunks["255"]
    assert c.title.startswith("Public servant disobeying direction of law")
    assert "knowingly disobeys any direction of the law" in c.text


def test_bns_hosts_no_longer_carry_the_split_sections():
    chunks = _by_unit("bns")
    assert "Whoever gives to any public servant any information" not in chunks["216"].text
    assert "knowingly disobeys any direction of the law" not in chunks["254"].text


def test_jj_61_is_its_own_chunk():
    chunks = _by_unit("jj2015")
    assert "61" in chunks
    c = chunks["61"]
    assert c.title == "Procedure for disposal of adoption proceedings"
    assert "Before issuing an adoption order" in c.text
    assert "Before issuing an adoption order" not in chunks["60"].text


def test_jj_86_is_its_own_chunk():
    chunks = _by_unit("jj2015")
    assert "86" in chunks
    c = chunks["86"]
    assert c.title == "Classification of offences and designated court"
    assert "punishable with imprisonment for a term of more than seven years" in c.text
    assert "punishable with imprisonment" not in chunks["85"].text


def test_rti_14_has_distinct_removal_text():
    ingest_source("rti")
    zones = {chunk.unit_number: chunk for chunk in load_chunks("rti")}
    assert "ground of proved misbehaviour" in zones["14"].text
    assert "ground of proved misbehaviour" not in zones["13"].text


def test_constitution_17_and_21a_are_distinct_articles():
    ingest_source("constitution")
    zones = {chunk.unit_number: chunk for chunk in load_chunks("constitution")}
    assert "Untouchability” is abolished" in zones["17"].text
    assert "Untouchability” is abolished" not in zones["16"].text
    assert "free and compulsory education" in zones["21A"].text
    assert "free and compulsory education" not in zones["21"].text


def test_split_chunks_cite_their_own_unit():
    for source_id, unit in [
        ("bns", "217"),
        ("bns", "255"),
        ("jj2015", "61"),
        ("jj2015", "86"),
        ("rti", "14"),
    ]:
        chunk = _by_unit(source_id)[unit]
        citation = chunk.citation(get_source(source_id))
        assert citation["unit"] == f"Section {unit}"
