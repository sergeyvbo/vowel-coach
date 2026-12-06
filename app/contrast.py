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


def score_of_ratio(r: float, key: str) -> int:
    """0-100 for a ratio, on the app's colour scale: the pair's yellow threshold -> 33, green -> 67,
    the natives' median -> 100 (linear in between; 0 at a merged pair or the wrong way round)."""
    th = THRESHOLDS[key]
    pts = [(0.0, 0), (th["yellow"], 33), (th["green"], 67), (max(th["median"], th["green"] + 0.01), 100)]
    if r <= 0:
        return 0
    for (r0, s0), (r1, s1) in zip(pts, pts[1:]):
        if r <= r1:
            return round(s0 + (s1 - s0) * (r - r0) / (r1 - r0))
    return 100


def color_of_ratio(r: float, key: str) -> str:
    th = THRESHOLDS[key]
    return "green" if r >= th["green"] else "yellow" if r >= th["yellow"] else "red"


def take_check(points: list[dict], word_pairs: list[tuple[int, int]], a: str, b: str, ta, tb) -> dict | None:
    """The contrast in one reading of a minimal-pair list: all its /a/ words against all its /b/ words
    (as player_contrasts, from one take), plus each word pair on its own. None if a vowel went unmeasured."""
    key = f"{a}-{b}"
    by_word = {p["word_index"]: [p["f1"], p["f2"]] for p in points}
    xa = [by_word[i] for i, _ in word_pairs if i in by_word]
    xb = [by_word[j] for _, j in word_pairs if j in by_word]
    if not xa or not xb:
        return None
    r = ratio(xa, xb, ta, tb)
    color = color_of_ratio(r, key)
    ex = EXAMPLES.get(key, (ta.example, tb.example))
    if color == "green":
        hint = f"Clearly different, like a native: /{ta.ipa}/ and /{tb.ipa}/ won't be confused."
    elif r < 0:
        hint = f"The wrong way round: your /{ta.ipa}/ words sound more like /{tb.ipa}/ than your /{tb.ipa}/ words do."
    else:
        hint = f"Too close: “{ex[0]}” and “{ex[1]}” may sound alike. Exaggerate the difference."
    pairs = []
    for i, j in word_pairs:
        if i in by_word and j in by_word:
            pr = ratio([by_word[i]], [by_word[j]], ta, tb)
            pairs.append({"a": i, "b": j, "ratio": round(pr, 2), "color": color_of_ratio(pr, key)})
    return {"ratio": round(r, 2), "score": score_of_ratio(r, key), "color": color, "hint": hint,
            "native": THRESHOLDS[key]["median"], "pairs": pairs}


def pair_list() -> list[dict]:
    """The pairs for the app's minimal-pair practice (those with word lists in app/sentences.py)."""
    from .sentences import PAIR_SENTENCES
    out = []
    for a, b in PAIRS:
        key = f"{a}-{b}"
        if key in PAIR_SENTENCES:
            out.append({"id": key, "a": a, "b": b, "examples": EXAMPLES.get(key)})
    return out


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
