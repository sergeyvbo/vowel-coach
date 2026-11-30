"""Best-of-N reading takes with Chatterbox (Resemble AI, MIT) on the GPU -- see scripts/make_audio.py.

Runs in its own environment (.venv-chatterbox, see requirements-chatterbox.txt). Each take clones a
reference voice (~10 s of a Kokoro voice reading other practice sentences) with random style
settings; Chatterbox samples, so every take differs.

    .venv-chatterbox/Scripts/python -m scripts.chatterbox_takes --takes 20
        -> data/tts_search_cb/<man|woman>/<sentence id>/<n>.wav (+ takes.jsonl)
    .venv/Scripts/python -m scripts.score_takes --dir data/tts_search_cb
"""

import argparse
import json
import os
import random
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_audio import CANDIDATES, ROOT, sentences  # noqa: E402

OUT = ROOT / "data" / "tts_search_cb"
REFS = ROOT / "data" / "tts_refs"
# reference voices (Kokoro candidates at speed 0.9) and the sentences stitched into each reference
# (a 4-take pilot over all sentences also tried am_echo, am_michael, af_sky, af_heart: 5-15 points
#  lower per take; exaggeration / cfg_weight / temperature made < 3 points of difference)
REF_VOICES = {"man": ["am_puck", "am_adam"],
              "woman": ["af_sarah", "af_nova"]}
REF_SENTENCES = ["ae-1", "i-1", "ow-1", "er-1", "eh-2"]


def _best_cb_reference(group: str, path: Path, k: int = 5) -> None:
    """Reference stitched from the group's top-scoring Chatterbox takes (one per sentence, all cloned
    from the same Kokoro voice so the reference is one consistent voice): bootstrapping from the
    clearest articulation found so far."""
    scores = json.loads((OUT / "scores.json").read_text(encoding="utf-8"))[group]
    by_ref: dict[str, list] = {}
    for sid, takes in scores.items():
        prms = {json.loads(x)["n"]: json.loads(x)
                for x in (OUT / group / sid / "takes.jsonl").read_text(encoding="utf-8").splitlines()}
        for n, sc in takes.items():
            prm = prms.get(int(n))
            if sc is not None and prm and not prm["ref"].startswith("cbbest"):
                by_ref.setdefault(prm["ref"], []).append((sc, sid, n))
    best = {}
    for ref, rows in by_ref.items():
        top = {}
        for sc, sid, n in sorted(rows, reverse=True):
            top.setdefault(sid, (sc, n))
        best[ref] = sorted(((sc, sid, n) for sid, (sc, n) in top.items()), reverse=True)[:k]
    ref = max(best, key=lambda r: sum(sc for sc, _, _ in best[r]))
    parts, sr = [], None
    for sc, sid, n in best[ref]:
        audio, sr = sf.read(OUT / group / sid / f"{n}.wav")
        parts += [audio, np.zeros(int(0.3 * sr))]
    sf.write(path, np.concatenate(parts), sr, subtype="PCM_16")
    print(f"reference {path.name}: {ref} takes {[f'{sid}#{n}={sc}' for sc, sid, n in best[ref]]}", flush=True)


def reference(voice: str) -> Path:
    """~10 s of `voice` (5 sentences with short gaps) -- Chatterbox clones from this.
    "cbbest_<group>": see _best_cb_reference."""
    path = REFS / f"{voice}.wav"
    if voice.startswith("cbbest_") and not path.exists():
        REFS.mkdir(parents=True, exist_ok=True)
        _best_cb_reference(voice.split("_", 1)[1], path)
    if not path.exists():
        REFS.mkdir(parents=True, exist_ok=True)
        parts = []
        for sid in REF_SENTENCES:
            audio, sr = sf.read(CANDIDATES / f"{voice}@0.9" / f"{sid}.wav")
            parts += [audio, np.zeros(int(0.3 * sr))]
        sf.write(path, np.concatenate(parts), sr, subtype="PCM_16")
    return path


def take_params(group: str, sid: str, n: int, refs: list[str] | None = None) -> dict:
    rng = random.Random(f"cb/{group}/{sid}/{n}")
    return {"n": n, "ref": rng.choice(refs or REF_VOICES[group]),
            "exaggeration": round(rng.uniform(0.25, 0.8), 2), "cfg_weight": round(rng.uniform(0.2, 0.7), 2),
            "temperature": round(rng.uniform(0.6, 0.9), 2), "seed": rng.randrange(2**31)}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--takes", type=int, default=20, help="takes per sentence and group (adds to existing)")
    p.add_argument("--only", nargs="*", help="sentence id prefixes")
    p.add_argument("--groups", nargs="*", default=["man", "woman"])
    p.add_argument("--part", default="0/1", help="k/m: do every m-th take starting at k (parallel runs)")
    p.add_argument("--below", type=float, help="only sentences whose shipped reading (static/audio/readings.json) "
                                               "scores below this, per group")
    p.add_argument("--refs", nargs="*", help="reference voices to draw from instead of REF_VOICES "
                                             "({kokoro} = those, {group} = man|woman), e.g. {kokoro} cbbest_{group}")
    a = p.parse_args()
    k_part, m_part = map(int, a.part.split("/"))

    import torch
    from chatterbox.tts import ChatterboxTTS
    model = ChatterboxTTS.from_pretrained(device="cuda" if torch.cuda.is_available() else "cpu")

    bank = sentences()
    shipped = json.loads((ROOT / "static" / "audio" / "readings.json").read_text(encoding="utf-8"))
    for group in a.groups:
        refs = None
        if a.refs:  # "{kokoro}" = this group's REF_VOICES, "{group}" = man / woman
            refs = [v for r in a.refs
                    for v in (REF_VOICES[group] if r == "{kokoro}" else [r.replace("{group}", group)])]
            if missing := [r for r in refs if not (REFS / f"{r}.wav").exists()
                           and not r.startswith("cbbest_") and not (CANDIDATES / f"{r}@0.9").exists()]:
                raise SystemExit(f"unknown reference voices: {missing}")
        ids = [sid for sid in bank
               if (not a.only or any(sid.startswith(o) for o in a.only))
               and (a.below is None or shipped[group][sid]["score"] < a.below)]
        for sid in ids:
            d = OUT / group / sid
            d.mkdir(parents=True, exist_ok=True)
            # parallel runs split the takes (n % m == k), so every run has the same amount of work
            todo = [n for n in range(a.takes) if n % m_part == k_part and not (d / f"{n}.wav").exists()]
            for n in todo:
                prm = take_params(group, sid, n, refs)
                torch.manual_seed(prm["seed"])
                wav = model.generate(bank[sid], audio_prompt_path=str(reference(prm["ref"])),
                                     exaggeration=prm["exaggeration"], cfg_weight=prm["cfg_weight"],
                                     temperature=prm["temperature"])
                audio = wav.squeeze(0).cpu().numpy()
                pad = np.zeros(int(0.25 * model.sr), dtype=audio.dtype)
                tmp = d / f"{n}.part"  # renamed when complete: a killed run never leaves a half-written take
                sf.write(tmp, np.concatenate([pad, audio, pad]), model.sr, format="WAV", subtype="PCM_16")
                os.replace(tmp, d / f"{n}.wav")
                with open(d / "takes.jsonl", "a", encoding="utf-8") as f:
                    f.write(json.dumps(prm) + "\n")
            if todo:
                print(f"{group} {sid}: {len(todo)} takes", flush=True)


if __name__ == "__main__":
    main()
