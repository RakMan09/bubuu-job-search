"""Read experience requirements for the HR search, including bounded ranges."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

NUMBER_WORDS = dict(zip("zero one two three four five six seven eight nine ten".split(), range(11)))
SPELLED_DURATION = re.compile(
    r"\b(" + "|".join(NUMBER_WORDS) + r")\b(?=\s*(?:\+?\s*(?:years?|yrs?|months?|mos?)\b|to\b|[-–—]))",
    re.I,
)
NUMBER = r"\d{1,2}(?:\.\d+)?"
UNIT = r"years?|yrs?|months?|mos?"
DURATION = rf"(?P<low>{NUMBER})\s*(?P<first_unit>{UNIT})?\s*(?P<plus>\+)?(?:\s*(?:to|[-–—])\s*(?P<high>{NUMBER}))?\s*(?P<last_unit>{UNIT})?\b"
DURATION_RE = re.compile(rf"(?<![\w.]){DURATION}", re.I)
FRESHER = re.compile(r"\b(?:freshers? (?:may apply|welcome|can apply|encouraged|accepted)|no (?:prior )?experience (?:required|needed)|entry[- ]level)\b|^freshers?[.! ]*$", re.I)
EXPERIENCE = re.compile(r"\b(?:experience|exp\.?|minimum|min\.?|at least|up to|maximum|less than|more than)\b", re.I)
OPTIONAL = re.compile(r"\b(?:preferred|desirable|nice to have|a plus|an advantage|optional)\b", re.I)
COMPANY = re.compile(r"\b(?:our company|we have|about us|established in|company has|years of industry presence)\b", re.I)
MANDATORY = re.compile(r"\b(?:must have|required|mandatory|minimum|at least)\b", re.I)
DOMAIN = re.compile(
    r"\b(?:experience (?:in|with|as) (?:an? )?|of |years? (?:of )?)"
    r"(?:hands-on |prior |relevant )?(?:us it |it |technical |corporate )?"
    r"(?:recruit(?:ing|ment|er)|talent acquisition|human resources|hr (?:operations|generalist|executive)|payroll|staffing)\b", re.I,
)
TRANSFERABLE = re.compile(r"\b(?:psycholog\w*|therap\w*|counsel\w*|mental health|or equivalent)\b", re.I)


@dataclass(frozen=True)
class Requirement:
    minimum: float
    maximum: float | None = None
    open_ended: bool = False


def _duration(match: re.Match, prefix: str) -> Requirement | None:
    low, first_unit, plus, high, last_unit = match.groups()
    if not (first_unit or last_unit):
        return None
    first_unit = first_unit or last_unit
    last_unit = last_unit or first_unit
    minimum = float(low) / (12 if first_unit.lower().startswith("mo") else 1)
    maximum = float(high) / (12 if last_unit.lower().startswith("mo") else 1) if high else None
    if maximum is not None and maximum < minimum:
        return None
    if re.search(r"\b(?:up to|maximum|less than)\s*[: ]*$", prefix, re.I):
        return Requirement(0, minimum)
    if minimum == 2 and re.search(r"\b(?:more than|over|greater than)\s*$|>\s*$", prefix, re.I):
        return Requirement(3)
    open_ended = bool(plus) or bool(re.search(r"\b(?:minimum|min\.?|at least)\s*[: ]*$", prefix, re.I))
    return Requirement(minimum, maximum, maximum is None and open_ended)


def _in_text(line: str, *, structured: bool = False) -> list[Requirement]:
    if not line or not structured and (COMPANY.search(line) or not EXPERIENCE.search(line)):
        return []
    line = SPELLED_DURATION.sub(lambda m: str(NUMBER_WORDS[m[1].lower()]), line)
    found = []
    for match in DURATION_RE.finditer(line):
        before = line[max(0, match.start() - 34):match.start()]
        after = line[match.end():match.end() + 36]
        requirement = _duration(match, before)
        if requirement and (structured or EXPERIENCE.search(before) or EXPERIENCE.search(after)):
            found.append(requirement)
    return found


def requirement_from(source_range: str, lines: list[str], url: str) -> Requirement | None:
    source = _in_text(source_range, structured=True)
    if not source and FRESHER.search(source_range):
        source = [Requirement(0)]
    stated = []
    for line in lines:
        if OPTIONAL.search(line) and not MANDATORY.search(line):
            continue
        stated.extend(_in_text(line))
        if FRESHER.search(line):
            stated.append(Requirement(0))
    if not source:
        parts = urlsplit(url)
        if (parts.hostname or "").removeprefix("www.") == "naukri.com":
            slug = re.search(r"-(\d{1,2})-to-(\d{1,2})-years\b", parts.path)
            if slug:
                source = [Requirement(float(slug[1]), float(slug[2]))]
    if not source and not stated:
        # Preferred experience alone does not establish a minimum.
        return None
    return max(source + stated, key=lambda item: (item.minimum, item.maximum or item.minimum, item.open_ended))


def allows_candidate(minimum: float | None, maximum: float | None) -> bool:
    return minimum is None or minimum < 2 or minimum == 2 and (maximum is None or maximum <= 2)


def requires_other_background(lines: list[str]) -> bool:
    return any(
        MANDATORY.search(line) and DOMAIN.search(line) and not TRANSFERABLE.search(line)
        for line in lines
    )


def band(minimum: float | None) -> str:
    if minimum is None:
        return "unknown"
    if minimum < 1:
        return "under-one"
    if minimum == 1:
        return "one"
    return "one-to-two"
