import json
from pathlib import Path
import tempfile
import unittest

from intelligence import competitors, dashboard_production as production, hotspots, jobs, original_topics
from intelligence.store import Store, pack, stamp


class OriginalTopicsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name) / "topics.sqlite")
        self.url = "https://www.bilibili.com/video/BV1fmKc6DEWk/"
        with self.store.connect() as c:
            c.executescript(production.SCHEMA)
        with self.store.tx() as c:
            self.peer = competitors.add_account(c, {"platform": "bilibili", "external_id": "7389", "name": "测试同行"})["id"]
            self.source_task = jobs.create(c, "import", {"platform": "bilibili", "observed_at": stamp() - 60,
                "source_url": self.url, "provenance": "隔离测试授权观测", "records": [{
                    "bvid": "BV1fmKc6DEWk", "owner": {"mid": 7389, "name": "测试同行"},
                    "title": "RAG 零基础检索问答操作教程", "description":
                        "昆明示例集团已部署知识库检索问答。\n我认为先验证资料引用更合适。",
                    "comments": [{"content": {"message": "检索步骤报错怎么办？"}}]}]})
        self.assertEqual(jobs.run_one(self.store), self.source_task)
        with self.store.connect() as c:
            self.event = hotspots.cards(c)[0]["id"]
        self.rev = 0

    def action(self, name, role="editor", **params):
        with self.store.tx() as c:
            result = production.apply(c, self.event, dict(action=name, revision=self.rev, **params), role)
        self.rev = result["revision"]
        return result

    def add_courses(self):
        with self.store.tx() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS dashboard_course(id TEXT PRIMARY KEY,title TEXT NOT NULL,
                         direction TEXT NOT NULL,keywords TEXT NOT NULL,source_url TEXT NOT NULL,active INTEGER NOT NULL)""")
            for cid, keywords, active in (("matched", ["RAG"], 1), ("irrelevant", ["物流调度"], 1),
                                          ("generic", ["AI", "课程"], 1), ("disabled", ["RAG"], 0)):
                c.execute("INSERT INTO dashboard_course VALUES(?,?,?,?,?,?)", (cid, "练习资料", "知识库问答",
                          pack(keywords), "https://example.org/authorized-course/" + cid, active))

    def test_freeze_real_inputs_optional_courses_and_distinct_original_directions(self):
        with self.store.connect() as c:
            state = production.event_state(c, self.event)
            self.assertIsNone(state["input_evidence"]["score"])
            self.assertEqual(state["input_evidence"]["courses"], [])
        with self.assertRaisesRegex(ValueError, "真实匹配课程"):
            self.action("generate_topics", directions=["课程获客"])
        self.add_courses()
        with self.store.tx() as c:
            self.score_id = jobs.create(c, "score", {"scope": "all"})
        jobs.run_one(self.store)
        state = self.action("generate_topics", count=5, directions=list(original_topics.DIRECTIONS)[:5])
        remaining = list(original_topics.DIRECTIONS)[5:]
        state = self.action("generate_topics", count=5, directions=remaining)
        self.assertEqual({t["direction"] for t in state["topics"]}, set(original_topics.DIRECTIONS))
        first = state["topics"][0]
        for field in (*original_topics.EDITABLE, "hotspot_facts", "author_views", "input_evidence", "source_ids"):
            self.assertIn(field, first)
        self.assertEqual(first["input_evidence"]["score"]["run_id"], self.score_id)
        self.assertEqual(first["input_evidence"]["score"]["card_version"], first["source_version"])
        self.assertEqual(first["input_evidence"]["questions"][0]["question"], "检索步骤报错怎么办？")
        self.assertEqual(first["input_evidence"]["competitors"][0]["account_id"], self.peer)
        self.assertEqual(first["input_evidence"]["competitors"][0]["match"], "同一作品")
        self.assertTrue(first["input_evidence"]["enterprise_cases"])
        self.assertEqual(first["author_views"][0]["text"], "我认为先验证资料引用更合适")
        self.assertNotIn(first["author_views"][0]["text"], first["original_expression"])
        self.assertEqual(first["hotspot_facts"][0]["source_id"], first["source_ids"][0])
        marketing = next(t for t in state["topics"] if t["direction"] == "课程获客")
        self.assertEqual(marketing["course_ids"], ["matched"])
        self.assertEqual(first["course_ids"], [])
        self.assertNotIn("RAG 零基础检索问答操作教程", first["title"])
        repeat = self.action("generate_topics", count=5, directions=remaining)
        self.assertEqual(repeat["revision"], state["revision"])
        self.assertEqual(len(repeat["topics"]), 10)
        with self.store.connect() as c:
            task = c.execute("SELECT input FROM tasks WHERE id=?", (first["task_id"],)).fetchone()
            self.assertEqual(json.loads(task["input"])["batch_key"], first["batch_key"])
            self.assertEqual(json.loads(task["input"])["count"], 5)
            self.assertEqual(json.loads(task["input"])["score_run_id"], self.score_id)
            self.assertEqual({r[0] for r in c.execute("SELECT parent FROM deps WHERE task=?", (first["task_id"],))},
                             {self.score_id, self.source_task})
            for table in ("cost_ledger", "datax_calls", "publish_metric"):
                self.assertEqual(c.execute("SELECT count(*) FROM " + table).fetchone()[0], 0)
        self.action("set_topic", topic_id=marketing["id"], decision="accepted")
        with self.store.tx() as c:
            c.execute("UPDATE dashboard_course SET active=0 WHERE id='matched'")
        with self.assertRaisesRegex(ValueError, "停用"):
            self.action("generate_script", topic_id=marketing["id"], duration_seconds=15)

    def test_edit_favorite_accept_and_script_freeze(self):
        state = self.action("generate_topics")
        self.assertEqual(len(state["topics"]), 4)
        card = state["topics"][0]
        self.assertEqual(len({t["content_angle"] for t in state["topics"]}), 4)
        with self.assertRaisesRegex(ValueError, "课程必须"):
            self.action("edit_topic", topic_id=card["id"], course_ids=["fabricated"])
        with self.assertRaises(ValueError):
            self.action("edit_topic", topic_id=card["id"], source_ids=["other"])
        changed = self.action("edit_topic", topic_id=card["id"], core_point="先验证引用文档标题。",
                              original_expression="画一张自己的检索卡。", recommended_duration=15)["topics"][0]
        self.assertEqual(changed["version"], 2)
        self.action("set_topic", topic_id=card["id"], decision="accepted")
        state = self.action("generate_script", topic_id=card["id"], duration_seconds=15)
        self.assertIn("先验证引用文档标题。", state["scripts"][0]["text"])
        self.assertIn("画一张自己的检索卡。", state["scripts"][0]["shots"][0]["visual"])
        state = self.action("favorite_topic", topic_id=card["id"], enabled=True)
        self.assertEqual(state["topics"][0]["state"], "accepted")
        self.assertEqual(state["topics"][0]["version"], 2)
        self.assertTrue(state["topics"][0]["favorite"])
        self.assertTrue(state["scripts"][0]["current"])
        with self.store.connect() as c:
            draft = c.execute("SELECT draft FROM production_draft_version WHERE task_id=?", (state["scripts"][0]["id"],)).fetchone()
            self.assertEqual(json.loads(draft[0])["topic_brief"]["core_point"], "先验证引用文档标题。")
        with self.assertRaises(PermissionError):
            self.action("favorite_topic", "viewer", topic_id=card["id"], enabled=False)

    def test_unsupported_direction_missing_evidence_and_legacy_history(self):
        state = self.action("generate_topics")
        keep = state["topics"][0]
        with self.store.tx() as c:
            row = c.execute("SELECT body FROM dashboard_production_event WHERE event_id=?", (self.event,)).fetchone()
            body = json.loads(row[0])
            body["topics"] = [{k:keep[k] for k in ("id", "title", "angle", "exercise", "audience", "task_id",
                              "source_version", "source", "version", "state", "subject", "history")} | {"approach": 1}]
            c.execute("UPDATE dashboard_production_event SET body=? WHERE event_id=?", (pack(body), self.event))
        with self.assertRaises(ValueError):
            self.action("generate_topics", count=6)
        state = self.action("generate_topics", count=3)
        self.assertEqual(sum(t.get("topic_agent_version") == original_topics.VERSION for t in state["topics"]), 3)
        self.assertEqual(state["topics"][0]["id"], keep["id"])
        self.action("edit_topic", topic_id=keep["id"], title="原路径仍可编辑")
        self.action("set_topic", topic_id=keep["id"], decision="accepted")
        state = self.action("generate_script", topic_id=keep["id"], duration_seconds=10)
        self.assertIn("原路径仍可编辑", state["scripts"][0]["shots"][0]["visual"])
        with self.store.tx() as c:
            c.execute("DELETE FROM hotspot_event_member WHERE event=?", (self.event,))
            c.execute("DELETE FROM hotspot_event WHERE id=?", (self.event,))
        state = self.action("favorite_topic", topic_id=keep["id"], enabled=True)
        self.assertTrue(state["topics"][0]["favorite"])
        self.assertFalse(state["scripts"][0]["current"])

    def test_missing_or_negated_case_cannot_be_marketed_as_enterprise_example(self):
        with self.store.tx() as c:
            card = production._card(c, self.event)
            source = card["sources"][0]["content_id"]
            for description in ("泛泛讨论企业落地", "某企业集团已部署知识库。", "昆明示例集团并未实际部署知识库。"):
                c.execute("UPDATE raw_content SET body=json_set(body,'$.description',?) WHERE id=?", (description, source))
                inputs = original_topics.evidence(c, card)
                self.assertEqual(inputs["enterprise_cases"], [])
                self.assertNotIn("企业应用案例", original_topics.available(inputs))
                with self.assertRaises(ValueError):
                    original_topics.selection(card, inputs, 3, ["企业应用案例"])
