"""Practice sentences.

Authoring format: wrap the letters that spell the target vowel in square brackets,
e.g. "P[a]t's bl[a]ck c[a]t". Every word containing brackets becomes a scored target,
and the bracketed letters tell the aligner where the vowel sits inside the word.

Minimal pairs (PAIR_SENTENCES): lists of word pairs that differ only in the vowel, "Sh[ee]p, sh{i}p."
-- [ ] marks the pair's first vowel, { } its second; the k-th [ ] word is paired with the k-th { } word.

Tips: avoid the target vowel before nasals/r/l where GA shifts it (e.g. TRAP before
n/m is raised), keep the vowel in stressed syllables, and put GOOSE /u/ after lips or
h/k/g -- after t/d/s/n/l/r/ch it is fronted even in native speech ("new", "soup").
"""

import json
import random
import re
from dataclasses import dataclass, field
from pathlib import Path

SENTENCES: dict[str, list[str]] = {
    "i":  ["W[e] s[ee] thr[ee] gr[ee]n tr[ee]s by the str[ee]t.",
           "Pl[ea]se k[ee]p the k[ey]s n[ea]r the s[ea]t.",
           "Th[e]se b[ea]ds and p[ea]s are ch[ea]p.",
           "Sh[e] b[ea]t the h[ea]t with sw[ee]t t[ea].",
           "G[ee]se f[ee]d by the cr[ee]k.",
           "P[e]te's n[ie]ce h[ea]ted the s[ea]ts."],
    "ih": ["J[i]m w[i]ll f[i]x the b[i]g p[i]nk sh[i]p.",
           "Th[i]s l[i]ttle k[i]tten sl[i]pped and h[i]t the l[i]d.",
           "S[i]x k[i]ds d[i]d the qu[i]z.",
           "Th[i]s f[i]sh s[i]ts in a d[i]tch.",
           "L[i]z's s[i]ster k[i]cked the st[i]ck.",
           "Th[i]s tr[i]p was qu[i]ck."],
    "ey": ["K[a]te g[a]ve J[a]ne a gr[ay] c[a]ke.",
           "Th[ey] st[ay]ed l[a]te to pl[ay] the g[a]me.",
           "D[a]ve p[ai]d for the gr[a]pes.",
           "J[a]ke b[a]ked a gr[a]pe c[a]ke.",
           "Th[ey] w[ai]ted at the g[a]te.",
           "R[ay] tr[a]ded his sk[a]tes."],
    "eh": ["T[e]d s[e]nt t[e]n r[e]d p[e]ns.",
           "B[e]n l[e]ft his b[e]st dr[e]ss on the b[e]d.",
           "Fr[e]d g[e]ts w[e]t in the sl[e]d.",
           "M[e]g's p[e]t b[e]gs for br[ea]d.",
           "J[e]ss k[e]pt the ch[e]ss s[e]t.",
           "The v[e]t sl[e]pt n[e]xt to the d[e]sk."],
    "ae": ["P[a]t's bl[a]ck c[a]t s[a]t on a h[a]t.",
           "J[a]ck h[a]d a s[a]ck of [a]pples.",
           "D[a]d's b[a]g has a cr[a]ck.",
           "The f[a]t r[a]t gr[a]bbed a sn[a]ck.",
           "Z[a]ck tr[a]cked the c[a]t's p[a]th.",
           "Gr[a]b a b[a]sket of h[a]ts."],
    "aa": ["B[o]b g[o]t a h[o]t p[o]t from the sh[o]p.",
           "T[o]m's f[a]ther st[o]pped the cl[o]ck.",
           "D[o]t g[o]t a sp[o]t on her s[o]ck.",
           "R[o]b dr[o]pped the b[o]x on the d[o]ck.",
           "The c[o]p st[o]pped a r[o]bber on the j[o]b.",
           "P[a]pa's s[o]cks are on the c[o]t."],
    "ao": ["P[au]l s[aw] the t[a]ll w[a]ll f[a]ll.",
           "D[aw]n b[ou]ght a l[o]ng str[aw].",
           "The d[au]ghter c[au]ght a m[o]th.",
           "S[au]l b[ou]ght s[au]ce for the h[aw]k.",
           "We th[ou]ght the cl[o]th was s[o]ft.",
           "The b[o]ss's d[au]ghter t[au]ght."],
    "ow": ["J[oe] w[o]ke and dr[o]ve h[o]me al[o]ne.",
           "Sl[o]w b[oa]ts g[o] by the c[oa]st.",
           "R[o]se ch[o]se a r[o]be and a c[oa]t.",
           "The g[oa]t d[o]zed by the r[oa]d.",
           "Bl[ow] the sn[ow] off the b[oa]t.",
           "J[oe] wr[o]te a n[o]te by the st[o]ve."],
    "uh": ["L[oo]k at the g[oo]d b[oo]k by the w[oo]ds.",
           "I sh[ou]ld p[u]t the w[oo]l h[oo]d on.",
           "The c[oo]k t[oo]k a h[oo]k from the h[oo]d.",
           "P[u]sh the b[u]sh and l[oo]k.",
           "Br[oo]k st[oo]d on one f[oo]t.",
           "We sh[ou]ld c[oo]k with s[u]gar."],
    "uw": ["The n[ew] f[oo]d at sch[oo]l was c[oo]l.",
           "S[ue] m[o]ved her b[oo]ts to the r[oo]m.",
           "Wh[o] m[o]ved my b[oo]ts?",
           "The g[oo]se ate f[oo]d from a sc[oo]p.",
           "We m[o]ved the h[oo]ps to the c[oo]p.",
           "A sp[oo]ky m[oo]se b[oo]ed at the g[oo]se."],
    "ah": ["B[u]d's p[u]p d[u]g in the m[u]d.",
           "R[u]ss h[u]ng his r[u]g on the b[u]s.",
           "The d[u]ck's t[u]b is st[u]ck in s[u]ds.",
           "Br[u]sh the d[u]st off the tr[u]ck.",
           "Ch[u]ck c[o]vers the c[u]p.",
           "G[u]s t[u]cked the p[u]p in a r[u]g."],
    "er": ["The b[ir]d h[ear]d the n[ur]se's w[or]d.",
           "F[ir]st, t[ur]n the sh[ir]t and c[ur]l the f[ur].",
           "H[er] th[ir]d sk[ir]t is d[ir]ty.",
           "The cl[er]k w[or]ked on Th[ur]sday.",
           "B[er]t s[er]ved th[ir]ty b[ur]gers.",
           "P[ear]l l[ear]ned to t[ur]n the c[ur]ve."],
    # the wide diphthongs: every target word checked against the CMU dictionary (one pronunciation, the
    # diphthong, not before r) -- scripts/calibrate_sentences.target_vowel, as the corpus words
    "ay": ["N[i]ne k[i]nd m[i]ce h[i]de at n[i]ght.",
           "M[i]ke t[ie]d a k[i]te to the p[i]ne.",
           "Sm[i]le w[i]de and r[i]de the b[i]ke.",
           "Sl[i]ce the r[i]pe l[i]me for the p[ie].",
           "Tr[y] to fl[y] a k[i]te on t[i]me.",
           "Wh[i]te sl[i]des sh[i]ne in the l[i]ght."],
    "aw": ["The br[ow]n c[ow] f[ou]nd the h[ou]se.",
           "A l[ou]d cr[ow]d sh[ou]ts in t[ow]n.",
           "A br[ow]n m[ou]se cr[ou]ched on the c[ou]ch.",
           "Gr[ou]nd h[ou]nds h[ow]l at the cl[ou]ds.",
           "The sc[ou]t f[ou]nd a r[ou]nd br[ow]n m[ou]nd.",
           "A c[ow] fr[ow]ned at the s[ou]th h[ou]se."],
    "oy": ["R[oy] p[oi]nts at the t[oy] c[oi]n.",
           "The b[oy]'s v[oi]ce made a n[oi]se.",
           "B[oy]d b[oi]led the s[oy] in [oi]l.",
           "Sp[oi]led b[oy]s t[oi]l in the s[oi]l.",
           "J[oy]ce j[oi]ned the b[oy]s with j[oy].",
           "Fl[oy]d's t[oy] has c[oi]led f[oi]l."],
}

