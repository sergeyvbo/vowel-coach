"""Sentence-level targets: native read speech measured by this app's own pipeline.

The Hillenbrand targets (scripts/calibrate.py) come from careful isolated words ("hVd"); players read
sentences, and connected speech is more centralized, so even good native readers scored ~40-60.
Here the targets come from natives reading connected text, measured exactly like a player's
attempt (wav2vec2 alignment -> Praat formants -> length / glide / F3), so the scorer compares like
with like.

Corpora (data/corpora, see README "Calibration"):
  LibriSpeech dev-clean + test-clean (openslr.org/12, CC BY 4.0): 80 audiobook readers, accent not
      labelled -- speakers who don't r-colour /ɝ/ (non-rhotic accents) are screened out.
  CMU ARCTIC bdl, rms (men), slt, clb (women) (festvox.org, attribution): known US English speakers,
      a check on the screening and extra data.
  CMU Pronouncing Dictionary (BSD): which words carry which stressed vowel.

Target words: stressed one-syllable content words whose vowel letters are unambiguous in the
spelling ("cake" -> c[a]ke), in the same kinds of contexts the practice sentences use (no vowel
before /r/ except /ɝ/, no /æ/ before nasals, no /u/ after t/d/s/n/l/... -- see app/sentences.py).

    .venv/Scripts/python -m scripts.calibrate_sentences measure    # -> data/corpora/tokens.jsonl (~15 min)
    .venv/Scripts/python -m scripts.calibrate_sentences stats      # -> app/sentence_targets.json + report
"""

import argparse
import json
import math
import re
import statistics as st
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
CORPORA = ROOT / "data" / "corpora"
TOKENS = CORPORA / "tokens.jsonl"
OUT_JSON = ROOT / "app" / "sentence_targets.json"
H95_JSON = ROOT / "app" / "h95_targets.json"
REDUCED_JSON = ROOT / "app" / "reduced_vowels.json"
CODAS_JSON = ROOT / "app" / "word_codas.json"

ARPA = {"IY": "i", "IH": "ih", "EY": "ey", "EH": "eh", "AE": "ae", "AA": "aa", "AO": "ao",
        "OW": "ow", "UH": "uh", "UW": "uw", "AH": "ah", "ER": "er", "AY": "ay", "AW": "aw", "OY": "oy"}
# the wide diphthongs PRICE, MOUTH, CHOICE: not in Hillenbrand's recordings (see pseudo_h95)
DIPHTHONGS = ("ay", "aw", "oy")
ARPA_VOWELS = {"IY", "IH", "EY", "EH", "AE", "AA", "AO", "OW", "UH", "UW", "AH", "ER", "AY", "AW", "OY"}
CORONAL = {"T", "D", "S", "Z", "N", "L", "R", "CH", "JH", "SH", "ZH", "Y", "TH", "DH"}
NASAL = {"N", "M", "NG"}
ARCTIC_SEX = {"bdl": "man", "rms": "man", "slt": "woman", "clb": "woman"}
# reduced in connected speech, or not really carrying the sentence stress
FUNCTION_WORDS = set("""a an the and or but nor so yet if as than that this these those then there
here where when what which who whom whose why how of to in on at by for from with into onto upon off
out up down over under through is am are was were be been being have has had do does did done will
would shall should can could may might must not no yes it its it's he him his she her hers we us our
you your yours they them their theirs i me my mine one ones some any all each both such own same just
very too also oh ah well now still yet ever even let get got said says say""".split())

GLIDE_VOWELS = ("ey", "ow", "ay", "aw", "oy")
# Spread of the targets = this x the Hillenbrand (isolated-word, between-speaker) spread, not the full
# token spread of natives in sentences: connected-speech vowels overlap their neighbours so much that
# targets wide enough for nearly every native token also pass most vowel substitutions. Held-out
# LibriSpeech readers, mean position score per word -- natives / typical substitutions (/ɪ/ for /i/ ...):
#   token spread 86 / 57,  1.5 x Hillenbrand 73 / 36 ("balanced", default),  speakers' spread floored at
#   Hillenbrand's ("strict") 65 / 27,
#   Hillenbrand targets as they were 44 / 21.
SPREAD = 1.5
# strictness levels (app/settings.py): how wide each vowel's target is
SPREADS = ("lenient", "balanced", "strict")
DEFAULT_LEVEL = "balanced"
RHOTIC_VOWELS = ("er",)


# ---------- word selection ----------

def load_cmudict() -> dict[str, list[list[str]]]:
    d = defaultdict(list)
    for ln in (CORPORA / "cmudict.dict").read_text(encoding="utf-8").splitlines():
        ln = ln.split("#")[0].strip()
        if ln:
            w, *ph = ln.split()
            d[re.sub(r"\(\d+\)$", "", w).upper()].append(ph)
    return d


_GROUP = re.compile(r"[AEIOU]+(?:[WY](?![AEIOU]))?")


def vowel_span(letters: str, vowel: str) -> tuple[int, int] | None:
    """Letters spelling the vowel of a one-syllable word, or None if ambiguous."""
    groups = [m.span() for m in _GROUP.finditer(letters)]
    # "qu": the u is a consonant (quiz)
    groups = [(a + 1, b) if letters[a] == "U" and a > 0 and letters[a - 1] == "Q" else (a, b) for a, b in groups]
    groups = [(a, b) for a, b in groups if b > a]
    # PRICE spelled with y alone: my, fly, sky, try (the y is the vowel)
    if vowel == "ay" and not groups and letters.rstrip("S").endswith("Y"):
        i = letters.rindex("Y")
        groups = [(i, i + 1)]
    # silent final e: cake, cakes, baked, Kate's
    if len(groups) == 2 and letters[groups[1][0]:groups[1][1]] == "E" and \
            re.fullmatch(r"[SD]?'?S?", letters[groups[1][1]:]):
        groups = groups[:1]
    if len(groups) != 1:
        return None
    a, b = groups[0]
    if vowel == "er":  # the r belongs to the vowel: b[ir]d, h[ear]d, w[or]d
        if b < len(letters) and letters[b] == "R":
            b += 1
        else:
            return None
    return a, b


def target_vowel(word: str, cmu: dict) -> tuple[str, tuple[int, int]] | None:
    """(vowel id, letter span) if `word` (upper case, apostrophes kept) is a usable target word."""
    core = word[:-2] if word.endswith("'S") else word  # possessive: look up the noun
    if "'" in core or core.lower() in FUNCTION_WORDS:  # contractions (don't, I'll) and function words
        return None
    prons = cmu.get(core)
    if not prons:
        return None
    found = set()
    for ph in prons:
        vs = [(i, p[:-1], p[-1]) for i, p in enumerate(ph) if p[:-1] in ARPA_VOWELS]
        if len(vs) != 1 or vs[0][2] != "1" or vs[0][1] not in ARPA:
            return None
        i, v, _ = vs[0]
        before, after = ph[i - 1] if i > 0 else None, ph[i + 1] if i + 1 < len(ph) else None
        if after == "R" and v != "ER":  # here, care, four: r-coloured, not the plain vowel
            return None
        if v == "AE" and after in NASAL:  # TRAP raises before nasals in GA
            return None
        if v == "UW" and before in CORONAL:  # GOOSE fronts after coronals ("new", "soup")
            return None
        found.add(ARPA[v])
    if len(found) != 1:
        return None
    vowel = found.pop()
    span = vowel_span(word, vowel)
    return (vowel, span) if span else None


