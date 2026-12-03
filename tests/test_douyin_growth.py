import tempfile
import unittest
from pathlib import Path

from intelligence import catalog, insights, jobs, service
from intelligence.store import Store, config, pack, stamp


class DouyinGrowthTests(unittest.TestCase):
    def test_adjacent_counts_and_hourly_threshold(self):
        rule = {"min_window_minutes": 60, "min_interactions_per_hour": 100}
        changes = {"likes": 150, "comments": 20, "favorites": 20, "shares": 10}
        cases = [
            (7200, changes, True, "evaluated"),
            (7200, dict(changes, likes=149, followers=900000), False, "evaluated"),
            (3600, dict.fromkeys(changes, 0), False, "evaluated"),
            (3599, changes, None, "short_window"),
            (None, {}, None, "no_previous_snapshot"),
            (3600, dict(changes, likes=None), None, "missing_counts"),
            (3600, {"likes": 150}, None, "missing_counts"),
            (3600, dict(changes, shares=-1), None, "counter_decrease"),
        ]
        for window, delta, fast, reason in cases:
            with self.subTest(window=window, delta=delta):
                result = insights.douyin_growth({}, {"window_seconds": window, "change": delta}, rule)
                self.assertIs(result["is_fast"], fast)
                self.assertEqual(result["reason"], reason)
                if fast is None:
                    self.assertIsNone(result["interactions_per_hour"])
        topic = insights.douyin_growth({"content_type": "hot_topic"}, {"window_seconds": 3600, "change": changes}, rule)
        self.assertEqual((topic["is_fast"], topic["reason"]), (None, "not_applicable"))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name) / "growth.sqlite")

    def test_old_settings_and_clients_preserve_current_growth_rule(self):
        legacy = catalog.DEFAULT_SETTINGS.copy()
        del legacy["douyin_growth"]
        with self.store.tx() as c:
            c.execute("update settings set body=? where id=1", (pack(legacy),))
            self.assertEqual(config(c)["douyin_growth"], catalog.DEFAULT_SETTINGS["douyin_growth"])
        rule = {"min_window_minutes": 15, "min_interactions_per_hour": 90}
        self.store.configure(dict(legacy, douyin_growth=rule))
        self.store.configure(legacy)
        with self.store.connect() as c:
            self.assertEqual(config(c)["douyin_growth"], rule)
        for key in rule:
            for invalid in (0, -1, True, 1.1):
                with self.subTest(key=key, invalid=invalid), self.assertRaises(ValueError):
                    self.store.configure(dict(legacy, douyin_growth=dict(rule, **{key: invalid})))

    def test_imports_detail_list_trends_and_scoring_share_the_rule(self):
        at = int(stamp()) - 8000
        url = "https://www.douyin.com/video/101"
        def observe(offset, likes):
            row = {"aweme_id": "101", "title": "Codex 教学（隔离测试）", "observed_at": at + offset,
                   "metrics": {"likes": likes, "comments": 10, "favorites": 20, "shares": 30}}
            return row

        # Deliberately import the middle snapshot last to exercise window repair for legacy derived rows.
        with self.store.tx() as c:
            jobs.create(c, "import", {"platform": "douyin", "provenance": "隔离测试", "source_url": url,
                                      "observed_at": at, "records": [observe(0, 10), observe(7200, 120), observe(3600, 20)]})
        jobs.run_one(self.store)

        def verify(fast, score, rate):
            with self.store.connect() as c:
                entry, = service.content(c, "douyin")
                snapshots = service.history(c, entry["id"])["snapshots"]
                self.assertEqual(len(snapshots), 3)
                growth = entry["derived"]["rapid_growth"]
                self.assertEqual(growth, snapshots[0]["derived"]["rapid_growth"])
                self.assertIs(growth["is_fast"], fast)
                self.assertEqual(growth["interactions_per_hour"], rate)
                self.assertIsNone(snapshots[-1]["derived"]["rapid_growth"]["is_fast"])
                trend = insights.report(c, "trend")["observed_growth"]
                self.assertEqual(len(trend), int(fast is True))
                if trend:
                    self.assertEqual(trend[0]["rapid_growth"], growth)
                candidate, = insights.report(c, "topics")["candidates"]
                self.assertEqual(candidate["rapid_growth"], growth)
                self.assertEqual(candidate["score"], score)
                self.assertEqual(candidate["evidence"], snapshots[0]["evidence"])
        verify(True, 10, 100)
        with self.store.connect() as c:
            cfg = config(c)
        cfg["douyin_growth"]["min_interactions_per_hour"] = 101
        self.store.configure(cfg)
        verify(False, 9, 100)
        cfg["douyin_growth"]["min_window_minutes"] = 61
        self.store.configure(cfg)
        verify(None, 9, None)
