"""Exercise the card and review contracts using the regular collection and event paths."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from intelligence import events, hotspots, jobs, store, xiaohongshu


class HotspotCardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = store.Store(Path(tmp.name) / "hotspots.sqlite")
        with db.connect() as conn:
            conn.executescript(hotspots.SCHEMA)
        txn = db.tx()
        self.c = txn.__enter__()
        self.addCleanup(txn.__exit__, None, None, None)
        self.at = time.time() - 180
        self.cfg = store.config(self.c)
        self.i = 0

    def collect(self, item, platform="douyin", scope="snapshot", target=None):
        self.i += 1
        payload = dict(platform=platform, scope=scope, target=target or item["external_id"])
        task = jobs.create(self.c, "collect", payload)
        at = self.at + self.i
        result = dict(status="success", items=[item], observed_at=at, source_url="https://example.org/collection",
                      response={"records": [item.get("raw")]})
        with patch.object(jobs, "stamp", return_value=at):
            status, output = jobs.record_collection(self.c, task, payload, result, self.cfg)
        self.assertEqual(status, "success", output)
        cid = self.c.execute("select id from raw_content where platform=? and external_id=?",
                             (platform, item["external_id"])).fetchone()[0]
        return cid, output["evidence"]

    def item(self, ext, title, *, platform="douyin", metrics=None, **values):
        urls = {"douyin": "https://www.douyin.com/video/", "bilibili": "https://www.bilibili.com/video/"}
        data = dict(external_id=ext, title=title, url=urls[platform] + ext, content_type="video", **values)
        metrics = dict.fromkeys(("views", "likes", "comments", "favorites", "shares", "followers"), 10) if metrics is None else metrics
        return self.collect(dict(data, metrics=metrics, raw=data), platform)

    def test_multiple_sources_quality_and_provenance_survive_rebuild(self):
        title = "零基础 AI 入门教程：用提示词生成教学练习"
        first, ev1 = self.item("110", title, description="实操对比提示词结果。")
        second, ev2 = self.item("BV1fmKc6DEWk", title, platform="bilibili", metrics={})
        card, = hotspots.cards(self.c)
        self.assertEqual(card, hotspots.for_content(self.c, second))
        self.assertEqual(card["category"], "A")
        self.assertEqual(card["platforms"], ["bilibili", "douyin"])
        self.assertEqual(card["first_platforms"], ["douyin"])
        self.assertEqual(card["first_seen"], self.at + 1)
        self.assertEqual(card["summary"], "实操对比提示词结果。")
        self.assertEqual(card["summary_source"]["evidence_id"], ev1)
        self.assertEqual({r["evidence_id"] for r in card["sources"]}, {ev1, ev2})
        self.assertEqual({r["content_id"] for r in card["sources"]}, {first, second})
        self.assertIn("入门学习者", card["audience"])
        self.assertTrue(card["knowledge_points"])
        self.assertEqual(card["real_questions"], [])
        self.assertEqual(card["lifecycle"], "首次观测")
        self.assertTrue(card["allow_script"])
        self.assertFalse(card["auto_eligible"])
        self.assertNotIn("metrics", card)
        events.rebuild(self.c, self.cfg)
        self.assertEqual(hotspots.cards(self.c), [card])
        self.item("110", title)
        changed = hotspots.for_content(self.c, first)
        self.assertNotEqual(changed["version"], card["version"])
        self.assertEqual(changed["lifecycle"], "持续观测")

    def test_c_needs_a_real_angle_and_e_does_not_enter_production(self):
        cid, _ = self.item("120", "人工智能模型的推理成本影响企业选型")
        card = hotspots.for_content(self.c, cid)
        self.assertEqual(card["category"], "C")
        self.assertIn("推理成本", card["teaching_angle"])
        self.assertTrue(card["allow_script"])
        neutral, _ = self.item("121", "城市马拉松志愿者招募")
        self.assertEqual(hotspots.for_content(self.c, neutral)["category"], "E")
        events.decision(self.c, "merge", cid, neutral)
        events.rebuild(self.c, self.cfg)
        merged = hotspots.for_content(self.c, cid)
        self.assertEqual((merged["category"], merged["allow_script"], merged["auto_eligible"]), ("E", False, False))

    def test_gate_requires_authentic_reference_and_rejects_reported_risks(self):
        for i, trigger in enumerate(("网传", "隐私泄露", "未经授权搬运", "未经证实")):
            cid, _ = self.item(str(240 + i), f"AI 入门教程 {i}，{trigger}案例")
            card = hotspots.for_content(self.c, cid)
            self.assertTrue(card["risks"])
            self.assertFalse(card["auto_eligible"])
            self.assertFalse(card["allow_script"])
        cid, _ = self.item("300", "用提示词设计实操教程")
        healthy = hotspots.for_content(self.c, cid)
        self.assertTrue(healthy["auto_eligible"])
        self.c.execute("update metric_snapshot set evidence=null where content=?", (cid,))
        invalid = hotspots.for_content(self.c, cid)
        self.assertFalse(invalid["allow_script"])
        self.assertIsNone(invalid["summary"])
        self.assertIsNone(invalid["summary_source"])

    def test_dual_d_review_is_versioned_and_fail_closed(self):
        cid, _ = self.item("150", "城市演唱会采用 AI 语音识别生成现场字幕")
        card = hotspots.for_content(self.c, cid)
        self.assertEqual(card["category"], "D")
        self.assertFalse(card["allow_script"])
        eid = card["id"]
        data = dict(version=card["version"], naturalness=True, risk=False, note="已核查现场字幕使用记录")
        self.assertFalse(hotspots.review(self.c, eid, data)["allow_script"])
        for invalid in (dict(data, risk="true"), dict(data, note=""), dict(data, version="old")):
            with self.assertRaises(ValueError):
                hotspots.review(self.c, eid, invalid)
        approved = hotspots.review(self.c, eid, dict(data, risk=True))
        self.assertTrue(approved["allow_script"])
        self.assertEqual(approved["review"]["note"], data["note"])
        self.assertEqual(hotspots.review(self.c, eid, dict(data, risk=True))["review"], approved["review"])
        events.rebuild(self.c, self.cfg)
        self.assertTrue(hotspots.for_content(self.c, cid)["allow_script"])
        self.item("150", "城市演唱会采用 AI 语音识别生成现场字幕", description="主办方更新了说明")
        new = hotspots.for_content(self.c, cid)
        self.assertNotEqual(new["version"], approved["version"])
        self.assertIsNone(new["review"])
        self.assertFalse(new["allow_script"])
        with self.assertRaises(ValueError):
            hotspots.review(self.c, eid, dict(data, risk=True))

    def test_questions_use_actual_comment_evidence_and_preserve_original_voice(self):
        nid = "a" * 24
        item = xiaohongshu.normalize_record(dict(id=nid, title="AI 入门教程：怎么办？", type="normal"))
        cid, note_evidence = self.collect(item, platform="xiaohongshu")
        self.assertEqual(hotspots.for_content(self.c, cid)["real_questions"], [])
        question = "有没有课？"
        record = dict(id="c7", post_id=nid, text=question)
        job = {"scope": "comments", "target": nid}
        comment = xiaohongshu.datax_comment(record, job, "https://example.org/collection")
        comment_cid, evidence = self.collect(comment, platform="xiaohongshu", scope="comments", target=nid)
        ref, = hotspots.for_content(self.c, cid)["real_questions"]
        self.assertEqual((ref["question"], ref["comment_id"], ref["evidence_id"]), (question, "c7", evidence))
        self.assertNotEqual(ref["evidence_id"], note_evidence)
        self.assertEqual(ref["content_id"], cid)
        self.assertEqual(ref["sample_content_id"], comment_cid)
        sample = self.c.execute("select evidence from metric_snapshot where id=? and content=?",
                                (ref["snapshot_id"], comment_cid)).fetchone()
        self.assertEqual(sample["evidence"], evidence)
        self.assertEqual(ref["observed_at"], self.at + 2)
        body, analysis, observation = hotspots.classifier_inputs(self.c, cid)
        self.assertEqual(body["title"], item["title"])
        self.assertIn(question, [s["question"] for s in analysis["demand_signals"]])
        self.assertEqual(observation["evidence_id"], note_evidence)
