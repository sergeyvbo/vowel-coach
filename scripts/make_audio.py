"""Model readings of the practice sentences with Kokoro (offline neural TTS, Apache 2.0).

Runs in its own environment (kokoro-onnx doesn't support the app's dependencies / Python 3.14
officially) -- see README "Model readings". Two steps:

    .venv-tts/Scripts/python -m scripts.make_audio candidates am_michael af_heart ... --speed 0.9
        -> data/tts_candidates/<voice>@<speed>/<sentence id>.wav
    .venv/Scripts/python -m scripts.pick_voices
        -> scores every candidate with the app's own analysis, prints the ranking
        -> data/tts_candidates/scores.json (score of every candidate on every sentence)
    .venv-tts/Scripts/python -m scripts.make_audio export
        -> static/audio/<man|woman>/<sentence id>.flac: per sentence, the best-scoring take among
           the am_* (man) or af_* (woman) candidates  (committed; the app just plays these)

Best-of-N search (what the shipped readings use): many takes per sentence, each a random blend
of 2-3 voices of the right sex at a random speed, scored like the app scores ▶ Listen:

    .venv-tts/Scripts/python -m scripts.make_audio search --takes 40
        -> data/tts_search/<man|woman>/<sentence id>/<n>.wav (+ takes.jsonl: voices, weights, speed)
    .venv/Scripts/python -m scripts.score_takes
        -> data/tts_search/scores.json
    .venv-tts/Scripts/python -m scripts.make_audio export --from-search data/tts_search [data/tts_search_cb]
"""

import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
MODEL = ROOT / "models" / "kokoro"
CANDIDATES = ROOT / "data" / "tts_candidates"
SEARCH = ROOT / "data" / "tts_search"
OUT = ROOT / "static" / "audio"


def _marked() -> dict[str, str]:
    """Sentence id -> sentence with [ ] (and, in a minimal-pair list, { }) marks: the one-vowel
    sentences, then the minimal-pair lists. Parsed from app/sentences.py without importing the
    app (this environment lacks its dependencies)."""
    src = (ROOT / "app" / "sentences.py").read_text(encoding="utf-8")
    out = {}
    for name in ("SENTENCES", "PAIR_SENTENCES"):
        m = re.search(r"^" + name + r": dict\[str, list\[str\]\] = (\{.*?\n\})", src, re.S | re.M)
        bank = eval(m.group(1))  # noqa: S307
        out.update({f"{v}-{i}": s for v, items in bank.items() for i, s in enumerate(items, start=1)})
    return out


_MARKS = str.maketrans("", "", "[]{}")


def sentences() -> dict[str, str]:
    return {sid: s.translate(_MARKS) for sid, s in _marked().items()}


def target_words() -> dict[str, list[str]]:
    """Sentence id -> the scored (marked) words, lower-case, punctuation stripped."""
    return {sid: [re.sub(r"[^a-z']", "", w.lower().translate(_MARKS))
                  for w in s.split() if "[" in w or "{" in w]
            for sid, s in _marked().items()}


_STRESS = str.maketrans("", "", "ˈˌ")


def stressed_phonemes(k, text: str, targets: list[str]) -> str:
    """The sentence's phonemes with every target word given full (primary) stress -- the text
    front end sometimes reads e.g. "got" as unstressed, which centralizes its vowel."""
    words = k.tokenizer.phonemize(text, "en-us").split(" ")
    for t in targets:
        iso = k.tokenizer.phonemize(t, "en-us").strip(" .")
        if "ˈ" not in iso:
            iso = iso.replace("ˌ", "ˈ", 1)  # "had" -> secondary stress only; make it primary
        for i, w in enumerate(words):
            core = w.rstrip(".,!?")
            if core != iso and core.translate(_STRESS) == iso.translate(_STRESS):
                words[i] = iso + w[len(core):]
                break
    return " ".join(words)


def kokoro(threads: int | None = None):
    from kokoro_onnx import Kokoro
    if threads is None:
        return Kokoro(str(MODEL / "kokoro-v1.0.onnx"), str(MODEL / "voices-v1.0.bin"))
    import onnxruntime as ort
    opts = ort.SessionOptions()
    opts.intra_op_num_threads, opts.inter_op_num_threads = threads, 1
    sess = ort.InferenceSession(str(MODEL / "kokoro-v1.0.onnx"), opts, providers=["CPUExecutionProvider"])
    return Kokoro.from_session(sess, str(MODEL / "voices-v1.0.bin"))


