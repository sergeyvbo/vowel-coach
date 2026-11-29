"""Calibrate Vowel Coach against the Hillenbrand et al. (1995) recordings.

Download https://github.com/santiagobarreda/hillenbrand_et_al_1995 (h95-alldata.zip, MIT)
into reference/h95 and unzip men.zip / women.zip / kids.zip into reference/h95/{men,women,kids}.

    python -m scripts.calibrate stats            # write app/h95_targets.json (our measurement of the recordings)
    python -m scripts.calibrate stats --source published  # ... or Hillenbrand's own steady-state values
    python -m scripts.calibrate measure          # our Praat measurement vs. Hillenbrand's values
    python -m scripts.calibrate measure --ceilings  # also sweep the Praat formant ceiling per group
    python -m scripts.calibrate score            # how native speakers score with current thresholds
    python -m scripts.calibrate align [--limit N]  # aligner timing + vowel length vs. hand-marked boundaries
"""

import argparse
import json
import math
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
H95 = ROOT / "reference" / "h95"
TARGETS_JSON = ROOT / "app" / "h95_targets.json"

# Hillenbrand vowel code -> our vowel id
CODE = {"iy": "i", "ih": "ih", "ei": "ey", "ey": "ey", "eh": "eh", "ae": "ae", "ah": "aa",
        "aw": "ao", "oa": "ow", "oo": "uh", "uw": "uw", "uh": "ah", "er": "er"}
GLIDE_VOWELS = ("ey", "ow")
RHOTIC_VOWELS = ("er",)
GROUP = {"m": "man", "w": "woman", "b": "child", "g": "child"}
FOLDER = {"m": "men", "w": "women", "b": "kids", "g": "kids"}
# spelling + bracketed vowel letters, for the aligner test
WORDS = {"i": "h[ee]d", "ih": "h[i]d", "ey": "h[aye]d", "eh": "h[ea]d", "ae": "h[a]d", "aa": "h[o]d",
         "ao": "h[aw]ed", "ow": "h[oe]d", "uh": "h[oo]d", "uw": "wh[o]'d", "ah": "h[u]d", "er": "h[ear]d"}


# ---------- data loading ----------

def load_tokens() -> list[dict]:
    misid = {ln.split()[0].split(".")[0] for ln in (H95 / "misid.dat").read_text().splitlines()
             if ln.strip() and ln[0] in "mwbg" and ln[1:3].isdigit()}
    times = {}
    for ln in (H95 / "timedata.dat").read_text().splitlines():
        p = ln.split()
        if len(p) == 5 and p[0][:1] in "mwbg" and p[0][1:3].isdigit():
            times[p[0]] = tuple(float(x) / 1000 for x in p[1:])
    out = []
    for ln in (H95 / "vowdata.dat").read_text().splitlines():
        p = ln.split()
        if len(p) != 16 or p[0][:1] not in "mwbg" or not p[0][1:3].isdigit():
            continue
        name, v = p[0], [int(x) for x in p[1:]]
        out.append({
            "file": name, "group": GROUP[name[0]], "vowel": CODE[name[3:5]],
            "speaker": name[:3], "dur": v[0] / 1000,
            "ss": (v[2], v[3]), "mid": (v[9], v[10]), "f3": v[4], "f3mid": v[11],
            "p20": (v[6], v[7]), "p80": (v[12], v[13]),
            "misid": name in misid, "times": times.get(name),
            "wav": H95 / FOLDER[name[0]] / f"{name}.wav",
        })
    return out


def ok(fm) -> bool:
    return fm is not None and fm[0] > 0 and fm[1] > 0


# ---------- stats: reference targets ----------

def _close(a, b, tol=0.2) -> bool:
    return a is not None and b > 0 and abs(a - b) / b <= tol