# minimal pairs, keyed "<vowel a>-<vowel b>" as app/contrast.py PAIRS: read as a list, each pair in turn
PAIR_SENTENCES: dict[str, list[str]] = {
    "i-ih":  ["Sh[ee]p, sh{i}p. S[ea]t, s{i}t. B[ea]t, b{i}t.",
              "H[ea]t, h{i}t. F[ee]t, f{i}t. P[ea]k, p{i}ck.",
              "Ch[ee]k, ch{i}ck. D[ee]p, d{i}p. B[ea]d, b{i}d.",
              "S[ee]k, s{i}ck. L[ea]p, l{i}p. Ch[ea]p, ch{i}p."],
    "ih-eh": ["B[i]t, b{e}t. P[i]ck, p{e}ck. S[i]t, s{e}t.",
              "B[i]d, b{e}d. P[i]t, p{e}t. D[i]d, d{ea}d.",
              "Ch[i]ck, ch{e}ck. W[i]t, w{e}t. B[i]g, b{e}g.",
              "L[i]d, l{e}d. P[i]g, p{e}g. H[i]d, h{ea}d."],
    "eh-ae": ["B[e]d, b{a}d. P[e]t, p{a}t. S[e]t, s{a}t.",
              "P[e]ck, p{a}ck. B[e]g, b{a}g. S[ai]d, s{a}d.",
              "H[ea]d, h{a}d. B[e]t, b{a}t. D[ea]d, d{a}d.",
              "M[e]t, m{a}t. L[e]d, l{a}d. N[e]ck, kn{a}ck."],
    "ae-aa": ["C[a]t, c{o}t. S[a]ck, s{o}ck. H[a]t, h{o}t.",
              "Bl[a]ck, bl{o}ck. C[a]p, c{o}p. T[a]p, t{o}p.",
              "P[a]t, p{o}t. R[a]ck, r{o}ck. L[a]ck, l{o}ck.",
              "M[a]p, m{o}p. Kn[a]ck, kn{o}ck. [A]dd, {o}dd."],
    "aa-ah": ["C[o]t, c{u}t. L[o]ck, l{u}ck. H[o]t, h{u}t.",
              "C[o]p, c{u}p. D[o]ck, d{u}ck. Sh[o]t, sh{u}t.",
              "R[o]b, r{u}b. P[o]p, p{u}p. N[o]t, n{u}t.",
              "B[o]x, b{u}cks. St[o]ck, st{u}ck. C[o]b, c{u}b."],
    "uw-uh": ["P[oo]l, p{u}ll. F[oo]l, f{u}ll. Wh[o]'d, h{oo}d.",
              "C[oo]ed, c{ou}ld. W[oo]ed, w{oo}d. Sh[oe]d, sh{ou}ld.",
              "L[u]ke, l{oo}k. S[ui]t, s{oo}t. K[oo]k, c{oo}k."],
}

