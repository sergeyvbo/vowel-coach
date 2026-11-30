"""Unstressed vowels: in connected speech natives say "the", "a", "to", "of", the "-et" of "basket"... as
a short, weak schwa ("uh"). Giving every syllable a full vowel is one of the clearest marks of an accent.

Each unstressed vowel of the sentence (Sentence.reduced, from the CMU Pronouncing Dictionary) is
measured against native readers measured the same way (scripts/calibrate_sentences.py ->
sentence_targets.json "reduction"):
- length -- the score: its aligner interval / the median interval of the sentence's stressed target
  vowels, as a z against natives (shorter is fine). The check's score comes from the sentence's mean
  z: 100 up to what 75 % of natives' sentences reach, 0 at the median of full vowels said in those
  slots ("scale").
- quality -- shown, not scored: F1/F2 distance from the natives' schwa. It barely tells reduced and
  full vowels apart (a native's schwa takes much of its colour from the neighbouring consonants).
Shown as its own check; not part of the vowel score (REDUCTION_WEIGHT = 0).
"""

import json
import math
import statistics
from pathlib import Path

from . import formants, scoring
from .vowels import MAX_FORMANT_HZ, plausible

REDUCTION_WEIGHT = 0.0  # share of the attempt score (0: shown, not counted)
_FILE = Path(__file__).with_name("sentence_targets.json")
NORMS: dict = json.loads(_FILE.read_text(encoding="utf-8")).get("reduction", {}) if _FILE.exists() else {}


def _quality_z(f1: float, f2: float, n: dict) -> float:
    a, b, r = (f1 - n["f1"]) / n["sd_f1"], (f2 - n["f2"]) / n["sd_f2"], n["rho"]
    return math.sqrt(max(0.0, (a * a - 2 * r * a * b + b * b) / (1 - r * r)))


def length_score(z: float, scale: dict | None = None) -> int:
    s = scale or NORMS["scale"]
    full, zero = s["z_full_score"], s["z_zero_score"]
    return round(100 * min(1.0, max(0.0, (zero - z) / (zero - full))))


def check(sound, alignment, sentence, voice: str) -> dict | None:
    """The reduction check for one reading, or None (no unstressed vowels, no norms)."""
    norms = NORMS.get(voice)
    ref = [s.end - s.start for s in alignment.segments if s.confidence >= scoring.MIN_CONFIDENCE]
    if not norms or not ref or not alignment.reduced:
        return None
    ref_dur = statistics.median(ref)
    items = []
    for seg in alignment.reduced:
        if seg.confidence < scoring.MIN_CONFIDENCE or seg.end <= seg.start:
            continue
        log_ratio = math.log((seg.end - seg.start) / ref_dur)
        z_len = (log_ratio - norms["log_ratio"]) / norms["sd_log_ratio"]
        m = formants.measure_full(sound, seg.start, seg.end, MAX_FORMANT_HZ[voice])
        z_q = _quality_z(m.f1, m.f2, norms) if m is not None and plausible(m.f1, m.f2, voice) else None
        items.append({"word": seg.word, "word_index": seg.word_index, "ratio": round(math.exp(log_ratio), 2),
                      "z_length": round(z_len, 2), "z_quality": None if z_q is None else round(z_q, 2),
                      "score": length_score(z_len)})
    if not items:
        return None
    sc = length_score(sum(i["z_length"] for i in items) / len(items))
    weak = sorted((i for i in items if i["score"] < 67), key=lambda i: i["score"])
    native = math.exp(norms["log_ratio"])
    if sc >= 67:
        hint = "Good: the unstressed words are short and weak, like a native's."
        if weak:
            hint += f" “{weak[0]['word'].lower()}” could be a little shorter."
    else:
        worst = weak or sorted(items, key=lambda i: i["score"])[:1]
        words = ", ".join(f"“{w}”" for w in dict.fromkeys(i["word"].lower() for i in worst[:3]))
        neutral = " and more neutral" if any((i["z_quality"] or 0) > 2.5 for i in worst) else ""
        hint = (f"Make {words} shorter{neutral}: a quick, weak “uh”"
                f" (natives: about {native:.1f}× as long as a stressed vowel).")
    return {"score": sc, "color": scoring.color_of_score(sc), "scored": REDUCTION_WEIGHT > 0,
            "hint": hint, "items": items}
