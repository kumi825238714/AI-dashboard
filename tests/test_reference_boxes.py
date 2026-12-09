"""Exercise storage and composition using a disposable, locally imported video."""
import unittest
import sqlite3
import base64
from contextlib import ExitStack
from unittest.mock import patch

from intelligence import dashboard_production, operations, ops_fusion, reference_boxes, video_structures
from tests import test_dashboard_production
from intelligence.store import pack, stamp
from intelligence import ops_optics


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

    def test_four_extracted_dimensions_retain_evidence_and_nulls(self):
        self.analysis.return_value.update(vision={"state":"success","id":"watch-test","duration":10,
            "segments":[{"start":0,"end":3,"summary":"开场展示操作前后对比"},{"start":3,"end":10,"summary":"演示与结尾"}]})
        self.analysis.return_value["dimensions"]=[
            dict(key="motion",status="verified",summary="切换后高亮关键字段",evidence=["3 秒 · 高亮字段"]),
            dict(key="script",status="verified",summary="开场提问，结尾邀请练习",evidence=["0 秒 · 提问","9 秒 · 练习"]),
            dict(key="voice",status="verified",summary="中段有短暂停顿",evidence=["独立人声测量"]),
            dict(key="visual",status="verified",summary="竖屏构图，蓝色调，人物与场景连续",evidence=["逐秒画面"]),
            dict(key="lighting",status="verified",summary="亮度平稳",evidence=["光影测量"])]
        result=reference_boxes.write(self.c,dict(action="save",boxes=list(reference_boxes.BOXES),content_id=self.cid),"editor")
        self.assertTrue(result["saved"])
        items=result["items"]
        self.assertEqual(items["motion"]["extracted"]["camera_composition"]["value"],"切换后高亮关键字段")
        self.assertIsNone(items["hotspot"]["extracted"]["learner_questions"])
        self.assertEqual(items["structure"]["extracted"]["segment_timing"]["value"][0]["ratio"],.3)
        self.assertEqual(items["style"]["extracted"]["palette"]["status"],"observed")
        for item in items.values():
            self.assertEqual(item["carrier_type"],"video")
            self.assertIsNone(item["clip_start_sec"])
            self.assertIn("compliance",item["extracted"])
            self.assertIn("snapshot_id",item)

    def test_real_questions_require_comment_snapshot_evidence(self):
        analysis={"demand_signals":[{"sources":[
            {"field":"comment","question":"怎么给零基础学员演示检索？"},
            {"field":"title","question":"作者标题不能作为评论问题"},
            {"field":"comment","question":"无证据的用户问题","evidence_id":"missing"}]}]}
        self.c.execute("UPDATE metric_snapshot SET analysis=? WHERE id=?",(pack(analysis),self.sid))
        facts=self.save(box="hotspot")["extracted"]
        self.assertEqual([q["question"] for q in facts["learner_questions"]],["怎么给零基础学员演示检索？"])
        self.assertNotIn("个人备注",pack(facts))

    def test_carrier_rules_and_authorized_cover(self):
        self.c.execute("UPDATE raw_content SET body=json_set(body,'$.content_type','article')")
        self.assertEqual(self.save(box="hotspot")["carrier_type"],"article")
        for box in ("motion","structure","style"):
            with self.subTest(box=box),self.assertRaisesRegex(ValueError,"图文"):
                self.save(box=box)
        observed=self.c.execute("SELECT at FROM metric_snapshot WHERE id=?",(self.sid,)).fetchone()[0]
        self.c.execute("INSERT INTO material_analysis(content,observed_at,kind,version,sha256,source_url,provenance,created,result) VALUES(?,?,?,?,?,?,?,?,?)",
                       (self.cid,observed,"cover_design","cover-gray-v1","a"*64,self.project.url,"测试授权",stamp(),pack({"quadrant_mean_luma_0_255":[10,20,30,40]})))
        style=self.save(box="style")
        self.assertEqual(style["status"],"observed")
        self.assertIsNone(style["extracted"]["palette"]["value"])
        with self.assertRaisesRegex(ValueError,"没有视频时间段"):
            self.save(box="hotspot",clip_start_sec=0,clip_end_sec=1)
        with self.assertRaisesRegex(ValueError,"载体类型"):
            self.save(box="hotspot",carrier_type="video")

    def test_clip_bounds_notes_and_metadata_updates(self):
        self.c.execute("UPDATE raw_content SET body=json_set(body,'$.duration_seconds',12)")
        first=self.save(clip_start_sec=0,clip_end_sec=3.25)
        self.assertEqual(first["clip_end_sec"],3.25)
        for start,end in ((None,2),(0,None),(-1,2),(3,3),(4,3),(0,13),(True,2),("0",2),(0,float("inf")),(float("nan"),2)):
            with self.subTest(start=start,end=end),self.assertRaises(ValueError):
                self.save(clip_start_sec=start,clip_end_sec=end)
        for reason in ("x"*1001,["not text"]):
            with self.assertRaises(ValueError):
                self.save(reason=reason)
        second=self.save(clip_start_sec=0,clip_end_sec=3.25,reason="人工补充的借鉴点")
        self.assertNotEqual(first["id"],second["id"])
        self.assertEqual(second["extracted"],first["extracted"])
        self.assertEqual(second,self.save(clip_start_sec=0,clip_end_sec=3.25,reason="人工补充的借鉴点"))

    def test_atomic_save_rolls_back_validation_and_database_errors(self):
        self.c.execute("UPDATE raw_content SET body=json_set(body,'$.content_type','image')")
        with self.assertRaises(ValueError):
            reference_boxes.write(self.c,dict(action="save",boxes=["hotspot","motion"],content_id=self.cid),"editor")
        self.assertEqual(sum(map(len,reference_boxes.list_boxes(self.c).values())),0)
        self.c.execute("UPDATE raw_content SET body=json_set(body,'$.content_type','video')")
        self.c.execute("CREATE TEMP TRIGGER fail_style BEFORE INSERT ON reference_box_item WHEN NEW.box='style' BEGIN SELECT RAISE(ABORT,'test failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            reference_boxes.write(self.c,dict(action="save",boxes=["motion","style"],content_id=self.cid),"editor")
        self.assertEqual(sum(map(len,reference_boxes.list_boxes(self.c).values())),0)
        for boxes in ([],["motion","motion"],["bad"],"motion",[{}]):
            with self.assertRaises(ValueError):
                reference_boxes.write(self.c,dict(action="save",boxes=boxes,content_id=self.cid),"editor")

    def test_sync_preserves_notes_clip_and_updates_all_saved_evidence(self):
        before=self.save(clip_start_sec=0,clip_end_sec=2)
        self.save(box="structure",reason="结构备注")
        self.analysis.return_value["dimensions"][0].update(status="verified",summary="逐秒观察的动画",evidence=["1 秒 · 箭头"])
        result=reference_boxes.write(self.c,dict(action="sync",content_id=self.cid),"editor")
        self.assertEqual(set(result["items"]),{"motion","structure"})
        after=result["items"]["motion"]
        self.assertEqual((after["reason"],after["clip_end_sec"]),("个人备注",2))
        self.assertEqual(after["status"],"observed")
        self.assertNotEqual(before["id"],after["id"])
        with self.assertRaises(PermissionError):
            reference_boxes.write(self.c,dict(action="sync",content_id=self.cid),"viewer")

    def test_saved_script_version_and_report_as_structure_templates(self):
        state=self.project.script()
        script=state["scripts"][0]
        item=reference_boxes.write(self.c,dict(action="save",box="structure",script_id=script["id"],script_version=script["version"]),"editor")["item"]
        self.assertEqual(item["carrier_type"],"script")
        self.assertEqual(item["content_id"],self.cid)
        self.assertTrue(item["extracted"]["segment_timing"]["value"])
        self.assertIn("计划",item["extracted"]["hook_first_3s"]["scope"])
        for changes in (dict(box="motion"),dict(box="style"),dict(script_version=999),dict(content_id="spoof")):
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                reference_boxes.write(self.c,{"action":"save","box":"structure","script_id":script["id"],"script_version":script["version"],**changes},"editor")
        report={"snapshot_id":self.sid,"title":"存量结构报告","url":self.project.url,"evidence":[{"id":"cue","start":0,"end":2}],
                "dimensions":[{"key":"opening","value":"前三秒提问式","evidence_ids":["cue"],"reason":"字幕样本"}]}
        self.c.execute("INSERT INTO video_structure_report VALUES(?,?,?,?,?,?,?)",("report-test",self.cid,1,self.project.import_id,"test",stamp(),pack(report)))
        saved=reference_boxes.write(self.c,dict(action="save",box="structure",report_id="report-test"),"editor")["item"]
        self.assertEqual(saved["extracted"]["hook_first_3s"]["value"],"前三秒提问式")
        self.assertEqual(saved["carrier_type"],"report")
        self.assertEqual(self.save(box="structure")["extracted"]["hook_first_3s"]["value"],"前三秒提问式")
        for box in ("motion","style","hotspot"):
            with self.assertRaises(ValueError):
                reference_boxes.write(self.c,dict(action="save",box=box,report_id="report-test"),"editor")
        with self.assertRaises(ValueError):
            reference_boxes.write(self.c,dict(action="save",box="structure",report_id="missing"),"editor")

    def test_optical_measurements_never_invent_cut_counts_or_color(self):
        measured=ops_optics.write(self.c,"motion",dict(action="measure",content_id=self.cid,source="隔离测试授权画面",
            frames=[dict(ms=0,gray=base64.b64encode(bytes(576)).decode()),
                    dict(ms=1000,gray=base64.b64encode(bytes([30])*576).decode())]),"editor")
        extracted=self.save()["extracted"]
        self.assertEqual(extracted["optical_measurement"]["id"],measured["id"])
        self.assertIsNone(extracted["cut_frequency"]["value"])
        self.assertIsNone(extracted["camera_composition"]["value"])
        self.assertIn("不能单独判断",pack(extracted))
        self.c.execute("UPDATE ops_optics SET source=''")
        self.assertIsNone(self.save()["extracted"]["optical_measurement"])

    def test_historical_report_keeps_frozen_snapshot_and_duration(self):
        payload={"snapshot_id":self.sid,"title":"历史报告", "url":self.project.url,
            "dimensions":[{"key":"duration","value":"12 秒","evidence_ids":["snapshot"]}],"evidence":[{"id":"snapshot"}]}
        self.c.execute("INSERT INTO video_structure_report VALUES(?,?,?,?,?,?,?)",("historical",self.cid,1,self.project.import_id,"historical",stamp(),pack(payload)))
        self.c.execute("""INSERT INTO metric_snapshot(content,evidence,at,metrics,derived,raw,analysis)
            SELECT content,evidence,at+1,metrics,derived,raw,analysis FROM metric_snapshot WHERE id=?""",(self.sid,))
        self.c.execute("UPDATE raw_content SET last_seen=last_seen+1,body=json_set(body,'$.title','后来改名','$.duration_seconds',100)")
        data=dict(action="save",box="structure",report_id="historical",clip_start_sec=0,clip_end_sec=12)
        item=reference_boxes.write(self.c,data,"editor")["item"]
        self.assertEqual((item["title"],item["snapshot_id"],item["duration_seconds"]),("历史报告",self.sid,12))
        with self.assertRaisesRegex(ValueError,"已知时长"):
            reference_boxes.write(self.c,{**data,"clip_end_sec":13},"editor")
        with self.assertRaises(ValueError):
            reference_boxes.write(self.c,{**data,"snapshot_id":True},"editor")
