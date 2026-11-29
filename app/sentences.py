"""Practice sentences.

Authoring format: wrap the letters that spell the target vowel in square brackets,
e.g. "P[a]t's bl[a]ck c[a]t". Every word containing brackets becomes a scored target,
and the bracketed letters tell the aligner where the vowel sits inside the word.

Tips: avoid the target vowel before nasals/r/l where GA shifts it (e.g. TRAP before
n/m is raised), and keep the vowel in stressed syllables.
"""

import random
import re
from dataclasses import dataclass

SENTENCES: dict[str, list[str]] = {
    "i":  ["W[e] s[ee] thr[ee] gr[ee]n tr[ee]s by the str[ee]t.",
           "Pl[ea]se k[ee]p the k[ey]s n[ea]r the s[ea]t."],
    "ih": ["J[i]m w[i]ll f[i]x the b[i]g p[i]nk sh[i]p.",
           "Th[i]s l[i]ttle k[i]tten sl[i]pped and h[i]t the l[i]d."],
    "ey": ["K[a]te g[a]ve J[a]ne a gr[ay] c[a]ke.",
           "Th[ey] st[ay]ed l[a]te to pl[ay] the g[a]me."],
    "eh": ["T[e]d s[e]nt t[e]n r[e]d p[e]ns.",
           "B[e]n l[e]ft his b[e]st dr[e]ss on the b[e]d."],
    "ae": ["P[a]t's bl[a]ck c[a]t s[a]t on a h[a]t.",
           "J[a]ck h[a]d a s[a]ck of [a]pples."],
    "aa": ["B[o]b g[o]t a h[o]t p[o]t from the sh[o]p.",
           "T[o]m's f[a]ther st[o]pped the cl[o]ck."],
    "ao": ["P[au]l s[aw] the t[a]ll w[a]ll f[a]ll.",
           "D[aw]n b[ou]ght a l[o]ng str[aw]."],
    "ow": ["J[oe] w[o]ke and dr[o]ve h[o]me al[o]ne.",
           "Sl[o]w b[oa]ts g[o] by the c[oa]st."],
    "uh": ["L[oo]k at the g[oo]d b[oo]k by the w[oo]ds.",
           "I sh[ou]ld p[u]t the w[oo]l h[oo]d on."],
    "uw": ["The n[ew] f[oo]d at sch[oo]l was c[oo]l.",
           "S[ue] m[o]ved her b[oo]ts to the r[oo]m."],
    "ah": ["B[u]d's p[u]p d[u]g in the m[u]d.",
           "R[u]ss h[u]ng his r[u]g on the b[u]s."],
    "er": ["The b[ir]d h[ear]d the n[ur]se's w[or]d.",
           "F[ir]st, t[ur]n the sh[ir]t and c[ur]l the f[ur]."],
}

_ALLOWED = re.compile(r"[A-Za-z']")
_VOWEL_GROUPS = re.compile(r"[AEIOUY]+")
_VOICELESS = set("PTKFSCX")  # spelling-level guess; enough for this sentence bank


@dataclass
class Word:
    display: str              # as shown to the user, punctuation kept
    letters: str              # cleaned: letters/apostrophes only, upper-case
    vowel_span: tuple[int, int] | None  # [start, end) into `letters`, None if not a target

    @property
    def syllables(self) -> int:
        """Rough syllable count from spelling (vowel-letter groups, silent final e)."""
        w = self.letters.replace("'", "")
        n = len(_VOWEL_GROUPS.findall(w))
        if n > 1 and w.endswith("E") and not w.endswith(("LE", "EE")):
            n -= 1
        elif n > 1 and w.endswith("ED") and w[-3:-2] not in ("T", "D"):  # slipped, moved
            n -= 1
        return max(1, n)

    @property
    def voiceless_after(self) -> bool:
        """Is the target vowel followed by a voiceless consonant? ("sat" vs "sad": vowels are
        shorter before voiceless consonants). Silent "gh" is skipped ("bought")."""
        rest = self.letters[self.vowel_span[1]:].replace("'", "") if self.vowel_span else ""
        if rest.startswith("GH"):
            rest = rest[2:]
        if rest.startswith("TH") and _VOWEL_GROUPS.match(rest[2:3]):  # "father", "other": voiced th
            return False
        return bool(rest) and rest[0] in _VOICELESS


@dataclass
class Sentence:
    id: str
    vowel: str
    text: str
    words: list[Word]

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "vowel": self.vowel,
            "text": self.text,
            "words": [{"text": w.display, "target": w.vowel_span is not None} for w in self.words],
        }

    @property
    def syllables(self) -> int:
        return sum(w.syllables for w in self.words)


def parse(sentence_id: str, vowel: str, marked: str) -> Sentence:
    words = []
    for raw in marked.split():
        display, letters, span_start, span_end, inside = [], [], None, None, False
        for ch in raw:
            if ch == "[":
                inside, span_start = True, len(letters)
            elif ch == "]":
                inside, span_end = False, len(letters)
            else:
                display.append(ch)
                if _ALLOWED.match(ch):
                    letters.append(ch.upper())
        if inside:
            raise ValueError(f"Unclosed bracket in {sentence_id}: {raw}")
        span = (span_start, span_end) if span_start is not None else None
        if letters:
            words.append(Word("".join(display), "".join(letters), span))
    text = " ".join(w.display for w in words)
    return Sentence(sentence_id, vowel, text, words)


_BANK: dict[str, Sentence] = {
    f"{v}-{i}": parse(f"{v}-{i}", v, s)
    for v, items in SENTENCES.items()
    for i, s in enumerate(items, start=1)
}


def get_sentence(sentence_id: str) -> Sentence:
    return _BANK[sentence_id]


def pick_sentence(vowel: str, exclude: str | None = None) -> Sentence:
    options = [s for s in _BANK.values() if s.vowel == vowel]
    if not options:
        raise KeyError(vowel)
    others = [s for s in options if s.id != exclude]
    return random.choice(others or options)
