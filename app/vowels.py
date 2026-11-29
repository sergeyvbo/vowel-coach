"""General American vowel reference targets.

Means are from Hillenbrand, Getty, Clark & Wheeler (1995), "Acoustic characteristics
of American English vowels", JASA 97(5) -- steady-state F1/F2 in Hz for adult men, adult women and children (10-12 y,
boys and girls pooled).
Double-check these against Table V of the paper before relying on them.

The spread (sd_f1, sd_f2) is an APPROXIMATION: proportional to the mean, roughly matching
the between-speaker spread reported in such studies. Replace with real SDs, or better,
with per-user normalized values once calibration is implemented.
"""

from dataclasses import dataclass, asdict

# id -> (IPA, lexical-set keyword, example word, men, women, children) -- each (F1, F2)
_RAW = {
    "i":  ("i",  "FLEECE",  "heed",   (342, 2322), (437, 2761), (452, 3081)),
    "ih": ("ɪ",  "KIT",     "hid",    (427, 2034), (483, 2365), (511, 2552)),
    "ey": ("eɪ", "FACE",    "hayed",  (476, 2089), (536, 2530), (564, 2656)),
    "eh": ("ɛ",  "DRESS",   "head",   (580, 1799), (731, 2058), (749, 2267)),
    "ae": ("æ",  "TRAP",    "had",    (588, 1952), (669, 2349), (717, 2501)),
    "aa": ("ɑ",  "LOT",     "hod",    (768, 1333), (936, 1551), (1002, 1688)),
    "ao": ("ɔ",  "THOUGHT", "hawed",  (652,  997), (781, 1136), (803, 1210)),
    "ow": ("oʊ", "GOAT",    "hoed",   (497,  910), (555, 1035), (597, 1137)),
    "uh": ("ʊ",  "FOOT",    "hood",   (469, 1122), (519, 1225), (568, 1490)),
    "uw": ("u",  "GOOSE",   "who'd",  (378,  997), (459, 1105), (494, 1345)),
    "ah": ("ʌ",  "STRUT",   "hud",    (623, 1200), (753, 1426), (749, 1546)),
    "er": ("ɝ",  "NURSE",   "heard",  (474, 1379), (523, 1588), (586, 1719)),
}

SD_F1_RATIO = 0.11
SD_F2_RATIO = 0.08

VOICE_COLUMN = {"man": 3, "woman": 4, "child": 5}

# Praat formant ceiling per voice type (Praat manual recommendations).
MAX_FORMANT_HZ = {"man": 5000.0, "woman": 5500.0, "child": 8000.0}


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

    def to_dict(self) -> dict:
        return asdict(self)


def get_targets(voice: str) -> list[VowelTarget]:
    if voice not in VOICE_COLUMN:
        raise ValueError(f"voice must be one of {list(VOICE_COLUMN)}")
    idx = VOICE_COLUMN[voice]
    out = []
    for vid, row in _RAW.items():
        f1, f2 = row[idx]
        out.append(VowelTarget(vid, row[0], row[1], row[2], f1, f2,
                               round(f1 * SD_F1_RATIO, 1), round(f2 * SD_F2_RATIO, 1)))
    return out


def get_target(vowel_id: str, voice: str) -> VowelTarget:
    for t in get_targets(voice):
        if t.id == vowel_id:
            return t
    raise KeyError(vowel_id)
