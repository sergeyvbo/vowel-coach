"""Player profiles and per-vowel high scores, persisted to data/players.json, plus each player's
best recording of every sentence in data/recordings/<player id>/<sentence id>.wav."""

import json
import os
import shutil
import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .vowels import voice_for

DATA_FILE = Path(os.environ.get("VOWEL_COACH_DATA",
                                Path(__file__).resolve().parent.parent / "data" / "players.json"))
SEXES = ("male", "female")
AGES = ("adult", "kid")
MAX_NAME = 30
RECORDINGS_DIR = DATA_FILE.parent / "recordings"
LENGTH_HISTORY = 30  # per vowel: last N word lengths (log, rate-normalized) -- the player's length baseline

_lock = threading.Lock()


@dataclass
class VowelStats:
    best: int = 0
    attempts: int = 0
    best_at: str | None = None


@dataclass
class Player:
    id: str
    name: str
    sex: str
    age: str
    created: str
    stats: dict[str, VowelStats] = field(default_factory=dict)
    lengths: dict[str, list[float]] = field(default_factory=dict)
    # sentence id -> {"score", "at"}: best attempt at that exact sentence (its recording is kept)
    sentence_best: dict[str, dict] = field(default_factory=dict)

    @property
    def voice(self) -> str:
        return voice_for(self.sex, self.age)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["voice"] = self.voice
        return d


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _load() -> list[Player]:
    if not DATA_FILE.exists():
        return []
    raw = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    return [Player(**{**p, "stats": {v: VowelStats(**s) for v, s in p.get("stats", {}).items()}})
            for p in raw]


def _save(players: list[Player]) -> None:
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = DATA_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps([asdict(p) for p in players], ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, DATA_FILE)  # atomic: never leaves a half-written file


def validate(name: str, sex: str, age: str) -> str:
    name = " ".join(name.split())
    if not 1 <= len(name) <= MAX_NAME:
        raise ValueError(f"Name must be 1-{MAX_NAME} characters")
    if sex not in SEXES:
        raise ValueError(f"sex must be one of {SEXES}")
    if age not in AGES:
        raise ValueError(f"age must be one of {AGES}")
    return name


def list_players() -> list[Player]:
    with _lock:
        return _load()


def get_player(player_id: str) -> Player:
    for p in list_players():
        if p.id == player_id:
            return p
    raise KeyError(player_id)


def create_player(name: str, sex: str, age: str) -> Player:
    name = validate(name, sex, age)
    with _lock:
        players = _load()
        if any(p.name.casefold() == name.casefold() for p in players):
            raise ValueError(f"A player named {name!r} already exists")
        player = Player(uuid.uuid4().hex[:8], name, sex, age, _now())
        players.append(player)
        _save(players)
        return player


def update_player(player_id: str, name: str, sex: str, age: str) -> Player:
    name = validate(name, sex, age)
    with _lock:
        players = _load()
        player = next((p for p in players if p.id == player_id), None)
        if player is None:
            raise KeyError(player_id)
        if any(p.id != player_id and p.name.casefold() == name.casefold() for p in players):
            raise ValueError(f"A player named {name!r} already exists")
        player.name, player.sex, player.age = name, sex, age
        _save(players)
        return player


def delete_player(player_id: str) -> None:
    with _lock:
        players = _load()
        remaining = [p for p in players if p.id != player_id]
        if len(remaining) == len(players):
            raise KeyError(player_id)
        _save(remaining)
    shutil.rmtree(RECORDINGS_DIR / player_id, ignore_errors=True)


def record_score(player_id: str, vowel: str, score: int, lengths: list[float] | None = None,
                 sentence_id: str | None = None, wav: bytes | None = None) -> tuple[VowelStats, bool, bool]:
    """Count the attempt and remember its word lengths. If it beats the player's best score on this
    sentence, its recording replaces the previous best one. Returns (vowel stats, new vowel best,
    new sentence best)."""
    with _lock:
        players = _load()
        player = next((p for p in players if p.id == player_id), None)
        if player is None:
            raise KeyError(player_id)
        st = player.stats.setdefault(vowel, VowelStats())
        st.attempts += 1
        new_best = score > st.best
        if new_best:
            st.best, st.best_at = score, _now()
        if lengths:
            hist = player.lengths.setdefault(vowel, [])
            hist.extend(round(x, 4) for x in lengths)
            del hist[:-LENGTH_HISTORY]
        new_sentence_best = False
        if sentence_id and wav:
            prev = player.sentence_best.get(sentence_id)
            if prev is None or score > prev["score"]:
                _write_recording(player_id, sentence_id, wav)  # overwrites (= deletes) the old best
                player.sentence_best[sentence_id] = {"score": score, "at": _now()}
                new_sentence_best = True
        _save(players)
        return st, new_best, new_sentence_best


def recording_path(player_id: str, sentence_id: str) -> Path:
    return RECORDINGS_DIR / player_id / f"{sentence_id}.wav"


def _write_recording(player_id: str, sentence_id: str, wav: bytes) -> None:
    path = recording_path(player_id, sentence_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(wav)
    os.replace(tmp, path)  # atomic: the old best stays intact until the new one is complete


def merge_players(incoming: list[dict]) -> int:
    """Fold in players a browser kept in localStorage (the short-lived browser-storage version).
    Same id: keep the higher best / attempt count per vowel, and the length history of whichever
    side had more attempts. Unknown id: add the player (name suffixed if it clashes).
    Returns the number of players changed or added."""
    changed = 0
    with _lock:
        players = _load()
        by_id = {p.id: p for p in players}
        for raw in incoming:
            if not isinstance(raw, dict) or not isinstance(raw.get("id"), str):
                continue
            stats = {v: VowelStats(int(s.get("best", 0)), int(s.get("attempts", 0)), s.get("best_at"))
                     for v, s in (raw.get("stats") or {}).items() if isinstance(s, dict)}
            lengths = {v: [float(x) for x in xs][-LENGTH_HISTORY:]
                       for v, xs in (raw.get("lengths") or {}).items() if isinstance(xs, list)}
            p = by_id.get(raw["id"])
            before = asdict(p) if p else None
            if p is None:
                try:
                    name = validate(str(raw.get("name", "")), raw.get("sex", ""), raw.get("age", ""))
                except ValueError:
                    continue
                taken = {q.name.casefold() for q in players}
                base, n = name[:MAX_NAME - 4], 2
                while name.casefold() in taken:
                    name, n = f"{base} ({n})", n + 1
                p = Player(raw["id"], name, raw["sex"], raw["age"], str(raw.get("created") or _now()))
                players.append(p)
                by_id[p.id] = p
            for v, s in stats.items():
                mine = p.stats.setdefault(v, VowelStats())
                if s.attempts > mine.attempts and v in lengths:
                    p.lengths[v] = lengths[v]
                if s.best > mine.best:
                    mine.best, mine.best_at = s.best, s.best_at
                mine.attempts = max(mine.attempts, s.attempts)
            changed += before is None or asdict(p) != before
        if changed:
            _save(players)
    return changed