# ---------- the consonant after the vowel (app/voicing.py) ----------

VOICED_CODA = {"B", "D", "G", "V", "DH", "Z", "ZH", "JH"}
VOICELESS_CODA = {"P", "T", "K", "F", "TH", "S", "SH", "CH"}


def coda_class(word: str, cmu: dict) -> str | None:
    """Is the stressed vowel of a one-vowel word followed by a voiced obstruent ("vd": bag, bed, has) or a
    voiceless one ("vl": back, bet, hiss)? None for anything else (open syllable, nasal, l, r, more vowels)
    or if the pronunciations disagree."""
    core = word[:-2] if word.endswith("'S") else word
    found = set()
    for ph in cmu.get(core, []):
        idx = [i for i, x in enumerate(ph) if x[:-1] in ARPA_VOWELS]
        if len(idx) != 1:
            return None
        nxt = ph[idx[0] + 1] if idx[0] + 1 < len(ph) else None
        found.add("vd" if nxt in VOICED_CODA else "vl" if nxt in VOICELESS_CODA else None)
    return found.pop() if len(found) == 1 else None


# ---------- unstressed (reduced) vowels (app/reduction.py) ----------

# function words natives reduce to a short schwa in connected speech -> the letters of that vowel
# (not "for", "her", "or": an r-coloured schwa; not "can", "that": ambiguous)
REDUCED_FUNCTION = {"A": (0, 1), "AN": (0, 1), "THE": (2, 3), "TO": (1, 2), "OF": (0, 1), "AND": (0, 1),
                    "FROM": (2, 3), "AT": (0, 1), "AS": (0, 1), "WAS": (1, 2)}
_VOWELS = set("AEIOU")


def _letter_groups(letters: str) -> list[tuple[int, int]]:
    groups = [m.span() for m in _GROUP.finditer(letters)]
    groups = [(a + 1, b) if letters[a] == "U" and a > 0 and letters[a - 1] == "Q" else (a, b) for a, b in groups]
    return [(a, b) for a, b in groups if b > a]


def reduced_spans(words: list[str], cmu: dict) -> list[tuple[int, tuple[int, int]]]:
    """(word index, letter span) of each unstressed vowel natives reduce to schwa, for words given as
    upper-case letters (apostrophes kept): function words (REDUCED_FUNCTION; not before a vowel or
    sentence-final, where they keep a full vowel: "the apple", "what for?"), and schwas (AH0) of longer
    words whose vowel letters map one-to-one on the dictionary's vowels ("b[a]sk{e}t", "{a}bout") --
    except before a final n / l / m, where natives say a syllabic consonant ("kitten", "little")."""
    out = []
    last = len(words) - 1
    for wi, w in enumerate(words):
        core = w[:-2] if w.endswith("'S") else w
        nxt = words[wi + 1] if wi < last else ""
        if core in REDUCED_FUNCTION:
            if wi < last and nxt[:1] not in _VOWELS:
                out.append((wi, REDUCED_FUNCTION[core]))
            continue
        prons = cmu.get(core)
        if not prons or "'" in core:
            continue
        shapes = {tuple(p[-1] for p in ph if p[-1].isdigit()) for ph in prons}
        if len(shapes) != 1:
            continue  # pronunciations disagree on the syllables
        ph = prons[0]
        vowels = [(i, p) for i, p in enumerate(ph) if p[-1].isdigit()]
        if len(vowels) < 2:
            continue
        groups = _letter_groups(core)
        if len(groups) == len(vowels) + 1 and core[groups[-1][0]:groups[-1][1]] == "E" and \
                re.fullmatch(r"[SD]?", core[groups[-1][1]:]):
            groups = groups[:-1]  # silent final e ("palace", "spokes")
        if len(groups) != len(vowels):
            continue
        for (i, p), span in zip(vowels, groups):
            if p != "AH0":
                continue
            rest = ph[i + 1:]
            if rest and rest[0] in ("N", "L", "M") and all(q in ("Z", "S", "D") for q in rest[1:]):
                continue  # syllabic consonant
            out.append((wi, span))
    return out


# ---------- corpora ----------

def utterances() -> list[dict]:
    """[{corpus, speaker, group, path, text}]"""
    out = []
    ls = CORPORA / "LibriSpeech"
    sex = {}
    for ln in ((ls / "SPEAKERS.TXT").read_text(encoding="utf-8").splitlines() if ls.exists() else []):
        p = [x.strip() for x in ln.split("|")]
        if len(p) >= 3 and p[0].isdigit():
            sex[p[0]] = {"M": "man", "F": "woman"}[p[1]]
    for subset in ("dev-clean", "test-clean"):
        if not (ls / subset).exists():
            print(f"missing {ls / subset}", flush=True)
            continue
        for trans in sorted((ls / subset).glob("*/*/*.trans.txt")):
            spk = trans.parent.parent.name
            for ln in trans.read_text(encoding="utf-8").splitlines():
                uid, text = ln.split(" ", 1)
                out.append({"corpus": f"libri-{subset}", "speaker": f"ls{spk}", "group": sex[spk],
                            "path": str(trans.parent / f"{uid}.flac"), "text": text})
    for spk, group in ARCTIC_SEX.items():
        base = CORPORA / "arctic" / f"cmu_us_{spk}_arctic"
        for ln in (base / "etc" / "txt.done.data").read_text(encoding="utf-8").splitlines():
            m = re.match(r'\(\s*(\S+)\s+"(.*)"\s*\)', ln)
            if m:
                out.append({"corpus": "arctic", "speaker": f"arctic-{spk}", "group": group,
                            "path": str(base / "wav" / f"{m.group(1)}.wav"), "text": m.group(2)})
    return out


def marked_text(text: str, cmu: dict) -> tuple[str, dict[int, str]] | None:
    """Transcript with target vowels bracketed (app/sentences.py format), and word index -> vowel."""
    text = text.replace("-", " ")
    if re.search(r"\d", text):
        return None
    words, vowels = [], {}
    for wi, raw in enumerate(text.split()):
        w = re.sub(r"[^A-Za-z']", "", raw).upper().strip("'")
        if not w:
            return None  # keep word indices aligned with the parsed sentence
        t = target_vowel(w, cmu)
        if t:
            vowels[wi] = t[0]
            a, b = t[1]
            w = f"{w[:a]}[{w[a:b]}]{w[b:]}"
        words.append(w)
    return (" ".join(words), vowels) if vowels else None


# ---------- measure ----------

_cmu = None


def _init_worker():
    global _cmu
    import os
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    import torch
    torch.set_num_threads(2)
    _cmu = load_cmudict()


