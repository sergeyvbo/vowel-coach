"""The player's vowel map: where each of their vowels sits on average, against the native target.

From their recent words of each vowel (players.Player.formants, up to FORMANT_HISTORY, whatever the
sentence or strictness), averaged in log Hz like app/contrast.py, then placed against the current
strictness's target with the word scoring's distance (scoring.z_distance) and colours.

An average of several words is steadier than one word, so it lands nearer the target: native readers
of LibriSpeech test-clean (held out of the targets) average 87 at balanced from 5 words, 89 from 10,
and 86-89% of their vowels are green (per word: ~73). A vowel said as its neighbour is mostly caught
(native /i/ words placed as /ɪ/: 6-15% green; /eɪ/ as /ɛ/: 6%), but vowels with nearby targets are
not always (/ɑ/ as /ʌ/: ~45-50% green) -- the Pairs & voicing meters measure those pairs directly.
(scratchpad check, `map_check.py`, mirrors scripts/calibrate_sentences.py's held-out split.)

That steadiness also hides scatter: a vowel aimed right but said differently each time still averages
near the centre. So each row also carries `consistency`, the mean of the same words' own scores (what
a sentence's score is made of), next to the average's `score` ("centre").
"""

import math

from . import scoring
from .vowels import get_targets

MIN_WORDS = 5  # words of a vowel before its average is shown


def player_map(formants: dict[str, list[list[float]]], voice: str, strictness: str | None = None) -> dict:
    vowels = []
    for t in get_targets(voice, strictness):
        xs = formants.get(t.id, [])
        row = {"id": t.id, "ipa": t.ipa, "keyword": t.keyword, "words": len(xs),
               "native": [round(t.f1), round(t.f2)]}
        if len(xs) >= MIN_WORDS:
            f1 = math.exp(sum(math.log(a) for a, _ in xs) / len(xs))
            f2 = math.exp(sum(math.log(b) for _, b in xs) / len(xs))
            z = scoring.z_distance(f1, f2, t)
            # consistency: the mean of the words' own scores -- an average point can sit dead centre
            # while the words scatter around it, so the two are shown side by side
            cons = round(sum(scoring.score(scoring.z_distance(a, b, t)) for a, b in xs) / len(xs))
            row.update(f1=round(f1), f2=round(f2), z=round(z, 2), score=scoring.score(z),
                       color=scoring.color(z), hint=scoring.hint(f1, f2, t),
                       consistency=cons, consistency_color=scoring.color_of_score(cons))
        vowels.append(row)
    return {"min_words": MIN_WORDS, "vowels": vowels, "weakest": weakest(vowels)}


def weakest(vowels: list[dict]) -> dict | None:
    """What to practise next: the lowest-scoring vowel that isn't green; if all measured ones are,
    the vowel with the fewest words (to fill in the map); then simply the lowest-scoring one."""
    measured = [v for v in vowels if "score" in v]
    off = [v for v in measured if v["color"] != "green"]
    if off:
        v = min(off, key=lambda v: v["score"])
        return {"id": v["id"], "reason": f"/{v['ipa']}/ is furthest from the target ({v['score']}/100)."}
    missing = [v for v in vowels if "score" not in v]
    if missing:
        v = min(missing, key=lambda v: v["words"])
        n = MIN_WORDS - v["words"]
        return {"id": v["id"], "reason": f"/{v['ipa']}/ isn't on your map yet ({n} more word{'s' * (n != 1)})."}
    if measured:
        v = min(measured, key=lambda v: v["score"])
        return {"id": v["id"], "reason": f"All on target; /{v['ipa']}/ has the most room ({v['score']}/100)."}
    return None