def _duration_ratios(tokens) -> dict:
    """Per vowel: native duration relative to the same speaker's average vowel (log scale).

    Hand-marked Hillenbrand durations. Each speaker's mean log duration over their vowels is
    the baseline, so the ratio is independent of speaking rate and speaker."""
    by_spk = defaultdict(list)
    for t in tokens:
        by_spk[t["speaker"]].append(t)
    rel = defaultdict(list)  # (group, vowel) -> log ratios
    for toks in by_spk.values():
        if len({t["vowel"] for t in toks}) < 10:  # need (nearly) the full vowel set for a fair baseline
            continue
        base = st.mean(math.log(t["dur"]) for t in toks)
        for t in toks:
            rel[(t["group"], t["vowel"])].append(math.log(t["dur"]) - base)
    return rel


def cmd_stats(args):
    from app.vowels import MAX_FORMANT_HZ
    tokens = [t for t in load_tokens() if not t["misid"] and ok(t["ss"])]
    durs = _duration_ratios(tokens)
    if args.source == "measured":
        # Reference = the native recordings as measured by OUR pipeline, so any systematic
        # difference between our measurement and Hillenbrand's hand-checked one is absorbed.
        kept = []
        for t in tokens:
            if not (t["times"] and t["wav"].exists() and ok(t["mid"])):
                continue
            m = our_measurement(t, MAX_FORMANT_HZ[t["group"]], full=True)
            # drop measurement failures (>20% off the hand-checked value): pipeline errors, not accent
            if m and _close(m.f1, t["mid"][0]) and _close(m.f2, t["mid"][1]):
                glide = m.glide if (m.glide and ok(t["p20"]) and ok(t["p80"]) and _close(m.f1_20, t["p20"][0])
                                    and _close(m.f2_20, t["p20"][1]) and _close(m.f1_80, t["p80"][0])
                                    and _close(m.f2_80, t["p80"][1])) else None
                f3 = m.f3 if _close(m.f3, t["f3mid"]) else None
                kept.append({**t, "ss": (m.f1, m.f2), "glide": glide, "f3": f3})
        print(f"measured {len(kept)} of {len(tokens)} tokens")
        tokens = kept
    else:
        for t in tokens:
            t["glide"] = (t["p80"][0] - t["p20"][0], t["p80"][1] - t["p20"][1]) if ok(t["p20"]) and ok(t["p80"]) else None
            t["f3"] = t["f3"] or None
    out: dict = {}
    for g in ("man", "woman", "child"):
        out[g] = {}
        for v in sorted({t["vowel"] for t in tokens}):
            sel = [t for t in tokens if t["group"] == g and t["vowel"] == v]
            f1 = [t["ss"][0] for t in sel]; f2 = [t["ss"][1] for t in sel]
            d = out[g][v] = {"f1": round(st.mean(f1)), "f2": round(st.mean(f2)),
                             "sd_f1": round(st.stdev(f1), 1), "sd_f2": round(st.stdev(f2), 1),
                             "rho": round(float(np.corrcoef(f1, f2)[0, 1]), 3), "n": len(sel)}
            lr = durs[(g, v)]
            d["dur_ratio"] = round(math.exp(st.mean(lr)), 3)
            d["sd_log_dur"] = round(st.stdev(lr), 3)
            if v in GLIDE_VOWELS:
                gl = np.array([t["glide"] for t in sel if t["glide"]])
                mu = gl.mean(axis=0)
                proj = gl @ mu / (mu @ mu)  # 1.0 = the average native glide
                d["glide"] = {"d1": round(float(mu[0])), "d2": round(float(mu[1])),
                              "sd": round(float(proj.std(ddof=1)), 3), "n": len(gl),
                              "scored": g != "child"}  # kids' glide tracking too noisy to score
            if v in RHOTIC_VOWELS:
                f3 = [t["f3"] for t in sel if t["f3"]]
                d["f3"] = {"mean": round(st.mean(f3)), "sd": round(st.stdev(f3), 1), "n": len(f3)}
    meta = {"source": ("Hillenbrand, Getty, Clark & Wheeler (1995) recordings, formants measured by this app's pipeline "
                       "(Praat median over the middle 40% of the hand-marked vowel; glide = 20% -> 80%)")
                      if args.source == "measured"
                      else "Hillenbrand, Getty, Clark & Wheeler (1995), vowdata.dat steady-state F1/F2",
            "duration": "dur_ratio = vowel duration / the same speaker's mean vowel duration (geometric), "
                        "hand-marked durations; sd_log_dur = SD of its natural log across speakers",
            "glide": "mean (dF1, dF2) from 20% to 80% of the vowel; sd = SD of the projection onto it (mean = 1)",
            "excluded": "tokens listed in misid.dat (listener majority heard another vowel) and unmeasured (0) values",
            "groups": "child = boys and girls aged 10-12 pooled"}
    TARGETS_JSON.write_text(json.dumps({"meta": meta, "targets": out}, indent=2), encoding="utf-8")
    print(f"wrote {TARGETS_JSON.relative_to(ROOT)}")
    print(f"{'vowel':6}" + "".join(f"{g:>48}" for g in out))
    for v in out["man"]:
        print(f"{v:6}" + "".join(
            f"   F1 {d['f1']:4}±{d['sd_f1']:5.1f}  F2 {d['f2']:4}±{d['sd_f2']:5.1f}  len x{d['dur_ratio']:.2f}"
            for d in (out[g][v] for g in out)))
    for g in out:
        for v in GLIDE_VOWELS:
            print(f"glide {g:6} {v}: {out[g][v]['glide']}")
        for v in RHOTIC_VOWELS:
            print(f"F3    {g:6} {v}: {out[g][v]['f3']}")