def _measure(utt: dict) -> list[dict]:
    import parselmouth
    from app import aligner, audio, formants, scoring
    from app.sentences import parse
    from app.vowels import MAX_FORMANT_HZ, plausible
    mt = marked_text(utt["text"], _cmu)
    if not mt:
        return []
    marked, vowels = mt
    sent = parse("corpus", "x", marked)
    if len(sent.words) != len(marked.split()):
        return []
    snd = parselmouth.Sound(utt["path"])
    if snd.n_channels > 1:
        snd = snd.convert_to_mono()
    try:
        al = aligner.align(audio.to_16k(snd), sent, reduced_spans([w.letters for w in sent.words], _cmu))
    except ValueError:
        return []
    group, last = utt["group"], len(sent.words) - 1
    nuclei = [formants.refine_bounds(snd, s.start, s.end, scoring.LENGTH_REFINE_DB) for s in al.segments]
    durs = [b - a for a, b in nuclei]
    # the wide diphthongs (added later) stay out of the yardsticks, as before they were targets: the rate
    # (time per syllable outside the scored vowels) and the unstressed vowels' reference -- so adding them
    # left every other vowel's lengths and the reduction norms exactly as they were
    mono = [vowels[s.word_index] not in DIPHTHONGS for s in al.segments]
    rate = (al.speech_sec - sum(d for d, m in zip(durs, mono) if m)) / sent.syllables
    out = []
    for seg, dur, (n0, n1) in zip(al.segments, durs, nuclei):  # same steps as app.main.score_take
        if seg.confidence < scoring.MIN_CONFIDENCE:
            continue
        g0, g1 = max(seg.start, n0), min(seg.end, n1)
        m = formants.measure_full(snd, seg.start, seg.end, MAX_FORMANT_HZ[group], (g0, g1) if g1 > g0 else None)
        if m is None or not plausible(m.f1, m.f2, group):
            continue
        glide = None
        if m.glide and plausible(m.f1_20, m.f2_20, group) and plausible(m.f1_80, m.f2_80, group):
            glide = [round(m.glide[0], 1), round(m.glide[1], 1)]
        word = sent.words[seg.word_index]
        out.append({"speaker": utt["speaker"], "group": group, "corpus": utt["corpus"],
                    "vowel": vowels[seg.word_index], "word": word.letters,
                    "f1": round(m.f1, 1), "f2": round(m.f2, 1), "f3": round(m.f3, 1) if m.f3 else None,
                    "glide": glide, "conf": round(seg.confidence, 2),
                    "log_len": (round(scoring.word_log_length(dur, rate, word.voiceless_after), 4)
                                if seg.word_index != last and rate > 0.02 and dur > 0 else None),
                    # app/voicing.py: rate-normalized length without the voiceless correction, + the coda
                    "log_len_raw": (round(math.log(dur / rate), 4)
                                    if seg.word_index != last and rate > 0.02 and dur > 0 else None),
                    "coda": coda_class(word.letters, _cmu),
                    "raw_dur": round(seg.end - seg.start, 3)})
    # unstressed vowels: length relative to the sentence's stressed target vowels (aligner intervals,
    # both), and quality -- as app/reduction.py measures a player
    ref = [s.end - s.start for s, m in zip(al.segments, mono) if m and s.confidence >= scoring.MIN_CONFIDENCE]
    if ref:
        ref_dur = st.median(ref)
        for seg in al.reduced:
            if seg.confidence < scoring.MIN_CONFIDENCE or seg.end <= seg.start:
                continue
            m = formants.measure_full(snd, seg.start, seg.end, MAX_FORMANT_HZ[group])
            ok = m is not None and plausible(m.f1, m.f2, group)
            out.append({"kind": "reduced", "speaker": utt["speaker"], "group": group, "corpus": utt["corpus"],
                        "word": sent.words[seg.word_index].letters, "conf": round(seg.confidence, 2),
                        "f1": round(m.f1, 1) if ok else None, "f2": round(m.f2, 1) if ok else None,
                        "log_ratio": round(math.log((seg.end - seg.start) / ref_dur), 4)})
    return out


