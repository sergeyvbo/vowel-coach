import math
import unittest

from app import scoring
from app.vowels import PLAUSIBLE_HZ, VOICES, get_target, get_targets, plausible, voice_for


class Targets(unittest.TestCase):
    def test_all_groups_have_fifteen_vowels(self):
        for voice in VOICES:
            ts = get_targets(voice)
            self.assertEqual(len(ts), 15)  # 12 + the wide diphthongs /aɪ aʊ ɔɪ/
            for t in ts:
                self.assertGreater(t.sd_f1, 0)
                self.assertGreater(t.sd_f2, 0)
                self.assertLess(abs(t.rho), 1)
        with self.assertRaises(ValueError):
            get_targets("robot")

    def test_only_diphthongs_glide_and_only_nurse_is_rhotic(self):
        t = {x.id: x for x in get_targets("man")}
        self.assertEqual({k for k, x in t.items() if x.glide}, {"ey", "ow", "ay", "aw", "oy"})
        self.assertEqual({k for k, x in t.items() if x.f3}, {"er"})

    def test_wide_diphthongs_glide_the_right_way(self):
        # /aɪ/ and /aʊ/ sit at nearly the same point: the glide direction (F2 up vs down) tells them apart
        for voice in VOICES:
            t = {x.id: x for x in get_targets(voice)}
            self.assertGreater(t["ay"].glide["d2"], 150, voice)
            self.assertLess(t["aw"].glide["d2"], -150, voice)
            self.assertGreater(t["oy"].glide["d2"], 150, voice)
            # an /aʊ/ glide where /aɪ/ was meant: the wrong way, red, and the hint names the right start / end
            g = scoring.glide_check((t["aw"].glide["d1"], t["aw"].glide["d2"]), t["ay"])
            self.assertEqual(g["color"], "red")
            self.assertLess(g["ratio"], 0)
            self.assertIn("“father”", g["hint"])
            self.assertIn("[ɪ]", g["hint"])
        g = scoring.glide_check((0, 0), get_target("aw", "man"))
        self.assertIn("[ʊ]", g["hint"])
        self.assertIn("/ɔ/", scoring.glide_check((0, 0), get_target("oy", "man"))["hint"])

    def test_native_means_are_plausible(self):
        # the plausibility limits must never reject a native vowel's average
        for voice in VOICES:
            for t in get_targets(voice):
                self.assertTrue(plausible(t.f1, t.f2, voice), f"{voice} {t.id}")

    def test_plausible(self):
        lo1, hi1, lo2, hi2 = PLAUSIBLE_HZ["man"]
        self.assertFalse(plausible(1800, 2400, "man"))   # F2 mistaken for F1
        self.assertFalse(plausible(hi1 + 1, 2000, "man"))
        self.assertFalse(plausible(500, lo2 - 1, "man"))
        self.assertFalse(plausible(900, 880, "man"))     # F2 must be above F1
        self.assertTrue(plausible(500, 1500, "man"))

    def test_voice_for(self):
        self.assertEqual(voice_for("male", "adult"), "man")
        self.assertEqual(voice_for("female", "adult"), "woman")
        self.assertEqual(voice_for("female", "kid"), "child")


class Position(unittest.TestCase):
    def test_z_and_score(self):
        t = get_target("aa", "man")
        self.assertAlmostEqual(scoring.z_distance(t.f1, t.f2, t), 0.0)
        self.assertEqual(scoring.score(0.0), 100)
        self.assertEqual(scoring.score(scoring.FULL_SCORE_Z), 100)
        self.assertEqual(scoring.score(scoring.ZERO_SCORE_Z), 0)
        self.assertEqual(scoring.score(99), 0)
        self.assertEqual(scoring.score(2.5), 50)
        scores = [scoring.score(z / 10) for z in range(60)]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_z_uses_the_correlation(self):
        # with rho > 0, moving F1 and F2 up together is more typical than moving them apart
        t = get_target("ae", "man")
        if abs(t.rho) < 0.05:
            self.skipTest("no correlation")
        s = math.copysign(1, t.rho)
        same = scoring.z_distance(t.f1 + t.sd_f1, t.f2 + s * t.sd_f2, t)
        opposite = scoring.z_distance(t.f1 + t.sd_f1, t.f2 - s * t.sd_f2, t)
        self.assertLess(same, opposite)

    def test_color_matches_color_of_score(self):
        self.assertEqual(scoring.color(1.9), "green")
        self.assertEqual(scoring.color(2.5), "yellow")
        self.assertEqual(scoring.color(3.5), "red")
        for z in (scoring.GREEN_MAX_Z, scoring.YELLOW_MAX_Z):
            self.assertEqual(scoring.color(z), scoring.color_of_score(scoring.score(z)))

    def test_hints(self):
        t = get_target("i", "man")
        self.assertEqual(scoring.hint(t.f1, t.f2, t), "On target.")
        self.assertIn("forward", scoring.hint(t.f1, t.f2 - 5 * t.sd_f2, t).lower())
        self.assertIn("back", scoring.hint(t.f1, t.f2 + 5 * t.sd_f2, t).lower())
        self.assertIn("open", scoring.hint(t.f1 - 5 * t.sd_f1, t.f2, t).lower())
        self.assertIn("close", scoring.hint(t.f1 + 5 * t.sd_f1, t.f2, t).lower())


