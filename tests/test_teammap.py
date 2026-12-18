import os
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS

from totoplan_data.teammap import TeamMap, norm

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
T0 = datetime(2026, 12, 19, 17, 0, tzinfo=timezone.utc)


def m(ext, home, away, dt=T0):
    return NS(ext_id=ext, home=home, away=away, kickoff=dt)


def ev(home, away, dt=T0):
    return NS(home=home, away=away, kickoff_utc=dt)


class TeamMapTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tm = TeamMap.load(os.path.join(ROOT, "team_map.json"))

    def test_turkish_folding(self):
        self.assertEqual(norm("İSTANBULSPOR"), "istanbulspor")     # İ -> i
        self.assertEqual(norm("Fenerbahçe Spor Kulübü"), "fenerbahce")
        self.assertEqual(norm("Çaykur Rizespor A.Ş."), "caykur rizespor")
        self.assertEqual(norm("IĞDIR FK"), "igdir")                # I -> ı -> i
        self.assertEqual(norm("Şanlıurfaspor"), "sanliurfaspor")

    def test_suffix_tokens_are_dropped_but_never_all(self):
        self.assertEqual(norm("Galatasaray A.Ş."), "galatasaray")
        self.assertEqual(norm("Başakşehir FK"), "basaksehir")
        self.assertEqual(norm("Futbol Kulübü"), "futbol kulubu")  # only suffixes: kept
        self.assertTrue(norm("FK"))  # only a suffix: kept

    def test_alias_scores_one(self):
        self.assertEqual(self.tm.score("Tümosan Konyaspor", "Konyaspor"), 1.0)
        self.assertEqual(self.tm.score("B. Leverkusen", "Bayer Leverkusen"), 1.0)
        self.assertEqual(self.tm.score("Leipzig", "RB Leipzig"), 1.0)

    def test_fuzzy_score_without_alias(self):
        self.assertGreater(self.tm.score("Zonguldak Kömürspor", "Zonguldak Komurspor"), 0.95)
        self.assertLess(self.tm.score("Galatasaray", "Fenerbahçe"), 0.5)

    def test_short_names(self):
        self.assertEqual(self.tm.short("Tümosan Konyaspor"), "Konyaspor")
        self.assertEqual(self.tm.short("Kasımpaşa A.Ş."), "Kasımpaşa")
        self.assertEqual(self.tm.short("Bilinmeyen Spor Kulübü"), "Bilinmeyen")
        self.assertEqual(self.tm.short("Beşiktaş"), "Beşiktaş")   # 'aş' inside a word stays
        self.assertEqual(TeamMap().short("Zeytinburnuspor AŞ"), "Zeytinburnuspor")
        self.assertIsNone(self.tm.short("Çok Uzun Bir Takım Adı Futbol Anonim"))
        for v in self.tm.short_map.values():
            self.assertLessEqual(len(v), 20)

    def test_pairs_by_alias_and_time(self):
        matches = [m(1, "Tümosan Konyaspor", "ikas Eyüpspor"),
                   m(2, "Rams Başakşehir", "Erzurumspor FK", T0 + timedelta(hours=2))]
        events = [ev("Başakşehir", "Erzurumspor", T0 + timedelta(hours=2)),
                  ev("Konyaspor", "Eyüpspor")]
        pairs, log = self.tm.match_events(matches, events)
        self.assertEqual(pairs[1][0].home, "Konyaspor")
        self.assertEqual(pairs[2][0].home, "Başakşehir")
        self.assertEqual(log, [])  # alias hits are not logged

    def test_kickoff_window_blocks_a_pair(self):
        pairs, _ = self.tm.match_events([m(1, "Galatasaray", "Alanyaspor")],
                                        [ev("Galatasaray", "Alanyaspor", T0 + timedelta(hours=5))])
        self.assertEqual(pairs, {})

    def test_fuzzy_pair_is_logged_below_095(self):
        tm = TeamMap()
        pairs, log = tm.match_events([m(1, "Bodrum Belediyespor", "Sarıyer Gençlik")],
                                     [ev("Bodrum Belediye", "Sariyer Genclik")])
        self.assertIn(1, pairs)
        self.assertEqual(len(log), 1)
        self.assertIn("fuzzy", log[0])

    def test_ambiguous_pair_is_not_forced(self):
        tm = TeamMap()
        # Two similar events for one match; both are weak, so no unique best.
        pairs, _ = tm.match_events([m(1, "Aksaray Spor", "Belen Ada")],
                                   [ev("Aksa Sport", "Bela Ada"), ev("Aksar Sporu", "Belena Adas")])
        self.assertEqual(pairs, {})

    def test_one_event_serves_one_match(self):
        matches = [m(1, "Galatasaray", "Alanyaspor"), m(2, "Galatasaray", "Alanyaspor")]
        pairs, _ = self.tm.match_events(matches, [ev("Galatasaray", "Alanyaspor")])
        self.assertEqual(len(pairs), 1)


if __name__ == "__main__":
    unittest.main()
