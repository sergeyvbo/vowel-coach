import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import players


class PlayerStore(unittest.TestCase):
    """Each test gets its own empty players.json and recordings folder."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="vc-players-"))
        patches = [mock.patch.object(players, "DATA_FILE", self.dir / "players.json"),
                   mock.patch.object(players, "RECORDINGS_DIR", self.dir / "recordings")]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(shutil.rmtree, self.dir, True)


class Profiles(PlayerStore):
    def test_create_list_update_delete(self):
        p = players.create_player("  Ann   Lee ", "female", "adult")
        self.assertEqual((p.name, p.voice), ("Ann Lee", "woman"))
        self.assertEqual([q.id for q in players.list_players()], [p.id])
        players.update_player(p.id, "Ann", "female", "kid")
        self.assertEqual(players.get_player(p.id).voice, "child")
        players.delete_player(p.id)
        self.assertEqual(players.list_players(), [])
        with self.assertRaises(KeyError):
            players.delete_player(p.id)

    def test_validation(self):
        for args in (("", "male", "adult"), ("x" * 31, "male", "adult"), ("Bo", "robot", "adult"),
                     ("Bo", "male", "teen")):
            with self.subTest(args=args), self.assertRaises(ValueError):
                players.create_player(*args)

    def test_names_are_unique_ignoring_case(self):
        a = players.create_player("Max", "male", "adult")
        b = players.create_player("Kim", "female", "adult")
        with self.assertRaises(ValueError):
            players.create_player("max", "male", "kid")
        with self.assertRaises(ValueError):
            players.update_player(b.id, "MAX", "female", "adult")
        players.update_player(a.id, "MAX", "male", "adult")  # renaming yourself is fine

    def test_saved_file_is_valid_json(self):
        players.create_player("Max", "male", "adult")
        self.assertEqual(len(json.loads(players.DATA_FILE.read_text(encoding="utf-8"))), 1)
        self.assertFalse(players.DATA_FILE.with_suffix(".tmp").exists())


class Scores(PlayerStore):
    def setUp(self):
        super().setUp()
        self.pid = players.create_player("Max", "male", "adult").id

    def test_vowel_best_and_attempts(self):
        st, new_best, _ = players.record_score(self.pid, "ae", 60)
        self.assertEqual((st.best, st.attempts, new_best), (60, 1, True))
        st, new_best, _ = players.record_score(self.pid, "ae", 50)
        self.assertEqual((st.best, st.attempts, new_best), (60, 2, False))
        st, new_best, _ = players.record_score(self.pid, "ae", 60)
        self.assertFalse(new_best)  # a tie is not a new best

    def test_length_history_is_capped(self):
        for _ in range(10):
            players.record_score(self.pid, "i", 50, [0.1, 0.2, 0.3, 0.4])
        self.assertEqual(len(players.get_player(self.pid).lengths["i"]), players.LENGTH_HISTORY)

    def test_best_recording_is_replaced_only_by_a_higher_score(self):
        path = players.recording_path(self.pid, "ae-1")
        *_, new = players.record_score(self.pid, "ae", 70, None, "ae-1", b"first")
        self.assertTrue(new)
        self.assertEqual(path.read_bytes(), b"first")
        *_, new = players.record_score(self.pid, "ae", 70, None, "ae-1", b"tie")
        self.assertFalse(new)
        *_, new = players.record_score(self.pid, "ae", 40, None, "ae-1", b"worse")
        self.assertFalse(new)
        self.assertEqual(path.read_bytes(), b"first")
        *_, new = players.record_score(self.pid, "ae", 85, None, "ae-1", b"better")
        self.assertTrue(new)
        self.assertEqual(path.read_bytes(), b"better")
        self.assertEqual(players.get_player(self.pid).sentence_best["ae-1"]["score"], 85)
        self.assertEqual(sorted(p.name for p in path.parent.iterdir()), ["ae-1.wav"])  # no leftovers

    def test_deleting_a_player_deletes_their_recordings(self):
        players.record_score(self.pid, "ae", 70, None, "ae-1", b"x")
        players.delete_player(self.pid)
        self.assertFalse((players.RECORDINGS_DIR / self.pid).exists())

    def test_unknown_player(self):
        with self.assertRaises(KeyError):
            players.record_score("nobody", "ae", 50)


class Merge(PlayerStore):
    def test_merge_keeps_the_better_side(self):
        p = players.create_player("Max", "male", "adult")
        players.record_score(p.id, "ae", 60, [0.5] * 3)
        incoming = [
            {"id": p.id, "stats": {"ae": {"best": 80, "attempts": 5, "best_at": "x"},
                                   "i": {"best": 30, "attempts": 1}},
             "lengths": {"ae": [0.1] * 5}},
            {"id": "new1", "name": "max", "sex": "female", "age": "kid", "stats": {}},  # name clash
            {"id": "bad", "name": "", "sex": "x", "age": "y"},  # invalid: skipped
            "garbage",
        ]
        self.assertEqual(players.merge_players(incoming), 2)
        me = players.get_player(p.id)
        self.assertEqual((me.stats["ae"].best, me.stats["ae"].attempts), (80, 5))
        self.assertEqual(me.lengths["ae"], [0.1] * 5)  # more attempts on the browser side
        self.assertEqual(me.stats["i"].best, 30)
        self.assertEqual(players.get_player("new1").name, "max (2)")
        self.assertEqual(len(players.list_players()), 2)
        self.assertEqual(players.merge_players(incoming), 0)  # idempotent


if __name__ == "__main__":
    unittest.main()
