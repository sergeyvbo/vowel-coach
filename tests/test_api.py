"""API handlers, called directly (no HTTP client needed). Nothing here loads wav2vec2."""

import asyncio
import io
import json
import shutil
import unittest
from pathlib import Path

from fastapi import HTTPException
from starlette.datastructures import UploadFile

from app import main
from app.sentences import PAIR_SENTENCES, SENTENCES

from . import synth
from .test_players import PlayerStore

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"


def upload(data: bytes) -> UploadFile:
    return UploadFile(io.BytesIO(data), filename="take.wav")


def status(fn, *args, **kw) -> int:
    try:
        fn(*args, **kw)
    except HTTPException as e:
        return e.status_code
    return 200


class Reference(unittest.TestCase):
    def test_vowels(self):
        vs = main.vowels("woman")
        self.assertEqual(len(vs), 15)
        self.assertEqual(vs[0]["limits"]["f1"], [220.0, 1250.0])
        self.assertEqual(vs[0]["max_formant"], 5750.0)  # the live chart tracks with the server's ceiling
        self.assertEqual(status(main.vowels, "robot"), 400)

    def test_pairs(self):
        ps = main.pairs()
        self.assertEqual(ps[0], {"id": "i-ih", "a": "i", "b": "ih", "examples": ("sheep", "ship")})
        s = main.sentence("i-ih")
        self.assertEqual(s["pair"], ["i", "ih"])
        self.assertEqual({w["vowel"] for w in s["words"] if w["target"]}, {"i", "ih"})

    def test_sentence(self):
        s = main.sentence("ae", "ae-1")
        self.assertEqual(s["vowel"], "ae")
        self.assertNotEqual(s["id"], "ae-1")
        self.assertTrue(any(w["target"] for w in s["words"]))
        self.assertEqual(status(main.sentence, "xx"), 404)

    def test_reading_rejects_bad_input(self):
        self.assertEqual(status(main.reading, "ae-1", "robot"), 400)
        self.assertEqual(status(main.reading, "zz-9", "man"), 404)


class Settings(PlayerStore):
    def test_get_and_switch(self):
        self.assertEqual(main.get_settings()["strictness"], "balanced")
        self.assertEqual(main.get_settings()["levels"], ["lenient", "balanced", "strict"])
        self.assertEqual(main.put_settings(main.SettingsIn(strictness="strict"))["strictness"], "strict")
        self.assertEqual(main.vowels("man")[0]["strictness"], "strict")
        self.assertEqual(status(main.put_settings, main.SettingsIn(strictness="harsh")), 400)
        self.assertEqual(main.get_settings()["strictness"], "strict")


class Players(PlayerStore):
    def test_crud(self):
        p = main.create_player(main.PlayerIn(name="Ann", sex="female", age="adult"))
        self.assertEqual(p["voice"], "woman")
        self.assertEqual(status(main.create_player, main.PlayerIn(name="ann", sex="male", age="adult")), 400)
        self.assertEqual(main.update_player(p["id"], main.PlayerIn(name="Ann", sex="male", age="kid"))["voice"],
                         "child")
        self.assertEqual(status(main.update_player, "nope", main.PlayerIn(name="X", sex="male", age="adult")), 404)
        self.assertEqual([q["id"] for q in main.list_players()], [p["id"]])
        main.delete_player(p["id"])
        self.assertEqual(status(main.delete_player, p["id"]), 404)

    def test_best_recording(self):
        pid = main.create_player(main.PlayerIn(name="Max", sex="male", age="adult"))["id"]
        self.assertEqual(status(main.best_recording, pid, "ae-1"), 404)              # none yet
        self.assertEqual(status(main.best_recording, "nope", "ae-1"), 404)           # unknown player
        self.assertEqual(status(main.best_recording, pid, "../../players"), 404)     # not a sentence id
        main.players.record_score(pid, "ae", 50, None, "ae-1", b"RIFF")
        r = main.best_recording(pid, "ae-1")
        self.assertEqual(Path(r.path), main.players.recording_path(pid, "ae-1"))
        self.assertEqual(r.media_type, "audio/wav")

    def test_analyze_rejects_bad_requests(self):
        pid = main.create_player(main.PlayerIn(name="Max", sex="male", age="adult"))["id"]
        good = synth.wav_bytes(synth.sound(synth.steady(700, 1700, dur=1.0)))
        short = synth.wav_bytes(synth.sound(synth.steady(700, 1700, dur=0.3)))

        def call(data, sid="ae-1", player=pid):
            try:
                asyncio.run(main.analyze(upload(data), sid, player))
            except HTTPException as e:
                return e.status_code
            return 200

        self.assertEqual(call(good, player="nope"), 404)
        self.assertEqual(call(good, sid="zz-9"), 404)
        self.assertEqual(call(b"not a wav"), 400)
        self.assertEqual(call(short), 400)
        self.assertEqual(main.players.get_player(pid).boards, {})  # nothing was recorded


class Assets(unittest.TestCase):
    def test_every_sentence_has_both_readings(self):
        readings = json.loads((STATIC / "audio" / "readings.json").read_text(encoding="utf-8"))
        ids = {f"{v}-{i}" for bank in (SENTENCES, PAIR_SENTENCES) for v, items in bank.items()
               for i in range(1, len(items) + 1)}
        for group in ("man", "woman"):
            self.assertEqual(set(readings[group]), ids, group)
            for sid in ids:
                self.assertTrue((STATIC / "audio" / group / f"{sid}.flac").exists(), f"{group}/{sid}")

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_frontend_script_parses(self):
        import subprocess
        r = subprocess.run(["node", "--check", str(STATIC / "app.js")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_index_references_existing_files(self):
        import re
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        for ref in re.findall(r'(?:src|href)="([^"#:]+)"', html):
            self.assertTrue((STATIC / ref.split("?")[0]).exists(), ref)


if __name__ == "__main__":
    unittest.main()
