"""Explicit statutory citations: parse, resolve or ask, never guess.

A citizen who names a provision should get that provision. The first
confirmation set showed seven of 26 explicit citations missed because
the earlier lookup accepted one word order and one spelling per Act:
"s. 197 BNS", "JJ Act 2015 s 101", "Article 243ZD" with no Act named and
"Explain Article 323A, Constitution of India" all fell through to ranked
retrieval. This parser accepts the forms people actually write:

* the Act before or after the number, with or without "of/under/in";
* label variants: section, sec., s., s, u/s, §, article, art., clause;
* alphanumeric units (243ZD, 239AA, 66C) and hyphenated ones (243-ZD);
* sub-sections and clauses, "106(2)" or "2(1)(w)", which resolve to the
  indexed provision that contains them;
* short names, abbreviations and full titles, with an optional year.

The outcome is one of four: ``none`` (no single citation, so the normal
pipeline continues), ``resolved`` (exactly one Act and one provision),
``ambiguous`` (a provision whose Act cannot be identified, so the
caller asks which Act is meant) or ``unavailable`` (the Act is
identified but the provision or edition is not held, so the caller
abstains). Nothing is inferred from the number alone except that only
the Constitution has Articles.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# Names for each indexed Act. Order inside an alternation matters only for
# readability; matches are scored by position, not by pattern order.
_ACT_NAMES: dict[str, str] = {
    "constitution": r"(?:the\s+)?(?:indian\s+constitution|constitution(?:\s+of\s+india)?|coi)",
    "bns": r"bharatiya\s+nyaya\s+sanhita|nyaya\s+sanhita|b\.?\s?n\.?\s?s\.?",
    "bnss": r"bharatiya\s+nagarik\s+suraksha\s+sanhita|nagarik\s+suraksha\s+sanhita|b\.?n\.?s\.?s\.?",
    "bsa": r"bharatiya\s+sakshya\s+adhin(?:iy|y)am|sakshya\s+adhin(?:iy|y)am|b\.?s\.?a\.?(?=\W|$)",
    "it_act": r"information\s+technology\s+act|i\.?\s?t\.?\s+act",
    "pwdva": (r"protection\s+of\s+women\s+from\s+domestic\s+violence\s+act|domestic\s+violence\s+act|"
              r"d\.?v\.?\s+act|pwdva|pwdv\s+act"),
    "lsa": r"legal\s+services\s+authorities\s+act|lsa\s+act|l\.?s\.?a\.?(?=\W|$)",
    "cpa2019": r"consumer\s+protection\s+act|cpa|copra",
    "jj2015": (r"juvenile\s+justice\s*(?:\(\s*care\s+and\s+protection\s+of\s+children\s*\)\s*)?act|"
               r"j\.?\s?j\.?\s+act|jja"),
    "rti": r"right\s+to\s+information\s+act|r\.?t\.?i\.?(?:\s+act)?",
}
# The year an Act carries in its short title. The Juvenile Justice Act,
# 2015 is Act 2 of 2016, so the year must come from the title, not the
# Act number.
_ACT_YEAR = {"bns": "2023", "bnss": "2023", "bsa": "2023", "it_act": "2000", "pwdva": "2005",
             "lsa": "1987", "cpa2019": "2019", "jj2015": "2015", "rti": "2005", "constitution": None}
_YEAR = r"(?:\s*,?\s*(?P<year>(?:18|19|20)\d{2})\b)?"
_ACT_PATTERNS = {
    source_id: re.compile(rf"(?<![\w.])(?:{name})(?![\w]){_YEAR}", re.IGNORECASE)
    for source_id, name in _ACT_NAMES.items()
}

# Names that identify no single indexed Act. "the Sanhita" is either BNS
# or BNSS; "the new criminal law" is any of three.
_UNRESOLVABLE_NAME = re.compile(
    r"(?<!nyaya\s)(?<!suraksha\s)\bsanhita\b|"
    r"\b(?:new|old)\s+criminal\s+(?:law|laws|code|codes)\b|\bthe\s+(?:act|code|statute)\b|"
    r"\b(?:this|that|which|the\s+same|the\s+relevant|the\s+said)\s+(?:act|law|statute|code)\b",
    re.IGNORECASE,
)

# Predecessors and other laws. A citation to one of these is not a request
# for an indexed provision: the earlier pipeline (scope guard, mapping
# notes, ranked retrieval) handles it.
_OTHER_LAW = re.compile(
    r"\b(?:ipc|i\.p\.c\.?|indian\s+penal\s+code|penal\s+code|crpc|cr\.?\s?p\.?\s?c\.?|"
    r"code\s+of\s+criminal\s+procedure|criminal\s+procedure\s+code|"
    r"(?:indian\s+)?evidence\s+act|cpc|code\s+of\s+civil\s+procedure|civil\s+procedure\s+code|"
    r"companies\s+act|motor\s+vehicles\s+act|negotiable\s+instruments\s+act|n\.?\s?i\.?\s+act|"
    r"pocso|ndps|hindu\s+marriage\s+act|special\s+marriage\s+act|contract\s+act|"
    r"income[- ]tax\s+act|gst\s+act|arbitration\s+act|limitation\s+act)\b",
    re.IGNORECASE,
)

_LABEL = (r"(?P<label>articles?|arts?\.?|sections?|secs?\.?|sect\.?|ss?\.?|u\s*/\s*s\.?|§+|"
          r"clauses?|cl\.?|sub[- ]?sections?)")
_UNIT = r"(?P<unit>\d{1,3}(?:-?[a-z]{1,3})?)(?![\w])"
_SUBDIVISION = r"(?P<sub>(?:\s*\(\s*[0-9a-z]{1,4}\s*\))*)"
_PROVISION = re.compile(rf"(?<![\w'’]){_LABEL}\s*{_UNIT}{_SUBDIVISION}", re.IGNORECASE)
_BARE_UNIT = re.compile(r"\s*,?\s*(?P<unit>\d{1,3}(?:-?[a-z]{1,3})?)(?![\w])(?!\s*(?:years?|days?|months?|%|rupees|lakh|crore))",
                        re.IGNORECASE)
# "sub-section (2) of section 106": the sub-section qualifies the section.
_SUBSECTION_PHRASE = re.compile(
    r"\b(?:sub[- ]?sections?|clauses?|cl\.)\s*\(\s*[0-9a-z]{1,4}\s*\)\s*(?:of|in|under)\s+", re.IGNORECASE)
# "sections 3 to 5", "s. 4, 6": several provisions, not one.
_SERIES = re.compile(r"^\s*(?:\([0-9a-z]+\))*\s*(?:,|&|and|or|to|-|–|through)\s*\d", re.IGNORECASE)


@dataclass(frozen=True)
class Citation:
    status: str  # "none", "resolved", "ambiguous" or "unavailable"
    source_id: str | None = None
    unit: str | None = None


NO_CITATION = Citation("none")


def _units(question: str) -> list[re.Match]:
    text = _SUBSECTION_PHRASE.sub(" ", question)
    found = []
    for match in _PROVISION.finditer(text):
        label = match["label"].lower().replace(" ", "")
        if label in ("s", "ss") and not re.match(r"\s*\d", text[match.start("label") + len(label):]):
            continue
        if label.startswith(("clause", "cl", "sub")):
            continue  # a clause or sub-section alone names no provision
        if _SERIES.match(text[match.end():]):
            return []
        found.append(match)
    return found


def _acts(question: str) -> list[tuple[str, re.Match]]:
    hits = []
    for source_id, pattern in _ACT_PATTERNS.items():
        for match in pattern.finditer(question):
            hits.append((source_id, match))
    # "BNSS" also matches the BNS abbreviation; keep the longer reading.
    hits = [(s, m) for s, m in hits
            if not any(o is not m and o.start() <= m.start() and o.end() >= m.end()
                       and (o.end() - o.start()) > (m.end() - m.start()) for _, o in hits)]
    return hits


def parse_citation(question: str) -> Citation:
    """Classify a question's explicit citation; see the module docstring."""
    units = _units(question)
    acts = _acts(question)
    if units:
        keys = {(u["label"].lower().startswith("art"), u["unit"].upper().replace("-", "")) for u in units}
    else:
        # "BNS 103", "Constitution 21A": an Act name followed directly by a
        # number. A four-digit year is consumed by the Act pattern itself.
        keys = set()
        for source_id, match in acts:
            bare = _BARE_UNIT.match(question, match.end())
            if bare:
                keys.add((source_id == "constitution", bare["unit"].upper().replace("-", "")))
        if not keys:
            return NO_CITATION
    if len(keys) != 1:
        return NO_CITATION
    is_article, unit = next(iter(keys))
    if _OTHER_LAW.search(question):
        return NO_CITATION
    sources = {source_id for source_id, _ in acts}
    if len(sources) > 1:
        return NO_CITATION  # a comparison or a mapping question, not a lookup
    if not sources:
        if is_article and not _UNRESOLVABLE_NAME.search(question):
            sources = {"constitution"}  # only the Constitution has Articles
        else:
            # A section with no identifiable Act. The caller decides between
            # asking and the bare-reference rule; nothing is looked up.
            return Citation("ambiguous", None, unit)
    source_id = next(iter(sources))
    if is_article != (source_id == "constitution"):
        return Citation("ambiguous", None, unit)
    years = {m["year"] for s, m in acts if m["year"]}
    if _ACT_YEAR[source_id] and years and years != {_ACT_YEAR[source_id]}:
        return Citation("unavailable", source_id, unit)
    return Citation("resolved", source_id, unit)
