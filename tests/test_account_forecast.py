import unittest

from intelligence.account_forecast import forecast


def rows(values):
    return [{"date":f"2026-01-{i:02d}", "followers":value, "views":0}
            for i, value in enumerate(values, 1)]


class AccountForecastTest(unittest.TestCase):
    def test_calendar_day_spacing_missing_and_measured_zero(self):
        history = rows([10, None, 14, None, 18, 20])
        result = forecast(reversed(history), "followers", horizon=2)
        self.assertEqual((result["samples"],result["daily_change"],result["prediction"]), (4,2,24))
        self.assertEqual((result["as_of"],result["target_date"]),("2026-01-06","2026-01-08"))
        self.assertEqual((result["backtest_n"],result["backtest_mae"]), (0,None))
        zero = forecast(history,"views")
        self.assertEqual((zero["status"],zero["last"],zero["prediction"]), ("ready",0,0))
        self.assertEqual((zero["backtest_n"],zero["backtest_mae"]),(3,0))

    def test_window_latest_gap_and_small_samples(self):
        for history in ([], rows([1,2]),rows([1,2,3,None]),rows([1,2,3,None,5])):
            result = forecast(history, "followers", window=3)
            self.assertEqual(result["status"],"insufficient")
            self.assertIsNone(result["prediction"])
            self.assertIsNone(result["daily_change"])
        old = forecast(rows([1,2,3,None]), "followers")
        self.assertEqual((old["samples"],old["last"],old["as_of"]),(3,None,"2026-01-04"))
        self.assertEqual(forecast(rows([1,2,3]),"followers",min_samples=4)["status"],"insufficient")
        self.assertEqual(forecast(rows([9999,4,2,0]),"followers",window=3)["prediction"],0)

    def test_walk_forward_never_uses_target_or_unmatched_days(self):
        # The first three points predict 50 on day 5. Day 4 must not leak into the fit.
        result = forecast(rows([10,20,30,900,61]),"followers",horizon=2)
        self.assertEqual((result["backtest_n"],result["backtest_mae"]),(1,11))
        large = forecast(rows([10**12-1,10**12-2,10**12-3]),"followers")
        self.assertEqual(large["prediction"],10**12-4)

    def test_bad_inputs(self):
        for history in (rows([1])*2, rows([True]), rows([-1]), rows([1.0]),
                        [{"date":"2026-02-29","followers":3}]):
            with self.assertRaises(ValueError):
                forecast(history,"followers")
        for opts in (dict(horizon=0), dict(window=366),dict(horizon=True)):
            with self.assertRaises(ValueError):
                forecast([],"views",**opts)
        with self.assertRaises(ValueError):
            forecast([],"shares")
