"""Vowel contrasts: does the player keep commonly confused vowels apart ("sheep" vs "ship")?

From the player's own recent words (players.Player.formants), not against fixed targets: the gap
between their two vowels, along the natives' direction, as a share of the natives' gap, in log Hz
(so vocal-tract size cancels out: it scales both vowels alike). 1 = native-like, 0 = merged,
below 0 = the wrong way round. Thresholds: what native readers reach from 5 words of each vowel
(scripts/calibrate_sentences.py -> sentence_targets.json "contrasts").
"""

import json
import math
from pathlib import Path

from .vowels import get_targets

_CFG = json.loads((Path(__file__).with_name("sentence_targets.json")).read_text(encoding="utf-8"))["contrasts"]
PAIRS: list[tuple[str, str]] = [tuple(p) for p in _CFG["pairs"]]
THRESHOLDS: dict[str, dict] = _CFG["thresholds"]
MIN_WORDS: int = _CFG["min_words"]
EXAMPLES = {"i-ih": ("sheep", "ship"), "ih-eh": ("bit", "bet"), "eh-ae": ("bed", "bad"),
            "ae-aa": ("cat", "cot"), "aa-ah": ("cot", "cut"), "uw-uh": ("pool", "pull")}


def _log_mean(xs: list[list[float]]) -> tuple[float, float]:
    return (sum(math.log(f1) for f1, _ in xs) / len(xs), sum(math.log(f2) for _, f2 in xs) / len(xs))


def ratio(a: list[list[float]], b: list[list[float]], ta, tb) -> float:
    """Projection of the player's log-Hz gap (b - a) on the natives' (targets ta -> tb), / natives' gap."""
    la, lb = _log_mean(a), _log_mean(b)
    d = (lb[0] - la[0], lb[1] - la[1])
    n = (math.log(tb.f1) - math.log(ta.f1), math.log(tb.f2) - math.log(ta.f2))
    return (d[0] * n[0] + d[1] * n[1]) / (n[0] ** 2 + n[1] ** 2)


def player_contrasts(formants: dict[str, list[list[float]]], voice: str) -> list[dict]:
    targets = {t.id: t for t in get_targets(voice)}
    out = []
    for a, b in PAIRS:
        key = f"{a}-{b}"
        ta, tb = targets[a], targets[b]
        xa, xb = formants.get(a, []), formants.get(b, [])
        row = {"pair": key, "a": a, "b": b, "ipa_a": ta.ipa, "ipa_b": tb.ipa, "examples": EXAMPLES.get(key),
               "words": [len(xa), len(xb)], "min_words": MIN_WORDS, "native": [[ta.f1, ta.f2], [tb.f1, tb.f2]]}
        if len(xa) < MIN_WORDS or len(xb) < MIN_WORDS:
            need = [f"/{t.ipa}/" for t, x in ((ta, xa), (tb, xb)) if len(x) < MIN_WORDS]
            row["hint"] = f"Practise {' and '.join(need)} to measure this ({MIN_WORDS} words of each)."
            out.append(row)
            continue
        r = ratio(xa, xb, ta, tb)
        th = THRESHOLDS[key]
        color = "green" if r >= th["green"] else "yellow" if r >= th["yellow"] else "red"
        ex = EXAMPLES.get(key, (ta.example, tb.example))
        if color == "green":
            hint = f"Clearly different, like a native: “{ex[0]}” and “{ex[1]}” won't be confused."
        elif r < 0:
            hint = f"The wrong way round: your /{ta.ipa}/ sounds more like /{tb.ipa}/ than your /{tb.ipa}/ does."
        else:
            hint = f"Too close: “{ex[0]}” and “{ex[1]}” may sound alike. Exaggerate the difference."
        la, lb = _log_mean(xa), _log_mean(xb)
        row.update(ratio=round(r, 2), color=color, score=round(100 * min(1.0, max(0.0, r))), hint=hint,
                   mine=[[round(math.exp(la[0])), round(math.exp(la[1]))],
                         [round(math.exp(lb[0])), round(math.exp(lb[1]))]])
        out.append(row)
    return out