_ALLOWED = re.compile(r"[A-Za-z']")
_VOWEL_GROUPS = re.compile(r"[AEIOUY]+")
_VOICELESS = set("PTKFSCX")  # spelling-level guess; enough for this sentence bank


@dataclass
class Word:
    display: str              # as shown to the user, punctuation kept
    letters: str              # cleaned: letters/apostrophes only, upper-case
    vowel_span: tuple[int, int] | None  # [start, end) into `letters`, None if not a target
    vowel: str | None = None  # the target vowel of this word (a minimal-pair list has two)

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
        spelled = self.letters[slice(*self.vowel_span)] if self.vowel_span else ""
        if rest == "S" and len(spelled) >= 2:  # "trees", "keys", "shoes": plural -s is /z/
            return False
        if rest == "SE" and spelled not in ("EE", "OO", "OU"):  # "please", "rose" (not "geese", "goose")
            return False
        return bool(rest) and rest[0] in _VOICELESS


@dataclass
class Sentence:
    id: str
    vowel: str
    text: str
    words: list[Word]
    # unstressed vowels natives reduce to a short "uh": (word index, letter span) -- app/reduction.py
    reduced: list[tuple[int, tuple[int, int]]] = field(default_factory=list)
    # target word index -> the consonant after its vowel: "vd" voiced (bag) / "vl" voiceless (back);
    # other target words (open syllable, nasal, l...) are absent -- app/voicing.py
    codas: dict[int, str] = field(default_factory=dict)

    @property
    def pair(self) -> tuple[str, str] | None:
        """A minimal-pair list: its two vowels ("i", "ih"); None for a one-vowel sentence."""
        a, _, b = self.vowel.partition("-")
        return (a, b) if b else None

    @property
    def word_pairs(self) -> list[tuple[int, int]]:
        """A minimal-pair list's word pairs, as word indices: the k-th word of each vowel."""
        if not self.pair:
            return []
        a = [i for i, w in enumerate(self.words) if w.vowel == self.pair[0]]
        b = [i for i, w in enumerate(self.words) if w.vowel == self.pair[1]]
        return list(zip(a, b))

    def to_dict(self) -> dict:
        red = {wi for wi, _ in self.reduced}
        return {
            "id": self.id,
            "vowel": self.vowel,
            "text": self.text,
            "pair": list(self.pair) if self.pair else None,
            "words": [{"text": w.display, "target": w.vowel_span is not None, "reduced": i in red,
                       "coda": self.codas.get(i), "vowel": w.vowel}
                      for i, w in enumerate(self.words)],
        }

    @property
    def syllables(self) -> int:
        return sum(w.syllables for w in self.words)


