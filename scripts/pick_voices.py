"""Score every Kokoro candidate voice with the app's own analysis and rank them.

    python -m scripts.pick_voices [--only am_michael@0.9 ...]

Each candidate is a fresh player (af_* voices = adult female, am_* = adult male) who reads all
sentences through /api/analyze, interleaved by vowel so the length check gets its baseline early.
See scripts/make_audio.py for the whole workflow.
"""

import argparse
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CANDIDATES = ROOT / "data" / "tts_candidates"


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--only", nargs="*")
    p.add_argument("--detail", action="store_true", help="per-sentence scores")
    a = p.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    from fastapi.testclient import TestClient
    from app.main import app
    from app.players import LENGTH_HISTORY
    from app.sentences import _BANK

    by_round: dict[int, list[str]] = {}
    for sid in _BANK:
        by_round.setdefault(int(sid.split("-")[1]), []).append(sid)
    order = [sid for r in sorted(by_round) for sid in by_round[r]]

    c = TestClient(app)
    rows = []
    for d in sorted(CANDIDATES.iterdir()):
        if a.only and d.name not in a.only:
            continue
        sex = "female" if d.name.startswith("af_") else "male"
        history: dict[str, list[float]] = {}  # what the browser would keep
        res = {}
        for sid in order:
            f = d / f"{sid}.wav"
            if not f.exists():
                continue
            with open(f, "rb") as fh:
                r = c.post("/api/analyze", files={"audio": ("t.wav", fh, "audio/wav")},
                           data={"sentence_id": sid, "sex": sex, "age": "adult",
                                 "length_history": json.dumps(history)})
            res[sid] = r.json() if r.status_code == 200 else None
            if res[sid] and res[sid]["lengths"]:
                h = history.setdefault(res[sid]["vowel"], [])
                h.extend(res[sid]["lengths"])
                del h[:-LENGTH_HISTORY]
        ok = [b for b in res.values() if b]
        per_vowel = {}
        for b in ok:
            per_vowel.setdefault(b["vowel"], []).append(b["score"])
        lengths = [b["length"]["score"] for b in ok if b["length"] and "score" in b["length"]]
        row = {"name": d.name, "sex": sex, "n": len(ok), "failed": len(res) - len(ok),
               "total": statistics.mean(b["score"] for b in ok),
               "position": statistics.mean(b["position_score"] for b in ok),
               "length": statistics.mean(lengths) if lengths else float("nan"),
               "missing": sum(len(b["missing"]) for b in ok),
               "worst": min(per_vowel, key=lambda v: statistics.mean(per_vowel[v])),
               "per_vowel": {v: statistics.mean(s) for v, s in per_vowel.items()},
               "scores": {sid: b["score"] if b else None for sid, b in res.items()}}
        rows.append(row)
        print(f"{d.name:16} total {row['total']:5.1f}  position {row['position']:5.1f}  "
              f"length {row['length']:5.1f}  missing words {row['missing']}  failed {row['failed']}  "
              f"worst /{row['worst']}/ {row['per_vowel'][row['worst']]:.0f}", flush=True)
        if a.detail:
            for sid, b in res.items():
                print(f"   {sid:6} {b['score'] if b else 'FAILED'}")

    if not a.only:  # full run: keep per-sentence scores for `make_audio export`
        scores = {r["name"]: r["scores"] for r in rows}
        (CANDIDATES / "scores.json").write_text(json.dumps(scores, indent=1), encoding="utf-8")
        print(f"\nper-sentence scores -> {CANDIDATES / 'scores.json'}")

    for sex in ("male", "female"):
        best = sorted((r for r in rows if r["sex"] == sex), key=lambda r: -r["total"])
        if best:
            print(f"\nbest {sex}: " + ", ".join(f"{r['name']} {r['total']:.1f}" for r in best[:5]))
            b = best[0]
            print("   per vowel: " + "  ".join(f"{v} {s:.0f}" for v, s in sorted(b["per_vowel"].items())))


if __name__ == "__main__":
    main()
