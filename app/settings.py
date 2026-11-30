"""App-wide settings, persisted to data/settings.json (next to players.json).

strictness: how wide each vowel's target is (app/sentence_targets.json "spread", see
scripts/calibrate_sentences.py). Held-out native readers / vowel substitutions, mean score per word:
lenient 86 / 57, balanced 73 / 36, strict 65 / 27. Scores and bests are kept per level.
"""

import json
import os
import threading
from pathlib import Path

STRICTNESS = ("lenient", "balanced", "strict")
DEFAULTS = {"strictness": "balanced"}

_FILE = Path(os.environ.get("VOWEL_COACH_DATA",
                            Path(__file__).resolve().parent.parent / "data" / "players.json")).parent / "settings.json"
_lock = threading.Lock()
_cache: dict | None = None


def _load() -> dict:
    global _cache
    if _cache is None:
        try:
            raw = json.loads(_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = {}
        _cache = {**DEFAULTS, **{k: v for k, v in raw.items() if k in DEFAULTS}}
        if _cache["strictness"] not in STRICTNESS:
            _cache["strictness"] = DEFAULTS["strictness"]
    return _cache


def get() -> dict:
    with _lock:
        return dict(_load())


def strictness() -> str:
    return get()["strictness"]


def set_strictness(level: str) -> dict:
    if level not in STRICTNESS:
        raise ValueError(f"strictness must be one of {STRICTNESS}")
    with _lock:
        s = _load()
        s["strictness"] = level
        _FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(s, indent=2), encoding="utf-8")
        os.replace(tmp, _FILE)
        return dict(s)
