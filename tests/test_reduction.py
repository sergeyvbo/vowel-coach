"""Unstressed-vowel reduction (app/reduction.py) and how those vowels are chosen."""

import unittest

from app import reduction
from app.aligner import Alignment, VowelSegment
from app.sentences import SENTENCES, get_sentence
from scripts.calibrate_sentences import reduced_spans

from . import synth

CMU = {"BASKET": [["B", "AE1", "S", "K", "AH0", "T"]], "ABOUT": [["AH0", "B", "AW1", "T"]],
       "KITTEN": [["K", "IH1", "T", "AH0", "N"]], "LITTLE": [["L", "IH1", "T", "AH0", "L"]],
       "HATS": [["HH", "AE1", "T", "S"]], "APPLE": [["AE1", "P", "AH0", "L"]],
       "BANANA": [["B", "AH0", "N", "AE1", "N", "AH0"]]}


class Selection(unittest.TestCase):
    def test_function_words_and_schwas(self):
        words = "GRAB A BASKET OF HATS".split()
        self.assertEqual(reduced_spans(words, CMU), [(1, (0, 1)), (2, (4, 5)), (3, (0, 1))])
        self.assertEqual(reduced_spans(["ABOUT", "THE", "BANANA"], CMU), [(0, (0, 1)), (1, (2, 3)), (2, (1, 2)), (2, (5, 6))])

    def test_full_vowels_kept(self):
        self.assertEqual(reduced_spans(["THE", "APPLE"], CMU), [])     # "the" before a vowel: /ði/
        self.assertEqual(reduced_spans(["HATS", "TO"], CMU), [])       # sentence-final "to"
        self.assertEqual(reduced_spans(["KITTEN", "LITTLE"], CMU), [])  # syllabic n / l, no vowel

    def test_practice_sentences(self):
        n = 0
        for v, items in SENTENCES.items():
            for i in range(1, len(items) + 1):
                s = get_sentence(f"{v}-{i}")
                for wi, (a, b) in s.reduced:
                    n += 1
                    letters = s.words[wi].letters
                    self.assertTrue(0 <= a < b <= len(letters), s.id)
                    self.assertTrue(set(letters[a:b]) <= set("AEIOU"), (s.id, letters))
                flags = [w["reduced"] for w in s.to_dict()["words"]]
                self.assertEqual(sum(flags), len({wi for wi, _ in s.reduced}))
        self.assertGreater(n, 90)


class Scoring(unittest.TestCase):
    def test_length_score_curve(self):
        sc = reduction.NORMS["scale"]
        self.assertEqual(reduction.length_score(sc["z_full_score"]), 100)
        self.assertEqual(reduction.length_score(-3), 100)  # shorter than natives is fine
        self.assertEqual(reduction.length_score(sc["z_zero_score"]), 0)
        self.assertLess(sc["z_full_score"], sc["z_zero_score"])

    def _check(self, reduced_sec: float):
        # two stressed vowels of 180 ms, two unstressed ones of `reduced_sec`, on a synthetic schwa
        snd = synth.sound(synth.silence(0.1), synth.steady(500, 1500, dur=1.5), synth.silence(0.1))
        stressed = [VowelSegment(0, "cat", 0.2, 0.38, -0.1), VowelSegment(2, "hat", 0.6, 0.78, -0.1)]
        red = [VowelSegment(1, "the", 0.45, 0.45 + reduced_sec, -0.1),
               VowelSegment(3, "a", 0.9, 0.9 + reduced_sec, -0.1)]
        return reduction.check(snd, Alignment(stressed, 1.2, red), None, "man")

    def test_short_weak_vowels_pass_full_ones_fail(self):
        good, bad = self._check(0.05), self._check(0.18)
        self.assertEqual(good["color"], "green")
        self.assertGreaterEqual(good["score"], 90)
        self.assertEqual(bad["color"], "red")
        self.assertIn("“the”", bad["hint"])
        self.assertEqual([i["ratio"] for i in bad["items"]], [1.0, 1.0])
        self.assertFalse(good["scored"])  # shown, not counted

    def test_nothing_to_check(self):
        snd = synth.sound(synth.steady(500, 1500, dur=0.5))
        al = Alignment([VowelSegment(0, "cat", 0.1, 0.3, -0.1)], 0.5, [])
        self.assertIsNone(reduction.check(snd, al, None, "man"))


if __name__ == "__main__":
    unittest.main()