def cmd_measure(a):
    utts = utterances()
    if a.limit:
        utts = utts[:: max(1, len(utts) // a.limit)]
    print(f"{len(utts)} utterances, {len({u['speaker'] for u in utts})} speakers", flush=True)
    n = 0
    with open(TOKENS, "w", encoding="utf-8") as f, \
            ProcessPoolExecutor(a.workers, initializer=_init_worker) as ex:
        for i, toks in enumerate(ex.map(_measure, utts, chunksize=8)):
            for t in toks:
                f.write(json.dumps(t) + "\n")
            n += len(toks)
            if i % 500 == 0:
                print(f"  {i}/{len(utts)} utterances, {n} vowel tokens", flush=True)
    print(f"wrote {n} tokens -> {TOKENS.relative_to(ROOT)}")


# ---------- stats ----------

def load_tokens(kind: str = "target") -> list[dict]:
    """Measured tokens: "target" = stressed vowels of target words, "reduced" = unstressed ones."""
    return [t for t in map(json.loads, TOKENS.read_text(encoding="utf-8").splitlines())
            if t.get("kind", "target") == kind]


def rhotic_index(toks: list[dict]) -> float | None:
    """median F3 of /ɝ/ / median F3 of the speaker's other vowels: ~0.7 when r-coloured, ~1 when not."""
    er = [t["f3"] for t in toks if t["vowel"] == "er" and t["f3"]]
    # the monophthongs and /eɪ oʊ/ only: adding /aɪ aʊ ɔɪ/ moved the baseline and changed which speakers
    # are kept (33 -> 36 men), shifting every other vowel's targets
    other = [t["f3"] for t in toks if t["vowel"] not in ("er", *DIPHTHONGS) and t["f3"]]
    return st.median(er) / st.median(other) if len(er) >= 5 and len(other) >= 20 else None


def _weighted_stats(x: np.ndarray, w: np.ndarray):
    w = w / w.sum()
    mu = w @ x
    d = x - mu
    cov = (d * w[:, None]).T @ d / (1 - (w ** 2).sum())
    return mu, cov


def fit_vowel(toks: list[dict], clip_z: float = 3.5, iters: int = 5) -> dict:
    """Mean / SDs / correlation of F1-F2 over tokens, every speaker weighted equally, after dropping
    tokens beyond `clip_z` (Mahalanobis; chi2(2): 0.2% of a clean native distribution) -- these are
    alignment / tracking errors, not native variation."""
    x = np.array([[t["f1"], t["f2"]] for t in toks])
    spk = [t["speaker"] for t in toks]
    count = defaultdict(int)
    for s in spk:
        count[s] += 1
    w = np.array([1.0 / count[s] for s in spk])
    keep = np.ones(len(x), bool)
    for _ in range(iters):
        mu, cov = _weighted_stats(x[keep], w[keep])
        d = x - mu
        z = np.sqrt(np.einsum("ij,jk,ik->i", d, np.linalg.inv(cov), d))
        new = z <= clip_z
        if (new == keep).all():
            break
        keep = new
    sd = np.sqrt(np.diag(cov))
    return {"f1": round(float(mu[0])), "f2": round(float(mu[1])), "sd_f1": round(float(sd[0]), 1),
            "sd_f2": round(float(sd[1]), 1), "rho": round(float(cov[0, 1] / (sd[0] * sd[1])), 3),
            "n": len({s for s, k in zip(spk, keep) if k}), "n_tokens": int(keep.sum()),
            "dropped": round(float(1 - keep.mean()), 3), "_keep": keep}


def fit_group(toks: list[dict], vowels: list[str]) -> dict:
    out = {}
    by_v = defaultdict(list)
    for t in toks:
        by_v[t["vowel"]].append(t)
    # length: per speaker, each vowel's median log length relative to the speaker's average vowel
    by_spk = defaultdict(lambda: defaultdict(list))
    for t in toks:
        if t["log_len"] is not None:
            by_spk[t["speaker"]][t["vowel"]].append(t["log_len"])
    rel = defaultdict(list)
    for vs in by_spk.values():
        med = {v: st.median(xs) for v, xs in vs.items() if len(xs) >= 3}
        mono = [m for v, m in med.items() if v not in DIPHTHONGS]
        if len(mono) >= 10:
            # the speaker's average vowel: over the original vowels only (the long diphthongs would lower
            # every other vowel's ratio by ~3 %); the diphthongs get their ratio to that same average
            base = st.mean(mono)
            for v, m in med.items():
                rel[v].append(m - base)
    for v in vowels:
        sel = by_v[v]
        d = fit_vowel(sel)
        keep = d.pop("_keep")
        kept = [t for t, k in zip(sel, keep) if k]
        d["dur_ratio"] = round(math.exp(st.mean(rel[v])), 3)
        d["sd_log_dur"] = round(st.stdev(rel[v]), 3)
        d["speaker_spread"] = speaker_spread(kept)
        if v in GLIDE_VOWELS:
            gl = np.array([t["glide"] for t in kept if t["glide"]])
            spk = [t["speaker"] for t in kept if t["glide"]]
            cnt = defaultdict(int)
            for s in spk:
                cnt[s] += 1
            w = np.array([1.0 / cnt[s] for s in spk])
            mu = (w / w.sum()) @ gl
            proj = gl @ mu / (mu @ mu)
            pm = (w / w.sum()) @ proj
            d["glide"] = {"d1": round(float(mu[0])), "d2": round(float(mu[1])),
                          "sd": round(float(math.sqrt((w / w.sum()) @ (proj - pm) ** 2)), 3),
                          "n": len(set(spk)), "scored": True}
        if v in RHOTIC_VOWELS:
            f3 = [t["f3"] for t in kept if t["f3"]]
            med = st.median(f3)
            f3 = [x for x in f3 if abs(x - med) < 800]  # tracking errors
            d["f3"] = {"mean": round(st.mean(f3)), "sd": round(st.stdev(f3), 1), "n": len(f3)}
        out[v] = d
    return out


def speaker_spread(kept: list[dict]) -> dict:
    """SD / correlation of the speakers' own medians (>= 3 tokens each): how much natives differ from
    each other, without their word-to-word variation -- like Hillenbrand's one token per speaker."""
    by = defaultdict(list)
    for t in kept:
        by[t["speaker"]].append(t)
    med = np.array([[st.median(t["f1"] for t in ts), st.median(t["f2"] for t in ts)]
                    for ts in by.values() if len(ts) >= 3])
    sd = med.std(axis=0, ddof=1)
    out = {"sd_f1": round(float(sd[0]), 1), "sd_f2": round(float(sd[1]), 1),
           "rho": round(float(np.corrcoef(med.T)[0, 1]), 3)}
    f3 = [st.median(x for x in (t["f3"] for t in ts) if x) for ts in by.values()
          if sum(1 for t in ts if t["f3"]) >= 3]
    if len(f3) >= 3:
        out["f3_sd"] = round(st.stdev(f3), 1)
    return out


def pseudo_h95(fit: dict, h95: dict) -> dict:
    """Hillenbrand has no /aɪ aʊ ɔɪ/. Stand-ins so they go through the same steps as the other vowels:
    per group and axis, the speakers' spread x the median Hillenbrand / speakers' ratio of the other
    vowels (rho: the speakers'); length SD: the median of the others; means and glide: the sentence
    fit itself (so the isolated -> sentence change is 1). Children: the adults x the mean
    Hillenbrand child / adult formant ratio, glide shown but not scored (as for /eɪ oʊ/)."""
    out = {g: dict(by_v) for g, by_v in h95.items()}
    adults = ("man", "woman")
    for g in adults:
        have = [v for v in fit[g] if v in h95[g]]
        k = {ax: st.median(h95[g][v][ax] / fit[g][v]["speaker_spread"][ax] for v in have) for ax in ("sd_f1", "sd_f2")}
        for v in fit[g]:
            if v in h95[g]:
                continue
            spk, d = fit[g][v]["speaker_spread"], fit[g][v]
            out[g][v] = {"f1": d["f1"], "f2": d["f2"], "sd_f1": round(spk["sd_f1"] * k["sd_f1"], 1),
                         "sd_f2": round(spk["sd_f2"] * k["sd_f2"], 1), "rho": spk["rho"],
                         "sd_log_dur": round(st.median(h95[g][u]["sd_log_dur"] for u in have), 3),
                         "pseudo": True, **({"glide": d["glide"]} if "glide" in d else {})}
    r = {ax: st.mean(h95["child"][v][ax] / st.mean(h95[g][v][ax] for g in adults) for v in h95["child"])
         for ax in ("f1", "f2")}
    for v in fit["man"]:
        if v in h95["child"]:
            continue
        a = lambda key: st.mean(out[g][v][key] for g in adults)  # noqa: E731
        c = {"f1": round(a("f1") * r["f1"]), "f2": round(a("f2") * r["f2"]), "sd_f1": round(a("sd_f1") * r["f1"], 1),
             "sd_f2": round(a("sd_f2") * r["f2"], 1), "rho": round(a("rho"), 3), "n": 0,
             "sd_log_dur": round(a("sd_log_dur"), 3), "pseudo": True}
        if "glide" in out["man"][v]:
            c["glide"] = {"d1": round(st.mean(out[g][v]["glide"]["d1"] for g in adults) * r["f1"]),
                          "d2": round(st.mean(out[g][v]["glide"]["d2"] for g in adults) * r["f2"]),
                          "sd": out["man"][v]["glide"]["sd"], "scored": False}
        out["child"][v] = c
    return out


def make_spreads(fit: dict, h95: dict) -> dict:
    """Sentence means, with the three spreads (strictness levels, see SPREADS) per vowel under
    "spread"; the top-level sd_f1 / sd_f2 / rho / f3.sd are the default level's."""
    h95 = pseudo_h95(fit, h95)
    out = {}
    for g, by_v in fit.items():
        out[g] = {}
        for v, d in by_v.items():
            h = h95[g][v]
            spk = d.pop("speaker_spread")
            # per axis, lenient >= balanced >= strict: for a few vowels the speakers' spread is wider than
            # 1.5 x Hillenbrand's (or the token spread narrower), which would make "strict" the kinder level
            bal = {"sd_f1": round(SPREAD * h["sd_f1"], 1), "sd_f2": round(SPREAD * h["sd_f2"], 1)}
            levels = {
                "lenient": {k: max(d[k], bal[k]) for k in bal} | {"rho": d["rho"]},
                "balanced": bal | {"rho": h["rho"]},
                # never narrower than Hillenbrand's natives (same word, same context, between speakers):
                # the spread of speakers' medians over many words is shrunk by the averaging itself
                # (woman /æ/ F2: 86 Hz vs 147 Hz) and turned native-like readings red
                # same for the tilt: the medians' F1-F2 correlation mostly says how central a reader is
                # overall (woman /i/: -0.53 vs +0.26) and turned a both-high /i/ (F1 470, F2 2900) red
                "strict": {k: min(max(spk[k], h[k]), bal[k]) for k in bal} | {"rho": h["rho"]},
            }
            if "f3" in d:
                bal_f3 = round(SPREAD * h["f3"]["sd"], 1)
                levels["lenient"]["f3_sd"] = max(d["f3"]["sd"], bal_f3)
                levels["balanced"]["f3_sd"] = bal_f3
                levels["strict"]["f3_sd"] = min(max(spk.get("f3_sd", bal_f3), h["f3"]["sd"]), bal_f3)
            # the length check adds the per-word alignment / context noise itself (scoring.length_check),
            # which the measured spread already contains: use Hillenbrand's hand-marked one
            out[g][v] = with_level({**d, "spread": levels, "sd_log_dur": h["sd_log_dur"],
                                    "measured_sd_log_dur": d["sd_log_dur"]}, DEFAULT_LEVEL)
    return out


def with_level(d: dict, level: str) -> dict:
    """A target with its top-level spread set to strictness `level` (no-op without "spread")."""
    s = d.get("spread", {}).get(level)
    if not s:
        return d
    d = {**d, "sd_f1": s["sd_f1"], "sd_f2": s["sd_f2"], "rho": s["rho"]}
    if "f3" in d and "f3_sd" in s:
        d["f3"] = {**d["f3"], "sd": s["f3_sd"]}
    return d


def at_level(targets: dict, level: str) -> dict:
    return {g: {v: with_level(d, level) for v, d in by_v.items()} for g, by_v in targets.items()}


def child_from_adults(h95: dict, sent: dict) -> dict:
    """No free child corpus: apply the adults' isolated-word -> sentence change, as ratios (formants
    scale with vocal-tract length), to the Hillenbrand children -- means and each level's spread."""
    adults = ("man", "woman")
    out = {}
    for v, c in h95["child"].items():
        r = lambda key: st.mean(sent[g][v][key] / h95[g][v][key] for g in adults)  # noqa: E731
        levels = {}
        for lv in SPREADS:
            s = lambda key: st.mean(sent[g][v]["spread"][lv][key] / h95[g][v][key] for g in adults)  # noqa: E731
            levels[lv] = {"sd_f1": round(c["sd_f1"] * s("sd_f1"), 1), "sd_f2": round(c["sd_f2"] * s("sd_f2"), 1),
                          "rho": round(st.mean(sent[g][v]["spread"][lv]["rho"] for g in adults), 3)}
            if "f3" in c:
                levels[lv]["f3_sd"] = round(c["f3"]["sd"] * st.mean(
                    sent[g][v]["spread"][lv]["f3_sd"] / h95[g][v]["f3"]["sd"] for g in adults), 1)
        d = {"f1": round(c["f1"] * r("f1")), "f2": round(c["f2"] * r("f2")), "n": c["n"],
             "dur_ratio": round(st.mean(sent[g][v]["dur_ratio"] for g in adults), 3),
             "sd_log_dur": c["sd_log_dur"], "spread": levels, "scaled_from_adults": True}
        if "glide" in c:
            k = st.mean(math.hypot(sent[g][v]["glide"]["d1"], sent[g][v]["glide"]["d2"]) /
                        math.hypot(h95[g][v]["glide"]["d1"], h95[g][v]["glide"]["d2"]) for g in adults)
            d["glide"] = {**c["glide"], "d1": round(c["glide"]["d1"] * k), "d2": round(c["glide"]["d2"] * k)}
        if "f3" in c:
            d["f3"] = {**c["f3"], "mean": round(c["f3"]["mean"] * st.mean(
                sent[g][v]["f3"]["mean"] / h95[g][v]["f3"]["mean"] for g in adults))}
        out[v] = with_level(d, DEFAULT_LEVEL)
    return out


def native_scores(test: list[dict], targets: dict) -> dict:
    """Position score (as the app gives per word) of held-out native tokens against `targets`."""
    from app import scoring
    from app.vowels import VowelTarget
    res = defaultdict(list)
    for t in test:
        tg = targets[t["group"]][t["vowel"]]
        vt = VowelTarget(t["vowel"], "", "", "", tg["f1"], tg["f2"], tg["sd_f1"], tg["sd_f2"], tg["rho"], 1, 1)
        res[(t["group"], t["vowel"])].append(scoring.score(scoring.z_distance(t["f1"], t["f2"], vt)))
    return res


def screen(toks: list[dict], threshold: float) -> tuple[list[dict], dict]:
    by_spk = defaultdict(list)
    for t in toks:
        by_spk[t["speaker"]].append(t)
    idx = {s: rhotic_index(ts) for s, ts in by_spk.items()}
    # >= 100 tokens of the original vowels (the diphthongs would let 5 more speakers in)
    keep = {s for s, r in idx.items() if r is not None and r <= threshold
            and sum(t["vowel"] not in DIPHTHONGS for t in by_spk[s]) >= 100}
    return [t for t in toks if t["speaker"] in keep], idx



# ---------- vowel contrasts (app/contrast.py) ----------

CONTRAST_PAIRS = [("i", "ih"), ("ih", "eh"), ("eh", "ae"), ("ae", "aa"), ("aa", "ah"), ("uw", "uh")]
CONTRAST_WORDS = 5  # a player's meter starts with a few words of each vowel: calibrate at that size


def contrast_ratio(a: np.ndarray, b: np.ndarray, native: np.ndarray) -> float:
    """How far apart two vowels are, along the natives' direction, as a share of the natives' gap:
    projection of mean(log b) - mean(log a) on `native` (log-Hz F1/F2 difference). 1 = native-like,
    0 = merged, < 0 = the wrong way round. Log Hz: vocal-tract size scales both vowels alike."""
    d = np.log(b).mean(axis=0) - np.log(a).mean(axis=0)
    return float(d @ native / (native @ native))


def contrast_thresholds(kept: list[dict], targets: dict, draws: int = 200, seed: int = 0) -> dict:
    """Per pair: the ratio natives reach from CONTRAST_WORDS random words of each vowel (their own
    gap, measured from as few words as a player starts with). green = 15th percentile, yellow = 5th."""
    rng = np.random.default_rng(seed)
    by = defaultdict(lambda: defaultdict(list))
    for t in kept:
        by[(t["speaker"], t["group"])][t["vowel"]].append((t["f1"], t["f2"]))
    out = {}
    for a, b in CONTRAST_PAIRS:
        vals, full = [], []
        for (spk, g), vs in by.items():
            if len(vs[a]) < CONTRAST_WORDS or len(vs[b]) < CONTRAST_WORDS:
                continue
            ta, tb = targets[g][a], targets[g][b]
            native = np.log([tb["f1"], tb["f2"]]) - np.log([ta["f1"], ta["f2"]])
            xa, xb = np.array(vs[a]), np.array(vs[b])
            full.append(contrast_ratio(xa, xb, native))
            for _ in range(draws):
                vals.append(contrast_ratio(xa[rng.choice(len(xa), CONTRAST_WORDS, replace=False)],
                                           xb[rng.choice(len(xb), CONTRAST_WORDS, replace=False)], native))
        out[f"{a}-{b}"] = {"green": round(float(np.percentile(vals, 15)), 3),
                           "yellow": round(float(np.percentile(vals, 5)), 3),
                           "median": round(float(np.median(full)), 3), "speakers": len(full)}
    return out


def reduction_norms(red: list[dict], h95: dict) -> dict:
    """Per group: natives' unstressed-vowel length (log of interval / the sentence's stressed vowels,
    speaker-balanced mean and token SD) and schwa F1/F2 (fit_vowel: token spread, outliers dropped).
    Children: adult lengths, schwa formants x the Hillenbrand child/adult ratio."""
    out = {}
    for g in ("man", "woman"):
        toks = [t for t in red if t["group"] == g]
        spk = defaultdict(int)
        for t in toks:
            spk[t["speaker"]] += 1
        w = np.array([1.0 / spk[t["speaker"]] for t in toks])
        lr = np.array([t["log_ratio"] for t in toks])
        mu = float((w / w.sum()) @ lr)
        sd = float(math.sqrt((w / w.sum()) @ (lr - mu) ** 2))
        q = fit_vowel([t for t in toks if t["f1"]])
        q.pop("_keep")
        out[g] = {"log_ratio": round(mu, 3), "sd_log_ratio": round(sd, 3),
                  **{k: q[k] for k in ("f1", "f2", "sd_f1", "sd_f2", "rho")},
                  "n": len(spk), "n_tokens": len(toks)}
    ratio = {k: st.mean(h95["child"][v][k] / st.mean(h95[g][v][k] for g in ("man", "woman")) for v in h95["child"])
             for k in ("f1", "f2")}
    a = {k: st.mean(out[g][k] for g in ("man", "woman")) for k in out["man"]}
    out["child"] = {"log_ratio": round(a["log_ratio"], 3), "sd_log_ratio": round(a["sd_log_ratio"], 3),
                    "f1": round(a["f1"] * ratio["f1"]), "f2": round(a["f2"] * ratio["f2"]),
                    "sd_f1": round(a["sd_f1"] * ratio["f1"], 1), "sd_f2": round(a["sd_f2"] * ratio["f2"], 1),
                    "rho": round(a["rho"], 3), "scaled_from_adults": True}
    return out


def _full_vowel_z(stressed: list[dict], norms: dict) -> list[float]:
    """Length z of natives' stressed (full) vowels as if said in an unstressed slot: their interval
    relative to the speaker's median stressed vowel. /ʌ/ is left out: it is schwa-like by nature."""
    med = defaultdict(list)
    for t in stressed:
        med[t["speaker"]].append(t["raw_dur"])
    med = {k: st.median(v) for k, v in med.items()}
    return [(math.log(t["raw_dur"] / med[t["speaker"]]) - norms[t["group"]]["log_ratio"])
            / norms[t["group"]]["sd_log_ratio"] for t in stressed if t["vowel"] != "ah"]


def _reduced_z(red: list[dict], norms: dict) -> list[float]:
    return [(t["log_ratio"] - norms[t["group"]]["log_ratio"]) / norms[t["group"]]["sd_log_ratio"] for t in red]


def _means_of(zs: list[float], k: int, rng, draws: int = 20000) -> np.ndarray:
    """Sentence-level: the mean z of k unstressed vowels (practice sentences have 1-3)."""
    return np.array([np.mean(rng.choice(zs, k)) for _ in range(draws)])


def reduction_scale(red: list[dict], stressed: list[dict], norms: dict) -> dict:
    """Score curve of the sentence's mean length z: 100 up to what 75 % of natives' sentences reach,
    0 at the median of full vowels said in those slots (two unstressed vowels per sentence)."""
    rng = np.random.default_rng(0)
    nat = _means_of(_reduced_z(red, norms), 2, rng)
    full = _means_of(_full_vowel_z(stressed, norms), 2, rng)
    return {"z_full_score": round(float(np.percentile(nat, 75)), 3), "z_zero_score": round(float(np.median(full)), 3)}


def reduction_report(red: list[dict], stressed: list[dict], norms: dict, scale: dict) -> None:
    """Held-out check, per sentence (2 unstressed vowels): natives vs full vowels in their place."""
    from app import reduction
    rng = np.random.default_rng(1)
    for name, zs in (("natives' unstressed vowels", _reduced_z(red, norms)),
                     ("full vowels in their place", _full_vowel_z(stressed, norms))):
        sc = np.array([reduction.length_score(z, scale) for z in _means_of(zs, 2, rng, 5000)])
        print(f"  {name:28} mean {sc.mean():5.1f}  green {100 * np.mean(sc >= 67):4.0f}%  "
              f"red {100 * np.mean(sc < 33):4.0f}%")


# ---------- vowel length before voiced / voiceless consonants (app/voicing.py) ----------

VOICING_WORDS = 10  # the meter starts at this many words of each kind: calibrate at that size (fewer: a
# reader with no length difference still comes out green 16-29 % of the time; at 10, 7 %)


def _voicing_cells(toks: list[dict]) -> dict:
    """speaker -> vowel -> {"vd": [...], "vl": [...]}: rate-normalized log lengths of non-final words."""
    out = defaultdict(lambda: defaultdict(lambda: {"vd": [], "vl": []}))
    for t in toks:
        if t.get("coda") in ("vd", "vl") and t.get("log_len_raw") is not None:
            out[t["speaker"]][t["vowel"]][t["coda"]].append(t["log_len_raw"])
    return out


def _voicing_draw(cells: dict, rng, k: int, mode: str = "native", d0: float = 0.0) -> float | None:
    """A player-like history of one speaker: k (voiced, voiceless) word pairs, each pair from one vowel (a
    player practises a vowel's sentences together). mode "none": both words drawn from the vowel's pooled
    words = a reader with no length difference; "half": the voiced words shortened by d0/2."""
    from app.voicing import effect
    both = [(v, c) for v, c in cells.items() if c["vd"] and c["vl"]]
    if not both:
        return None
    items = []
    for _ in range(k):
        v, c = both[rng.integers(len(both))]
        if mode == "none":
            pool = c["vd"] + c["vl"]
            a, b = pool[rng.integers(len(pool))], pool[rng.integers(len(pool))]
        else:
            a, b = c["vd"][rng.integers(len(c["vd"]))], c["vl"][rng.integers(len(c["vl"]))]
            if mode == "half":
                a -= d0 / 2
        items += [(v, "vd", a), (v, "vl", b)]
    e = effect(items)
    return e[0] if e else None


def voicing_norms(toks: list[dict], draws: int = 200, seed: int = 0) -> dict:
    """Natives' voiced/voiceless length ratio (median speaker, all their words) and the meter's
    thresholds: the share of it natives reach from VOICING_WORDS pairs (green = 15th percentile,
    yellow = 5th)."""
    from app.voicing import effect
    cells = _voicing_cells(toks)
    full = {}
    for spk, cs in cells.items():
        e = effect([(v, k, x) for v, c in cs.items() for k, xs in c.items() for x in xs])
        if e and e[1] >= 2 * VOICING_WORDS and e[2] >= 2 * VOICING_WORDS:
            full[spk] = e[0]
    d0 = float(np.median(list(full.values())))
    rng = np.random.default_rng(seed)
    shares = [d / d0 for spk in full for _ in range(draws)
              if (d := _voicing_draw(cells[spk], rng, VOICING_WORDS)) is not None]
    return {"log_ratio": round(d0, 4), "ratio": round(math.exp(d0), 3),
            "speaker_sd": round(float(np.std(list(full.values()))), 4), "speakers": len(full),
            "min_words": VOICING_WORDS, "green": round(float(np.percentile(shares, 15)), 3),
            "yellow": round(float(np.percentile(shares, 5)), 3)}


def voicing_report(toks: list[dict], norms: dict, draws: int = 200, seed: int = 1) -> None:
    """The meter on simulated players: native speakers, half the native difference, none."""
    cells = _voicing_cells(toks)
    rng = np.random.default_rng(seed)
    d0 = norms["log_ratio"]
    for k in (VOICING_WORDS, 2 * VOICING_WORDS):
        for mode, name in (("native", "native readers"), ("half", "half the difference"), ("none", "no difference")):
            sh = np.array([d / d0 for cs in cells.values() for _ in range(draws)
                           if (d := _voicing_draw(cs, rng, k, mode, d0)) is not None])
            print(f"  {k:2} pairs, {name:20} green {100 * np.mean(sh >= norms['green']):3.0f}%"
                  f"  red {100 * np.mean(sh < norms['yellow']):3.0f}%   median share {np.median(sh):5.2f}")


SUBSTITUTIONS = [("i", "ih"), ("ih", "i"), ("ih", "eh"), ("eh", "ae"), ("ae", "eh"), ("ae", "aa"), ("aa", "ah"),
                 ("ah", "aa"), ("ao", "ow"), ("uh", "uw"), ("uw", "uh"), ("ey", "eh"), ("eh", "ih"), ("ah", "uh")]


def cmd_stats(a):
    toks = load_tokens()
    vowels = list(ARPA.values())
    h95 = json.loads(H95_JSON.read_text(encoding="utf-8"))["targets"]

    kept, idx = screen(toks, a.rhotic_max)
    print("rhotic index (median F3 of /ɝ/ / other vowels; lower = more r-coloured):")
    arctic = {s: r for s, r in idx.items() if s.startswith("arctic")}
    print("  ARCTIC (known American):", {s: round(r, 3) for s, r in arctic.items() if r})
    libri = sorted(r for s, r in idx.items() if s.startswith("ls") and r)
    print("  LibriSpeech:", [round(r, 2) for r in libri])
    print(f"  kept {len({t['speaker'] for t in kept})} of {len(idx)} speakers (index <= {a.rhotic_max}); "
          f"{len(kept)} of {len(toks)} tokens")
    for g in ("man", "woman"):
        print(f"  {g}: {len({t['speaker'] for t in kept if t['group'] == g})} speakers")

    # held-out check: fit on dev-clean + ARCTIC, score test-clean speakers
    train = [t for t in kept if t["corpus"] != "libri-test-clean"]
    test = [t for t in kept if t["corpus"] == "libri-test-clean"]
    fit = make_spreads({g: fit_group([t for t in train if t["group"] == g], vowels) for g in ("man", "woman")}, h95)
    print("\nheld-out native readers (LibriSpeech test-clean), mean position score per word / % green;")
    print("substitutions = the same tokens scored against a confusable vowel (/ɪ/ for /i/, /ɛ/ for /æ/ ...):")
    print(f"{'targets':22}{'natives':>9}{'green':>7}{'substitutions':>15}{'green':>7}")
    for name, tg in [("isolated words (h95)", h95)] + [(lv, at_level(fit, lv)) for lv in SPREADS]:
        test_v = [t for t in test if t["vowel"] in tg[t["group"]]]  # h95: no diphthongs /aɪ aʊ ɔɪ/
        nat = [s for v in native_scores(test_v, tg).values() for s in v]
        err = []
        for x, y in SUBSTITUTIONS:
            err += [s for v in native_scores([dict(t, vowel=y) for t in test if t["vowel"] == x], tg).values()
                    for s in v]
        print(f"{name:22}{st.mean(nat):9.0f}{100 * np.mean(np.array(nat) >= 67):6.0f}%"
              f"{st.mean(err):15.0f}{100 * np.mean(np.array(err) >= 67):6.0f}%")

    # ARCTIC vs screened LibriSpeech: do the known-American readers agree with the screened set?
    print("\nARCTIC vs screened LibriSpeech means (F1/F2, Hz):")
    for g in ("man", "woman"):
        fa = fit_group([t for t in kept if t["group"] == g and t["corpus"] == "arctic"], vowels)
        fl = fit_group([t for t in kept if t["group"] == g and t["corpus"] != "arctic"], vowels)
        print(f"  {g}: " + ", ".join(f"{v} {fa[v]['f1']}/{fa[v]['f2']} vs {fl[v]['f1']}/{fl[v]['f2']}"
                                     for v in vowels))

    if a.dry_run:
        return
    out = make_spreads({g: fit_group([t for t in kept if t["group"] == g], vowels) for g in ("man", "woman")}, h95)
    out["child"] = child_from_adults(pseudo_h95(
        {g: fit_group([t for t in kept if t["group"] == g], vowels) for g in ("man", "woman")}, h95), out)
    meta = {"source": "native read sentences measured by this app's pipeline (wav2vec2 alignment, Praat median "
                      "over the middle 40% of the aligned vowel; glide = 20% -> 80% of the vowel nucleus): "
                      "LibriSpeech dev-clean + test-clean (CC BY 4.0), rhotic speakers only, and CMU ARCTIC "
                      "bdl, rms, slt, clb. scripts/calibrate_sentences.py",
            "words": "stressed one-syllable content words, CMU Pronouncing Dictionary; no vowel before /r/ "
                     "(except NURSE), no TRAP before nasals, no GOOSE after coronals",
            "spread": "per strictness level (app/settings.py): lenient = the spread of native tokens in "
                      "sentences (every speaker weighted equally, tokens beyond z 3.5 dropped as measurement "
                      f"errors); balanced = {SPREAD} x Hillenbrand's; strict = the spread of the speakers' own "
                      f"medians. Top-level sd_* / rho / f3.sd = {DEFAULT_LEVEL}",
            "duration": "dur_ratio = rate-normalized vowel length / the same speaker's average vowel, as the app "
                        "measures it; sd_log_dur = Hillenbrand's (hand-marked) -- the measured one, which includes "
                        "the alignment noise length_check adds on its own, is measured_sd_log_dur",
            "child": "no free child corpus: Hillenbrand children x the adults' isolated-word -> sentence ratios",
            "rhotic_max": a.rhotic_max}
    contrasts = {"pairs": [list(p) for p in CONTRAST_PAIRS], "min_words": 3, "calibrated_words": CONTRAST_WORDS,
                 "thresholds": contrast_thresholds(kept, out)}
    print("\nvowel contrasts (natives, ratio of the native gap from", CONTRAST_WORDS, "words each):")
    for k, v in contrasts["thresholds"].items():
        print(f"  {k:6} {v}")
    keep_spk = {t["speaker"] for t in kept}
    red = [t for t in load_tokens("reduced") if t["speaker"] in keep_spk and t["conf"] >= -4.0]
    reduction = reduction_norms(red, h95) if red else {}
    if red:
        print("\nunstressed vowels (natives):", {g: {k: v for k, v in n.items() if k in ("log_ratio", "sd_log_ratio",
                                                  "f1", "f2", "n_tokens")} for g, n in reduction.items()})
        test_red = [t for t in red if t["corpus"] == "libri-test-clean"]
        train_red = [t for t in red if t["corpus"] != "libri-test-clean"]
        norms_train = reduction_norms(train_red, h95)
        scale_train = reduction_scale(train_red, [t for t in train if "raw_dur" in t], norms_train)
        print("  held-out (test-clean) sentences with 2 unstressed vowels, scored by norms fitted without them:")
        reduction_report(test_red, [t for t in test if "raw_dur" in t], norms_train, scale_train)
        reduction["scale"] = reduction_scale(red, [t for t in kept if "raw_dur" in t], reduction)
        print("  score curve:", reduction["scale"])
    voicing = {}
    if any("coda" in t for t in kept):
        adults = [t for t in kept if t["group"] in ("man", "woman")]
        for g in ("man", "woman"):
            n = voicing_norms([t for t in adults if t["group"] == g])
            print(f"\nvoicing, {g}: ratio {n['ratio']} ({n['speakers']} speakers, speaker SD {n['speaker_sd']})")
        n_train = voicing_norms([t for t in adults if t["corpus"] != "libri-test-clean"])
        print("voicing meter, held-out (test-clean) speakers, thresholds fitted without them:", n_train)
        voicing_report([t for t in adults if t["corpus"] == "libri-test-clean"], n_train)
        voicing = voicing_norms(adults)
        print("voicing (all adults, used for children too):", voicing)
    OUT_JSON.write_text(json.dumps({"meta": meta, "targets": out, "contrasts": contrasts, "reduction": reduction,
                                    "voicing": voicing}, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nwrote {OUT_JSON.relative_to(ROOT)}")
    print(f"{'':6}{'man: Hillenbrand -> sentences':>44}{'woman':>40}")
    for v in [v for v in vowels if v in h95["man"]]:
        print(f"{v:6}" + "".join(
            f"   {h95[g][v]['f1']:4}/{h95[g][v]['f2']:4} -> {out[g][v]['f1']:4}/{out[g][v]['f2']:4}"
            f" ±{out[g][v]['sd_f1']:3.0f}/{out[g][v]['sd_f2']:3.0f} n={out[g][v]['n']:2}"
            for g in ("man", "woman")))
    for g in ("man", "woman", "child"):
        for v in GLIDE_VOWELS:
            print(f"glide {g:6} {v}: {h95[g][v]['glide']['d1']}/{h95[g][v]['glide']['d2']} -> {out[g][v]['glide']}")
        print(f"F3    {g:6} er: {h95[g]['er']['f3']['mean']} -> {out[g]['er']['f3']}")


def cmd_mark_reduced(a):
    """Write app/reduced_vowels.json: each practice sentence's unstressed vowels (reduced_spans), so the
    app needs no pronouncing dictionary. Re-run after editing app/sentences.py."""
    from app.sentences import SENTENCES, parse
    cmu = load_cmudict()
    out = {}
    for v, items in SENTENCES.items():
        for i, marked in enumerate(items, start=1):
            sid = f"{v}-{i}"
            words = [w.letters for w in parse(sid, v, marked).words]
            out[sid] = [[wi, a_, b_] for wi, (a_, b_) in reduced_spans(words, cmu)]
    REDUCED_JSON.write_text(json.dumps({"meta": "sentence id -> [word index, letter start, letter end] of each "
                                                "unstressed vowel; scripts/calibrate_sentences.py mark-reduced",
                                        "reduced": out}, indent=1), encoding="utf-8")
    print(f"wrote {REDUCED_JSON.relative_to(ROOT)}: {sum(map(len, out.values()))} vowels in {len(out)} sentences")


def cmd_mark_codas(a):
    """Write app/word_codas.json: for each practice sentence's target words, whether the vowel is followed
    by a voiced ("vd") or voiceless ("vl") consonant (coda_class). Re-run after editing app/sentences.py."""
    from app.sentences import SENTENCES, parse
    cmu = load_cmudict()
    out = {}
    for v, items in SENTENCES.items():
        for i, marked in enumerate(items, start=1):
            sid = f"{v}-{i}"
            words = parse(sid, v, marked).words
            out[sid] = {str(wi): c for wi, w in enumerate(words) if w.vowel_span and (c := coda_class(w.letters, cmu))}
    CODAS_JSON.write_text(json.dumps({"meta": "sentence id -> {target word index: 'vd' (voiced consonant after the "
                                              "vowel) / 'vl' (voiceless)}; scripts/calibrate_sentences.py mark-codas",
                                      "codas": out}, indent=1), encoding="utf-8")
    both = sum(1 for c in out.values() if {"vd", "vl"} <= set(c.values()))
    print(f"wrote {CODAS_JSON.relative_to(ROOT)}: {sum(map(len, out.values()))} words, "
          f"{both} sentences with both kinds")


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("measure")
    m.add_argument("--workers", type=int, default=12)
    m.add_argument("--limit", type=int, default=0, help="only ~N utterances (a quick check)")
    s = sub.add_parser("stats")
    s.add_argument("--rhotic-max", type=float, default=0.85, help="keep speakers at or below this rhotic index")
    s.add_argument("--dry-run", action="store_true", help="report only, don't write the targets")
    sub.add_parser("mark-reduced")
    sub.add_parser("mark-codas")
    a = p.parse_args()
    {"measure": cmd_measure, "stats": cmd_stats, "mark-reduced": cmd_mark_reduced,
     "mark-codas": cmd_mark_codas}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
