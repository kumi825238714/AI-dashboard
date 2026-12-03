import tempfile
import unittest
from pathlib import Path

from intelligence import insights, jobs, xiaohongshu as xhs
from intelligence.store import Store, config, stamp


NOTE = "a" * 24
OTHER = "b" * 24


def response(scope, records, **meta):
    job = {"scope": scope, "target": NOTE}
    return xhs.datax_result(job, {"code": "ok", "data": {"items": records}, "meta": meta})


class FieldEvidenceTests(unittest.TestCase):
    def test_metadata_and_row_flags_are_applied_before_analysis(self):
        record = {"id": NOTE, "title": "原始问题？", "text": "第一步 求教程",
                  "comments": [{"id": "c", "text": "有没有课？"}], "metrics": {"views": 100, "likes": 0},
                  "author": {"name": "作者", "followers": 12}, "hashtags": ["课程"], "type": "video",
                  "ext": {"duration": 5, "cover_url": "https://example.org/c.png"},
                  "approximate": [{"field": "title"}, {"field": "ext.duration"}]}
        envelope = {"code": "ok", "data": {"item": record}, "meta": {"unavailable": {
            key: "capability" for key in ("text", "hashtags", "metrics.views", "author.followers", "comments.text", "ext.cover_url")}}}
        item, = xhs.datax_result({"scope": "snapshot", "target": NOTE}, envelope)["items"]
        self.assertIs(item["raw"], record)
        for key in ("title", "body", "description", "tags", "duration_seconds", "cover"):
            self.assertIsNone(item[key])
        self.assertEqual((item["author"], item["content_type"], item["metrics"]["likes"]), ("作者", "video", 0))
        self.assertIsNone(item["metrics"]["views"])
        self.assertIsNone(item["metrics"]["followers"])
        self.assertEqual(item["analysis"]["demand_signals"], [])
        self.assertEqual(item["analysis"]["visibility"]["public_comment_samples"], 0)
        self.assertIsNone(item["analysis"]["step_excerpts"])
        self.assertEqual(record["comments"][0]["text"], "有没有课？")

    def test_withheld_comment_and_hot_fields_keep_raw_only(self):
        comment = {"id": "c", "text": "有没有课？", "post_id": NOTE}
        for flags in ({"unavailable": {"text": "platform"}}, {"approximate": [{"field": "text"}]}):
            result = response("comments", [comment], **flags)
            self.assertEqual((result["items"], result["status"]), ([], "failed"))
            self.assertEqual(result["response"]["data"]["items"], [comment])
        qualified, = response("comments", [dict(comment, post_id=OTHER)], unavailable={"post_id": "platform"})["items"]
        self.assertEqual(qualified["parent_external_id"], NOTE)
        topic, = response("hot", [{"name": "课程", "rank": 4, "heat": 100,
                                   "approximate": [{"field": "rank"}]}], unavailable={"heat": "platform"})["items"]
        self.assertIsNone(topic["rank"])
        self.assertIsNone(topic["metrics"]["heat"])
        self.assertEqual(response("hot", [{"name": "课程"}], unavailable=["heat"])["status"], "failed")

    def test_nested_public_comments_respect_item_flags(self):
        row = xhs.normalize_record({"id": NOTE, "comments": [
            {"id": "approx", "content": "求教程", "approximate": [{"field": "text"}]},
            {"id": "private", "content": "求教程", "public": False},
            {"id": "real", "content": "求教程"}]})
        self.assertEqual([s["comment_id"] for s in row["analysis"]["demand_signals"]], ["real"])


class LinkedCommentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name) / "notes.sqlite")
        self.at = int(stamp()) - 60

    def observe(self, con, scope, records, when, parent=NOTE):
        job = {"platform": "xiaohongshu", "scope": scope, "target": parent}
        task = jobs.create(con, "collect", job)
        data = {"item": records[0]} if scope == "snapshot" else {"items": records}
        result = xhs.datax_result(job, {"code": "ok", "data": data})
        result["observed_at"] = when
        state, output = jobs.record_collection(con, task, job, result, config(con))
        self.assertEqual(state, "success")
        return output["evidence"]

    def test_parent_context_and_sources_count_unique_comments(self):
        comment = {"id": "c1", "text": "求教程！如何学？"}
        with self.store.tx() as con:
            self.observe(con, "snapshot", [{"id": NOTE, "title": "Codex 入门", "comments": [comment, comment["text"]]}], self.at)
            extra = self.observe(con, "comments", [dict(comment, post_id=NOTE.upper()),
                                 {"id": "c2", "text": comment["text"], "post_id": NOTE}], self.at + 1)
            self.observe(con, "comments", [{"id": "orphan", "text": "Codex 求教程"}], self.at + 2, parent=OTHER)
            latest = xhs.linked_comments(con, NOTE)
            self.assertEqual({r["id"] for r in latest}, {"c1", "c2"})
            self.assertTrue(all(r["evidence"] == extra for r in latest))
            self.assertEqual(len(xhs.linked_comments(con, NOTE, as_of=self.at)), 1)
            market = insights.report(con, "market")
            demand, = market["demand"]
            self.assertEqual((demand["observations"], demand["distinct_content"]), (2, 1))
            self.assertEqual({s["samples"][0]["evidence"] for s in demand["sources"]}, {extra})
            self.assertEqual(market["matched_content"], 1)
            self.assertEqual(len(insights.report(con, "topics")["candidates"]), 1)
            self.assertTrue(all(topic["sample_count"] == 1 for topic in insights.report(con, "trend")["topics"]))

    def test_fresh_question_on_old_note_is_one_market_sample(self):
        with self.store.tx() as con:
            self.observe(con, "snapshot", [{"id": NOTE, "title": "Codex 入门"}], self.at - 10 * 86400)
            self.observe(con, "comments", [{"id": "c1", "text": "Codex 有没有课？"}], self.at)
            market = insights.report(con, "market")
            demand, = market["demand"]
            self.assertEqual((demand["observations"], demand["distinct_content"]), (1, 1))
            self.assertEqual(market["matched_content"], 0)
            self.assertEqual(insights.report(con, "trend")["topics"], [])
