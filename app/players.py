"""Players now live in the browser (localStorage), so the server is stateless and can run on hosts
without persistent disk (Hugging Face Spaces). This module only exposes players saved by older
versions in data/players.json, so the browser can import them once."""

import json
import os
from pathlib import Path

DATA_FILE = Path(os.environ.get("VOWEL_COACH_DATA",
                                Path(__file__).resolve().parent.parent / "data" / "players.json"))
SEXES = ("male", "female")
AGES = ("adult", "kid")
LENGTH_HISTORY = 30  # per vowel: last N word lengths the browser keeps (mirrored in static/app.js)
MAX_HISTORY_VOWELS = 20


def legacy_players() -> list[dict]:
    if not DATA_FILE.exists():
        return []
    try:
        return json.loads(DATA_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def parse_history(raw: str | None) -> dict[str, list[float]]:
    """Length history sent by the browser: {vowel: [log lengths]}. Malformed input -> empty."""
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    out = {}
    for v, xs in list(data.items())[:MAX_HISTORY_VOWELS]:
        if isinstance(v, str) and isinstance(xs, list):
            vals = [float(x) for x in xs[-LENGTH_HISTORY:] if isinstance(x, (int, float)) and abs(x) < 50]
            if vals:
                out[v] = vals
    return out
