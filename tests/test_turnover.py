import unittest

from tests.helpers import load
from totoplan_data import turnover
from totoplan_data.sources import operator

ORDER = list(range(1540, 1550))   # operator rounds 13..22 (P13..P22 in the research)


def seq():
    res = load("op_results.json")
    return [(rid, operator.parse_result(res[str(rid)]).tiers) for rid in ORDER]


class TurnoverTest(unittest.TestCase):
    def test_pool_from_clean_round(self):
        # P22 (1549) had winners but also a rollover in: its 15-tier is not clean.
        tiers = seq()[-1][1]
        clean = turnover.pool_of(tiers, [14, 13, 12])
        expect = (1229 * 24439.89 + 14130 * 2007.63 + 101015 * 330.38) / 0.55
        self.assertAlmostEqual(clean, expect, places=2)

    def test_pool_uses_all_tiers_when_all_have_winners(self):
        # P15 (1542): 118 winners at 15, 14, 13 and 12 all had winners; the 4 tier shares add to 1.
        tiers = dict(seq())[1542]
        full = turnover.pool_of(tiers, [15, 14, 13, 12])
        total = sum(c * p for c, p in tiers.values())
        self.assertAlmostEqual(full, total, places=2)

    def test_carryover_chain_matches_the_operator_figures(self):
        c = turnover.chain(seq())
        # P18 had no 15: the operator shows 37,634,106.02 as its 15-tier amount (the rollover).
        self.assertAlmostEqual(c[1545]["carry_out"], 37634106.02, delta=37634106.02 * 0.001)
        self.assertEqual(c[1546]["carry_in"], c[1545]["carry_out"])
        self.assertEqual(c[1546]["carry_out"], 0.0)       # P19 had 10 winners
        # P20 and P21 had none in a row: the chain adds up.
        self.assertAlmostEqual(c[1547]["carry_out"], 45624157.09, delta=45624157.09 * 0.001)
        self.assertAlmostEqual(c[1548]["carry_out"], 93395659.54, delta=93395659.54 * 0.001)
        # P22: carry came in (so its 15-tier is not clean), 56 winners reset it.
        self.assertAlmostEqual(c[1549]["carry_in"], c[1548]["carry_out"])
        self.assertEqual(c[1549]["carry_out"], 0.0)

    def test_oldest_round_has_unknown_carry_in(self):
        c = turnover.chain(seq())
        self.assertIsNone(c[1540]["carry_in"])
        self.assertEqual(c[1541]["carry_in"], 0.0)

    def test_missing_result_makes_carry_unknown(self):
        s = seq()
        s[5] = (s[5][0], None)    # no result for P18
        c = turnover.chain(s)
        self.assertIsNone(c[1545]["carry_out"])
        self.assertIsNone(c[1546]["carry_in"])

    def test_turnover_is_median_of_last_eight_over_payout_ratio(self):
        c = turnover.chain(seq())
        pools = sorted(c[r]["pool"] for r in ORDER[-8:] if c[r]["pool"] is not None)
        mid = (pools[3] + pools[4]) / 2
        want = int(round(mid / 0.775, -5))
        got = turnover.estimate_turnover(c, ORDER)
        self.assertEqual(got, want)
        self.assertEqual(got % 100000, 0)
        self.assertTrue(50_000_000 < got < 400_000_000)

    def test_no_results_gives_no_estimate(self):
        self.assertIsNone(turnover.estimate_turnover({}, [1, 2]))

    def test_payout_ratio_matches_the_app(self):
        self.assertEqual(turnover.PAYOUT_RATIO, 0.775)
        self.assertAlmostEqual(sum(turnover.SHARES.values()), 1.0)


if __name__ == "__main__":
    unittest.main()
