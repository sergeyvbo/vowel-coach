import functools
import math
import os
import statistics
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import parselmouth

from . import aligner, audio, contrast, formants, players, reduction, scoring, settings, voicing, vowelmap
from .sentences import get_sentence, pick_sentence
from .vowels import MAX_FORMANT_HZ, PLAUSIBLE_HZ, get_targets, plausible

STATIC = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def lifespan(_app):
    # load wav2vec2 in the background so the first analysis isn't slow
    threading.Thread(target=aligner.warm_up, daemon=True).start()
    yield


app = FastAPI(title="Vowel Coach", lifespan=lifespan)

# the page can also be served from GitHub Pages and call this server through a tunnel;
# VOWEL_COACH_ORIGINS (comma-separated) overrides which sites may do that
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("VOWEL_COACH_ORIGINS", "https://sergeyvbo.github.io").split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def revalidate_app_files(request, call_next):
    """The page, scripts and styles: browsers must check for a newer version before using a cached copy
    (otherwise, after an update, a cached live.js can run against a new app.js)."""
    response = await call_next(request)
    path = request.url.path
    if path == "/" or path.endswith((".html", ".js", ".css")):
        response.headers["Cache-Control"] = "no-cache"
    return response


# ---------- reference data ----------

@app.get("/api/vowels")
def vowels(voice: str = "man"):
    try:
        targets = get_targets(voice)
        lo1, hi1, lo2, hi2 = PLAUSIBLE_HZ[voice]
        limits = {"f1": [lo1, hi1], "f2": [lo2, hi2]}  # the chart never zooms out beyond these
        level = settings.strictness()
        # max_formant: the Praat ceiling, for the live chart's in-browser tracker (static/live.js)
        return [{**t.to_dict(), "ellipse_z": scoring.GREEN_MAX_Z, "limits": limits, "strictness": level,
                 "max_formant": MAX_FORMANT_HZ[voice]}
                for t in targets]
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/pairs")
def pairs():
    """The minimal pairs to practise (app/contrast.py PAIRS with word lists in app/sentences.py)."""
    return contrast.pair_list()


@app.get("/api/sentence")
def sentence(vowel: str, exclude: str | None = None):
    try:
        return pick_sentence(vowel, exclude).to_dict()
    except KeyError:
        raise HTTPException(404, f"No sentences for vowel {vowel!r}")


# ---------- settings ----------

class SettingsIn(BaseModel):
    strictness: str


@app.get("/api/settings")
def get_settings():
    return {**settings.get(), "levels": list(settings.STRICTNESS)}


@app.put("/api/settings")
def put_settings(body: SettingsIn):
    """App-wide: changes every player's targets (scores and bests are kept per level)."""
    try:
        return {**settings.set_strictness(body.strictness), "levels": list(settings.STRICTNESS)}
    except ValueError as e:
        raise HTTPException(400, str(e))


# ---------- players ----------

class PlayerIn(BaseModel):
    name: str
    sex: str
    age: str


@app.get("/api/players")
def list_players():
    return [p.to_dict() for p in players.list_players()]


@app.post("/api/players", status_code=201)
def create_player(body: PlayerIn):
    try:
        return players.create_player(body.name, body.sex, body.age).to_dict()
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/players/merge")
def merge_players(body: list[dict]):
    """One-time upload of players a browser stored locally (see static/app.js loadPlayers)."""
    return {"changed": players.merge_players(body)}


@app.put("/api/players/{player_id}")
def update_player(player_id: str, body: PlayerIn):
    try:
        return players.update_player(player_id, body.name, body.sex, body.age).to_dict()
    except KeyError:
        raise HTTPException(404, "Unknown player")
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.delete("/api/players/{player_id}", status_code=204)
def delete_player(player_id: str):
    try:
        players.delete_player(player_id)
    except KeyError:
        raise HTTPException(404, "Unknown player")


# ---------- analysis ----------

PAIR_WEIGHT = 0.5  # minimal pairs: share of the score from the contrast (the rest: the words' positions)