class Glide(unittest.TestCase):
    def test_native_glide_scores_full(self):
        t = get_target("ey", "man")
        g = t.glide
        r = scoring.glide_check((g["d1"], g["d2"]), t)
        self.assertEqual((r["score"], r["color"]), (100, "green"))
        self.assertAlmostEqual(r["ratio"], 1.0)

    def test_no_or_backwards_glide(self):
        t = get_target("ow", "man")
        g = t.glide
        self.assertEqual(scoring.glide_check((0, 0), t)["score"], 0)
        back = scoring.glide_check((-g["d1"], -g["d2"]), t)
        self.assertEqual((back["score"], back["color"]), (0, "red"))
        self.assertIn("Glide more", back["hint"])
        self.assertEqual(scoring.glide_check((0.4 * g["d1"], 0.4 * g["d2"]), t)["color"], "yellow")

    def test_overshoot_is_not_penalized(self):
        t = get_target("ey", "woman")
        g = t.glide
        self.assertEqual(scoring.glide_check((3 * g["d1"], 3 * g["d2"]), t)["score"], 100)

    def test_not_applicable(self):
        self.assertIsNone(scoring.glide_check((10, 10), get_target("i", "man")))
        self.assertIsNone(scoring.glide_check(None, get_target("ey", "man")))

    def test_children_glide_is_shown_not_scored(self):
        self.assertFalse(scoring.glide_check((0, 0), get_target("ey", "child"))["scored"])


class Rhotic(unittest.TestCase):
    def test_low_f3_is_good(self):
        t = get_target("er", "man")
        self.assertEqual(scoring.rhotic_check(t.f3["mean"] - 300, t)["score"], 100)
        self.assertEqual(scoring.rhotic_check(t.f3["mean"] + 5 * t.f3["sd"], t)["color"], "red")
        self.assertIsNone(scoring.rhotic_check(1500, get_target("ah", "man")))


class Length(unittest.TestCase):
    def setUp(self):
        self.targets = {t.id: t for t in get_targets("man")}

    def test_voiceless_context_is_normalized(self):
        voiced = scoring.word_log_length(0.10, 0.2, False)
        voiceless = scoring.word_log_length(0.10 * scoring.VOICELESS_LENGTH, 0.2, True)
        self.assertAlmostEqual(voiced, voiceless)

    def test_baseline_needs_enough_words_of_another_vowel(self):
        self.assertIsNone(scoring.length_baseline({"ae": [0.1] * 10}, self.targets, "ae"))
        self.assertIsNone(scoring.length_baseline({"i": [0.1] * 2}, self.targets, "ae"))
        base, n = scoring.length_baseline({"i": [0.0] * 3, "ae": [5.0] * 9}, self.targets, "ae")
        self.assertEqual(n, 1)
        self.assertAlmostEqual(base, -math.log(self.targets["i"].dur_ratio))

    def test_native_ratio_is_green_and_too_long_lax_vowel_is_not(self):
        t = self.targets["ih"]
        good = scoring.length_check([math.log(t.dur_ratio)] * 3, 0.0, t)
        self.assertEqual(good["color"], "green")
        self.assertEqual(good["score"], 100)
        long_ = scoring.length_check([math.log(t.dur_ratio * 1.8)] * 3, 0.0, t)
        self.assertNotEqual(long_["color"], "green")
        self.assertIn("shorter", long_["hint"])


if __name__ == "__main__":
    unittest.main()
