import unittest

from app import main, players, vowelmap
from app.vowels import get_target

from .test_api import status
from .test_contrast import around
from .test_players import PlayerStore


class PlayerMap(unittest.TestCase):
    def test_on_target_is_green_and_needs_enough_words(self):
        i = get_target("i", "man")
        m = vowelmap.player_map({"i": around(i), "ih": around(get_target("ih", "man"), n=4)}, "man")
        rows = {v["id"]: v for v in m["vowels"]}
        self.assertEqual(len(rows), 15)
        self.assertEqual(rows["i"]["color"], "green")
        self.assertEqual(rows["i"]["words"], 5)
        self.assertAlmostEqual(rows["i"]["f1"], i.f1, delta=0.03 * i.f1)
        self.assertNotIn("score", rows["ih"])  # 4 < MIN_WORDS
        self.assertEqual(rows["ih"]["words"], 4)

    def test_wrong_vowel_is_off_with_a_direction(self):
        # /ɪ/ said as /i/: too close and too front
        m = vowelmap.player_map({"ih": around(get_target("i", "man"))}, "man")
        ih = next(v for v in m["vowels"] if v["id"] == "ih")
        self.assertNotEqual(ih["color"], "green")
        self.assertIn("tongue", ih["hint"])
        self.assertEqual(m["weakest"]["id"], "ih")

    def test_scatter_keeps_the_centre_but_lowers_consistency(self):
        # words alternating far either side of the target: the average is on target, each word is not
        i = get_target("ih", "man")
        xs = [[i.f1 * k, i.f2] for k in (0.75, 1 / 0.75) * 3]
        row = next(v for v in vowelmap.player_map({"ih": xs}, "man")["vowels"] if v["id"] == "ih")
        self.assertEqual(row["color"], "green")
        self.assertLess(row["consistency"], row["score"] - 20)
        tight = next(v for v in vowelmap.player_map({"ih": around(i)}, "man")["vowels"] if v["id"] == "ih")
        self.assertGreater(tight["consistency"], row["consistency"])

    def test_weakest_fills_the_map_when_all_green(self):
        m = vowelmap.player_map({"i": around(get_target("i", "man"))}, "man")
        w = m["weakest"]
        self.assertNotEqual(w["id"], "i")
        self.assertIn("isn't on your map yet (5 more words)", w["reason"])
        self.assertIsNone(vowelmap.weakest([]))


class Api(PlayerStore):
    def test_endpoint(self):
        pid = players.create_player("Max", "male", "adult").id
        players.record_score(pid, "ae", 50, formants=[tuple(x) for x in around(get_target("ae", "man"))])
        m = main.player_vowel_map(pid)
        ae = next(v for v in m["vowels"] if v["id"] == "ae")
        self.assertEqual(ae["color"], "green")
        self.assertEqual(status(main.player_vowel_map, "nobody"), 404)


if __name__ == "__main__":
    unittest.main()
