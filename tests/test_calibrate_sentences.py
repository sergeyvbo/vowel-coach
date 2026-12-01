"""Word selection for the sentence-level calibration (scripts/calibrate_sentences.py)."""

import unittest

import numpy as np

from scripts.calibrate_sentences import fit_vowel, marked_text, target_vowel, vowel_span

CMU = {  # a few CMU Pronouncing Dictionary entries
    "CAKE": [["K", "EY1", "K"]], "CAT": [["K", "AE1", "T"]], "MAN": [["M", "AE1", "N"]],
    "BIRD": [["B", "ER1", "D"]], "HEARD": [["HH", "ER1", "D"]], "QUIZ": [["K", "W", "IH1", "Z"]],
    "CARE": [["K", "EH1", "R"]], "SOUP": [["S", "UW1", "P"]], "MOVED": [["M", "UW1", "V", "D"]],
    "THE": [["DH", "AH0"], ["DH", "AH1"], ["DH", "IY0"]], "WATER": [["W", "AO1", "T", "ER0"]],
    "SNOW": [["S", "N", "OW1"]], "READ": [["R", "EH1", "D"], ["R", "IY1", "D"]],
    "THEY": [["DH", "EY1"]], "SEE": [["S", "IY1"]], "BOB": [["B", "AA1", "B"]],
    "FLY": [["F", "L", "AY1"]], "NIGHT": [["N", "AY1", "T"]], "COW": [["K", "AW1"]], "COIN": [["K", "OY1", "N"]],
    "FIRE": [["F", "AY1", "ER0"], ["F", "AY1", "R"]], "HOUR": [["AW1", "ER0"], ["AW1", "R"]],
}


class Words(unittest.TestCase):
    def test_spans(self):
        for word, vowel, span in [("CAKE", "ey", (1, 2)), ("CAKES", "ey", (1, 2)), ("BAKED", "ey", (1, 2)),
                                  ("KATE'S", "ey", (1, 2)), ("SNOW", "ow", (2, 4)), ("DAY", "ey", (1, 3)),
                                  ("BIRD", "er", (1, 3)), ("HEARD", "er", (1, 4)), ("QUIZ", "ih", (2, 3)),
                                  ("PLEASE", "i", (2, 4)), ("BOUGHT", "ao", (1, 3))]:
            with self.subTest(word):
                self.assertEqual(vowel_span(word, vowel), span)
        self.assertIsNone(vowel_span("WATER", "ao"))  # two syllables
        # PRICE spelled with y alone, or i + silent gh; MOUTH / CHOICE spelled ow, ou, oi, oy
        for word, vowel, span in [("FLY", "ay", (2, 3)), ("SKIES", "ay", (2, 4)), ("NIGHT", "ay", (1, 2)),
                                  ("COW", "aw", (1, 3)), ("HOUSE", "aw", (1, 3)), ("COIN", "oy", (1, 3)),
                                  ("BOY'S", "oy", (1, 3))]:
            with self.subTest(word):
                self.assertEqual(vowel_span(word, vowel), span)
        self.assertIsNone(vowel_span("MY", "i"))  # y alone is the vowel only for PRICE

    def test_selection(self):
        self.assertEqual(target_vowel("CAKE", CMU), ("ey", (1, 2)))
        self.assertEqual(target_vowel("CAT", CMU), ("ae", (1, 2)))
        self.assertEqual(target_vowel("BOB'S", CMU), ("aa", (1, 2)))
        self.assertEqual(target_vowel("MOVED", CMU), ("uw", (1, 2)))   # after a labial: fine
        self.assertEqual(target_vowel("FLY", CMU), ("ay", (2, 3)))
        self.assertEqual(target_vowel("COW", CMU), ("aw", (1, 3)))
        self.assertEqual(target_vowel("COIN", CMU), ("oy", (1, 3)))
        self.assertIsNone(target_vowel("FIRE", CMU))  # diphthong before /r/
        self.assertIsNone(target_vowel("HOUR", CMU))
        for skipped in ("MAN",    # TRAP before a nasal
                        "CARE",   # vowel before /r/
                        "SOUP",   # GOOSE after a coronal
                        "THE", "THEY",  # function words
                        "READ",   # two pronunciations, two vowels
                        "WATER",  # two syllables
                        "DON'T", "NOPE"):  # contraction, not in the dictionary
            with self.subTest(skipped):
                self.assertIsNone(target_vowel(skipped, CMU))

    def test_marked_text(self):
        marked, vowels = marked_text("They see the cake, Bob's cat.", CMU)
        self.assertEqual(marked, "THEY S[EE] THE C[A]KE B[O]B'S C[A]T")
        self.assertEqual(vowels, {1: "i", 3: "ey", 4: "aa", 5: "ae"})
        self.assertIsNone(marked_text("In 1908 they see", CMU))  # numbers: no reliable transcript
        self.assertIsNone(marked_text("The water", CMU))         # no target words


class Fit(unittest.TestCase):
    def test_speakers_weighted_equally_and_outliers_dropped(self):
        rng = np.random.default_rng(0)
        toks = []
        for spk, (f1, n) in {"a": (500, 400), "b": (600, 20)}.items():  # a talks 20x more than b
            for x in rng.normal([f1, 1500], [20, 60], size=(n, 2)):
                toks.append({"speaker": spk, "f1": x[0], "f2": x[1]})
        toks += [{"speaker": "a", "f1": 1000, "f2": 900}] * 5  # tracking errors
        d = fit_vowel(toks)
        self.assertAlmostEqual(d["f1"], 550, delta=10)  # mean of the two speakers, not of the tokens
        self.assertEqual(d["n"], 2)
        self.assertTrue(410 <= d["n_tokens"] <= 420)  # the 5 errors gone (plus a few extreme real ones)
        self.assertLess(d["sd_f2"], 80)


if __name__ == "__main__":
    unittest.main()