# voices per group for the search: the American voices, best-scoring first (pick_voices, Nov 2026)
SEARCH_VOICES = {
    "man": ["am_adam", "am_echo", "am_michael", "am_puck", "am_fenrir", "am_liam", "am_onyx", "am_eric"],
    "woman": ["af_sky", "af_sarah", "af_heart", "af_jessica", "af_aoede", "af_nova", "af_alloy", "af_river",
              "af_bella", "af_kore", "af_nicole"],
}


def take_params(group: str, sid: str, n: int) -> dict:
    """Deterministic random take n: a blend of 2-3 voices (better voices more likely) + a speed."""
    import random
    rng = random.Random(f"{group}/{sid}/{n}")
    pool = SEARCH_VOICES[group]
    weights = [1 / (i + 2) for i in range(len(pool))]
    voices = []
    while len(voices) < rng.choice((2, 2, 3)):
        v = rng.choices(pool, weights)[0]
        if v not in voices:
            voices.append(v)
    mix = [rng.random() + 0.2 for _ in voices]
    return {"n": n, "voices": voices, "weights": [round(w / sum(mix), 3) for w in mix],
            "speed": round(rng.uniform(0.8, 1.0), 3)}


def _search_worker(job):
    group, sid, text, ns, threads, out_dir, stress = job
    k = _search_worker.k = getattr(_search_worker, "k", None) or kokoro(threads)
    if stress:
        text = stressed_phonemes(k, text, target_words()[sid])
    d = out_dir / group / sid
    d.mkdir(parents=True, exist_ok=True)
    out = []
    for n in ns:
        prm = take_params(group, sid, n)
        style = sum(w * k.get_voice_style(v) for v, w in zip(prm["voices"], prm["weights"]))
        audio, sr = synth(k, text, style.astype(np.float32), prm["speed"], is_phonemes=stress)
        sf.write(d / f"{n}.wav", audio, sr, subtype="PCM_16")
        out.append({**prm, "stress": stress})
    return group, sid, out


def cmd_search(a) -> None:
    from multiprocessing import Pool
    bank = sentences()
    out_dir = ROOT / a.out
    jobs = []
    for group in ("man", "woman"):
        for sid, text in bank.items():
            if a.only and not any(sid.startswith(o) for o in a.only):
                continue
            todo = [n for n in range(a.takes) if not (out_dir / group / sid / f"{n}.wav").exists()]
            if todo:
                jobs.append((group, sid, text, todo, a.threads, out_dir, a.stress))
    print(f"{len(jobs)} sentence jobs, {sum(len(j[3]) for j in jobs)} takes, {a.workers} workers", flush=True)
    done = 0
    with Pool(a.workers) as pool:
        for group, sid, prms in pool.imap_unordered(_search_worker, jobs):
            with open(out_dir / group / sid / "takes.jsonl", "a", encoding="utf-8") as f:
                for prm in prms:
                    f.write(json.dumps(prm) + "\n")
            done += 1
            if done % 12 == 0 or done == len(jobs):
                print(f"  {done}/{len(jobs)}", flush=True)


def synth(k, text: str, voice, speed: float, is_phonemes: bool = False) -> tuple[np.ndarray, int]:
    audio, sr = k.create(text, voice=voice, speed=speed, lang="en-us", is_phonemes=is_phonemes)
    pad = np.zeros(int(0.25 * sr), dtype=audio.dtype)  # breathing room for the aligner
    return np.concatenate([pad, audio, pad]), sr


def cmd_candidates(a) -> None:
    k, bank = kokoro(), sentences()
    for voice in a.voices:
        d = CANDIDATES / f"{voice}@{a.speed:g}"
        d.mkdir(parents=True, exist_ok=True)
        for sid, text in bank.items():
            audio, sr = synth(k, text, voice, a.speed)
            sf.write(d / f"{sid}.wav", audio, sr, subtype="PCM_16")
        print(f"{d.name}: {len(bank)} sentences", flush=True)


MAX_EXTRA_CER = 0.10


