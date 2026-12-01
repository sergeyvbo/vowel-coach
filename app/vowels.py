"""General American vowel reference targets.

Two sets, chosen with the environment variable VOWEL_COACH_TARGETS:

- "sentence" (default): natives reading connected text -- LibriSpeech and CMU ARCTIC readers measured
  by this app's own pipeline, the way a player's attempt is measured
  (`python -m scripts.calibrate_sentences stats` -> sentence_targets.json). Children: Hillenbrand
  children scaled by the adults' isolated-word -> sentence change.
- "h95": careful isolated words, the Hillenbrand, Getty, Clark & Wheeler (1995) recordings ("Acoustic
  characteristics of American English vowels", JASA 97(5)): steady-state F1/F2 of 45 men, 48 women
  and 46 children aged 10-12 (boys and girls pooled), excluding tokens that listeners mostly heard
  as a different vowel (`python -m scripts.calibrate stats` -> h95_targets.json).
"""

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

from . import settings

TARGET_FILES = {"sentence": "sentence_targets.json", "h95": "h95_targets.json"}
TARGET_SET = os.environ.get("VOWEL_COACH_TARGETS", "sentence")
if not Path(__file__).with_name(TARGET_FILES.get(TARGET_SET, "")).exists():
    TARGET_SET = "h95"
_DATA = json.loads(Path(__file__).with_name(TARGET_FILES[TARGET_SET]).read_text(encoding="utf-8"))["targets"]

# id -> (IPA, lexical-set keyword, example word)
_LABELS = {
    "i":  ("i",  "FLEECE",  "heed"),
    "ih": ("ɪ",  "KIT",     "hid"),
    "ey": ("eɪ", "FACE",    "hayed"),
    "eh": ("ɛ",  "DRESS",   "head"),
    "ae": ("æ",  "TRAP",    "had"),
    "aa": ("ɑ",  "LOT",     "hod"),
    "ao": ("ɔ",  "THOUGHT", "hawed"),
    "ow": ("oʊ", "GOAT",    "hoed"),
    "uh": ("ʊ",  "FOOT",    "hood"),
    "uw": ("u",  "GOOSE",   "who'd"),
    "ah": ("ʌ",  "STRUT",   "hud"),
    "er": ("ɝ",  "NURSE",   "heard"),
    # wide diphthongs (sentence targets only: Hillenbrand didn't record them)
    "ay": ("aɪ", "PRICE",   "hide"),
    "aw": ("aʊ", "MOUTH",   "loud"),
    "oy": ("ɔɪ", "CHOICE",  "boy"),
}

# How to make each sound (General American), shown as a tooltip on the sound's name.
HOW = {
    "i":  "Tongue high and front, close to the roof of the mouth behind the teeth. Jaw nearly closed, "
          "lips spread as in a slight smile. Long and tense, like “ee”.",
    "ih": "Like /i/ but relaxed: the tongue a little lower and further back, the jaw a touch more open, "
          "lips neutral. Short. Don't stretch it into “ee”.",
    "ey": "Start at a mid front vowel (tongue front, halfway up, lips spread), then glide the tongue up "
          "towards /ɪ/ as the jaw closes a little. Two parts, not a flat “e”.",
    "eh": "Tongue front, halfway up; jaw half open; lips neutral and relaxed. Short and steady, with no "
          "glide to “ay”.",
    "ae": "Jaw wide open, tongue low but pushed forward, tip behind the lower teeth; lips spread. Between "
          "“eh” and “ah”, and fairly long.",
    "aa": "Jaw wide open, tongue low, flat and pulled back; lips relaxed and unrounded, the “ah” you say "
          "for the doctor.",
    "ao": "Tongue low and back, jaw open, lips slightly rounded and pushed forward. Like /ɑ/ with a little "
          "rounding (many Americans say it just like /ɑ/).",
    "ow": "Start with a rounded mid back vowel (lips rounded, tongue back, halfway up), then glide to /ʊ/ "
          "as the lips tighten. Not a flat, pure “o”.",
    "uh": "Tongue back and fairly high but relaxed, lower than for /u/; lips loosely rounded, not pushed "
          "forward; jaw almost closed. Short. Don't stretch it into “oo”.",
    "uw": "Tongue high and back (in American English nearer the centre), lips tightly rounded and pushed "
          "forward. Long, like “oo”.",
    "ah": "Everything relaxed: tongue resting in the middle, jaw half open, lips neutral. A short, "
          "stressed “uh”.",
    "er": "The whole vowel is r-coloured: curl the tongue tip up or bunch the tongue back without touching "
          "the roof; lips slightly rounded. One steady sound, with no separate vowel before the r.",
    "ay": "Start with the jaw open and the tongue low (the “ah” of “father”), then glide the tongue up and "
          "forward to /ɪ/ as the jaw closes.",
    "aw": "Start with the jaw open and the tongue low (the “ah” of “father”), then glide to /ʊ/: close "
          "the jaw and round the lips.",
    "oy": "Start at /ɔ/ with rounded lips pushed forward and the tongue back, then glide the tongue up "
          "and forward to /ɪ/, spreading the lips.",
}

