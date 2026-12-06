import unittest

from app import contrast, players
from app.vowels import get_target

from .test_players import PlayerStore


def around(t, scale=1.0, n=5):
    """n words near target t, all formants x scale (a bigger or smaller vocal tract)."""
    return [[t.f1 * scale * (1 + 0.01 * k), t.f2 * scale * (1 - 0.01 * k)] for k in range(n)]


class Ratio(unittest.TestCase):
    def setUp(self):
        self.i, self.ih = get_target("i", "man"), get_target("ih", "man")

    def test_native_like_is_one_and_merged_is_zero(self):
        self.assertAlmostEqual(contrast.ratio(around(self.i), around(self.ih), self.i, self.ih), 1.0, delta=0.05)
        self.assertAlmostEqual(contrast.ratio(around(self.ih), around(self.ih), self.i, self.ih), 0.0, delta=0.05)
        self.assertLess(contrast.ratio(around(self.ih), around(self.i), self.i, self.ih), -0.9)  # swapped

    def test_vocal_tract_size_cancels_out(self):
        # a child-sized voice (all formants x1.2) keeping the same contrast still scores ~1
        r = contrast.ratio(around(self.i, 1.2), around(self.ih, 1.2), self.i, self.ih)
        self.assertAlmostEqual(r, 1.0, delta=0.05)


class PlayerContrasts(unittest.TestCase):
    def test_needs_a_few_words_of_each(self):
        i, ih = get_target("i", "man"), get_target("ih", "man")
        rows = {r["pair"]: r for r in contrast.player_contrasts({"i": around(i, n=2), "ih": around(ih)}, "man")}
        self.assertNotIn("ratio", rows["i-ih"])
        self.assertIn("/i/", rows["i-ih"]["hint"])
        self.assertEqual(rows["i-ih"]["words"], [2, 5])
        self.assertEqual(len(rows), len(contrast.PAIRS))

    def test_colours(self):
        i, ih = get_target("i", "man"), get_target("ih", "man")
        good = contrast.player_contrasts({"i": around(i), "ih": around(ih)}, "man")[0]
        merged = contrast.player_contrasts({"i": around(ih), "ih": around(ih)}, "man")[0]
        self.assertEqual((good["pair"], good["color"]), ("i-ih", "green"))
        self.assertEqual(merged["color"], "red")
        self.assertIn("“sheep” and “ship”", merged["hint"])
        self.assertEqual(len(merged["mine"]), 2)

    def test_thresholds_are_ordered(self):
        for key, th in contrast.THRESHOLDS.items():
            self.assertLess(th["yellow"], th["green"], key)
            self.assertLess(th["green"], th["median"], key)


class TakeCheck(unittest.TestCase):
    def setUp(self):
        self.i, self.ih = get_target("i", "man"), get_target("ih", "man")

    def points(self, fa, fb):
        out = []
        for k in range(3):
            out.append({"word_index": 2 * k, "f1": fa[0], "f2": fa[1]})
            out.append({"word_index": 2 * k + 1, "f1": fb[0], "f2": fb[1]})
        return out

    def test_native_like_scores_high_and_merged_zero(self):
        wp = [(0, 1), (2, 3), (4, 5)]
        good = contrast.take_check(self.points((self.i.f1, self.i.f2), (self.ih.f1, self.ih.f2)), wp, "i", "ih", self.i, self.ih)
        self.assertEqual((good["color"], good["score"]), ("green", 100))
        self.assertEqual([p["color"] for p in good["pairs"]], ["green"] * 3)
        same = (self.ih.f1, self.ih.f2)
        merged = contrast.take_check(self.points(same, same), wp, "i", "ih", self.i, self.ih)
        self.assertEqual((merged["color"], merged["score"]), ("red", 0))
        self.assertIsNone(contrast.take_check(self.points(same, same)[:1], wp, "i", "ih", self.i, self.ih))

    def test_score_scale_follows_the_thresholds(self):
        th = contrast.THRESHOLDS["i-ih"]
        self.assertEqual([contrast.score_of_ratio(r, "i-ih") for r in (-1, 0, th["yellow"], th["green"], th["median"], 2)],
                         [0, 0, 33, 67, 100, 100])


class History(PlayerStore):
    def test_formants_are_kept_and_capped(self):
        pid = players.create_player("Max", "male", "adult").id
        for _ in range(12):
            players.record_score(pid, "ae", 50, formants=[(700.4, 1700.6), (710, 1690), (690, 1710)])
        fh = players.get_player(pid).formants["ae"]
        self.assertEqual(len(fh), players.FORMANT_HISTORY)
        self.assertEqual(fh[-3], [700, 1701])

    def test_a_pair_keeps_its_score_and_each_vowels_formants(self):
        pid = players.create_player("Ann", "female", "adult").id
        st, *_ = players.record_score(pid, "i-ih", 70, formants={"i": [(300, 2300)], "ih": [(420, 2000), (430, 1990)]})
        p = players.get_player(pid)
        self.assertEqual((st.best, p.board().stats["i-ih"].attempts), (70, 1))
        self.assertEqual((len(p.formants["i"]), len(p.formants["ih"])), (1, 2))
        self.assertNotIn("i-ih", p.formants)


if __name__ == "__main__":
    unittest.main()
