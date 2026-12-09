"""Exercise storage and composition using a disposable, locally imported video."""
import unittest
from contextlib import ExitStack
from unittest.mock import patch

from intelligence import dashboard_production, operations, ops_fusion, reference_boxes, video_structures
from tests import test_dashboard_production


class ReferenceBoxesTest(unittest.TestCase):
    def setUp(self):
        self.project = test_dashboard_production.ProductionTest()
        self.project.setUp()
        self.addCleanup(self.project.doCleanups)
        self.topic = self.project.apply("generate_topics")["topics"][0]
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.c = stack.enter_context(self.project.store.connect())
        self.c.executescript(video_structures.SCHEMA)
        operations.initialize(self.c)
        self.c.executescript(reference_boxes.SCHEMA)
        self.cid, self.sid = self.c.execute("SELECT content,id FROM metric_snapshot").fetchone()
        self.request = dict(action="save", box="motion", content_id=self.cid,
                            snapshot_id=self.sid, reason="个人备注", query="找动效参考")
        analysis = patch.object(reference_boxes, "_analysis")
        self.analysis = analysis.start()
        self.addCleanup(analysis.stop)
        self.analysis.return_value = dict(content_id=self.cid, snapshot_id=self.sid, version="test",
            dimensions=[dict(key="motion", status="inferred", summary="标题线索", evidence=["标题"]),
                        dict(key="visual", status="verified", summary="局部证据", evidence=["样本 1"], advice="先画两张原创草图。"),
                        dict(key="script", status="missing", summary=None, evidence=[])])

    def save(self, **fields):
        return reference_boxes.write(self.c, {**self.request, **fields}, "editor")["item"]

    def compose(self, refs):
        data = dict(action="compose", event_id=self.project.event, topic_id=self.topic["id"],
                    version=1, idea="自制检索卡片", references=refs)
        return ops_fusion.write(self.c, "fusion", data, "editor")

    def test_idempotent_save_server_evidence_and_separate_boxes(self):
        item = self.save()
        self.assertEqual(item, self.save(snapshot_id=None))
        self.assertEqual(item["original_url"], self.project.url)
        self.assertEqual(item["title"], "零基础 RAG 提示词实操课")
        self.assertTrue(item["evidence_id"])
        self.assertEqual(item["status"], "pending")
        self.assertEqual(item["evidence"], ["标题"])
        self.assertIsNone(item["metrics"]["views"])
        self.assertEqual(self.save(box="style")["status"], "observed")
        boxes = reference_boxes.list_boxes(self.c)
        self.assertEqual({key:len(rows) for key, rows in boxes.items()},
                         {"motion":1, "hotspot":0, "style":1, "structure":0})
        remove = dict(self.request, action="remove")
        self.assertFalse(reference_boxes.write(self.c, dict(remove, snapshot_id=self.sid+1), "admin")["removed"])
        self.assertTrue(reference_boxes.write(self.c, remove, "admin")["removed"])
        self.assertFalse(reference_boxes.write(self.c, remove, "admin")["removed"])
        self.assertEqual(len(reference_boxes.list_boxes(self.c)["style"]), 1)

    def test_reject_spoofed_fields_old_snapshots_and_untraceable_videos(self):
        for action in ("save", "remove"):
            with self.assertRaises(PermissionError):
                reference_boxes.write(self.c, dict(self.request, action=action), "viewer")
        for changes in (dict(box="unknown"), dict(content_id="bad"), dict(snapshot_id=True),
                        dict(snapshot_id=self.sid+1), dict(reason=["伪造"]), dict(title="伪造"),
                        dict(original_url="https://example.org/"), dict(status="verified"), dict(evidence=["伪造"])):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.save(**changes)
        self.c.execute("UPDATE raw_content SET body=json_set(body,'$.content_type','note')")
        with self.assertRaises(ValueError):
            self.save()
        self.c.execute("UPDATE raw_content SET body=json_set(body,'$.content_type','video')")
        self.c.execute("UPDATE collection_status SET status='failed'")
        with self.assertRaises(ValueError):
            self.save()

    def test_analysis_must_match_and_have_evidence(self):
        self.analysis.return_value["snapshot_id"] += 1
        item = self.save(box="style")
        self.assertEqual((item["status"], item["evidence"]), ("pending", []))
        self.analysis.return_value["snapshot_id"] = self.sid
        self.analysis.return_value["dimensions"][1]["evidence"] = []
        self.assertEqual(self.save(box="style")["status"], "pending")
        self.analysis.side_effect = LookupError()
        self.assertEqual(self.save()["status"], "pending")

    def test_style_and_structure_keep_verified_lighting_and_voice(self):
        self.analysis.return_value["dimensions"] = [
            dict(key="lighting",status="verified",summary="亮度",evidence=["测量"]),
            dict(key="visual",status="missing",evidence=[]),
            dict(key="voice",status="verified",summary="人声",evidence=["人声记录"]),
            dict(key="script",status="inferred",evidence=["题名"])]
        self.assertEqual(self.save(box="style")["summary"],"亮度")
        self.assertEqual(self.save(box="structure")["summary"],"人声")

    def test_replacing_a_snapshot_invalidates_old_selector(self):
        first = self.save()
        updated = self.c.execute("""INSERT INTO metric_snapshot(content,evidence,at,metrics,derived,raw,analysis)
            SELECT content,evidence,at+1,metrics,derived,raw,analysis FROM metric_snapshot WHERE id=?""",
            (self.sid,)).lastrowid
        self.c.execute("UPDATE raw_content SET last_seen=last_seen+1")
        with self.assertRaises(ValueError):
            self.save()
        latest = self.save(snapshot_id=updated)
        self.assertNotEqual(first["id"], latest["id"])
        self.assertEqual(reference_boxes.list_boxes(self.c)["motion"], [latest])
        with self.assertRaises(ValueError):
            self.compose({"motion":first["id"]})

    def test_frozen_brief_applies_after_removal_and_rejects_tampering(self):
        refs = {key:self.save(box=key)["id"] for key in reference_boxes.BOXES}
        for invalid in ([], {"extra":"abc"}, {"motion":refs["style"]}, {"motion":{"title":"伪造"}}):
            with self.assertRaises(ValueError):
                self.compose(invalid)
        saved = self.compose(refs)
        self.assertEqual(saved, self.compose(dict(reversed(list(refs.items())))))
        reference_boxes.write(self.c, dict(self.request, action="remove"), "editor")
        with self.assertRaises(ValueError):
            self.compose(refs)
        page = ops_fusion.read(self.c, "fusion", {}, "viewer")
        self.assertEqual(page["boxes"]["motion"], [])
        brief = page["items"][0]
        self.assertEqual(brief["references"]["motion"]["original_url"], self.project.url)
        self.assertNotIn("个人备注", brief["brief"])
        self.assertIn("先核验原片", brief["brief"])
        self.assertIn("先画两张原创草图", brief["brief"])
        self.assertNotIn("先画两张原创草图", reference_boxes.directions(brief["references"], 100))
        for label in reference_boxes.BOXES.values():
            self.assertIn(label + "参考", brief["brief"])
        for _ in range(2):
            result = ops_fusion.write(self.c, "fusion", dict(action="apply", **saved), "editor")
            self.assertEqual(result["version"], 2)
        current = dashboard_production.event_state(self.c, self.project.event)["topics"][0]
        self.assertEqual(current["original_expression"], brief["brief"])
