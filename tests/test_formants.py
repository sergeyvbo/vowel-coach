import unittest

from app import formants
from app.vowels import MAX_FORMANT_HZ

from . import synth

CEIL = MAX_FORMANT_HZ["man"]


def close(a: float, b: float, rel: float) -> bool:
    return abs(a - b) <= rel * b


class SteadyVowel(unittest.TestCase):
    def test_measures_known_formants(self):
        for f1, f2 in ((730, 1090), (270, 2290), (300, 870), (660, 1720)):  # /ɑ i u æ/, Peterson & Barney men
            with self.subTest(f1=f1, f2=f2):
                snd = synth.sound(synth.silence(0.1), synth.steady(f1, f2), synth.silence(0.1))
                m = formants.measure_full(snd, 0.1, 0.4, CEIL)
                self.assertIsNotNone(m)
                # LPC pulls a low F1 toward the nearest harmonic (f0 110 Hz): ~+40 Hz on /i u/
                self.assertLess(abs(m.f1 - f1), max(0.06 * f1, 50), f"F1 {m.f1:.0f} vs {f1}")
                self.assertTrue(close(m.f2, f2, 0.04), f"F2 {m.f2:.0f} vs {f2}")

    def test_no_glide_in_a_steady_vowel(self):
        snd = synth.sound(synth.silence(0.1), synth.steady(500, 1500), synth.silence(0.1))
        d1, d2 = formants.measure_full(snd, 0.1, 0.4, CEIL).glide
        self.assertLess(abs(d1), 60)
        self.assertLess(abs(d2), 120)

    def test_short_interval_is_widened(self):
        snd = synth.sound(synth.silence(0.1), synth.steady(500, 1500), synth.silence(0.1))
        m = formants.measure_full(snd, 0.24, 0.26, CEIL)  # 20 ms -> MIN_WINDOW_SEC
        self.assertIsNotNone(m)
        self.assertTrue(close(m.f2, 1500, 0.08))


class Glide(unittest.TestCase):
    def test_diphthong_direction(self):
        # /eɪ/-like: F1 falls, F2 rises
        v = synth.vowel([(550, 380), (1800, 2250), (2600, 2700), (3500, 3500)], 0.3)
        snd = synth.sound(synth.silence(0.1), v, synth.silence(0.1))
        m = formants.measure_full(snd, 0.1, 0.4, CEIL)
        d1, d2 = m.glide
        self.assertLess(d1, -60)
        self.assertGreater(d2, 150)
        # the dot (middle 30-70%) lies between the arrow's ends
        self.assertTrue(min(m.f2_20, m.f2_80) < m.f2 < max(m.f2_20, m.f2_80))

    def test_glide_bounds_keep_a_quiet_neighbour_out(self):
        # a quiet /r/-like stretch (low F2/F3, 18 dB down) inside a rough interval that is too early:
        # measured on the rough interval the arrow starts in the /r/; on the trimmed one it doesn't
        r = synth.vowel([(450, 450), (1150, 1150), (1650, 1650), (3300, 3300)], 0.1, gain_db=-18)
        v = synth.steady(500, 2000, dur=0.3)
        snd = synth.sound(synth.silence(0.1), r, v, synth.silence(0.1))
        rough = (0.1, 0.5)  # includes the /r/
        n0, n1 = formants.refine_bounds(snd, *rough, drop_db=12.0)
        trimmed = (max(rough[0], n0), min(rough[1], n1))
        self.assertGreater(trimmed[0], 0.17)  # the quiet part is cut off
        m_rough = formants.measure_full(snd, *rough, CEIL)
        m_trim = formants.measure_full(snd, *rough, CEIL, trimmed)
        self.assertLess(m_rough.f2_20, 1700)          # start pulled toward the /r/
        self.assertTrue(close(m_trim.f2_20, 2000, 0.08))
        self.assertLess(abs(m_trim.glide[1]), 150)    # a steady vowel again
        self.assertEqual((m_rough.f1, m_rough.f2), (m_trim.f1, m_trim.f2))  # the dot is unchanged


class RefineBounds(unittest.TestCase):
    def test_finds_the_loud_vowel(self):
        snd = synth.sound(synth.silence(0.2), synth.steady(600, 1200, dur=0.2), synth.silence(0.2))
        a, b = formants.refine_bounds(snd, 0.15, 0.45, drop_db=12.0)
        self.assertAlmostEqual(a, 0.2, delta=0.03)
        self.assertAlmostEqual(b, 0.4, delta=0.03)

    def test_can_grow_up_to_the_margin(self):
        snd = synth.sound(synth.silence(0.2), synth.steady(600, 1200, dur=0.3), synth.silence(0.2))
        a, b = formants.refine_bounds(snd, 0.3, 0.4, drop_db=12.0, margin=0.06)
        self.assertGreaterEqual(a, 0.24 - 0.006)
        self.assertLessEqual(b, 0.46 + 0.006)
        self.assertLess(a, 0.3)
        self.assertGreater(b, 0.4)


if __name__ == "__main__":
    unittest.main()
