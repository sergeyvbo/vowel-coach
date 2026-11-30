import unittest
from unittest import mock

from app import settings
from app.vowels import TARGET_SET, get_target, get_targets

from .test_players import PlayerStore


class Strictness(PlayerStore):  # PlayerStore: a fresh settings file per test
    def test_default_and_validation(self):
        self.assertEqual(settings.strictness(), "balanced")
        with self.assertRaises(ValueError):
            settings.set_strictness("harsh")
        settings.set_strictness("lenient")
        self.assertEqual(settings.strictness(), "lenient")
        with mock.patch.object(settings, "_cache", None):  # persisted: survives a restart
            self.assertEqual(settings.strictness(), "lenient")

    @unittest.skipUnless(TARGET_SET == "sentence", "isolated-word targets have one spread")
    def test_levels_change_the_spread_not_the_mean(self):
        for voice in ("man", "woman", "child"):
            by = {lv: {t.id: t for t in get_targets(voice, lv)} for lv in settings.STRICTNESS}
            for v in by["balanced"]:
                with self.subTest(voice=voice, vowel=v):
                    self.assertEqual({(t[v].f1, t[v].f2, t[v].dur_ratio) for t in by.values()}.__len__(), 1)
                    # per axis lenient >= balanced >= strict (equal where a level is capped)
                    for ax in ("sd_f1", "sd_f2"):
                        sd = {lv: getattr(by[lv][v], ax) for lv in by}
                        self.assertGreaterEqual(sd["lenient"], sd["balanced"])
                        self.assertGreaterEqual(sd["balanced"], sd["strict"])
            area = {lv: sum(t.sd_f1 * t.sd_f2 for t in by[lv].values()) for lv in by}
            self.assertGreater(area["lenient"], area["balanced"])
            self.assertGreater(area["balanced"], area["strict"])

    def test_targets_follow_the_setting(self):
        settings.set_strictness("strict")
        self.assertEqual(get_target("ih", "man"), get_target("ih", "man", "strict"))
        settings.set_strictness("lenient")
        self.assertEqual(get_target("ih", "man"), get_target("ih", "man", "lenient"))


if __name__ == "__main__":
    unittest.main()
