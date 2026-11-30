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

ARPA = {"IY": "i", "IH": "ih", "EY": "ey", "EH": "eh", "AE": "ae", "AA": "aa", "AO": "ao",
        "OW": "ow", "UH": "uh", "UW": "uw", "AH": "ah", "ER": "er"}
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

GLIDE_VOWELS = ("ey", "ow")
# Spread of the targets = this x the Hillenbrand (isolated-word, between-speaker) spread, not the full
# token spread of natives in sentences: connected-speech vowels overlap their neighbours so much that
# targets wide enough for nearly every native token also pass most vowel substitutions. Held-out
# LibriSpeech readers, mean position score per word -- natives / typical substitutions (/ɪ/ for /i/ ...):
#   token spread 86 / 56,  1.5 x Hillenbrand 73 / 36 ("balanced", chosen),  speaker spread 64 / 27,
#   Hillenbrand targets as they were 44 / 21.
SPREAD = 1.5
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
        al = aligner.align(audio.to_16k(snd), sent)
    except ValueError:
        return []
    group, last = utt["group"], len(sent.words) - 1
    nuclei = [formants.refine_bounds(snd, s.start, s.end, scoring.LENGTH_REFINE_DB) for s in al.segments]
    durs = [b - a for a, b in nuclei]
    rate = (al.speech_sec - sum(durs)) / sent.syllables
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
                                if seg.word_index != last and rate > 0.02 and dur > 0 else None)})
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

def load_tokens() -> list[dict]:
    return [json.loads(x) for x in TOKENS.read_text(encoding="utf-8").splitlines()]


def rhotic_index(toks: list[dict]) -> float | None:
    """median F3 of /ɝ/ / median F3 of the speaker's other vowels: ~0.7 when r-coloured, ~1 when not."""
    er = [t["f3"] for t in toks if t["vowel"] == "er" and t["f3"]]
    other = [t["f3"] for t in toks if t["vowel"] != "er" and t["f3"]]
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
        if len(med) >= 10:
            base = st.mean(med.values())
            for v, m in med.items():
                rel[v].append(m - base)
    for v in vowels:
        sel = by_v[v]
        d = fit_vowel(sel)
        keep = d.pop("_keep")
        kept = [t for t, k in zip(sel, keep) if k]
        d["dur_ratio"] = round(math.exp(st.mean(rel[v])), 3)
        d["sd_log_dur"] = round(st.stdev(rel[v]), 3)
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


def child_from_adults(h95: dict, sent: dict) -> dict:
    """No free child corpus: apply the adults' isolated-word -> sentence change, as ratios (formants
    scale with vocal-tract length), to the Hillenbrand children."""
    out = {}
    for v, c in h95["child"].items():
        r = lambda key: st.mean(sent[g][v][key] / h95[g][v][key] for g in ("man", "woman"))  # noqa: E731
        d = {"f1": round(c["f1"] * r("f1")), "f2": round(c["f2"] * r("f2")),
             "sd_f1": round(c["sd_f1"] * r("sd_f1"), 1), "sd_f2": round(c["sd_f2"] * r("sd_f2"), 1),
             "rho": round(st.mean(sent[g][v]["rho"] for g in ("man", "woman")), 3), "n": c["n"],
             "dur_ratio": round(st.mean(sent[g][v]["dur_ratio"] for g in ("man", "woman")), 3),
             "sd_log_dur": round(st.mean(sent[g][v]["sd_log_dur"] for g in ("man", "woman")), 3),
             "scaled_from_adults": True}
        if "glide" in c:
            k = st.mean(math.hypot(sent[g][v]["glide"]["d1"], sent[g][v]["glide"]["d2"]) /
                        math.hypot(h95[g][v]["glide"]["d1"], h95[g][v]["glide"]["d2"]) for g in ("man", "woman"))
            d["glide"] = {**c["glide"], "d1": round(c["glide"]["d1"] * k), "d2": round(c["glide"]["d2"] * k)}
        if "f3" in c:
            d["f3"] = {**c["f3"], "mean": round(c["f3"]["mean"] * st.mean(
                sent[g][v]["f3"]["mean"] / h95[g][v]["f3"]["mean"] for g in ("man", "woman")))}
        out[v] = d
    return out