def score_take(sound, sent, voice: str, length_history: dict[str, list[float]] | None) -> dict:
    """Score one reading of `sent`. length_history = the reader's earlier vowel lengths (None: no
    length check). A minimal-pair list (sent.pair) scores each word against its own vowel, adds the
    contrast between its two vowels and has no length check. Raises ValueError if it can't be aligned."""
    level = settings.strictness()  # read once: a switch mid-analysis must not mix two levels
    targets = {t.id: t for t in get_targets(voice, level)}
    alignment = aligner.align(audio.to_16k(sound), sent, sent.reduced)
    segments = alignment.segments

    # speaking rate: time per syllable outside the scored vowels (so a sentence full of long
    # vowels doesn't inflate its own yardstick)
    # vowel length: the aligner's rough interval tightened to the loud vowel nucleus
    nuclei = [formants.refine_bounds(sound, seg.start, seg.end, scoring.LENGTH_REFINE_DB) for seg in segments]
    durs = [b - a for a, b in nuclei]
    rate = (alignment.speech_sec - sum(durs)) / sent.syllables
    last_word = len(sent.words) - 1

    points, missing, lengths, coda_words = [], [], [], []
    for seg, dur, (n0, n1) in zip(segments, durs, nuclei):
        target = targets[sent.words[seg.word_index].vowel]
        # glide ends: the aligner's interval trimmed to the loud nucleus -- trimmed only, since growing it
        # reaches into loud neighbours (/r/ of "gray"): on 360 TTS takes of /eɪ oʊ/ wrong-way arrows
        # 9.7% -> 8.4% and glide score 83 -> 85 (growing: 17%, 77)
        g0, g1 = max(seg.start, n0), min(seg.end, n1)
        m = formants.measure_full(sound, seg.start, seg.end, MAX_FORMANT_HZ[voice],
                                  (g0, g1) if g1 > g0 else None)
        # implausible F1/F2 = a tracking error (e.g. F2 taken for F1), not a vowel: count as unmeasured
        if m is None or seg.confidence < scoring.MIN_CONFIDENCE or not plausible(m.f1, m.f2, voice):
            missing.append({"word": seg.word, "word_index": seg.word_index})
            continue
        glide = m.glide
        if glide and not (plausible(m.f1_20, m.f2_20, voice) and plausible(m.f1_80, m.f2_80, voice)):
            glide = None
        z = scoring.z_distance(m.f1, m.f2, target)
        pos_score = scoring.score(z)
        extra = scoring.glide_check(glide, target) or scoring.rhotic_check(m.f3, target)
        counted = extra and extra.get("scored", True)
        word_score = round((pos_score + extra["score"]) / 2) if counted else pos_score
        hint = scoring.hint(m.f1, m.f2, target)
        if extra and extra["color"] != "green":
            hint = extra["hint"] if hint == "On target." else f"{hint} {extra['hint']}"
        p = {
            "word": seg.word, "word_index": seg.word_index, "vowel": target.id,
            "f1": round(m.f1), "f2": round(m.f2),
            "start": round(seg.start, 3), "end": round(seg.end, 3),
            "z": round(z, 2), "color": scoring.color(z), "position_score": pos_score,
            "score": word_score, "hint": hint, "confidence": round(seg.confidence, 2),
            "length_ms": round(1000 * dur),
        }
        if target.glide and glide:
            p.update(f1_20=round(m.f1_20), f2_20=round(m.f2_20), f1_80=round(m.f1_80), f2_80=round(m.f2_80))
        if extra:
            p["glide" if target.glide else "rhotic"] = extra
        points.append(p)
        # phrase-final words are lengthened by everyone; leave them out of the length check
        if seg.word_index != last_word and rate > 0.02 and not sent.pair:
            lengths.append(scoring.word_log_length(dur, rate,
                                                   sent.words[seg.word_index].voiceless_after))
            coda = sent.codas.get(seg.word_index)
            if coda and dur > 0:  # app/voicing.py: before a voiced vs a voiceless consonant
                coda_words.append({"word": seg.word, "vowel": target.id, "coda": coda,
                                   "log_len": math.log(dur / rate)})

    quality = sum(p["score"] for p in points) / len(segments) if segments else 0
    length = None
    if lengths and length_history is not None:
        target = targets[sent.vowel]
        base = scoring.length_baseline(length_history, targets, sent.vowel)
        if base:
            length = {**scoring.length_check(lengths, base[0], target), "baseline_vowels": base[1]}
        else:
            length = {"pending": True, "hint": "Length check unlocks after you practise one more vowel."}
    total = round((1 - scoring.LENGTH_WEIGHT) * quality + scoring.LENGTH_WEIGHT * length["score"]
                  if length and "score" in length else quality)
    pair = None
    if sent.pair:  # minimal pairs: half the words' positions, half how far apart the two vowels are
        a, b = sent.pair
        pair = contrast.take_check(points, sent.word_pairs, a, b, targets[a], targets[b])
        total = round((1 - PAIR_WEIGHT) * quality + PAIR_WEIGHT * (pair["score"] if pair else 0))

    red = reduction.check(sound, alignment, sent, voice)
    if red and red["scored"]:
        total = round((1 - reduction.REDUCTION_WEIGHT) * total + reduction.REDUCTION_WEIGHT * red["score"])

    summary = {}
    for key in ("glide", "rhotic"):
        checks = [p[key] for p in points if key in p]
        if checks:
            sc = round(statistics.mean(c["score"] for c in checks))
            summary[key] = {"score": sc, "color": scoring.color_of_score(sc),
                            "scored": checks[0].get("scored", True),
                            "hint": min(checks, key=lambda c: c["score"])["hint"]}
    return {"sentence_id": sent.id, "vowel": sent.vowel, "score": total, "strictness": level, "contrast": pair,
            "position_score": round(sum(p["position_score"] for p in points) / len(segments)) if segments else 0,
            "length": length, **summary, "reduction": red, "voicing": voicing.sentence_check(coda_words),
            "points": points, "missing": missing, "lengths": lengths,
            "coda_words": coda_words}