VOICES = ("man", "woman", "child")

# Praat formant ceiling per voice type. Calibrated on the Hillenbrand recordings
# (`python -m scripts.calibrate measure --ceilings`): fewest gross (>20%) errors vs. hand-checked values.
MAX_FORMANT_HZ = {"man": 5250.0, "woman": 5750.0, "child": 6000.0}

# Physically plausible vowel formants per group: (F1 min, F1 max, F2 min, F2 max), a little wider than
# the native extremes (every vowel's mean +- ~4.5 SD). Outside this the tracker has mislabelled a
# formant (e.g. F2 reported as F1 -> "F1 1800 Hz"), so the word counts as unmeasured, not as a bad vowel.
PLAUSIBLE_HZ = {"man": (200.0, 1050.0, 500.0, 2950.0),
                "woman": (220.0, 1250.0, 550.0, 3400.0),
                "child": (250.0, 1400.0, 600.0, 3900.0)}


def plausible(f1: float, f2: float, voice: str) -> bool:
    lo1, hi1, lo2, hi2 = PLAUSIBLE_HZ[voice]
    return lo1 <= f1 <= hi1 and lo2 <= f2 <= hi2 and f2 > f1


def voice_for(sex: str, age: str) -> str:
    """Map a player profile to a reference group. Hillenbrand pools boys and girls."""
    if age == "kid":
        return "child"
    return "man" if sex == "male" else "woman"


@dataclass(frozen=True)
class VowelTarget:
    id: str
    ipa: str
    keyword: str
    example: str
    f1: float
    f2: float
    sd_f1: float
    sd_f2: float
    rho: float  # F1-F2 correlation across speakers: tilts the target ellipse
    dur_ratio: float   # native duration / the speaker's average vowel duration (e.g. /ɪ/ ~0.82, /æ/ ~1.15)
    sd_log_dur: float  # SD of log(dur_ratio) across native speakers
    glide: dict | None = None  # diphthongs: native {d1, d2} movement 20% -> 80% (Hz) and sd of its projection
    f3: dict | None = None     # r-coloured vowels: native F3 {mean, sd}
    how: str = ""              # how to make the sound (HOW)

    def to_dict(self) -> dict:
        return asdict(self)


def _at_level(d: dict, level: str) -> dict:
    """The target with the spread of strictness `level` (sentence targets carry one per level)."""
    s = d.get("spread", {}).get(level)
    if not s:
        return d
    d = {**d, "sd_f1": s["sd_f1"], "sd_f2": s["sd_f2"], "rho": s["rho"]}
    if "f3" in d and "f3_sd" in s:
        d["f3"] = {**d["f3"], "sd": s["f3_sd"]}
    return d


def get_targets(voice: str, strictness: str | None = None) -> list[VowelTarget]:
    """Targets for `voice` at `strictness` (default: the app-wide setting, app/settings.py)."""
    if voice not in VOICES:
        raise ValueError(f"voice must be one of {list(VOICES)}")
    level = strictness or settings.strictness()
    keys = ("f1", "f2", "sd_f1", "sd_f2", "rho", "dur_ratio", "sd_log_dur", "glide", "f3")
    out = []
    for vid, labels in _LABELS.items():
        if vid not in _DATA[voice]:  # the h95 set has no /aɪ aʊ ɔɪ/
            continue
        d = _at_level(_DATA[voice][vid], level)
        out.append(VowelTarget(vid, *labels, **{k: d[k] for k in keys if k in d}, how=HOW.get(vid, "")))
    return out


def get_target(vowel_id: str, voice: str, strictness: str | None = None) -> VowelTarget:
    for t in get_targets(voice, strictness):
        if t.id == vowel_id:
            return t
    raise KeyError(vowel_id)
