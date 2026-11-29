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


def reference(voice: str) -> Path:
    """~10 s of `voice` (5 sentences with short gaps) -- Chatterbox clones from this."""
    path = REFS / f"{voice}.wav"
    if not path.exists():
        REFS.mkdir(parents=True, exist_ok=True)
        parts = []
        for sid in REF_SENTENCES:
            audio, sr = sf.read(CANDIDATES / f"{voice}@0.9" / f"{sid}.wav")
            parts += [audio, np.zeros(int(0.3 * sr))]
        sf.write(path, np.concatenate(parts), sr, subtype="PCM_16")
    return path


def take_params(group: str, sid: str, n: int) -> dict:
    rng = random.Random(f"cb/{group}/{sid}/{n}")
    return {"n": n, "ref": rng.choice(REF_VOICES[group]),
            "exaggeration": round(rng.uniform(0.3, 0.7), 2), "cfg_weight": round(rng.uniform(0.3, 0.7), 2),
            "temperature": round(rng.uniform(0.6, 0.9), 2), "seed": rng.randrange(2**31)}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--takes", type=int, default=20, help="takes per sentence and group (adds to existing)")
    p.add_argument("--only", nargs="*", help="sentence id prefixes")
    p.add_argument("--groups", nargs="*", default=["man", "woman"])
    p.add_argument("--part", default="0/1", help="k/m: do every m-th sentence starting at k (parallel runs)")
    a = p.parse_args()
    k_part, m_part = map(int, a.part.split("/"))

    import torch
    from chatterbox.tts import ChatterboxTTS
    model = ChatterboxTTS.from_pretrained(device="cuda" if torch.cuda.is_available() else "cpu")

    bank = sentences()
    ids = [sid for i, sid in enumerate(bank) if i % m_part == k_part
           and (not a.only or any(sid.startswith(o) for o in a.only))]
    for group in a.groups:
        for sid in ids:
            d = OUT / group / sid
            d.mkdir(parents=True, exist_ok=True)
            todo = [n for n in range(a.takes) if not (d / f"{n}.wav").exists()]
            for n in todo:
                prm = take_params(group, sid, n)
                torch.manual_seed(prm["seed"])
                wav = model.generate(bank[sid], audio_prompt_path=str(reference(prm["ref"])),
                                     exaggeration=prm["exaggeration"], cfg_weight=prm["cfg_weight"],
                                     temperature=prm["temperature"])
                audio = wav.squeeze(0).cpu().numpy()
                pad = np.zeros(int(0.25 * model.sr), dtype=audio.dtype)
                sf.write(d / f"{n}.wav", np.concatenate([pad, audio, pad]), model.sr, subtype="PCM_16")
                with open(d / "takes.jsonl", "a", encoding="utf-8") as f:
                    f.write(json.dumps(prm) + "\n")
            if todo:
                print(f"{group} {sid}: {len(todo)} takes", flush=True)


if __name__ == "__main__":
    main()
