"""End-to-end: wav2vec2 alignment + formants + scoring on the shipped model readings.

Slow (loads wav2vec2, ~20 s): skipped when VOWEL_COACH_FAST=1 or the model isn't cached.
These are regression tests: a change to alignment, measurement or scoring that moves the
readings' scores shows up here -- if it is intended, re-score readings.json (see README).
"""

import asyncio
import io
import json
import os
import unittest
from pathlib import Path

import parselmouth

from . import synth
from .test_api import upload
from .test_players import PlayerStore

ROOT = Path(__file__).resolve().parent.parent
AUDIO = ROOT / "static" / "audio"
# one or two sentences per vowel, both groups: covers glides (ey, ow, ay, aw, oy), r-colour (er), low scores
SAMPLE = ["i-1", "ih-2", "ey-1", "eh-3", "ae-4", "aa-1", "ao-2", "ow-1", "uh-2", "uw-3", "ah-5", "er-1",
          "ay-4", "aw-2", "oy-5"]  # + the wide diphthongs (their lowest-scoring readings included)


def _model_available() -> bool:
    if os.environ.get("VOWEL_COACH_FAST"):
        return False
    try:
        from app import aligner
        aligner.warm_up()
        return True
    except Exception:  # noqa: BLE001 -- not cached and offline
        return False


SLOW = unittest.skipUnless(_model_available(), "wav2vec2 not available (or VOWEL_COACH_FAST=1)")


@SLOW
class ShippedReadings(unittest.TestCase):
    def test_scores_match_readings_json(self):
        from app.main import score_take
        from app.sentences import get_sentence
        readings = json.loads((AUDIO / "readings.json").read_text(encoding="utf-8"))
        for group in ("man", "woman"):
            for sid in SAMPLE:
                with self.subTest(group=group, sid=sid):
                    r = score_take(parselmouth.Sound(str(AUDIO / group / f"{sid}.flac")),
                                   get_sentence(sid), group, None)
                    self.assertEqual(r["score"], readings[group][sid]["score"])
                    self.assertEqual(len(r["points"]) + len(r["missing"]),
                                     sum(1 for w in get_sentence(sid).words if w.vowel_span))

    def test_reading_endpoint(self):
        from app import main
        r = main.reading("ey-1", "man")
        self.assertTrue(r["points"])
        self.assertNotIn("lengths", r)
        self.assertIsNone(r["length"])
        self.assertTrue(all("f1_20" in p for p in r["points"]))  # diphthong: glide arrows
        self.assertIn("glide", r)


@SLOW
class Analyze(PlayerStore):
    def test_full_attempt(self):
        """A player 'reads' the model reading: scored like /api/reading, recorded, best kept."""
        from app import main
        pid = main.create_player(main.PlayerIn(name="Max", sex="male", age="adult"))["id"]
        wav = synth.wav_bytes(parselmouth.Sound(str(AUDIO / "man" / "aa-1.flac")).resample(16000))
        r = asyncio.run(main.analyze(upload(wav), "aa-1", pid))
        self.assertTrue(r["new_best"])
        self.assertTrue(r["new_sentence_best"])
        self.assertEqual(r["attempts"], 1)
        self.assertTrue(r["length"]["pending"])  # no other vowel practised yet
        self.assertAlmostEqual(r["score"], main.reading("aa-1", "man")["score"], delta=5)  # 16 kHz PCM
        self.assertEqual(main.players.recording_path(pid, "aa-1").read_bytes(), wav)

        r2 = asyncio.run(main.analyze(upload(wav), "aa-1", pid))
        self.assertEqual(r2["attempts"], 2)
        self.assertFalse(r2["new_sentence_best"])  # same score: the first recording stays

        # garbage that can't be read as the sentence is rejected, not scored
        noise = synth.wav_bytes(synth.sound(synth.silence(1.0)))
        try:
            r3 = asyncio.run(main.analyze(upload(noise), "aa-1", pid))
            self.assertLess(r3["score"], 20)
        except main.HTTPException as e:
            self.assertEqual(e.status_code, 422)


if __name__ == "__main__":
    unittest.main()
