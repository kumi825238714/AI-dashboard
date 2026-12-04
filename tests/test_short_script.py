import json
import unittest

from intelligence import catalog, entities, short_script
from intelligence.store import task_row
from tests import test_dashboard_production as flow


class ShortScriptTests(unittest.TestCase):
    def setUp(self):
        self.flow = flow.ProductionTest()
        self.flow.setUp()
        self.addCleanup(self.flow.doCleanups)
        self.apply = self.flow.apply
        state = self.apply("generate_topics")
        self.topic = state["topics"][0]["id"]
        self.apply("set_topic", topic_id=self.topic, decision="accepted")

    def create(self, seconds=12, **options):
        return self.apply("generate_script", topic_id=self.topic, duration_seconds=seconds, **options)["scripts"][-1]

    def test_custom_durations_creation_keys_and_technical_estimates(self):
        for seconds in range(5, 31):
            row = self.create(seconds)
            self.assertEqual(row["shots"][0]["start_ms"], 0)
            self.assertEqual(row["shots"][-1]["end_ms"], seconds * 1000)
            self.assertTrue(all(a["end_ms"] == b["start_ms"] for a, b in zip(row["shots"], row["shots"][1:])))
            self.assertTrue(row["validation"]["timeline_ok"])
            self.assertFalse(row["validation"]["measured_ok"])
            self.assertEqual({shot["core_point"] for shot in row["shots"]}, {row["core_point"]})
            self.assertEqual(row["source_ids"], row["shots"][0]["source_ids"])
            self.assertTrue(row["source_ids"])
        custom = dict(target_platform="xiaohongshu", target_audience="给新员工带教的讲师", creative_brief="用一张自制索引卡演示",
                      script_type="剧情短片")
        changed = self.create(12, **custom)
        revision = self.flow.revision
        again = self.create(12, **custom)
        self.assertEqual((again["id"], self.flow.revision), (changed["id"], revision))
        for value in ("小红书", "用一张自制索引卡演示", "给新员工带教的讲师", "同一角色"):
            self.assertIn(value, changed["shots"][0]["visual"])
        for bad in [4, 31, "15", 12.3, True]:
            with self.assertRaises(ValueError):
                self.create(bad)
        with self.assertRaises(ValueError):
            self.create(12, script_type="课程宣传")
        result = short_script.estimate("RAG、2026、x=2*y", catalog.DEFAULT_SETTINGS["script_timing"])
        self.assertTrue(all(result[k] > 0 for k in ("formula_ms", "english_ms", "number_ms")))

    def test_invalid_timeline_is_saved_with_exact_issues_and_other_shots_unchanged(self):
        row = self.create(12)
        bad = self.apply("edit_script", script_id=row["id"], shot_index=1,
                         patch={"start_ms": 3100, "end_ms": 3100})["scripts"][0]
        self.assertEqual(bad["state"], "draft")
        self.assertEqual(bad["version"], 2)
        self.assertFalse(bad["validation"]["timeline_ok"])
        self.assertIn("shots[1].start_ms", {x["field"] for x in bad["validation"]["issues"]})
        self.assertEqual(bad["shots"][0], row["shots"][0])
        self.assertEqual(bad["history"][0]["shots"], row["shots"])
        with self.assertRaisesRegex(ValueError, "镜"):
            self.apply("submit_script", script_id=row["id"])
        malformed = dict(row["shots"][0], source_ids=["invented"])
        with self.assertRaisesRegex(ValueError, "不可改写"):
            self.apply("edit_script", script_id=row["id"], shots=[malformed] + row["shots"][1:])
        with self.flow.store.connect() as c:
            frozen = c.execute("SELECT draft FROM production_draft_version WHERE task_id=? AND version=2",
                               (row["id"],)).fetchone()
            self.assertFalse(json.loads(frozen[0])["validation"]["can_submit"])

    def test_verified_timing_bound_to_words_and_available_ms_rechecked_on_every_edit(self):
        row = self.create()
        sid = row["id"]
        self.flow.sid = sid
        ready = self.flow.measure()["scripts"][0]
        self.assertTrue(ready["validation"]["can_submit"])
        long = self.apply("edit_script", script_id=sid, shot_index=0, patch={"end_ms": 500})["scripts"][0]
        self.assertFalse(long["validation"]["measured_ok"])
        self.assertIn("加 180 毫秒停顿超出镜头", str(long["validation"]["issues"]))
        rewrite = self.apply("edit_script", script_id=sid, shot_index=0, patch={"end_ms": 3000, "narration": "原文写的哪天？"})
        renewed = rewrite["scripts"][0]
        self.assertNotIn("shot-1", {s["shot_id"] for s in renewed["timings"]})
        self.assertTrue(renewed["validation"]["timeline_ok"])
        self.assertFalse(renewed["validation"]["can_submit"])
        with self.assertRaises(ValueError):
            self.apply("measure_script", script_id=sid, timings=[{"duration_ms": 2}])
        self.flow.approve()
        with self.assertRaises(ValueError):
            self.apply("measure_script", script_id=sid)
        board = self.apply("generate_storyboard", script_id=sid)["storyboards"][0]
        bad = [dict(s) for s in board["shots"]]
        bad[0]["narration"] = "另说一句"
        with self.assertRaisesRegex(ValueError, "审核脚本"):
            self.apply("edit_storyboard", storyboard_id=board["id"], shots=bad)

    def test_millisecond_storyboard_and_filler_or_repeated_cta_kept_as_draft(self):
        row = self.create()
        sid = self.flow.sid = row["id"]
        self.apply("edit_script", script_id=sid, shot_index=0, patch={"end_ms": 2750})
        self.apply("edit_script", script_id=sid, shot_index=1, patch={"start_ms": 2750})
        self.flow.approve()
        board = self.apply("generate_storyboard", script_id=sid)["storyboards"][0]
        self.assertEqual(board["shots"][0]["duration_seconds"], 2.75)
        for i, text in enumerate(["大家好，今天我们来聊聊。", "点赞并关注我。"]):
            changed = self.apply("edit_script", script_id=sid, shot_index=i, patch={"narration": text})["scripts"][0]
        self.assertTrue({"opening_hook", "cta"} <= {r["field"] for r in changed["validation"]["issues"]})

    def test_recording_frame_integrity_and_immutable_reading_ledger(self):
        row = self.create()
        self.flow.sid = row["id"]
        row = self.flow.measure()["scripts"][0]
        reading, shot = row["timings"][0], row["shots"][0]
        self.assertTrue(short_script.valid_observation(reading, shot))
        for damaged in (dict(reading, method="estimate"), dict(reading, duration_ms=1),
                        dict(reading, evidence={}), dict(reading, narration_sha256="b"*64),
                        dict(reading, shot_id="wrong")):
            self.assertFalse(short_script.valid_observation(damaged, shot))
        self.apply("edit_script", script_id=row["id"], shot_index=0, patch={"sound":"翻页声"})
        with self.flow.store.connect() as c:
            records = entities.list_records(c, "script_reading_evidence")
            self.assertEqual([r["script_version"] for r in records], [2,1])
            self.assertEqual(records[0]["origin"], "retained_unchanged_lines")
            detail = task_row(c, c.execute("SELECT * FROM tasks WHERE id=?", (row["id"],)).fetchone(), True)
            self.assertEqual(detail["output"]["speech_reading"]["measurement_id"], records[0]["measurement_id"])
            self.assertEqual(detail["output"]["draft"]["reading_log"]["script_version"], 2)
            v1 = json.loads(c.execute("SELECT draft FROM production_draft_version WHERE task_id=? AND version=1",
                                      (row["id"],)).fetchone()[0])
            self.assertEqual(v1["timings"], [])
            self.assertTrue(records[-1]["validation"]["can_submit"])

    def test_regeneration_resize_and_rule_evidence(self):
        row = self.create(15)
        sid = row["id"]
        patched = self.apply("regenerate_script", script_id=sid, shot_index=1)["scripts"][0]
        self.assertEqual(row["shots"][0], patched["shots"][0])
        self.assertNotEqual(row["shots"][1]["visual"], patched["shots"][1]["visual"])
        for duration in (27, 7, 19):
            rebuilt = self.apply("resize_script", script_id=sid, duration_seconds=duration)["scripts"][0]
            self.assertEqual((rebuilt["id"], rebuilt["state"], rebuilt["validation"]["total_ms"]),
                             (sid, "draft", duration * 1000))
        topics = {"AI视频":"握杯不动", "RAG":"周三开会", "提示词":"列三条要点"}
        for subject, example in topics.items():
            topic = {"title": subject, "subject": subject, "direction": "AI 知识科普"}
            sample = dict(row, core_point=f"围绕{subject}，用一个定义区分概念与实例。")
            shots = short_script.compose(topic, sample, 5)
            self.assertIn(example, shots[0]["visual"])
            self.assertFalse(short_script.CTA.search(shots[0]["narration"]))
