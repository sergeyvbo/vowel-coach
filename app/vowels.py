"""General American vowel reference targets.

Means, SDs and F1-F2 correlations come from the Hillenbrand, Getty, Clark & Wheeler (1995)
recordings ("Acoustic characteristics of American English vowels", JASA 97(5)): steady-state
F1/F2 of 45 men, 48 women and 46 children aged 10-12 (boys and girls pooled), excluding tokens
that listeners mostly heard as a different vowel. Regenerate h95_targets.json with
`python -m scripts.calibrate stats`.
"""

import json
from dataclasses import asdict, dataclass
from pathlib import Path

_DATA = json.loads((Path(__file__).with_name("h95_targets.json")).read_text(encoding="utf-8"))["targets"]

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
}

VOICES = ("man", "woman", "child")

# Praat formant ceiling per voice type. Calibrated on the Hillenbrand recordings
# (`python -m scripts.calibrate measure --ceilings`): fewest gross (>20%) errors vs. hand-checked values.
MAX_FORMANT_HZ = {"man": 5250.0, "woman": 5750.0, "child": 6000.0}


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

    def to_dict(self) -> dict:
        return asdict(self)


def get_targets(voice: str) -> list[VowelTarget]:
    if voice not in VOICES:
        raise ValueError(f"voice must be one of {list(VOICES)}")
    keys = ("f1", "f2", "sd_f1", "sd_f2", "rho", "dur_ratio", "sd_log_dur", "glide", "f3")
    return [VowelTarget(vid, *labels, **{k: _DATA[voice][vid][k] for k in keys if k in _DATA[voice][vid]})
            for vid, labels in _LABELS.items()]


def get_target(vowel_id: str, voice: str) -> VowelTarget:
    for t in get_targets(voice):
        if t.id == vowel_id:
            return t
    raise KeyError(vowel_id)
