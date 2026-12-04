import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from intelligence import dashboard_production as production, hotspots, jobs
from intelligence.store import Store, stamp


class ProductionTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name) / "test.sqlite")
        with self.store.connect() as c:
            c.executescript(production.SCHEMA)
        self.url = "https://www.bilibili.com/video/BV1fmKc6DEWk/"
        with self.store.tx() as c:
            self.import_id = jobs.create(c, "import", {"platform": "bilibili", "observed_at": stamp() - 20,
                "source_url": self.url, "provenance": "隔离测试授权观测",
                "records": [{"bvid": "BV1fmKc6DEWk", "title": "零基础 RAG 提示词实操课", "description": "用自己的文档练习 RAG 检索问答。"}]})
        jobs.run_one(self.store)
        with self.store.connect() as c:
            self.event = hotspots.cards(c)[0]["id"]
        self.revision = 0

    def apply(self, action, role="editor", **fields):
        with self.store.tx() as c:
            state = production.apply(c, self.event, dict(action=action, revision=self.revision, **fields), role)
        self.revision = state["revision"]
        return state

    def script(self, duration=20):
        state = self.apply("generate_topics")
        self.topic = state["topics"][0]["id"]
        self.apply("set_topic", topic_id=self.topic, decision="accepted")
        state = self.apply("generate_script", topic_id=self.topic, duration_seconds=duration)
        self.sid = state["scripts"][0]["id"]
        return state

    def measure(self):
        # Workflow fixture. Real WAV and on-device voice are exercised by the local acceptance check.
        def observations(shots, recordings=None):
            return [dict(shot_id=s["shot_id"], narration_sha256=s["narration_sha256"], duration_ms=700,
                         method="human_recording", evidence={"scope": "unit-test", "sample_rate": 8000,
                         "frames": 5600, "audio_sha256": "a" * 64}) for s in shots if s["narration"]]
        with patch("intelligence.speech_timing.measure", side_effect=observations):
            return self.apply("measure_script", script_id=self.sid)

    def approve(self):
        self.measure()
        self.apply("submit_script", script_id=self.sid)
        self.apply("review_script", "admin", script_id=self.sid, approve=True, note="核对原文通过")

    def board(self):
        self.script()
        self.approve()
        return self.apply("generate_storyboard", script_id=self.sid)["storyboards"][0]

    def test_complete_chain_versions_local_patch_queue_and_no_billing(self):
        board = self.board()
        self.assertEqual(sum(s["duration_seconds"] for s in board["shots"]), 20)
        with self.assertRaisesRegex(ValueError,"分镜"):
            self.apply("generate_prompt", storyboard_id=board["id"])
        self.apply("review_storyboard", "admin", storyboard_id=board["id"], approve=True)
        prompt = self.apply("generate_prompt", storyboard_id=board["id"])["prompts"][0]
        self.assertFalse(prompt["package"]["ready"])
        with self.assertRaisesRegex(ValueError,"model_id"):
            self.apply("plan", prompt_id=prompt["id"], owner="编导", due_date="2026-12-15")
        shots = [dict(s) for s in board["shots"]]
        shots[0]["visual"] = "手画简图解释输入"
        changed = self.apply("edit_storyboard", storyboard_id=board["id"], shots=shots)
        self.assertFalse(changed["prompts"][0]["current"])
        self.assertEqual(changed["storyboards"][0]["state"], "draft")
        with self.assertRaises(ValueError):
            self.apply("generate_prompt", storyboard_id=board["id"])
        self.apply("review_storyboard", "admin", storyboard_id=board["id"], approve=True)
        updated = self.apply("generate_prompt", storyboard_id=board["id"])["prompts"][0]
        self.assertEqual((updated["version"],updated["storyboard_version"],updated["script_version"]),(2,2,1))
        self.assertIn("手画简图",updated["text"])
        with self.store.connect() as c:
            queue = production.queue(c)
            self.assertEqual([len(queue[k]) for k in ("topics","scripts","storyboards","prompts","items")], [4,1,1,1,0])
            self.assertTrue(queue["prompts"][0]["current"])
            frozen = c.execute("SELECT version,draft,model FROM production_draft_version WHERE task_id=? ORDER BY version",
                               (prompt["id"],)).fetchall()
            self.assertEqual([json.loads(r["draft"])["storyboard_version"] for r in frozen],[1,2])
            self.assertTrue(all(json.loads(r["draft"])["package"]["shot_prompts"] and r["model"] is None for r in frozen))
            for table in ("cost_ledger", "datax_calls", "publish_metric"):
                self.assertEqual(c.execute("SELECT count(*) FROM "+table).fetchone()[0],0)
            self.assertIsNone(jobs.claim_created(c,prompt["id"]))

    def test_submit_review_rejection_revision_and_all_duration_choices(self):
        state = self.script(5)
        self.assertEqual(len({t["angle"] for t in state["topics"]}), 4)
        self.assertEqual(len({t["exercise"] for t in state["topics"]}), 4)
        for duration in (10, 15, 20, 25, 30):
            state = self.apply("generate_script", topic_id=self.topic, duration_seconds=duration)
        self.assertEqual(sorted(s["duration_seconds"] for s in state["scripts"]), list(production.DURATIONS))
        custom = self.apply("generate_script", topic_id=self.topic, duration_seconds=12)["scripts"][-1]
        self.assertEqual(custom["validation"]["total_ms"], 12000)
        with self.assertRaises(ValueError):
            self.apply("generate_storyboard", script_id=self.sid)
        with self.assertRaisesRegex(ValueError, "试读"):
            self.apply("submit_script", script_id=self.sid)
        self.measure()
        self.apply("submit_script", script_id=self.sid)
        for role in ("viewer", "editor"):
            with self.assertRaises(PermissionError):
                self.apply("review_script", role, script_id=self.sid, approve=True)
        rejected = self.apply("review_script", "admin", script_id=self.sid, approve=False, note="这里缺少出处")
        self.assertEqual(rejected["scripts"][0]["note"], "这里缺少出处")
        self.apply("edit_script", script_id=self.sid, text="先核对检索文档，再记录问答引用了哪段来源。")
        self.approve()
        board = self.apply("generate_storyboard", script_id=self.sid)["storyboards"][0]
        self.assertEqual(board["script_version"], 2)
        state = self.apply("edit_script", script_id=self.sid, text="重新核对原文。")
        self.assertFalse(state["storyboards"][0]["current"])
        with self.assertRaises(ValueError):
            self.apply("generate_prompt", storyboard_id=board["id"])
        self.assertIn("这里缺少出处", [a["note"] for a in state["actions"]])

    def test_edit_topic_and_source_changes_protect_downstream(self):
        self.script()
        state = self.apply("edit_topic", topic_id=self.topic, title="新主题检索练习")
        self.assertEqual(state["topics"][0]["state"], "pending")
        self.assertFalse(state["scripts"][0]["current"])
        with self.assertRaises(ValueError):
            self.apply("submit_script", script_id=self.sid)
        self.apply("set_topic", topic_id=self.topic, decision="accepted")
        state = self.apply("generate_script", topic_id=self.topic, duration_seconds=10)
        self.assertIn("新主题检索练习", state["scripts"][-1]["shots"][0]["visual"])
        self.assertTrue(state["scripts"][-1]["current"])
        with self.store.tx() as c:
            c.execute("DELETE FROM hotspot_event_member WHERE event=?", (self.event,))
            c.execute("DELETE FROM hotspot_event WHERE id=?", (self.event,))
            merged = production.event_state(c, self.event)
            self.assertEqual(merged["title"], state["title"])
            self.assertEqual(merged["sources"], state["sources"])
            self.assertFalse(merged["allow_script"])
            self.assertFalse(any(row["current"] for row in production.queue(c)["topics"]))
        with self.assertRaises(LookupError):
            self.apply("generate_topics")

    def test_request_replay_stale_concurrent_revision_and_real_evidence_gate(self):
        with self.store.tx() as c:
            args = {"action": "generate_topics", "revision": 0, "request_id": "a1"}
            first = production.apply(c, self.event, args, "editor")
            dup = production.apply(c, self.event, args, "editor")
            self.assertEqual(dup, first)
            with self.assertRaisesRegex(ValueError, "同一请求 ID"):
                production.apply(c, self.event, dict(args, request_id="a1", revision=1), "editor")
            with self.assertRaisesRegex(ValueError, "版本已变化"):
                production.apply(c, self.event, dict(args, request_id="a2"), "editor")
            other = first["topics"][1]["id"]
            with self.assertRaisesRegex(ValueError, "采纳"):
                production.apply(c, self.event, dict(action="generate_script", topic_id=other, duration_seconds=5, revision=1), "editor")
            self.assertEqual(c.execute("SELECT count(*) FROM dashboard_production_action").fetchone()[0], 1)
            c.execute("DELETE FROM collection_status WHERE task=?", (self.import_id,))
            gated = production.event_state(c, self.event)
            self.assertFalse(gated["allow_script"])
            self.assertFalse(gated["topics"][0]["current"])
            with self.assertRaises(ValueError):
                production.apply(c, self.event, dict(action="generate_topics", revision=1), "editor")