def with_spread(fit: dict, h95: dict, k: float = SPREAD) -> dict:
    """Sentence means with k x the Hillenbrand SDs and correlation (see SPREAD). The token spread
    measured in sentences is kept as token_sd_f1 / token_sd_f2 for reference."""
    out = {}
    for g, by_v in fit.items():
        out[g] = {}
        for v, d in by_v.items():
            h = h95[g][v]
            out[g][v] = {**d, "sd_f1": round(k * h["sd_f1"], 1), "sd_f2": round(k * h["sd_f2"], 1), "rho": h["rho"],
                         "token_sd_f1": d["sd_f1"], "token_sd_f2": d["sd_f2"], "token_rho": d["rho"],
                         # the length check adds the per-word alignment / context noise itself
                         # (scoring.length_check), which this measured spread already contains
                         "sd_log_dur": h["sd_log_dur"], "measured_sd_log_dur": d["sd_log_dur"]}
            if "f3" in d:
                out[g][v]["f3"] = {**d["f3"], "sd": round(k * h["f3"]["sd"], 1), "token_sd": d["f3"]["sd"]}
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
    keep = {s for s, r in idx.items() if r is not None and r <= threshold and len(by_spk[s]) >= 100}
    return [t for t in toks if t["speaker"] in keep], idx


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
    fit = with_spread({g: fit_group([t for t in train if t["group"] == g], vowels) for g in ("man", "woman")}, h95)
    old = native_scores(test, h95)
    new = native_scores(test, fit)
    print("\nheld-out native readers (LibriSpeech test-clean), mean position score per word / % green:")
    print(f"{'':8}{'Hillenbrand targets':>28}{'sentence targets':>24}")
    for g in ("man", "woman"):
        for v in vowels:
            o, n = old[(g, v)], new[(g, v)]
            if o:
                print(f"{g[:1]} {v:5} {st.mean(o):10.0f} {100 * np.mean(np.array(o) >= 67):6.0f}%"
                      f" {st.mean(n):17.0f} {100 * np.mean(np.array(n) >= 67):6.0f}%   (n={len(o)})")
        ao = [x for v in vowels for x in old[(g, v)]]
        an = [x for v in vowels for x in new[(g, v)]]
        print(f"{g:7} {st.mean(ao):10.0f} {100 * np.mean(np.array(ao) >= 67):6.0f}%"
              f" {st.mean(an):17.0f} {100 * np.mean(np.array(an) >= 67):6.0f}%")

    pairs = [("i", "ih"), ("ih", "i"), ("ih", "eh"), ("eh", "ae"), ("ae", "eh"), ("ae", "aa"), ("aa", "ah"),
             ("ah", "aa"), ("ao", "ow"), ("uh", "uw"), ("uw", "uh"), ("ey", "eh"), ("eh", "ih"), ("ah", "uh")]
    for name, tg in (("Hillenbrand", h95), ("sentence", fit)):
        err = []
        for x, y in pairs:
            err += [s for v in native_scores([dict(t, vowel=y) for t in test if t["vowel"] == x], tg).values()
                    for s in v]
        print(f"substitutions (/ɪ/ for /i/, /ɛ/ for /æ/ ...) scored by {name} targets: mean {st.mean(err):.0f}, "
              f"{100 * np.mean(np.array(err) >= 67):.0f}% green")

    # ARCTIC vs screened LibriSpeech: do the known-American readers agree with the screened set?
    print("\nARCTIC vs screened LibriSpeech means (F1/F2, Hz):")
    for g in ("man", "woman"):
        fa = fit_group([t for t in kept if t["group"] == g and t["corpus"] == "arctic"], vowels)
        fl = fit_group([t for t in kept if t["group"] == g and t["corpus"] != "arctic"], vowels)
        print(f"  {g}: " + ", ".join(f"{v} {fa[v]['f1']}/{fa[v]['f2']} vs {fl[v]['f1']}/{fl[v]['f2']}"
                                     for v in vowels))

    if a.dry_run:
        return
    out = with_spread({g: fit_group([t for t in kept if t["group"] == g], vowels) for g in ("man", "woman")}, h95)
    out["child"] = child_from_adults(h95, out)
    meta = {"source": "native read sentences measured by this app's pipeline (wav2vec2 alignment, Praat median "
                      "over the middle 40% of the aligned vowel; glide = 20% -> 80% of the vowel nucleus): "
                      "LibriSpeech dev-clean + test-clean (CC BY 4.0), rhotic speakers only, and CMU ARCTIC "
                      "bdl, rms, slt, clb. scripts/calibrate_sentences.py",
            "words": "stressed one-syllable content words, CMU Pronouncing Dictionary; no vowel before /r/ "
                     "(except NURSE), no TRAP before nasals, no GOOSE after coronals",
            "spread": f"sd_f1 / sd_f2 / rho / F3 sd = {SPREAD} x Hillenbrand's (see SPREAD in the script); the "
                      "spread of native tokens in sentences is token_sd_* (every speaker weighted equally, tokens "
                      "beyond z 3.5 dropped as measurement errors)",
            "duration": "dur_ratio = rate-normalized vowel length / the same speaker's average vowel, as the app "
                        "measures it; sd_log_dur = Hillenbrand's (hand-marked) -- the measured one, which includes "
                        "the alignment noise length_check adds on its own, is measured_sd_log_dur",
            "child": "no free child corpus: Hillenbrand children x the adults' isolated-word -> sentence ratios",
            "rhotic_max": a.rhotic_max}
    OUT_JSON.write_text(json.dumps({"meta": meta, "targets": out}, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nwrote {OUT_JSON.relative_to(ROOT)}")
    print(f"{'':6}{'man: Hillenbrand -> sentences':>44}{'woman':>40}")
    for v in vowels:
        print(f"{v:6}" + "".join(
            f"   {h95[g][v]['f1']:4}/{h95[g][v]['f2']:4} -> {out[g][v]['f1']:4}/{out[g][v]['f2']:4}"
            f" ±{out[g][v]['sd_f1']:3.0f}/{out[g][v]['sd_f2']:3.0f} n={out[g][v]['n']:2}"
            for g in ("man", "woman")))
    for g in ("man", "woman", "child"):
        for v in GLIDE_VOWELS:
            print(f"glide {g:6} {v}: {h95[g][v]['glide']['d1']}/{h95[g][v]['glide']['d2']} -> {out[g][v]['glide']}")
        print(f"F3    {g:6} er: {h95[g]['er']['f3']['mean']} -> {out[g]['er']['f3']}")


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("measure")
    m.add_argument("--workers", type=int, default=12)
    m.add_argument("--limit", type=int, default=0, help="only ~N utterances (a quick check)")
    s = sub.add_parser("stats")
    s.add_argument("--rhotic-max", type=float, default=0.85, help="keep speakers at or below this rhotic index")
    s.add_argument("--dry-run", action="store_true", help="report only, don't write the targets")
    a = p.parse_args()
    {"measure": cmd_measure, "stats": cmd_stats}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
