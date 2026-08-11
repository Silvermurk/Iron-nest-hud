"""Ballistic solver for Iron Nest.

The empirical model used by the in-game artillery is

    elevation_deg = distance_m * MAGIC / charges

where ``MAGIC`` is an empirically derived constant and ``charges`` is the
number of powder charges loaded (1..6).  A gun is most accurate near
``TARGET_ELEVATION`` degrees, so the solver picks the charge count whose
resulting elevation lands closest to that target.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

#: Empirically derived constant of the in-game ballistics.
MAGIC = 0.012

#: Elevation the gunner wants to end up closest to.
TARGET_ELEVATION = 30.0

#: Valid powder charge range.
MIN_CHARGES = 1
MAX_CHARGES = 6

#: Above this |elevation - target| the firing solution is flagged as poor.
COMFORT_DELTA = 10.0


class BallisticsError(ValueError):
    """Raised when a firing solution cannot be computed."""


@dataclass(frozen=True)
class Solution:
    """A single ``charges -> elevation`` option."""

    charges: int
    elevation: float
    target: float = TARGET_ELEVATION

    @property
    def delta(self) -> float:
        """Absolute distance from the target elevation, in degrees."""
        return abs(self.elevation - self.target)

    @property
    def comfortable(self) -> bool:
        """Whether the option sits reasonably close to the target elevation."""
        return self.delta <= COMFORT_DELTA

    def __str__(self) -> str:
        return f"p{self.charges} -> {self.elevation:.2f} deg"


def elevation_for(distance_m: float, charges: int, magic: float = MAGIC) -> float:
    """Return the elevation in degrees for ``distance_m`` and ``charges``.

    ``distance_m`` is the ground distance to the target in metres.
    """
    if charges <= 0:
        raise BallisticsError("charges must be a positive integer")
    _validate_distance(distance_m)
    return distance_m * magic / charges


def all_solutions(
    distance_m: float,
    magic: float = MAGIC,
    target: float = TARGET_ELEVATION,
    min_charges: int = MIN_CHARGES,
    max_charges: int = MAX_CHARGES,
) -> list[Solution]:
    """Return every charge option for ``distance_m``, ordered by charge count."""
    _validate_distance(distance_m)
    if min_charges < 1 or max_charges < min_charges:
        raise BallisticsError("invalid charge range")
    return [
        Solution(charges=p, elevation=distance_m * magic / p, target=target)
        for p in range(min_charges, max_charges + 1)
    ]


def best_solution(
    distance_m: float,
    magic: float = MAGIC,
    target: float = TARGET_ELEVATION,
    min_charges: int = MIN_CHARGES,
    max_charges: int = MAX_CHARGES,
) -> Solution:
    """Return the charge option whose elevation is closest to ``target``.

    Ties are broken towards the larger charge count (flatter trajectory,
    shorter time of flight).
    """
    options = all_solutions(distance_m, magic, target, min_charges, max_charges)
    return min(options, key=lambda s: (round(s.delta, 9), -s.charges))


def _validate_distance(distance_m: float) -> None:
    if not isinstance(distance_m, (int, float)) or isinstance(distance_m, bool):
        raise BallisticsError("distance must be a number")
    if not math.isfinite(distance_m):
        raise BallisticsError("distance must be finite")
    if distance_m <= 0:
        raise BallisticsError("distance must be positive")
