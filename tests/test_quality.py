import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from intelligence import bilibili, jobs, quality
from intelligence.store import Store, config, pack

T = 1_700_000_000
METRICS = dict.fromkeys(("views", "likes", "comments", "favorites", "shares", "followers"), 10)


class GovernanceQualityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name) / "quality.sqlite")
        context = self.store.tx()
        self.c = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        self.cfg = config(self.c)

    def collect(self, observed_at, collected_at=None, platform="douyin", source_status="success",
                scope="snapshot", target="101", items=(), **params):
        data = dict(platform=platform, scope=scope, target=target, **params)
        task = jobs.create(self.c, "collect", data)
        result = dict(status=source_status, source_url="https://example.org/evidence",
                      observed_at=observed_at, items=items, response={"count": len(items)})
        with patch.object(jobs, "stamp", return_value=collected_at or observed_at):
            jobs.record_collection(self.c, task, data, result, self.cfg)
        return task

    def observe(self, at, external_id="101", metrics=None, kind="video", platform="douyin", **opts):
        metrics = METRICS if metrics is None else metrics
        urls = {"douyin": "https://www.douyin.com/video/", "xiaohongshu": "https://www.xiaohongshu.com/explore/",
                "bilibili": "https://www.bilibili.com/video/", "webintel": "https://example.org/"}
        body = dict(external_id=external_id, url=urls[platform] + external_id, title="隔离测试", content_type=kind)
        item = dict(body, raw=body.copy(), metrics=dict(metrics))
        self.collect(at, platform=platform, items=[item], **opts)
        return self.c.execute("select id from raw_content where external_id=? and platform=?", (external_id, platform)).fetchone()[0]

    def configure(self, **values):
        self.c.execute("update settings set body=? where id=1", (pack(dict(self.cfg, governance=values)),))

    def test_all_five_windows_use_observation_ids_and_timestamps_even_when_backfilled(self):
        cid = self.observe(T, metrics=dict(METRICS, likes=100))
        for duration in quality.WINDOWS.values():
            self.observe(T - duration + 2, metrics=dict(METRICS, likes=0))
        self.observe(T + 20, metrics=dict(METRICS, likes=999))  # Outside the requested as-of.
        for label, entry in quality.windows(self.c, cid, T).items():
            self.assertEqual(entry["actual_seconds"], quality.WINDOWS[label] - 2)
            self.assertEqual((entry["start"]["at"], entry["end"]["at"]), (T - quality.WINDOWS[label] + 2, T))
            for ref in (entry["start"], entry["end"]):
                self.assertEqual(self.c.execute("select evidence from metric_snapshot where id=?",
                                                (ref["snapshot_id"],)).fetchone()[0], ref["evidence_id"])
            self.assertEqual((entry["change"]["likes"], entry["change"]["views"], entry["status"]), (100, 0, "observed"))

    def test_missing_fields_and_sparse_baselines_stay_null(self):
        cid = self.observe(T - 3590, metrics={"likes": None, "shares": 4})
        first = quality.windows(self.c, cid, T - 3590)
        self.assertTrue(all(entry["status"] == "no_baseline" for entry in first.values()))
        self.observe(T, metrics={"likes": 300, "shares": 0})
        result = quality.windows(self.c, cid, T)
        self.assertEqual(result["1h"]["status"], "partial")
        self.assertEqual(result["1h"]["change"]["shares"], -4)
        self.assertIsNone(result["1h"]["change"]["likes"])
        self.assertIsNone(result["6h"]["start"])
        self.assertIsNone(result["6h"]["change"]["shares"])
        self.assertEqual(result["6h"]["status"], "outside_tolerance")
        self.configure(window_tolerance_ratio=0)
        self.assertEqual(quality.windows(self.c, cid, T)["1h"]["status"], "outside_tolerance")
        before = quality.windows(self.c, cid, T - 4000)
        self.assertTrue(all(entry["end"] is None and entry["status"] == "no_snapshot" for entry in before.values()))
        with self.assertRaises(LookupError):
            quality.windows(self.c, "does-not-exist")

    def test_quality_tracks_missing_and_decreasing_counters_and_has_configurable_gate(self):
        cid = self.observe(T)
        q = quality.get(self.c, cid, T)
        self.assertEqual((q["status"], q["auto_eligible"], q["last_success_at"]), ("fresh", True, T))
        self.configure(min_confidence=1)
        self.assertFalse(quality.get(self.c, cid, T)["auto_eligible"])
        self.observe(T + 3600)
        self.assertTrue(quality.get(self.c, cid, T + 3600)["auto_eligible"])
        self.observe(T + 5400, metrics=dict(METRICS, likes=None))
        self.observe(T + 7200, metrics=dict(METRICS, likes=2, favorites=None))
        q = quality.get(self.c, cid, T + 7200)
        self.assertEqual((q["status"], q["auto_eligible"], q["regressed_metrics"], q["missing_metrics"]),
                         ("partial", False, ["likes"], ["favorites"]))
        self.assertEqual(q["regression_baselines"]["likes"]["at"], T + 3600)
        self.assertLess(q["confidence"], 1)
        self.configure(stale_hours=1)
        q = quality.get(self.c, cid, T + 14400)
        self.assertEqual(q["status"], "stale")
        self.assertIn("counter_decrease", q["issues"])
        self.assertFalse(q["auto_eligible"])

    def test_scope_specific_failures_keep_last_success_and_do_not_contaminate_other_items(self):
        cid = self.observe(T, scope="keyword", query="python")
        self.collect(T + 5, scope="keyword", query="other", source_status="blocked")
        self.collect(T + 10, scope="snapshot", target="999", source_status="failed")
        self.assertEqual(quality.get(self.c, cid, T + 10)["status"], "fresh")
        task = self.collect(T + 20, scope="snapshot", source_status="blocked")
        self.collect(T + 25, scope="keyword", query="python")
        q = quality.get(self.c, cid, T + 25)
        self.assertEqual((q["status"], q["source"]["task"], q["last_success_at"]), ("failed", task, T))
        self.assertFalse(q["auto_eligible"])
        self.c.execute("update tasks set state='blocked' where id=?", (task,))
        jobs.retry(self.c, task)
        self.assertEqual(quality.get(self.c, cid, T + 25)["source"]["task"], task)
        self.observe(T + 30, source_status="partial")
        self.assertEqual(quality.get(self.c, cid, T + 31)["status"], "partial")
        self.observe(T + 40)
        self.assertEqual(quality.get(self.c, cid, T + 41)["status"], "fresh")
        self.assertEqual(quality.get(self.c, cid, T + 15)["status"], "fresh")

    def test_percentiles_group_by_native_metric_platform_type_and_effective_time(self):
        cid = self.observe(T, metrics=dict(METRICS, likes=2, followers=None))
        self.observe(T, "102", metrics=dict(METRICS, likes=2))
        self.observe(T, "103", metrics=dict(METRICS, likes=4))
        self.observe(T, "104", metrics=dict(METRICS, likes=1), kind="image")
        self.observe(T, "105", metrics=dict(METRICS, likes=1), platform="xiaohongshu")
        self.observe(T + 3600, "102", metrics=dict(METRICS, likes=100), kind="image")
        ranks = quality.percentiles(self.c, cid, T)
        self.assertEqual(ranks["metrics"]["likes"], {"percentile": 25.0, "value": 2, "sample_size": 3})
        self.assertEqual(ranks["metrics"]["followers"], {"percentile": None, "value": None, "sample_size": 2})
        self.assertEqual(quality.percentiles(self.c, cid, T + 3600)["metrics"]["likes"]["percentile"], 0)
        bid = self.observe(T, "BV1fmKc6DEWk", platform="bilibili", metrics=dict.fromkeys(bilibili.METRICS, 10))
        self.assertEqual(quality.percentiles(self.c, bid, T)["metrics"]["coins"],
                         {"percentile": None, "value": 10, "sample_size": 1})

    def test_hot_topic_gauge_may_fall_and_editorial_items_have_no_engagement_requirement(self):
        cid = self.observe(T - 3600, "topic-1", metrics={"hot_level": 8}, kind="hot_topic")
        self.observe(T, "topic-1", metrics={"hot_level": 2}, kind="hot_topic")
        self.assertEqual(quality.windows(self.c, cid, T)["1h"]["change"], {"hot_level": -6})
        self.assertEqual(quality.get(self.c, cid, T)["status"], "fresh")
        data = dict(platform="webintel", observed_at=T, records=[{"title": "示例"}], provenance="隔离测试",
                    source_url="https://example.org/news")
        task = jobs.create(self.c, "import", data)
        with patch.object(jobs, "stamp", return_value=T):
            jobs.record_collection(self.c, task, data, dict(status="success", source_url=data["source_url"],
                items=[dict(external_id="article:01", url=data["source_url"], title="示例", content_type="article",
                            raw=data["records"][0], metrics={})]), self.cfg)
        aid = self.c.execute("select id from raw_content where platform='webintel'").fetchone()[0]
        self.assertEqual(quality.get(self.c, aid, T)["status"], "fresh")
        self.assertEqual(quality.percentiles(self.c, aid, T)["metrics"], {})
        self.assertEqual(quality.windows(self.c, aid, T)["30d"]["status"], "not_applicable")

    def test_legacy_data_with_no_evidence_remains_inspectable_but_ineligible(self):
        cid = self.observe(T)
        self.c.execute("update metric_snapshot set evidence=null where content=?", (cid,))
        self.c.execute("pragma query_only=on")
        q = quality.get(self.c, cid, T)
        self.assertEqual((q["status"], q["last_success_at"], q["auto_eligible"]), ("partial", None, False))
        self.assertIn("missing_evidence", q["issues"])
        self.assertEqual(quality.percentiles(self.c, cid, T)["metrics"]["likes"]["sample_size"], 0)
        self.assertEqual(quality.get(self.c, cid, T - 100)["status"], "failed")
