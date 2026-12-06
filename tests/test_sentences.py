import unittest

from app import contrast
from app.sentences import _BANK, PAIR_SENTENCES, SENTENCES, Word, get_sentence, parse, pick_sentence
from app.vowels import get_targets


def word(marked: str) -> Word:
    return parse("t-1", "x", marked).words[0]


class Bank(unittest.TestCase):
    def test_every_vowel_has_six_sentences(self):
        self.assertEqual(set(SENTENCES), {t.id for t in get_targets("man")})
        for v, items in SENTENCES.items():
            self.assertEqual(len(items), 6, v)

    def test_every_sentence_parses_with_targets(self):
        for v, items in SENTENCES.items():
            for i in range(1, len(items) + 1):
                s = get_sentence(f"{v}-{i}")
                with self.subTest(sid=s.id):
                    targets = [w for w in s.words if w.vowel_span]
                    self.assertGreaterEqual(len(targets), 2)
                    for w in targets:
                        a, b = w.vowel_span
                        self.assertLess(a, b, w.display)
                        self.assertTrue(w.letters[a:b].replace("'", "").isalpha(), w.display)
                    self.assertNotIn("[", s.text)

    def test_minimal_pair_lists(self):
        keys = {f"{a}-{b}" for a, b in contrast.PAIRS}
        self.assertEqual(set(PAIR_SENTENCES), keys)  # one list set per measured pair
        for key, items in PAIR_SENTENCES.items():
            a, b = key.split("-")
            for i in range(1, len(items) + 1):
                s = get_sentence(f"{key}-{i}")
                with self.subTest(sid=s.id):
                    self.assertEqual(s.pair, (a, b))
                    self.assertEqual(len(s.word_pairs), 3)
                    for wa, wb in s.word_pairs:
                        self.assertEqual((s.words[wa].vowel, s.words[wb].vowel), (a, b))
                    self.assertNotIn("{", s.text)
        self.assertEqual(pick_sentence("i-ih").pair, ("i", "ih"))

    def test_one_vowel_sentences_have_no_pair(self):
        s = get_sentence("ae-1")
        self.assertIsNone(s.pair)
        self.assertEqual(s.word_pairs, [])
        self.assertTrue(all(w.vowel == "ae" for w in s.words if w.vowel_span))
        with self.assertRaises(ValueError):  # { } marks need a pair
            parse("t-1", "ae", "C{a}t")

    def test_unclosed_bracket(self):
        with self.assertRaises(ValueError):
            parse("t-1", "x", "C[a t")

    def test_pick_sentence_excludes_the_current_one(self):
        for _ in range(20):
            self.assertNotEqual(pick_sentence("ae", exclude="ae-1").id, "ae-1")
        with self.assertRaises(KeyError):
            pick_sentence("nope")

    def test_pick_sentence_avoids_all_seen_then_only_the_current(self):
        ids = [x.id for x in _BANK.values() if x.vowel == "ae"]
        for _ in range(20):
            self.assertNotIn(pick_sentence("ae", exclude=",".join(ids[:-1])).id, ids[:-1])
            # all seen: anything but the current (last) one
            self.assertNotEqual(pick_sentence("ae", exclude=",".join(ids)).id, ids[-1])


class Words(unittest.TestCase):
    def test_parse(self):
        w = word("P[a]t's")
        self.assertEqual((w.display, w.letters, w.vowel_span), ("Pat's", "PAT'S", (1, 2)))
        self.assertIsNone(word("the").vowel_span)

    def test_voiceless_after(self):
        cases = {"s[a]t": True, "s[a]d": False, "b[ou]ght": True, "f[a]ther": False, "tr[ee]s": False,
                 "k[ey]s": False, "pl[ea]se": False, "r[o]se": False, "g[ee]se": True, "b[o]x": True,
                 "s[ee]": False, "c[a]ke": True, "g[a]ve": False}
        for marked, expected in cases.items():
            with self.subTest(marked):
                self.assertIs(word(marked).voiceless_after, expected)

    def test_syllables(self):
        for marked, n in {"cake": 1, "little": 2, "kitten": 2, "slipped": 1, "waited": 2, "moved": 1,
                          "spooky": 2, "geese": 1, "apples": 2}.items():
            with self.subTest(marked):
                self.assertEqual(word(marked).syllables, n)


if __name__ == "__main__":
    unittest.main()
