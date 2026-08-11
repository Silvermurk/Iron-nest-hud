"""Extraction of ``<azimuth>deg / <distance>km`` readings from OCR text.

OCR of an in-game overlay is noisy: the degree sign turns into ``o`` or
``*``, the slash into a pipe, ``0`` into ``O`` and ``1`` into ``l``.  The
matcher below is deliberately lenient about those substitutions and then
validates the result numerically, which is a far more reliable filter than
a strict pattern.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

#: Plausible bounds for a reading, used to reject OCR garbage.
MAX_AZIMUTH = 360.0
MIN_DISTANCE_M = 1.0
MAX_DISTANCE_M = 60_000.0

#: Characters an OCR engine commonly emits instead of a digit.
_DIGIT_FIXES = {
    "O": "0", "o": "0", "Q": "0", "D": "0", "Ø": "0",
    "l": "1", "I": "1", "i": "1", "|": "1", "!": "1",
    "Z": "2", "z": "2",
    "S": "5", "s": "5",
    "b": "6", "G": "6",
    "T": "7",
    "B": "8",
    "g": "9", "q": "9",
}
_DIGIT_TABLE = str.maketrans(_DIGIT_FIXES)
_SEPARATOR_TABLE = str.maketrans({",": ".", "·": ".", ":": ".", "’": ".", "`": "."})

# Character class of "things that might really be a digit".  ``|`` and ``!``
# are left out on purpose: they double as the field separator and letting
# them into a number makes the pattern ambiguous.
_D = r"0-9OoQDlIZzSsBbGgTq"
_NUM = rf"[{_D}]{{1,5}}(?:\s?[.,·:]\s?[{_D}]{{1,3}})?"

_PATTERN = re.compile(
    rf"(?P<az>{_NUM})"
    r"\s*(?P<degmark>°|º|˚|\*|deg)?"
    r"\s*(?P<sep>[/|\\⁄]|\s)\s*"
    rf"(?P<dist>{_NUM})"
    r"\s*(?P<unit>km|км|m|м)?",
    re.IGNORECASE,
)

#: Offsets worth trying as the beginning of an azimuth.
_START = re.compile(rf"(?<![{_D}.])[{_D}]", re.IGNORECASE)


class ParseError(ValueError):
    """Raised when a text blob contains no usable reading."""


@dataclass(frozen=True)
class Reading:
    """A single azimuth/distance pair recovered from OCR output."""

    azimuth: float
    distance_m: float
    raw: str
    score: int = 0

    @property
    def distance_km(self) -> float:
        return self.distance_m / 1000.0

    def __str__(self) -> str:
        return f"{self.azimuth:.1f} deg / {self.distance_km:.2f} km"


def parse_all(text: str) -> list[Reading]:
    """Return every plausible reading in ``text``, best candidate first."""
    if not text:
        return []

    readings: list[Reading] = []
    seen: set[tuple[float, float]] = set()
    for start in _candidate_starts(text):
        match = _PATTERN.match(text, start)
        if match is None:
            continue
        reading = _reading_from_match(match)
        if reading is None:
            continue
        key = (reading.azimuth, reading.distance_m)
        if key in seen:
            continue
        seen.add(key)
        readings.append(reading)

    # A higher score means more of the expected decoration (degree sign,
    # unit, explicit separator) was actually present, i.e. less guessing.
    readings.sort(key=lambda r: (-r.score, -len(r.raw)))
    return readings


def parse(text: str) -> Reading | None:
    """Return the most plausible reading in ``text``, or ``None``."""
    readings = parse_all(text)
    return readings[0] if readings else None


def parse_strict(text: str) -> Reading:
    """Like :func:`parse` but raises :class:`ParseError` when nothing matches."""
    reading = parse(text)
    if reading is None:
        raise ParseError("no azimuth/distance pair found in OCR text")
    return reading


def _candidate_starts(text: str) -> list[int]:
    """Return every offset where a number could begin.

    Scanning from each candidate start instead of using ``finditer`` keeps a
    rejected match (``"HEADING 91.2"`` reading as azimuth ``G``) from eating
    the real reading that follows it.
    """
    return [match.start() for match in _START.finditer(text)]


def _reading_from_match(match: re.Match[str]) -> Reading | None:
    try:
        azimuth = _to_number(match.group("az"))
        distance = _to_number(match.group("dist"))
    except ValueError:
        return None

    unit = (match.group("unit") or "").lower()
    distance_m = _to_metres(distance, unit)

    if not 0.0 <= azimuth <= MAX_AZIMUTH:
        return None
    if not MIN_DISTANCE_M <= distance_m <= MAX_DISTANCE_M:
        return None

    score = 0
    if match.group("degmark"):
        score += 2
    if unit:
        score += 2
    if not match.group("sep").isspace():
        score += 1
    if "." in match.group("az") or "," in match.group("az"):
        score += 1
    if "." in match.group("dist") or "," in match.group("dist"):
        score += 1

    return Reading(
        azimuth=azimuth,
        distance_m=distance_m,
        raw=match.group(0).strip(),
        score=score,
    )


def _to_number(chunk: str) -> float:
    """Normalise an OCR-mangled number and return it as a float."""
    cleaned = chunk.translate(_SEPARATOR_TABLE).translate(_DIGIT_TABLE)
    cleaned = re.sub(r"\s+", "", cleaned)
    if not re.fullmatch(r"\d+(?:\.\d+)?", cleaned):
        raise ValueError(f"not a number: {chunk!r}")
    return float(cleaned)


def _to_metres(value: float, unit: str) -> float:
    """Convert ``value`` to metres, guessing the unit when it is missing."""
    if unit.startswith(("k", "к")):
        return value * 1000.0
    if unit:
        return value
    # No unit survived OCR.  In-game distances are shown in kilometres with
    # decimals, so a small number is almost certainly kilometres.
    return value * 1000.0 if value < 100.0 else value
