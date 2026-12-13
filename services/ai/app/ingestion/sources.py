"""Approved-source registry.

Only sources listed here may enter the RAG corpus. This mirrors
docs/LEGAL_SOURCES.md exactly on purpose -- if you add a source here,
add it there too (and vice versa). This is the "official-source
allow-list" the project spec requires before any admin-added document
can be indexed.
"""
from __future__ import annotations

import os

from .models import SourceMeta

_DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "data", "legal-corpus")


def _raw(source_id: str) -> str:
    return os.path.join(_DATA_DIR, source_id, "raw.txt")


APPROVED_SOURCES: dict[str, SourceMeta] = {
    "constitution": SourceMeta(
        source_id="constitution",
        display_name="Constitution of India",
        act_no="",
        official_url="https://www.legislative.gov.in/static/uploads/2025/08/b9a933fb88c0a5afba254256bc55a3f0.pdf",
        publisher="Legislative Department, Ministry of Law and Justice",
        as_on_date="As on 10 September 2026 (Legislative Department consolidation)",
        raw_path=_raw("constitution"),
        unit_label="Article",
        chunk_style="constitution_titled",
        extraction_mode="consolidated_body",
        # The Preamble is followed by the articles; the contents pages
        # before it repeat every article title and must not be chunked.
        chunk_start_marker="IN OUR CONSTITUENT ASSEMBLY",
        chunk_end_marker="FIRST SCHEDULE",
        coverage_note="Articles of the Legislative Department consolidation as on 10 September "
                       "2026, with titles from the source. Footnotes, schedules, appendices and "
                       "articles recorded as omitted are outside the index. Amendments that "
                       "commenced after that date are listed in the currency register.",
    ),
    "bns": SourceMeta(
        source_id="bns",
        display_name="Bharatiya Nyaya Sanhita, 2023",
        act_no="ACT NO. 45 OF 2023",
        official_url="https://www.indiacode.nic.in/bitstream/123456789/20062/1/a202345.pdf",
        publisher="India Code / Ministry of Law and Justice",
        as_on_date="user-supplied PDF, official India Code text",
        raw_path=_raw("bns"),
        unit_label="Section",
        chunk_style="sanhita",
        chunk_start_marker="BE it enacted",
        # Two headers the general pattern cannot match in this PDF: both
        # titles wrap across a line break (joined by cleaning into one
        # long title with no full stop before the em-dash). Located by
        # their full literal header text and split out, restoring each
        # section's own chunk and citation.
        section_splits=(
            (
                "216",
                "217",
                r"\n217\. False information, with intent to cause public "
                r"servant to use his lawful power to injury of another "
                r"person—",
                "False information, with intent to cause public servant to "
                "use his lawful power to injury of another person",
            ),
            (
                "254",
                "255",
                r"\s255\.—Public servant disobeying direction of law "
                r"with intent to save person from punishment or property "
                r"from forfeiture \.—",
                "Public servant disobeying direction of law with intent to "
                "save person from punishment or property from forfeiture",
            ),
        ),
        coverage_note="Full text as supplied from a single-column 'bare Act' India Code PDF "
                       "(the source is cleanly extractable, no two-column layout). Section "
                       "titles are inline in the source text and recovered for all 358 "
                       "sections. Two sections (217, 255) whose header titles wrap across a "
                       "line break in the source PDF -- which the general section-header "
                       "pattern cannot match -- are split out of the preceding section's "
                       "chunk by a curated, asserted repair (see section_splits), so each "
                       "carries its own citation (see docs/LEGAL_SOURCES.md).",
    ),
    "bnss": SourceMeta(
        source_id="bnss",
        display_name="Bharatiya Nagarik Suraksha Sanhita, 2023",
        act_no="ACT NO. 46 OF 2023",
        official_url="https://www.indiacode.nic.in/bitstream/123456789/20099/1/A202346.pdf",
        publisher="India Code / Ministry of Law and Justice",
        as_on_date="user-supplied PDF, official India Code text",
        raw_path=_raw("bnss"),
        unit_label="Section",
        chunk_style="sanhita",
        chunk_start_marker="BE it enacted",
        coverage_note="Full text as supplied from a single-column 'bare Act' India Code PDF "
                       "(replaced this session), including Chapter XIII investigation/FIR "
                       "(ss.173-196) and Chapter XXXV bail and bonds (ss.478-496). Section "
                       "titles are inline in the source text and recovered for all 531 sections "
                       "(100%) -- the old two-column source's ~51% title coverage and known "
                       "337/338 duplicate-numbering fault are both resolved by this replacement "
                       "(see docs/LEGAL_SOURCES.md).",
    ),
    "bsa": SourceMeta(
        source_id="bsa",
        display_name="Bharatiya Sakshya Adhiniyam, 2023",
        act_no="ACT NO. 47 OF 2023",
        official_url="https://www.indiacode.nic.in/bitstream/123456789/20063/1/aa202347.pdf",
        publisher="India Code / Ministry of Law and Justice",
        as_on_date="user-supplied PDF, official India Code text",
        raw_path=_raw("bsa"),
        unit_label="Section",
        chunk_style="sanhita",
        chunk_start_marker="BE it enacted",
        coverage_note="Full text as supplied from a single-column 'bare Act' India Code PDF "
                       "(replaced this session). Section titles are inline in the source text "
                       "and recovered for all 170 sections (100%) -- the old two-column source's "
                       "~52% title coverage is resolved by this replacement (see "
                       "docs/LEGAL_SOURCES.md).",
    ),
    "it_act": SourceMeta(
        source_id="it_act",
        display_name="Information Technology Act, 2000",
        act_no="ACT NO. 21 OF 2000",
        official_url="https://www.indiacode.nic.in/handle/123456789/1999",
        publisher="India Code / Ministry of Law and Justice",
        as_on_date="user-supplied PDF, official India Code text",
        raw_path=_raw("it_act"),
        unit_label="Section",
        chunk_style="sanhita",
        coverage_note="Full text as supplied (single-column official layout; cleanly "
                       "extractable). Covers digital signatures/electronic signatures, "
                       "electronic governance, certifying authorities, cyber offences "
                       "(hacking, identity theft, cyber terrorism) and penalties.",
    ),
    "pwdva": SourceMeta(
        source_id="pwdva",
        display_name="Protection of Women from Domestic Violence Act, 2005",
        act_no="ACT NO. 43 OF 2005",
        official_url="https://www.indiacode.nic.in/handle/123456789/2021",
        publisher="India Code / Ministry of Law and Justice",
        as_on_date="user-supplied PDF, official India Code text",
        raw_path=_raw("pwdva"),
        unit_label="Section",
        chunk_style="sanhita",
        coverage_note="Full text as supplied (single-column official layout; cleanly "
                       "extractable). Covers the definition of domestic violence, "
                       "Protection Officer/service provider duties, and protection, "
                       "residence, monetary relief and custody orders.",
    ),
    "lsa": SourceMeta(
        source_id="lsa",
        display_name="Legal Services Authorities Act, 1987",
        act_no="ACT NO. 39 OF 1987",
        official_url="https://www.indiacode.nic.in/handle/123456789/1925",
        publisher="India Code / Ministry of Law and Justice",
        as_on_date="user-supplied PDF, official India Code text",
        raw_path=_raw("lsa"),
        unit_label="Section",
        chunk_style="sanhita",
        coverage_note="Full text as supplied (single-column official layout; cleanly "
                       "extractable). Covers NALSA/State/District Legal Services "
                       "Authorities, free legal aid entitlement and Lok Adalats.",
    ),
    "cpa2019": SourceMeta(
        source_id="cpa2019",
        display_name="Consumer Protection Act, 2019",
        act_no="ACT NO. 35 OF 2019",
        official_url="https://indiacode.gov.in/server/api/core/bitstreams/0fafbf84-a511-49f7-a923-9bc4f5c54e68/content",
        publisher="India Code / Ministry of Law and Justice",
        as_on_date="As on 1 September 2026 (India Code consolidation)",
        raw_path=_raw("cpa2019"),
        layout_lines=("IndiaCode",),
        chunk_end_marker="STATEMENT OF OBJECTS AND REASONS",
        unit_label="Section",
        chunk_style="sanhita",
        chunk_start_marker="BE it enacted",
        coverage_note="Full text of the India Code consolidation as on 1 September 2026, "
                       "which incorporates the Tribunals Reforms Acts of 2021 and 2026 "
                       "(section 55(1A) substituted with effect from 25 August 2026). Section "
                       "titles are inline in the source text and recovered for all 107 "
                       "sections (see docs/LEGAL_SOURCES.md). Covers Central/State consumer protection "
                       "authorities and councils, consumer complaints and District/State/"
                       "National Commissions, mediation, and product liability.",
    ),
    "jj2015": SourceMeta(
        source_id="jj2015",
        display_name="Juvenile Justice (Care and Protection of Children) Act, 2015",
        act_no="ACT NO. 2 OF 2016",
        official_url="https://www.indiacode.nic.in/handle/123456789/2148",
        publisher="India Code / Ministry of Law and Justice",
        as_on_date="user-supplied PDF, official India Code text",
        raw_path=_raw("jj2015"),
        unit_label="Section",
        chunk_style="sanhita",
        chunk_start_marker="BE it enacted",
        # Two headers the general pattern cannot match in this PDF: the
        # 2021 amendment substituted both sections, so the source marks
        # their opening with a footnote bracket ("61. 2[Procedure...]",
        # "1[86 Classification..." -- s.86's even lacks the dot after
        # the number). Located by their full literal header text and
        # split out, restoring each section's own chunk and citation.
        section_splits=(
            (
                "60",
                "61",
                r"\n61\. 2\[Procedure for disposal of adoption "
                r"proceedings\] \.—",
                "Procedure for disposal of adoption proceedings",
            ),
            (
                "85",
                "86",
                r"\s1\[86 Classification of offences and designated "
                r"court \.—\s*",
                "Classification of offences and designated court",
            ),
        ),
        coverage_note="Full text as supplied from a single-column 'bare Act' India Code PDF. "
                       "Section titles are inline in the source text and recovered for all 112 "
                       "sections -- the old two-column source's ~40% title coverage is resolved "
                       "by this replacement. Two sections (61, 86) that the 2021 amendment "
                       "substituted -- so the source PDF marks their opening number with an "
                       "amendment-substitution footnote bracket (e.g. \"1[86 Classification...\") "
                       "the general section-header pattern cannot match -- are split out of the "
                       "preceding section's chunk by a curated, asserted repair (see "
                       "section_splits), so each carries its own citation (see "
                       "docs/LEGAL_SOURCES.md). Covers children in conflict with law (Juvenile "
                       "Justice Boards), children in need of care and protection (Child Welfare "
                       "Committees), and offences against children.",
    ),
    "rti": SourceMeta(
        source_id="rti",
        display_name="Right to Information Act, 2005",
        act_no="ACT NO. 22 OF 2005",
        official_url=("https://indiacode.gov.in/server/api/core/bitstreams/"
                      "78f68a27-8902-4081-8d53-a3932264ca52/content"),
        publisher="India Code / Ministry of Law and Justice",
        as_on_date="18 November 2025",
        raw_path=_raw("rti"),
        unit_label="Section",
        chunk_style="sanhita",
        chunk_start_marker="BE it enacted",
        chunk_end_marker="THE FIRST SCHEDULE",
        coverage_note="Chapters I–VI (sections 1–31) from the India Code edition of 18 November 2025. "
                      "Schedules and separate rules are outside this index.",
    ),
}


def get_source(source_id: str) -> SourceMeta:
    try:
        return APPROVED_SOURCES[source_id]
    except KeyError as exc:
        raise ValueError(
            f"'{source_id}' is not on the approved-source allow-list "
            f"(see docs/LEGAL_SOURCES.md). Approved: {list(APPROVED_SOURCES)}"
        ) from exc