@app.post("/api/analyze")
async def analyze(audio_file: UploadFile = File(..., alias="audio"),
                  sentence_id: str = Form(...),
                  player_id: str = Form(...)):
    try:
        player = players.get_player(player_id)
    except KeyError:
        raise HTTPException(404, "Unknown player")
    try:
        sent = get_sentence(sentence_id)
    except KeyError:
        raise HTTPException(404, "Unknown sentence")
    wav = await audio_file.read()
    try:
        sound = audio.load_wav(wav)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, f"Could not read audio: {e}")
    if sound.duration < 0.5:
        raise HTTPException(400, "Recording is too short")
    try:
        r = score_take(sound, sent, player.voice, player.lengths)
    except ValueError as e:
        raise HTTPException(422, str(e))
    stats, new_best, new_sentence_best = players.record_score(
        player.id, sent.vowel, r["score"], r.pop("lengths"), sent.id, wav, r["strictness"],
        {v: [(p["f1"], p["f2"]) for p in r["points"] if p["vowel"] == v] for v in {p["vowel"] for p in r["points"]}},
        r.pop("coda_words"))
    return {**r, "player_id": player.id, "best": stats.best, "attempts": stats.attempts,
            "new_best": new_best, "new_sentence_best": new_sentence_best,
            "sentence_best": players.get_player(player.id).board(r["strictness"]).sentence_best.get(sent.id)}


@app.get("/api/players/{player_id}/contrasts")
def player_contrasts(player_id: str):
    """Does the player keep commonly confused vowels apart? From their own recent words (app/contrast.py)."""
    try:
        p = players.get_player(player_id)
    except KeyError:
        raise HTTPException(404, "Unknown player")
    rows = contrast.player_contrasts(p.formants, p.voice)
    if voicing.NORMS:
        rows.append(voicing.player_row(p.voicing))
    return rows


@app.get("/api/players/{player_id}/vowel-map")
def player_vowel_map(player_id: str):
    """Where the player's vowels sit on average vs. the native targets (app/vowelmap.py)."""
    try:
        p = players.get_player(player_id)
    except KeyError:
        raise HTTPException(404, "Unknown player")
    return vowelmap.player_map(p.formants, p.voice)


@app.get("/api/players/{player_id}/recordings/{sentence_id}")
def best_recording(player_id: str, sentence_id: str):
    """The player's best-scoring recording of this sentence (the ▶ My best button)."""
    try:
        players.get_player(player_id)
        get_sentence(sentence_id)  # known ids only: nothing else can reach the file system
    except KeyError:
        raise HTTPException(404, "Unknown player or sentence")
    path = players.recording_path(player_id, sentence_id)
    if not path.exists():
        raise HTTPException(404, "No recording yet")
    return FileResponse(path, media_type="audio/wav", headers={"Cache-Control": "no-cache"})


@app.get("/api/reading")
def reading(sentence_id: str, voice: str = "man"):
    """How the model reading (static/audio, the ▶ Listen button) scores against `voice`'s targets.
    No length check: that needs the reader's other vowels. Not recorded anywhere."""
    if voice not in MAX_FORMANT_HZ:
        raise HTTPException(400, "Unknown voice")
    try:
        sent = get_sentence(sentence_id)
    except KeyError:
        raise HTTPException(404, "Unknown sentence")
    path = STATIC / "audio" / ("man" if voice == "man" else "woman") / f"{sentence_id}.flac"
    if not path.exists():
        raise HTTPException(404, "No model reading for this sentence")
    return _reading_cached(sentence_id, voice, path.stat().st_mtime_ns, settings.strictness())


@functools.lru_cache(maxsize=1024)
def _reading_cached(sentence_id: str, voice: str, _mtime: int, _strictness: str) -> dict:
    sent = get_sentence(sentence_id)
    path = STATIC / "audio" / ("man" if voice == "man" else "woman") / f"{sentence_id}.flac"
    try:
        r = score_take(parselmouth.Sound(str(path)), sent, voice, None)
    except ValueError as e:
        raise HTTPException(422, str(e))
    r.pop("lengths")
    r.pop("coda_words")
    return r


app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")
