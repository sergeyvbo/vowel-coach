"""Vowel length before voiced endings: natives hold a vowel clearly longer before b/d/g/v/z ("bag",
"bed", "has") than before p/t/k/f/s ("back", "bet", "hiss") -- about 1.4x in connected speech. For a
listener it's one of the main cues to the final consonant; speakers of languages that devoice final
consonants (Russian, German, Polish...) tend to make both equally long.

Measured on the player's own target words (not the final word of a sentence: everyone lengthens it),
as log(vowel length / speaking rate), compared within each vowel -- same vowel, same reader -- and
pooled over vowels. The result is the share of the natives' effect: 1 = native-like, 0 = no
difference, below 0 = the wrong way round.

- Across sentences (the meter in the Vowel contrasts tab): the player's last words, scored by what
  native readers reach from as few words (scripts/calibrate_sentences.py -> sentence_targets.json
  "voicing").
- In one sentence (a row under the result): shown, not judged. A sentence has only a word or two of
  each kind, and single words vary too much (natives: SD 0.26 in log length) to tell a learner from a
  native.
"""

import json
import math
from collections import defaultdict
from pathlib import Path

_FILE = Path(__file__).with_name("sentence_targets.json")
NORMS: dict = json.loads(_FILE.read_text(encoding="utf-8")).get("voicing", {}) if _FILE.exists() else {}
VOICED_EX, VOICELESS_EX = "bag", "back"


def effect(items) -> tuple[float, int, int] | None:
    """items: (vowel, coda "vd"/"vl", log length). The voiced-minus-voiceless log length within each
    vowel that has both, pooled with weights 1/(1/n_vd + 1/n_vl). Returns (log ratio, voiced words,
    voiceless words used) or None if no vowel has both."""
    by = defaultdict(lambda: {"vd": [], "vl": []})
    for v, c, x in items:
        if c in ("vd", "vl"):
            by[v][c].append(x)
    num = den = 0.0
    nvd = nvl = 0
    for d in by.values():
        a, b = d["vd"], d["vl"]
        if a and b:
            w = 1 / (1 / len(a) + 1 / len(b))
            num += w * (sum(a) / len(a) - sum(b) / len(b))
            den += w
            nvd, nvl = nvd + len(a), nvl + len(b)
    return (num / den, nvd, nvl) if den else None


def _native() -> float:
    return math.exp(NORMS["log_ratio"])


def player_row(history: list[list], norms: dict | None = None) -> dict:
    """The across-sentences meter, shaped like an app/contrast.py row. history: [vowel, coda, log length]."""
    n = norms or NORMS
    native = math.exp(n["log_ratio"])
    row = {"pair": "voicing", "label": "Voicing", "examples": [VOICED_EX, VOICELESS_EX],
           "min_words": n["min_words"], "native_ratio": round(native, 2)}
    e = effect(history)
    nvd, nvl = (e[1], e[2]) if e else (0, 0)
    row["words"] = [nvd, nvl]
    if not e or nvd < n["min_words"] or nvl < n["min_words"]:
        row["hint"] = (f"Vowel length before voiced endings (“{VOICED_EX}”) vs voiceless ones (“{VOICELESS_EX}”):"
                       f" measured once you've said {n['min_words']} words of each kind with the same vowel"
                       f" (so far {nvd} and {nvl}).")
        return row
    share = e[0] / n["log_ratio"]
    times = math.exp(e[0])
    color = "green" if share >= n["green"] else "yellow" if share >= n["yellow"] else "red"
    if color == "green":
        hint = (f"Like a native: your vowels are {times:.2f}× as long before b/d/g/v/z as before p/t/k/f/s"
                f" (natives {native:.2f}×), so “{VOICED_EX}” and “{VOICELESS_EX}” sound different.")
    elif share < 0:
        hint = (f"The wrong way round: your vowels are shorter before b/d/g/v/z than before p/t/k/f/s"
                f" ({times:.2f}×). Stretch the vowel in “{VOICED_EX}”, clip it in “{VOICELESS_EX}”"
                f" (natives {native:.2f}×).")
    else:
        hint = (f"Hold the vowel longer before a voiced ending: “{VOICED_EX}” about {native:.1f}× as long as"
                f" “{VOICELESS_EX}” (yours {times:.2f}×). Listeners hear the final b/d/g mostly from this.")
    row.update(ratio=round(share, 2), times=round(times, 2), color=color,
               score=round(100 * min(1.0, max(0.0, share))), hint=hint)
    return row


def sentence_check(items: list[dict]) -> dict | None:
    """One reading: items = {"word", "vowel", "coda", "log_len"} of its non-final target words. Shown,
    not judged (see the module note). None unless the sentence has both kinds of ending."""
    if not NORMS:
        return None
    e = effect([(i["vowel"], i["coda"], i["log_len"]) for i in items])
    if not e:
        return None
    times = math.exp(e[0])
    vd = [i["word"].lower() for i in items if i["coda"] == "vd"]
    vl = [i["word"].lower() for i in items if i["coda"] == "vl"]
    q = lambda ws: ", ".join(f"“{w}”" for w in dict.fromkeys(ws))  # noqa: E731
    hint = (f"Your vowel in {q(vd)} was {times:.2f}× as long as in {q(vl)}; natives make it about"
            f" {_native():.1f}× before a voiced ending. One sentence is only a rough guide: see the Voicing"
            f" meter in the Vowel contrasts tab.")
    return {"times": round(times, 2), "native": round(_native(), 2), "voiced": vd, "voiceless": vl,
            "scored": False, "hint": hint}
