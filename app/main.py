import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import aligner, audio, formants, players, scoring
from .sentences import get_sentence, pick_sentence
from .vowels import MAX_FORMANT_HZ, get_target, get_targets

STATIC = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def lifespan(_app):
    # load wav2vec2 in the background so the first analysis isn't slow
    threading.Thread(target=aligner.warm_up, daemon=True).start()
    yield


app = FastAPI(title="Vowel Coach", lifespan=lifespan)


# ---------- reference data ----------

@app.get("/api/vowels")
def vowels(voice: str = "man"):
    try:
        return [{**t.to_dict(), "ellipse_z": scoring.GREEN_MAX_Z} for t in get_targets(voice)]
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/sentence")
def sentence(vowel: str, exclude: str | None = None):
    try:
        return pick_sentence(vowel, exclude).to_dict()
    except KeyError:
        raise HTTPException(404, f"No sentences for vowel {vowel!r}")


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
    voice = player.voice
    target = get_target(sent.vowel, voice)

    try:
        sound = audio.load_wav(await audio_file.read())
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, f"Could not read audio: {e}")
    if sound.duration < 0.5:
        raise HTTPException(400, "Recording is too short")

    try:
        segments = aligner.align_vowels(audio.to_16k(sound), sent)
    except ValueError as e:
        raise HTTPException(422, str(e))

    points, missing = [], []
    for seg in segments:
        fm = formants.measure(sound, seg.start, seg.end, MAX_FORMANT_HZ[voice])
        if fm is None or seg.confidence < scoring.MIN_CONFIDENCE:
            missing.append({"word": seg.word, "word_index": seg.word_index})
            continue
        f1, f2 = fm
        z = scoring.z_distance(f1, f2, target)
        points.append({
            "word": seg.word, "word_index": seg.word_index,
            "f1": round(f1), "f2": round(f2),
            "start": round(seg.start, 3), "end": round(seg.end, 3),
            "z": round(z, 2), "color": scoring.color(z), "score": scoring.score(z),
            "hint": scoring.hint(f1, f2, target),
            "confidence": round(seg.confidence, 2),
        })

    total = round(sum(p["score"] for p in points) / len(segments)) if segments else 0
    stats, new_best = players.record_score(player.id, sent.vowel, total)
    return {"sentence_id": sent.id, "vowel": sent.vowel, "score": total,
            "points": points, "missing": missing, "target": target.to_dict(),
            "player_id": player.id, "best": stats.best, "attempts": stats.attempts,
            "new_best": new_best}


app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")
