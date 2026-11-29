"""Distance-to-target scoring. All tunables live here."""

import math

from .vowels import VowelTarget

GREEN_MAX_Z = 1.5   # inside the drawn ellipse (ellipse radius = GREEN_MAX_Z * SD)
YELLOW_MAX_Z = 2.5
FULL_SCORE_Z = 0.5  # 100 points at or below this distance
ZERO_SCORE_Z = 3.5  # 0 points at or beyond this distance
MIN_CONFIDENCE = -4.0  # alignment log-prob below this = "did we hear that word?"


def z_distance(f1: float, f2: float, t: VowelTarget) -> float:
    return math.hypot((f1 - t.f1) / t.sd_f1, (f2 - t.f2) / t.sd_f2)


def color(z: float) -> str:
    if z <= GREEN_MAX_Z:
        return "green"
    if z <= YELLOW_MAX_Z:
        return "yellow"
    return "red"


def score(z: float) -> int:
    frac = (ZERO_SCORE_Z - z) / (ZERO_SCORE_Z - FULL_SCORE_Z)
    return round(100 * min(1.0, max(0.0, frac)))


def hint(f1: float, f2: float, t: VowelTarget) -> str:
    """Plain-language direction to move toward the target (largest deviation first)."""
    d1 = (f1 - t.f1) / t.sd_f1
    d2 = (f2 - t.f2) / t.sd_f2
    if max(abs(d1), abs(d2)) <= GREEN_MAX_Z / 1.5:
        return "On target."
    parts = []
    if abs(d1) >= abs(d2):
        parts.append("open your mouth more / lower the tongue" if d1 < 0 else "raise the tongue / close the jaw a bit")
    else:
        parts.append("move the tongue further forward" if d2 < 0 else "pull the tongue further back")
    return parts[0].capitalize() + "."
