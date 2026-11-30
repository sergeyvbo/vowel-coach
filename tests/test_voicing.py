"""Vowel length before voiced / voiceless consonants (app/voicing.py) and how the endings are classified."""

import math
import unittest

from app import players, voicing
from app.sentences import SENTENCES, get_sentence
from scripts.calibrate_sentences import coda_class

from .test_players import PlayerStore

CMU = {"BAG": [["B", "AE1", "G"]], "BACK": [["B", "AE1", "K"]], "HAS": [["HH", "AE1", "Z"]],
       "BAD": [["B", "AE1", "D"]], "BEE": [["B", "IY1"]], "BEAN": [["B", "IY1", "N"]],
       "DAD'S": [["D", "AE1", "D", "Z"]], "DAD": [["D", "AE1", "D"]], "APPLE": [["AE1", "P", "AH0", "L"]],
       "USE": [["Y", "UW1", "S"], ["Y", "UW1", "Z"]]}
NORMS = {"log_ratio": math.log(1.4), "min_words": 4, "green": 0.5, "yellow": 0.2}


def history(times: float, pairs: int = 4, vowel: str = "ae") -> list[list]:
    """`pairs` voiced/voiceless word pairs whose voiced vowel is `times` as long."""
    return [[vowel, "vd", math.log(times) + 0.1 * i] for i in range(pairs)] + \
           [[vowel, "vl", 0.1 * i] for i in range(pairs)]


class Classification(unittest.TestCase):
    def test_coda(self):
        self.assertEqual(coda_class("BAG", CMU), "vd")
        self.assertEqual(coda_class("HAS", CMU), "vd")
        self.assertEqual(coda_class("BACK", CMU), "vl")
        self.assertEqual(coda_class("DAD'S", CMU), "vd")    # possessive: the noun's own ending
        self.assertIsNone(coda_class("BEE", CMU))          # open syllable
        self.assertIsNone(coda_class("BEAN", CMU))         # nasal: neither kind
        self.assertIsNone(coda_class("APPLE", CMU))        # more than one vowel
        self.assertIsNone(coda_class("USE", CMU))          # pronunciations disagree (noun / verb)
        self.assertIsNone(coda_class("NOTAWORD", CMU))

    def test_practice_sentences(self):
        s = get_sentence("ae-4")  # The fat rat grabbed a snack.
        self.assertEqual({s.words[i].letters: c for i, c in s.codas.items()},
                         {"FAT": "vl", "RAT": "vl", "GRABBED": "vd", "SNACK": "vl"})
        self.assertEqual([w["coda"] for w in s.to_dict()["words"]], [None, "vl", "vl", "vd", None, "vl"])
        both = 0
        for v, items in SENTENCES.items():
            for i in range(1, len(items) + 1):
                s = get_sentence(f"{v}-{i}")
                self.assertTrue(all(s.words[wi].vowel_span for wi in s.codas), s.id)  # target words only
                both += {"vd", "vl"} <= set(s.codas.values())
        self.assertGreater(both, 30)


class Effect(unittest.TestCase):
    def test_within_vowel_only(self):
        # a long /ɑ/ before a voiced ending, a short /ɪ/ before a voiceless one: no same-vowel pair, no effect
        self.assertIsNone(voicing.effect([("aa", "vd", 1.0), ("ih", "vl", 0.0)]))
        d, nvd, nvl = voicing.effect([("ae", "vd", 0.5), ("ae", "vl", 0.2), ("ae", "vl", 0.4), ("aa", "vd", 9)])
        self.assertAlmostEqual(d, 0.2)
        self.assertEqual((nvd, nvl), (1, 2))  # the unpaired /ɑ/ word isn't used

    def test_vowel_lengths_cancel(self):
        # /æ/ is long and /ɪ/ short whatever follows: only the within-vowel difference counts
        items = [("ae", "vd", 1.3), ("ae", "vl", 1.0), ("ih", "vd", 0.5), ("ih", "vl", 0.2)]
        self.assertAlmostEqual(voicing.effect(items)[0], 0.3)


class Meter(unittest.TestCase):
    def test_native_none_reversed(self):
        self.assertEqual(voicing.player_row(history(1.4), NORMS)["color"], "green")
        self.assertAlmostEqual(voicing.player_row(history(1.4), NORMS)["ratio"], 1.0)
        none = voicing.player_row(history(1.0), NORMS)
        self.assertEqual((none["color"], none["score"]), ("red", 0))
        self.assertIn("longer", none["hint"])
        rev = voicing.player_row(history(0.8), NORMS)
        self.assertIn("wrong way round", rev["hint"])
        self.assertEqual(voicing.player_row(history(1.4), NORMS)["times"], 1.4)

    def test_needs_enough_words(self):
        row = voicing.player_row(history(1.4, pairs=3), NORMS)
        self.assertNotIn("ratio", row)
        self.assertEqual(row["words"], [3, 3])
        self.assertIn("4 words of each", row["hint"])

    @unittest.skipUnless(voicing.NORMS, "run scripts/calibrate_sentences.py stats")
    def test_calibrated_norms(self):
        n = voicing.NORMS
        self.assertTrue(1.2 < n["ratio"] < 1.7, n)
        self.assertLess(n["yellow"], n["green"])
        self.assertLess(n["green"], 1.0)


class SentenceCheck(unittest.TestCase):
    @unittest.skipUnless(voicing.NORMS, "run scripts/calibrate_sentences.py stats")
    def test_shown_not_scored(self):
        items = [{"word": "GRABBED", "vowel": "ae", "coda": "vd", "log_len": math.log(1.5)},
                 {"word": "FAT", "vowel": "ae", "coda": "vl", "log_len": 0.0},
                 {"word": "RAT", "vowel": "ae", "coda": "vl", "log_len": 0.0}]
        r = voicing.sentence_check(items)
        self.assertEqual(r["times"], 1.5)
        self.assertFalse(r["scored"])
        self.assertNotIn("score", r)
        self.assertIn("“grabbed”", r["hint"])
        self.assertIsNone(voicing.sentence_check(items[1:]))  # no voiced ending: nothing to compare


class History(PlayerStore):
    def test_kept_and_capped(self):
        pid = players.create_player("Max", "male", "adult").id
        words = [{"word": "BAG", "coda": "vd", "log_len": 0.12345}, {"word": "BACK", "coda": "vl", "log_len": 0.0}]
        for _ in range(players.VOICING_HISTORY):  # 2 words each time: twice the cap
            players.record_score(pid, "ae", 50, voicing=words)
        vh = players.get_player(pid).voicing
        self.assertEqual(len(vh), players.VOICING_HISTORY)
        self.assertEqual(vh[-2:], [["ae", "vd", 0.1235], ["ae", "vl", 0.0]])


if __name__ == "__main__":
    unittest.main()