# ---------- measure: our Praat pipeline vs. Hillenbrand ----------

def our_measurement(tok, ceiling, full=False):
    import parselmouth
    from app import formants
    snd = parselmouth.Sound(str(tok["wav"]))
    start, end = tok["times"][:2]
    return (formants.measure_full if full else formants.measure)(snd, start, end, ceiling)


def cmd_measure(args):
    from app.vowels import MAX_FORMANT_HZ
    tokens = [t for t in load_tokens() if t["times"] and ok(t["mid"]) and t["wav"].exists()]
    groups = ("man", "woman", "child")
    sweeps = {"man": [4500, 5000, 5250, 5500], "woman": [5500, 5750, 6000, 6250],
              "child": [5500, 5750, 6000, 6250, 6500, 8000]} if args.ceilings else {g: [MAX_FORMANT_HZ[g]] for g in groups}
    best = {}
    for g in groups:
        toks = [t for t in tokens if t["group"] == g][:: args.step]
        print(f"\n== {g}: {len(toks)} tokens (reference = Hillenbrand 50% point) ==")
        results = {}
        for c in sweeps[g]:
            e1, e2, fails, gross = [], [], 0, 0
            for t in toks:
                fm = our_measurement(t, c)
                if fm is None:
                    fails += 1
                    continue
                d1, d2 = fm[0] - t["mid"][0], fm[1] - t["mid"][1]
                e1.append(d1); e2.append(d2)
                gross += abs(d1) / t["mid"][0] > 0.2 or abs(d2) / t["mid"][1] > 0.2
            rel = st.median([abs(a) / t["mid"][0] for a, t in zip(e1, toks)])
            results[c] = gross + fails
            print(f"  ceiling {c:5.0f} Hz: F1 bias {st.median(e1):+5.0f}, |err| med {st.median(map(abs, e1)):4.0f} | "
                  f"F2 bias {st.median(e2):+5.0f}, |err| med {st.median(map(abs, e2)):4.0f} | "
                  f">20% off {gross:3d} ({100 * gross / len(toks):4.1f}%), unmeasurable {fails}")
        best[g] = min(results, key=results.get)
    if args.ceilings:
        print("\nfewest gross errors:", best)


# ---------- score: native-speaker score distribution ----------

