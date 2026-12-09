import unittest

from intelligence.ad_math import evaluate, review


class AdMathTest(unittest.TestCase):
    def test_natural_rank_uses_real_denominators_and_midrank_only(self):
        prior = [dict(views=100, leads=n) for n in (1, 2, 3)]
        prior += [dict(views=0, leads=0), dict(views=None, leads=1)]
        result = evaluate(50, 1, prior, 3, "100")
        self.assertEqual((result["conversion_pct"], result["percentile"], result["samples"]), (2, 50, 3))
        self.assertEqual(result["ceiling_cpl"], "33.33")
        self.assertIsNone(result["recommended_budget"])
        self.assertIsNone(result["feasible_leads"])
        self.assertIsNone(evaluate(50, 1, prior, 3, "100", min_samples=4)["percentile"])
        self.assertEqual(evaluate(20, 0, prior, 3, "100")["percentile"], 0)
        self.assertIsNone(evaluate(0, 0, prior, 3, "100")["percentile"])

    def test_paid_scenario_respects_cap_without_organic_data(self):
        result = evaluate(None, None, [], 5, "0.29", "0.10")
        self.assertIsNone(result["conversion_pct"])
        self.assertEqual((result["recommended_budget"], result["feasible_leads"]), ("0.29", 2))
        self.assertEqual(result["ceiling_cpl"], "0.05")
        result = evaluate(30, 1, [], 3, "100.00", "0.10")
        self.assertEqual((result["recommended_budget"], result["feasible_leads"]), ("0.30", 3))

    def test_paid_review_half_up_missing_and_zero(self):
        report = review("3.01", 300, 10, 2, "6.02")
        self.assertEqual([report[k] for k in ("ctr_pct","conversion_pct","cpl","roas")],
                         [3.33, 20, "1.51", "2.00"])
        report = review("0", 0, 0, 0, None)
        for key in ("ctr_pct","conversion_pct","cpl","roas"):
            self.assertIsNone(report[key])
        self.assertEqual(review("1", 100, None, None, "0")["roas"], "0.00")
        self.assertEqual(review("2", 100, 10, 0, None)["conversion_pct"], 0)

    def test_invalid_values_are_rejected(self):
        for invalid in ("-1", "1e2", "NaN", 2.15, True, "0.001", ""):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                evaluate(100, 3, [], 1, invalid)
        for args in [(1, 2, [], 1, "3"), (None, True, [], 1, "1"),
                     (100, 4, [None], 1, "1"), (1, 0, [], 0, "1"),
                     (2, 0, [], 1, "5", "0")]:
            with self.assertRaises(ValueError):
                evaluate(*args)
        for row in [(1, 2, 1), (2, 1, 2), (0, None, 1), (-1, 0, 0), (True, 0, 0)]:
            with self.assertRaises(ValueError):
                review("1", *row, None)
