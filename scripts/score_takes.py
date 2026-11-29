"""Score the best-of-N reading takes (scripts/make_audio.py search) the way the app scores ▶ Listen:
position, glide and r-colour against the man / woman targets, no length check.

    python -m scripts.score_takes [--workers 6]   -> data/tts_search/scores.json (incremental)
"""

import argparse
import json
import statistics
import sys
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEARCH = ROOT / "data" / "tts_search"


def _init(threads: int) -> None:
    import torch
    torch.set_num_threads(threads)


def _cer(a: str, b: str) -> float:
    """Character error rate of transcript b against reference a (Levenshtein / len(a))."""
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1] / max(1, len(a))


def _asr(job):
    """How well the speech model's own transcript of a take matches the sentence (CER): catches
    takes with garbled, missing or extra words, which the vowel score alone can't see."""
    search, group, sid, n = job
    import numpy as np
    import parselmouth
    from app import aligner, audio
    from app.sentences import get_sentence
    _, processor = aligner._load()
    lp = aligner._emissions(audio.to_16k(parselmouth.Sound(str(search / group / sid / f"{n}.wav"))))
    ids = [int(i) for i in np.argmax(lp, axis=-1)]
    blank = processor.tokenizer.pad_token_id
    chars = [processor.tokenizer.convert_ids_to_tokens(i) for k, i in enumerate(ids)
             if i != blank and (k == 0 or i != ids[k - 1])]
    said = " ".join("".join(chars).replace("|", " ").split())
    ref = " ".join(w.letters for w in get_sentence(sid).words)
    return group, sid, n, round(_cer(ref, said), 3)


def _score(job):
    search, group, sid, n = job
    import parselmouth
    from app.main import score_take
    from app.sentences import get_sentence
    try:
        r = score_take(parselmouth.Sound(str(search / group / sid / f"{n}.wav")), get_sentence(sid), group, None)
        return group, sid, n, r["score"]
    except ValueError:
        return group, sid, n, None


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--threads", type=int, default=4, help="torch threads per worker")
    p.add_argument("--dir", default="data/tts_search", help="takes folder (relative to the repo)")
    a = p.parse_args()
    search = ROOT / a.dir
    scores_file = search / "scores.json"
    sys.stdout.reconfigure(encoding="utf-8")

    scores = json.loads(scores_file.read_text(encoding="utf-8")) if scores_file.exists() else {}
    jobs = [(search, g.name, s.name, w.stem)
            for g in sorted(search.iterdir()) if g.is_dir()
            for s in sorted(g.iterdir()) if s.is_dir()
            for w in sorted(s.glob("*.wav"), key=lambda f: int(f.stem))
            if w.stem not in scores.get(g.name, {}).get(s.name, {})]
    print(f"{len(jobs)} takes to score", flush=True)
    with Pool(a.workers, initializer=_init, initargs=(a.threads,)) as pool:
        for i, (group, sid, n, sc) in enumerate(pool.imap_unordered(_score, jobs, chunksize=4), 1):
            scores.setdefault(group, {}).setdefault(sid, {})[n] = sc
            if i % 200 == 0 or i == len(jobs):
                scores_file.write_text(json.dumps(scores), encoding="utf-8")
                print(f"  {i}/{len(jobs)}", flush=True)

    # transcript check -> asr.json (character error rate per take)
    asr_file = search / "asr.json"
    asr = json.loads(asr_file.read_text(encoding="utf-8")) if asr_file.exists() else {}
    jobs = [(search, g, s, n) for g, by_sid in scores.items() for s, t in by_sid.items() for n in t
            if n not in asr.get(g, {}).get(s, {})]
    print(f"{len(jobs)} takes to transcribe", flush=True)
    with Pool(a.workers, initializer=_init, initargs=(a.threads,)) as pool:
        for i, (group, sid, n, cer) in enumerate(pool.imap_unordered(_asr, jobs, chunksize=8), 1):
            asr.setdefault(group, {}).setdefault(sid, {})[n] = cer
            if i % 500 == 0 or i == len(jobs):
                asr_file.write_text(json.dumps(asr), encoding="utf-8")

    # summary: mean of the per-sentence best, and how it grows with the number of takes
    for group, by_sid in sorted(scores.items()):
        n_max = max(len(t) for t in by_sid.values())
        curve = []
        for k in (1, 5, 10, 20, 40, 80, 160, 320):
            if k > n_max:
                break
            best = [max((v for n, v in t.items() if int(n) < k and v is not None), default=0)
                    for t in by_sid.values()]
            curve.append(f"best of {k}: {statistics.mean(best):.1f}")
        print(f"{group}: {len(by_sid)} sentences;  " + ",  ".join(curve))


if __name__ == "__main__":
    main()