def _search_pool(dirs: list[str]) -> dict:
    """group -> sentence id -> [(score, wav path, take params)] over several search folders."""
    pool: dict = {}
    for name in dirs:
        root = ROOT / name
        scores = json.loads((root / "scores.json").read_text(encoding="utf-8"))
        asr_file = root / "asr.json"  # transcript check (scripts/score_takes.py)
        asr = json.loads(asr_file.read_text(encoding="utf-8")) if asr_file.exists() else {}
        for group, by_sid in scores.items():
            for sid, takes in by_sid.items():
                lines = (root / group / sid / "takes.jsonl").read_text(encoding="utf-8").splitlines()
                prms = {}
                for x in lines:  # parallel runs append to the same file: skip a garbled line
                    try:
                        prms[json.loads(x)["n"]] = json.loads(x)
                    except (ValueError, KeyError):
                        pass
                for n, sc in takes.items():
                    if sc is not None:
                        prm = {**prms.get(int(n), {}), "source": name,
                               "cer": asr.get(group, {}).get(sid, {}).get(n)}
                        pool.setdefault(group, {}).setdefault(sid, []).append((sc, root / group / sid / f"{n}.wav", prm))
    return pool


def cmd_export(a) -> None:
    if a.from_search:
        pool = _search_pool(a.from_search)
    else:
        scores = json.loads((CANDIDATES / "scores.json").read_text(encoding="utf-8"))
    # --only: replace just these sentences' readings, keep every other one (and its readings.json entry)
    only = lambda sid: not a.only or any(sid.startswith(o) for o in a.only)  # noqa: E731
    meta_file = OUT / "readings.json"
    meta = json.loads(meta_file.read_text(encoding="utf-8")) if a.only and meta_file.exists() else {}
    for group, prefix in (("man", "am_"), ("woman", "af_")):
        d = OUT / group
        d.mkdir(parents=True, exist_ok=True)
        for old in [*d.glob("*.mp3"), *d.glob("*.flac")]:
            if only(old.stem):
                old.unlink()
        picked = dict(meta.get(group, {})) if a.only else {}
        for sid in filter(only, sentences()):
            if a.from_search:
                takes = pool[group][sid]
                # only takes the speech model transcribes about as well as the sentence's best take
                # (a garbled or doubled word can still score well on the vowels alone)
                cers = [t[2]["cer"] for t in takes if t[2]["cer"] is not None]
                ok = [t for t in takes if t[2]["cer"] is None or t[2]["cer"] <= min(cers, default=0) + MAX_EXTRA_CER]
                score, src, prm = max(ok, key=lambda t: t[0])
                info = {"score": score, **prm}
            else:
                cands = {name: sc for name, sc in scores.items() if name.startswith(prefix)}
                name = max(cands, key=lambda n: cands[n].get(sid) or -1)
                src, info = CANDIDATES / name / f"{sid}.wav", {"take": name, "score": cands[name].get(sid)}
            audio, sr = sf.read(src)
            # lossless: MP3 moved the app's scores by -3..-4 on average (up to 33 on one reading)
            sf.write(d / f"{sid}.flac", audio, sr, format="FLAC", subtype="PCM_16")
            picked[sid] = info
        order = list(sentences())
        meta[group] = dict(sorted(picked.items(), key=lambda kv: order.index(kv[0]) if kv[0] in order else 1e9))
        new = [p["score"] or 0 for sid, p in picked.items() if only(sid)]
        print(f"{group}: {len(new)} readings exported, mean score {sum(new) / len(new):.1f} -> {d}"
              f" ({len(picked)} in readings.json)")
    meta_file.write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")


def main() -> None:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("candidates")
    c.add_argument("voices", nargs="+")
    c.add_argument("--speed", type=float, default=1.0)
    e = sub.add_parser("export")
    e.add_argument("--from-search", nargs="+", metavar="DIR",
                   help="best take per sentence across these search folders, e.g. data/tts_search data/tts_search_cb")
    e.add_argument("--only", nargs="*", help="sentence id prefixes: export just these, keep the other readings")
    s = sub.add_parser("search")
    s.add_argument("--takes", type=int, default=40, help="takes per sentence and group (adds to existing)")
    s.add_argument("--workers", type=int, default=6)
    s.add_argument("--threads", type=int, default=4, help="ONNX threads per worker")
    s.add_argument("--only", nargs="*", help="sentence id prefixes, e.g. ae ey-1")
    s.add_argument("--stress", action="store_true", help="give every target word full stress")
    s.add_argument("--out", default="data/tts_search", help="output folder (relative to the repo)")
    a = p.parse_args()
    {"candidates": cmd_candidates, "export": cmd_export, "search": cmd_search}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
