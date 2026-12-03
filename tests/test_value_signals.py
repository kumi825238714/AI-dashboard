"""Real SQLite paths with isolated, deliberately authored observations."""
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from intelligence import hotspots, jobs, store, value_signals, xiaohongshu


class ValueSignalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = store.Store(Path(tmp.name) / "test.sqlite")
        tx = self.db.tx()
        self.c = tx.__enter__()
        self.addCleanup(tx.__exit__, None, None, None)
        self.at = int(time.time()) - 120
        self.cfg = store.config(self.c)

    def collect(self, item, at, platform="douyin", scope="snapshot", target=None, collected=None):
        data = {"platform": platform, "scope": scope, "target": target or item["external_id"]}
        task = jobs.create(self.c, "collect", data)
        result = {"status": "success", "source_url": "https://example.test/source",
                  "response": {"fixture": item}, "items": [item], "observed_at": at}
        with patch.object(jobs, "stamp", return_value=collected or at):
            jobs.record_collection(self.c, task, data, result, self.cfg)
        return self.c.execute("select id from raw_content where platform=? and external_id=?",
                              (platform, item["external_id"])).fetchone()[0]

    def observe(self, ext, at, likes, *, collected=None, title="AI 入门教程：提示词实操", **body):
        obj = dict(url=f"https://www.douyin.com/video/{ext}", external_id=ext,
                   content_type="video", title=title, **body)
        return self.collect(dict(obj, raw=obj, metrics={"likes": likes}), at, collected=collected)

    def freeze(self, cid):
        return value_signals.freeze(self.c, hotspots.for_content(self.c, cid), self.at)

    def test_growth_percentile_and_education_keep_native_evidence(self):
        self.observe("100", self.at - 3600, 100)
        cid = self.observe("100", self.at, 125, published_at=self.at-3*86400)
        self.observe("200", self.at, 50, title="音乐粉丝俱乐部")
        result = self.freeze(cid)
        factors = result["factors"]
        self.assertEqual(factors["growth"]["value"], 85.71)
        proof, = factors["growth"]["evidence"]
        self.assertEqual((proof["metric"], proof["actual_seconds"], proof["baseline"], proof["current"]),
                         ("likes", 3600, 100, 125))
        self.assertNotEqual(proof["start"]["snapshot_id"], proof["end"]["snapshot_id"])
        self.assertEqual(factors["freshness"]["value"], 50)
        self.assertEqual(factors["relevance"]["value"], 100)
        self.assertEqual(result["indicators"]["platform_heat"]["value"], 100)
        self.assertEqual(result["indicators"]["platform_heat"]["evidence"][0]["sample_size"], 2)
        self.assertIsNone(factors["demand"]["value"])
        self.assertIsNone(factors["acquisition"]["value"])
        self.assertIsNone(result["indicators"]["spread_potential"]["value"])
        self.assertIsNone(result["indicators"]["competition"]["value"])
        self.assertFalse(result["eligible"])  # partial native metrics
        json.dumps(result, allow_nan=False)

    def test_flat_real_count_differs_from_missing_baseline_and_late_evidence(self):
        cid = self.observe("111", self.at-3600, 10)
        self.observe("111", self.at, 10)
        self.assertEqual(self.freeze(cid)["factors"]["growth"]["value"], 0)
        no_base = self.observe("112", self.at, 90, title="AI 课程报名试听")
        factors = self.freeze(no_base)["factors"]
        self.assertIsNone(factors["growth"]["value"])
        self.assertIsNone(factors["freshness"]["value"])
        self.assertEqual(factors["acquisition"]["value"], 85)
        self.observe("112", self.at-3600, 30, collected=self.at+50, title="AI 课程报名试听")
        self.assertIsNone(self.freeze(no_base)["factors"]["growth"]["value"])
        # A row observed before the cutoff but only received later must not give any score.
        future = self.observe("999", self.at, 50, collected=self.at + 1, title="AI 课程未来数据")
        snapshot = self.freeze(future)
        self.assertFalse(snapshot["eligible"])
        self.assertTrue(all(v["value"] is None for v in snapshot["factors"].values()))

    def test_questions_use_comment_evidence_and_remain_private_in_explanations(self):
        nid = "abcdef012345678901234567"
        note = xiaohongshu.normalize_record({"note_id":nid, "title":"零基础 AI 入门教程", "type":"normal"})
        cid = self.collect(note, self.at-3, platform="xiaohongshu")
        self.assertIsNone(self.freeze(cid)["factors"]["demand"]["value"])
        record = {"id":"c7", "post_id":nid, "text":"有没有课？"}
        comment = xiaohongshu.datax_comment(record, {"scope":"comments","target":nid}, "https://example.test/source")
        comment_cid = self.collect(comment, self.at, platform="xiaohongshu", scope="comments", target=nid)
        result = self.freeze(cid)["factors"]["demand"]
        self.assertEqual(result["value"], 50)
        self.assertNotIn(record["text"], result["reason"])
        proof, = result["evidence"]
        evidence = self.c.execute("select evidence from metric_snapshot where content=?", (comment_cid,)).fetchone()[0]
        self.assertEqual((proof["evidence_id"], proof["question"]), (evidence, record["text"]))

    def test_empty_and_future_metadata_do_not_become_automatic_scores(self):
        cid = self.observe("123", self.at, 0, title="", published_at=self.at+1000)
        result = self.freeze(cid)
        self.assertIsNone(result["factors"]["freshness"]["value"])
        self.assertIsNone(result["factors"]["relevance"]["value"])
        self.assertIsNone(result["indicators"]["knowledge_value"]["value"])

    def test_competition_requires_distinct_native_authors_of_same_event(self):
        cid = self.observe("701", self.at, 3, author_id="one", published_date="2023-01-01")
        self.observe("702", self.at, 5, author_id="one", published_date="2023-01-01")
        self.assertIsNone(self.freeze(cid)["indicators"]["competition"]["value"])
        self.observe("703", self.at, 4, author_id="two", published_date="2023-01-01")
        scores = self.freeze(cid)
        rank = scores["indicators"]["competition"]
        self.assertEqual(rank["value"], 50)
        self.assertEqual({v["author_id"] for v in rank["evidence"]}, {"one", "two"})
        self.assertEqual(scores["factors"]["freshness"]["evidence"][0]["precision"], "date")
