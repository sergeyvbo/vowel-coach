"""Distance-to-target scoring. All tunables live here.

z is the Mahalanobis distance from the native-speaker distribution (Hillenbrand recordings
measured by this pipeline). For natives z^2 follows ~chi-square(2), so the thresholds below
mean: green = within the range of ~86% of native tokens, yellow = up to ~99%.
Check with `python -m scripts.calibrate score`.
"""

import math
import statistics

from .vowels import VowelTarget

GREEN_MAX_Z = 2.0   # inside the drawn ellipse (ellipse = GREEN_MAX_Z standard deviations)
YELLOW_MAX_Z = 3.0
FULL_SCORE_Z = 1.0  # 100 points at or below this distance (~40% of native tokens)
ZERO_SCORE_Z = 4.0  # 0 points at or beyond this distance
MIN_CONFIDENCE = -4.0  # alignment log-prob below this = "did we hear that word?"


def z_distance(f1: float, f2: float, t: VowelTarget) -> float:
    """Mahalanobis distance from the native-speaker distribution (accounts for F1-F2 correlation)."""
    a, b, r = (f1 - t.f1) / t.sd_f1, (f2 - t.f2) / t.sd_f2, t.rho
    return math.sqrt(max(0.0, (a * a - 2 * r * a * b + b * b) / (1 - r * r)))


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


# ---------- length (tense vs. lax: /i/ vs /ɪ/, /æ/ vs /ɛ/, /u/ vs /ʊ/ ...) ----------
#
# Natives' vowel durations relative to their OWN average vowel are stable (Hillenbrand:
# /ɪ ɛ ʊ ʌ/ ~0.82x, /æ ɔ eɪ/ ~1.15x). The player's average vowel is estimated from their history on
# other vowels: baseline = mean over other vowels u of (median log length of u - log native ratio of u).
# Word lengths are normalized by speaking rate and by a following voiceless consonant.

LENGTH_REFINE_DB = 12.0   # vowel = stretch within this many dB of its loudness peak (formants.refine_bounds)
VOICELESS_LENGTH = 0.80   # vowel before p/t/k/f/s... vs. before a voiced consonant (connected speech)
ALIGN_LOG_DUR_SD = 0.09   # per-word error of the measured vowel length (log) vs. hand-marked, `calibrate align`
CONTEXT_LOG_DUR_SD = 0.12  # per-word variation from consonant context, word type -- estimate, uncalibrated
BASELINE_LOG_DUR_SD = 0.07  # sentence-to-sentence error of the rate normalization -- estimate, uncalibrated
LENGTH_MIN_WORDS = 3      # words of another vowel needed before it can serve as a baseline
LENGTH_WEIGHT = 0.2       # share of the attempt score that comes from length (when available)


def word_log_length(dur: float, rate: float, voiceless_after: bool) -> float:
    """log(vowel duration / speaking rate), corrected to a voiced context like Hillenbrand's h_d words."""
    return math.log(dur / rate) - (math.log(VOICELESS_LENGTH) if voiceless_after else 0.0)


def length_baseline(history: dict[str, list[float]], targets: dict[str, VowelTarget], exclude: str):
    """(log baseline, number of other vowels used) or None if no other vowel has enough words."""
    vals = [statistics.median(xs) - math.log(targets[u].dur_ratio)
            for u, xs in history.items() if u != exclude and u in targets and len(xs) >= LENGTH_MIN_WORDS]
    return (statistics.mean(vals), len(vals)) if vals else None


def length_check(xs: list[float], baseline: float, t: VowelTarget) -> dict:
    x = statistics.median(xs)
    rel = math.exp(x - baseline)  # this vowel / the player's average vowel
    word_sd2 = ALIGN_LOG_DUR_SD ** 2 + CONTEXT_LOG_DUR_SD ** 2
    sd = math.sqrt(t.sd_log_dur ** 2 + word_sd2 / len(xs) + BASELINE_LOG_DUR_SD ** 2)
    d = math.log(rel / t.dur_ratio)
    z = abs(d) / sd
    advice = "Good length." if z <= GREEN_MAX_Z else ("Make it shorter and crisper." if d > 0 else "Hold it longer.")
    h = f"{advice} Yours was {rel:.2f}x your average vowel; natives make /{t.ipa}/ {t.dur_ratio:.2f}x."
    return {"ratio": round(rel, 2), "native": t.dur_ratio, "z": round(z, 2),
            "color": color(z), "score": score(z), "hint": h}


# ---------- glide (/eɪ/, /oʊ/) ----------
#
# g = share of the average native 20%->80% movement (projection onto it). Native g varies a lot, so
# the cut-offs are percentiles of native adults (`calibrate score`): ~85% have g >= 0.5, ~95% g >= 0.3.
# One-sided: more glide than average is fine. For children Praat tracking is too noisy (17% of native
# kids measure g < 0.3), so their glide is shown but not scored (h95_targets.json: glide.scored).

GLIDE_GREEN = 0.5
GLIDE_YELLOW = 0.3
GLIDE_FULL = 0.75  # 100 points at or above this share; 0 at no glide
# where each diphthong starts, for the hint (/eɪ/, /oʊ/: their own first symbol)
GLIDE_START = {"ay": "an open /a/ (as in “father”)", "aw": "an open /a/ (as in “father”)",
               "oy": "/ɔ/ (as in “law”), lips rounded"}


def color_of_score(s: float) -> str:
    """Same cut-offs as color(z): z 2 -> 67 points, z 3 -> 33 points."""
    return "green" if s >= 67 else "yellow" if s >= 33 else "red"


def glide_check(glide: tuple[float, float] | None, t: VowelTarget) -> dict | None:
    if not t.glide or glide is None:
        return None
    m1, m2 = t.glide["d1"], t.glide["d2"]
    g = (glide[0] * m1 + glide[1] * m2) / (m1 * m1 + m2 * m2)
    c = "green" if g >= GLIDE_GREEN else "yellow" if g >= GLIDE_YELLOW else "red"
    if c == "green":
        h = "Good glide."
    else:
        end = "[ɪ] (as in “bit”)" if t.ipa.endswith("ɪ") else "[ʊ] (as in “book”)"
        start = GLIDE_START.get(t.id, f"/{t.ipa[0]}/")
        h = f"Glide more: start at {start} and move toward {end} by the end of the vowel."
    return {"ratio": round(g, 2), "color": c, "score": round(100 * min(1.0, max(0.0, g / GLIDE_FULL))),
            "scored": t.glide.get("scored", True), "hint": h}


# ---------- r-colouring (/ɝ/): F3 drops low, toward F2 ----------

def rhotic_check(f3: float | None, t: VowelTarget) -> dict | None:
    if not t.f3 or f3 is None:
        return None
    z = max(0.0, f3 - t.f3["mean"]) / t.f3["sd"]  # lower than native average is fine
    h = "Good r-colouring." if z <= GREEN_MAX_Z else \
        "More r: curl the tongue tip up and back (or bunch the tongue), lips slightly rounded."
    return {"f3": round(f3), "native": t.f3["mean"], "z": round(z, 2),
            "color": color(z), "score": score(z), "hint": h}