def cmd_score(args):
    from app import scoring
    from app.vowels import MAX_FORMANT_HZ, get_target
    tokens = [t for t in load_tokens() if t["times"] and not t["misid"] and t["wav"].exists()][:: args.step]
    zs = defaultdict(list)
    by_vowel = defaultdict(list)
    extra = defaultdict(list)  # (check, group) -> z
    for t in tokens:
        m = our_measurement(t, MAX_FORMANT_HZ[t["group"]], full=True)
        if m is None:
            continue
        tg = get_target(t["vowel"], t["group"])
        res = scoring.glide_check(m.glide, tg)
        if res:
            extra[("glide", t["group"])].append(res)
        res = scoring.rhotic_check(m.f3, tg)
        if res:
            extra[("r-colour", t["group"])].append(res)
        fm = (m.f1, m.f2)
        z = scoring.z_distance(*fm, tg)
        zs[t["group"]].append(z)
        by_vowel[t["vowel"]].append(z)

    def summary(z):
        n = len(z)
        g = sum(scoring.color(x) == "green" for x in z) / n
        y = sum(scoring.color(x) == "yellow" for x in z) / n
        sc = [scoring.score(x) for x in z]
        q = np.percentile(z, [50, 80, 95])
        return (f"n={n:4d}  green {100*g:4.1f}%  yellow {100*y:4.1f}%  red {100*(1-g-y):4.1f}%  "
                f"score mean {st.mean(sc):5.1f}  z p50/p80/p95 {q[0]:.2f}/{q[1]:.2f}/{q[2]:.2f}")

    print(f"thresholds: green<={scoring.GREEN_MAX_Z}  yellow<={scoring.YELLOW_MAX_Z}  "
          f"score 100@{scoring.FULL_SCORE_Z} 0@{scoring.ZERO_SCORE_Z}\n")
    allz = []
    for g, z in zs.items():
        print(f"{g:6} {summary(z)}")
        allz += z
    print(f"{'all':6} {summary(allz)}\n")
    for v, z in sorted(by_vowel.items()):
        print(f"  {v:4} {summary(z)}")
    print()
    for (name, g), rs in sorted(extra.items()):
        n = len(rs)
        share = {c: 100 * sum(r["color"] == c for r in rs) / n for c in ("green", "yellow", "red")}
        print(f"{name:8} {g:6} n={n:4d}  green {share['green']:4.1f}%  yellow {share['yellow']:4.1f}%  "
              f"red {share['red']:4.1f}%  score mean {st.mean(r['score'] for r in rs):5.1f}")


# ---------- align: aligner timing vs. hand-marked vowel boundaries ----------

def cmd_align(args):
    from app import aligner, audio, formants, scoring
    from app.sentences import parse
    tokens = [t for t in load_tokens() if t["times"] and t["wav"].exists()][:: args.step]
    if args.max_vowel:
        aligner.MAX_VOWEL_SEC = args.max_vowel
    if args.limit:
        tokens = tokens[: args.limit]
    inside, offs, errs = 0, [], 0
    per_vowel = defaultdict(list)
    our_dur = {}  # file -> aligner vowel duration
    for t in tokens:
        # pad with a carrier so CTC has context, like reading a sentence
        sent = parse("cal", t["vowel"], WORDS[t["vowel"]])
        snd = audio.load_wav(t["wav"].read_bytes())
        try:
            seg = aligner.align_vowels(audio.to_16k(snd), sent)[0]
        except Exception:  # noqa: BLE001
            errs += 1
            continue
        start, end = t["times"][:2]
        mid = (seg.start + seg.end) / 2
        # what we measure is the middle 40% of our interval; is its centre inside the true vowel?
        good = start <= mid <= end
        inside += good
        offs.append(mid - (start + end) / 2)
        per_vowel[t["vowel"]].append(good)
        # vowel length as the app measures it: aligner interval tightened to the loud nucleus
        a_, b_ = formants.refine_bounds(snd, seg.start, seg.end, args.refine or scoring.LENGTH_REFINE_DB)
        our_dur[t["file"]] = b_ - a_
    n = len(offs)
    print(f"{n} tokens aligned, {errs} failed")
    print(f"measurement window centre inside the hand-marked vowel: {100 * inside / n:.1f}%")
    print(f"offset from true vowel centre: median {1000 * st.median(offs):+.0f} ms, "
          f"median |offset| {1000 * st.median(map(abs, offs)):.0f} ms")
    for v, g in sorted(per_vowel.items()):
        print(f"  {v:4} {100 * sum(g) / len(g):5.1f}% inside  (n={len(g)})")

    # duration: aligner vs. hand-marked
    by_file = {t["file"]: t for t in tokens}
    err = [math.log(d / by_file[f]["dur"]) for f, d in our_dur.items()]
    print()
    print(f"vowel duration, aligner vs. hand-marked (log ratio): median {st.median(err):+.3f} "
          f"(x{math.exp(st.median(err)):.2f}), SD {st.stdev(err):.3f}, "
          f"robust SD {1.4826 * st.median([abs(e - st.median(err)) for e in err]):.3f}  -> ALIGN_LOG_DUR_SD")
    native_length_check(tokens, our_dur)


