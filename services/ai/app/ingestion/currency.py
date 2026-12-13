"""Provision-level statutory currency register.

Each corpus source is a dated official text (see sources.py). Law keeps
changing after that date, and an official consolidation that includes a
change can lag it by months. This register records, per provision, the
verified events that the indexed text does not reflect, so the pipeline
can act on them deterministically instead of presenting dated text as
current.

Two kinds of event are handled differently:

``in_force``
    An amendment already in force that the indexed text predates. The
    indexed wording is superseded, so the excerpt is withheld and the
    response names the amending instrument instead. CAT does not build
    its own consolidation from an amending Act: it waits for an official
    consolidated text and then re-ingests the source.

``pending``
    A change that has been enacted but has not yet commenced, or a
    sub-provision that was never brought into force. The indexed text is
    still the operative text, so it is released with a dated notice.

Entries are configuration data verified against the official record on
``verified_on``. They are not inferred, and a test asserts that every
entry names a provision that exists in the built corpus.
"""
from __future__ import annotations

from dataclasses import dataclass

IN_FORCE = "in_force"
PENDING = "pending"

VERIFIED_ON = "13 December 2026"


@dataclass(frozen=True)
class CurrencyEvent:
    status: str  # IN_FORCE | PENDING
    instrument: str
    effective: str
    notice: str
    official_url: str


_CONST_107 = CurrencyEvent(
    status=IN_FORCE,
    instrument="Constitution (One Hundred and Seventh Amendment) Act, 2026",
    effective="12 December 2026 (S.O. 6787(E))",
    notice=(
        "This article was amended by the Constitution (One Hundred and Seventh "
        "Amendment) Act, 2026, in force from 12 December 2026. The indexed text "
        "(consolidation as on 10 September 2026) predates that amendment, so it is "
        "not shown. Please read the amending Act in the Gazette of India."
    ),
    official_url="https://egazette.gov.in/WriteReadData/2026/278682.pdf",
)

_DPDP_44_2 = CurrencyEvent(
    status=PENDING,
    instrument="Digital Personal Data Protection Act, 2023, section 44(2)",
    effective="13 May 2027 (eighteen months after G.S.R. 843(E) of 13 November 2025)",
    notice=(
        "Section 44(2) of the Digital Personal Data Protection Act, 2023 amends this "
        "provision with effect from 13 May 2027 (G.S.R. 843(E), 13 November 2025). "
        "The text shown is the text in force until then."
    ),
    official_url="https://egazette.gov.in/WriteReadData/2025/267647.pdf",
)

_BNS_106_2 = CurrencyEvent(
    status=PENDING,
    instrument="Bharatiya Nyaya Sanhita, 2023, commencement notification S.O. 850(E)",
    effective="not notified (sub-section (2) excluded from commencement on 1 July 2024)",
    notice=(
        "Sub-section (2) of this section was excluded when the Sanhita was brought "
        "into force on 1 July 2024 (S.O. 850(E), 23 February 2024). No later "
        "commencement notification for it was located on 13 December 2026."
    ),
    official_url="https://www.indiacode.nic.in/bitstream/123456789/20062/1/a202345.pdf",
)

CURRENCY_REGISTER: dict[str, CurrencyEvent] = {
    **{f"constitution:{article}": _CONST_107
       for article in ("54", "55", "81", "82", "170", "330", "332", "334A")},
    "it_act:43A": _DPDP_44_2,
    "it_act:81": _DPDP_44_2,
    "it_act:87": _DPDP_44_2,
    "bns:106": _BNS_106_2,
}


def currency_event(chunk_id: str) -> CurrencyEvent | None:
    return CURRENCY_REGISTER.get(chunk_id)
