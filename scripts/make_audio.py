"""Model readings of the practice sentences with Kokoro (offline neural TTS, Apache 2.0).

Runs in its own environment (kokoro-onnx doesn't support the app's dependencies / Python 3.14
officially) -- see README "Model readings". Two steps:

    .venv-tts/Scripts/python -m scripts.make_audio candidates am_michael af_heart ... --speed 0.9
        -> data/tts_candidates/<voice>@<speed>/<sentence id>.wav
    .venv/Scripts/python -m scripts.pick_voices
        -> scores every candidate with the app's own analysis, prints the ranking
        -> data/tts_candidates/scores.json (score of every candidate on every sentence)
    .venv-tts/Scripts/python -m scripts.make_audio export
        -> static/audio/<man|woman>/<sentence id>.mp3: per sentence, the best-scoring take among
           the am_* (man) or af_* (woman) candidates  (committed; the app just plays these)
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
OUT = ROOT / "static" / "audio"


def sentences() -> dict[str, str]:
    # parse the bank without importing the app (this environment lacks its dependencies)
    src = (ROOT / "app" / "sentences.py").read_text(encoding="utf-8")
    bank = eval(re.search(r"SENTENCES: dict\[str, list\[str\]\] = (\{.*?\n\})", src, re.S).group(1))  # noqa: S307
    return {f"{v}-{i}": s.replace("[", "").replace("]", "")
            for v, items in bank.items() for i, s in enumerate(items, start=1)}


def kokoro():
    from kokoro_onnx import Kokoro
    return Kokoro(str(MODEL / "kokoro-v1.0.onnx"), str(MODEL / "voices-v1.0.bin"))


def synth(k, text: str, voice: str, speed: float) -> tuple[np.ndarray, int]:
    audio, sr = k.create(text, voice=voice, speed=speed, lang="en-us")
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


def cmd_export(a) -> None:
    scores = json.loads((CANDIDATES / "scores.json").read_text(encoding="utf-8"))
    meta = {}
    for group, prefix in (("man", "am_"), ("woman", "af_")):
        d = OUT / group
        d.mkdir(parents=True, exist_ok=True)
        for old in d.glob("*.mp3"):
            old.unlink()
        pool = {name: sc for name, sc in scores.items() if name.startswith(prefix)}
        picked = {}
        for sid in sentences():
            name = max(pool, key=lambda n: pool[n].get(sid) or -1)
            audio, sr = sf.read(CANDIDATES / name / f"{sid}.wav")
            sf.write(d / f"{sid}.mp3", audio, sr, format="MP3")
            picked[sid] = {"take": name, "score": pool[name].get(sid)}
        meta[group] = picked
        mean = sum(p["score"] or 0 for p in picked.values()) / len(picked)
        print(f"{group}: {len(picked)} readings, mean score {mean:.1f} -> {d}")
    (OUT / "readings.json").write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")


def main() -> None:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("candidates")
    c.add_argument("voices", nargs="+")
    c.add_argument("--speed", type=float, default=1.0)
    sub.add_parser("export")
    a = p.parse_args()
    {"candidates": cmd_candidates, "export": cmd_export}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