def native_length_check(tokens, our_dur):
    """Each native vowel scored for length against a baseline from the speaker's OTHER vowels."""
    from app import scoring
    from app.vowels import get_targets
    targets = {g: {t.id: t for t in get_targets(g)} for g in ("man", "woman", "child")}
    by_spk = defaultdict(list)
    for t in tokens:
        if t["file"] in our_dur and not t["misid"]:
            by_spk[t["speaker"]].append(t)
    zs, errs, per_vowel = [], [], defaultdict(list)
    for toks in by_spk.values():
        hist = defaultdict(list)
        for t in toks:
            hist[t["vowel"]].append(math.log(our_dur[t["file"]]))
        for t in toks:
            tg = targets[t["group"]]
            vals = [x - math.log(tg[u].dur_ratio) for u, xs in hist.items() if u != t["vowel"] for x in xs]
            if len(vals) < 3:
                continue
            base = st.mean(vals)
            x = math.log(our_dur[t["file"]])
            res = scoring.length_check([x], base, tg[t["vowel"]])
            errs.append(math.log(res["ratio"] / res["native"]))
            zs.append(res["z"])
            per_vowel[t["vowel"]].append(res["ratio"])
    print(f"native length check ({len(zs)} words, baseline = same speaker's other vowels):")
    print(f"  log(yours/native ratio): SD {st.stdev(errs):.3f}; with current SDs "
          f"green {100 * sum(z <= scoring.GREEN_MAX_Z for z in zs) / len(zs):.1f}%, "
          f"red {100 * sum(z > scoring.YELLOW_MAX_Z for z in zs) / len(zs):.1f}%, "
          f"mean score {st.mean(scoring.score(z) for z in zs):.1f}")
    print("  measured ratio by vowel (native table value in brackets):")
    for v, r in sorted(per_vowel.items()):
        print(f"    {v:4} x{st.median(r):.2f}  [{targets['man'][v].dur_ratio:.2f}]")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("stats").add_argument("--source", choices=["measured", "published"], default="measured")
    m = sub.add_parser("measure"); m.add_argument("--ceilings", action="store_true"); m.add_argument("--step", type=int, default=1)
    s = sub.add_parser("score"); s.add_argument("--step", type=int, default=1)
    a = sub.add_parser("align"); a.add_argument("--limit", type=int, default=0); a.add_argument("--step", type=int, default=1)
    a.add_argument("--refine", type=float, default=0, help="override scoring.LENGTH_REFINE_DB")
    a.add_argument("--max-vowel", type=float, default=0, help="override aligner.MAX_VOWEL_SEC")
    args = ap.parse_args()
    {"stats": cmd_stats, "measure": cmd_measure, "score": cmd_score, "align": cmd_align}[args.cmd](args)


if __name__ == "__main__":
    main()
