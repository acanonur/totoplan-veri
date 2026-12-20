import copy
import unittest

from tests.test_build import make_bulletin
from tests.helpers import NOW
from totoplan_data import build, validate


def good():
    return build.build_document(build.finalize([make_bulletin()], NOW), NOW, 900)


class ValidateTest(unittest.TestCase):
    def test_good_document_passes(self):
        self.assertEqual(validate.validate(good()), [])

    def test_empty_list_is_valid(self):
        self.assertEqual(validate.validate(build.build_document([], NOW, 7200)), [])

    def check(self, mutate, needle):
        d = copy.deepcopy(good())
        mutate(d)
        errs = validate.validate(d)
        self.assertTrue(any(needle in e for e in errs), (needle, errs))

    def test_schema_must_be_one(self):
        self.check(lambda d: d.update(schema=2), "schema")

    def test_active_bulletins_must_be_a_list(self):
        self.check(lambda d: d.update(active_bulletins={}), "array")

    def test_matches_must_be_fifteen(self):
        self.check(lambda d: d["active_bulletins"][0]["matches"].pop(), "exactly 15")

    def test_match_numbers_once_each(self):
        def f(d):
            d["active_bulletins"][0]["matches"][1]["no"] = 1
        self.check(f, "1..15")

    def test_program_no_positive(self):
        self.check(lambda d: d["active_bulletins"][0].update(program_no=0), "program_no")

    def test_closes_at_required_and_z(self):
        self.check(lambda d: d["active_bulletins"][0].update(closes_at="2026-12-18T19:55:00+03:00"), "closes_at")

    def test_blank_name(self):
        self.check(lambda d: d["active_bulletins"][0]["matches"][0].update(home="  "), "blank")

    def test_play_pct_sum(self):
        self.check(lambda d: d["active_bulletins"][0]["matches"][0].update(play_pct=[50, 30, 30]), "sum")

    def test_prob_must_be_positive_and_sum_to_one(self):
        self.check(lambda d: d["active_bulletins"][0]["matches"][0].update(prob=[0.5, 0.5, 0.0]), "prob")
        self.check(lambda d: d["active_bulletins"][0]["matches"][0].update(prob=[0.5, 0.2, 0.1]), "sum")

    def test_prob_src_is_odds_or_null_and_matches_prob(self):
        m0 = lambda d: d["active_bulletins"][0]["matches"][0]
        self.check(lambda d: m0(d).update(prob_src="crowd"), "prob_src")
        self.check(lambda d: m0(d).update(prob_src=None), "both set or both null")
        self.check(lambda d: m0(d).update(prob=None, prob_src=None), "value needs prob")

    def test_exactly_one_default(self):
        self.check(lambda d: d["active_bulletins"][0].update(is_default=False), "is_default")

    def test_title_length(self):
        self.check(lambda d: d["active_bulletins"][0].update(title="x" * 41), "title")

    def test_short_name_length(self):
        self.check(lambda d: d["active_bulletins"][0]["matches"][0].update(home_short="x" * 21), "home_short")

    def test_size_cap(self):
        self.check(lambda d: d["active_bulletins"][0].update(pad="x" * 600000) or
                   d.update(notice_tr=None), "512 KB")

    def test_unsorted_bulletins(self):
        def f(d):
            b = copy.deepcopy(d["active_bulletins"][0])
            b["program_no"], b["id"], b["is_default"] = 376, "sportoto-376", False
            b["closes_at"] = "2026-12-01T10:00:00Z"
            d["active_bulletins"].append(b)
        self.check(f, "sorted")


if __name__ == "__main__":
    unittest.main()