def parse(sentence_id: str, vowel: str, marked: str) -> Sentence:
    """`vowel`: a vowel id, or "<a>-<b>" for a minimal-pair list ([ ] marks a, { } marks b)."""
    first, _, second = vowel.partition("-")
    words = []
    for raw in marked.split():
        display, letters, span_start, span_end, inside, wv = [], [], None, None, False, None
        for ch in raw:
            if ch in "[{":
                inside, span_start, wv = True, len(letters), first if ch == "[" else second
            elif ch in "]}":
                inside, span_end = False, len(letters)
            else:
                display.append(ch)
                if _ALLOWED.match(ch):
                    letters.append(ch.upper())
        if inside:
            raise ValueError(f"Unclosed bracket in {sentence_id}: {raw}")
        span = (span_start, span_end) if span_start is not None else None
        if wv == "":
            raise ValueError(f"{{ }} outside a minimal-pair list in {sentence_id}: {raw}")
        if letters:
            words.append(Word("".join(display), "".join(letters), span, wv))
    text = " ".join(w.display for w in words)
    return Sentence(sentence_id, vowel, text, words)


_BANK: dict[str, Sentence] = {
    f"{v}-{i}": parse(f"{v}-{i}", v, s)
    for bank in (SENTENCES, PAIR_SENTENCES)
    for v, items in bank.items()
    for i, s in enumerate(items, start=1)
}
# generated from the CMU Pronouncing Dictionary: scripts/calibrate_sentences.py mark-reduced
_REDUCED_FILE = Path(__file__).with_name("reduced_vowels.json")
if _REDUCED_FILE.exists():
    for _sid, _spans in json.loads(_REDUCED_FILE.read_text(encoding="utf-8"))["reduced"].items():
        if _sid in _BANK:
            _BANK[_sid].reduced = [(wi, (a, b)) for wi, a, b in _spans]
# generated from the CMU Pronouncing Dictionary: scripts/calibrate_sentences.py mark-codas
_CODA_FILE = Path(__file__).with_name("word_codas.json")
if _CODA_FILE.exists():
    for _sid, _c in json.loads(_CODA_FILE.read_text(encoding="utf-8"))["codas"].items():
        if _sid in _BANK:
            _BANK[_sid].codas = {int(wi): c for wi, c in _c.items()}


def get_sentence(sentence_id: str) -> Sentence:
    return _BANK[sentence_id]


def pick_sentence(vowel: str, exclude: str | None = None) -> Sentence:
    """A random sentence for the vowel, avoiding `exclude` (comma-separated ids, the current one last).
    Once every sentence has been seen, only the current one is avoided."""
    options = [s for s in _BANK.values() if s.vowel == vowel]
    if not options:
        raise KeyError(vowel)
    seen = [x for x in (exclude or "").split(",") if x]
    others = [s for s in options if s.id not in seen]
    if not others and seen:
        others = [s for s in options if s.id != seen[-1]]
    return random.choice(others or options)
