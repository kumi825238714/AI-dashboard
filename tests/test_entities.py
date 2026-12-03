import sqlite3
import tempfile
import unittest
from pathlib import Path

from intelligence import entities, jobs, store, taxonomy


class EntityTests(unittest.TestCase):
    url = "https://www.bilibili.com/video/BV1fmKc6DEWk/"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = store.Store(Path(tmp.name) / "entities.sqlite")
        with self.store.connect() as c:
            c.executescript(entities.SCHEMA)
        self.at = store.stamp() - 500
        self.input = {"platform": "bilibili", "observed_at": self.at, "source_url": self.url,
                      "provenance": "隔离数据库的授权导入测试",
                      "records": [{"bvid": "BV1fmKc6DEWk", "title": "零基础 Codex 安装教程（隔离测试）", "stat": {"like": 0},
                                   "description": "测试数据摘要", "tags": ["测试标签"]}]}
        with self.store.tx() as c:
            self.import_id = jobs.create(c, "import", self.input)
        self.assertEqual(jobs.run_one(self.store), self.import_id)
        with self.store.connect() as c:
            self.content = entities.list_records(c, "content_item")[0]
        with self.store.tx() as c:
            self.pipeline = jobs.creation_pipeline(c, {"content_id": self.content["id"], "business_id": "demo",
                                                       "input_version": "v2"})
            self.script = self.pipeline["script"]
            self.draft = {"text": "手工草稿", "content_id": self.content["id"], "source_url": self.url,
                          "duration_seconds": 20}
            jobs.change(c, self.script, "review", "人工保存草稿", {"draft": self.draft, "version": 1, "provider": "manual"})

    def test_unified_content_snapshot_and_topic_use_the_same_evidence(self):
        row = self.content
        self.assertEqual((row["platform"], row["external_id"], row["original_url"]),
                         ("bilibili", "BV1fmKc6DEWk", self.url))
        self.assertEqual(row["metrics"]["likes"], 0)
        self.assertIsNone(row["metrics"]["favorites"])
        self.assertIsNone(row["published_at"])
        self.assertIsNone(row["author"])
        self.assertEqual(row["data_quality_status"], "success")
        self.assertEqual(row["summary"], "测试数据摘要")
        self.assertEqual(row["platform_tags"], ["测试标签"])
        self.assertIn("Codex", row["keyword_tags"])
        self.assertIn({"category": "AI 应用技能", "subcategory": "开发与办公"}, row["industry_categories"])
        self.assertEqual(row["observed_at"], self.at)
        self.assertGreaterEqual(row["collected_at"], self.at)
        with self.store.tx() as c:
            report = jobs.create(c, "topics", {}, [self.import_id])
            self.assertEqual(entities.list_records(c, "topic"), [])
        self.assertEqual(jobs.run_one(self.store), report)
        with self.store.connect() as c:
            snap, = entities.list_records(c, "metric_snapshot")
            topic, = entities.list_records(c, "topic")
            self.assertEqual(snap["id"], row["snapshot_id"])
            self.assertEqual(snap["content_id"], row["id"])
            self.assertEqual(snap["metrics"], row["metrics"])
            self.assertEqual(topic["content_id"], row["id"])
            self.assertEqual(topic["source_url"], row["url"])
            self.assertEqual(topic["task_id"], report)
            self.assertEqual(topic["evidence_id"], snap["evidence_id"])
            self.assertEqual(row["collection_task_id"], self.import_id)

    def test_current_and_historical_draft_references(self):
        with self.store.tx() as c:
            prompt = self.pipeline["seedance_prompt"]
            tasks = {t["id"]: t for t in entities.list_records(c, "production_task")}
            self.assertEqual(set(tasks), set(self.pipeline.values()))
            self.assertEqual(tasks[prompt]["dependencies"], [self.script])
            self.assertEqual(entities.list_records(c, "prompt"), [])
            self.assertEqual(tasks[prompt]["state"], "approval")
            self.assertEqual(tasks[prompt]["input_version"], "v2")
            for tid in (self.script, prompt):
                jobs.change(c, tid, "review", "人工保存草稿",
                            {"draft": dict(self.draft, text="修订草稿"), "provider": "manual",
                             "version": 2 if tid == self.script else 1})
                jobs.review(c, tid, True)
            scripts = entities.list_records(c, "script")
            self.assertEqual([(s["id"], s["version"], s["text"]) for s in scripts],
                             [(self.script, 2, "修订草稿"), (self.script, 1, "手工草稿")])
            result, = entities.list_records(c, "prompt")
            self.assertEqual(result["dependencies"], [self.script])
            self.assertEqual(result["content_id"], self.content["id"])
            self.assertEqual(result["source_url"], self.url)
            self.assertEqual(c.execute("SELECT count(*) FROM cost_ledger").fetchone()[0], 0)

    def test_storyboard_versions_idempotence_and_durations(self):
        shots = [{"visual": "镜头一", "duration_seconds": 20}]
        data = {"script_id": self.script, "script_version": 1, "version": 1, "shots": shots}
        with self.store.tx() as c:
            self.assertEqual(entities.list_records(c, "storyboard"), [])
            saved = entities.record(c, "storyboard", data)
            self.assertEqual(saved, entities.record(c, "storyboard", data))
            self.assertEqual(saved["source_url"], self.url)
            self.assertEqual(saved["content_id"], self.content["id"])
            self.assertIsNone(saved["shots"][0]["narration"])
            for invalid in (dict(data, script_version=2), dict(data, script_id=self.pipeline["seedance_prompt"]),
                            dict(data, shots=[dict(shots[0], visual="冲突")]), dict(data, version=3),
                            dict(data, version=2, shots=[dict(shots[0], duration_seconds=19)]),
                            dict(data, shots=[dict(shots[0], duration_seconds=True)]),
                            dict(data, shots=[dict(shots[0], source_url="未知的字段")])):
                with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                    entities.record(c, "storyboard", invalid)
            second = entities.record(c, "storyboard", dict(data, version=2, shots=[dict(shots[0], visual="修订")]))
            self.assertEqual(second["id"], saved["id"])
        with self.store.connect() as c:
            self.assertEqual([r["version"] for r in entities.list_records(c, "storyboard")], [2, 1])
            self.assertEqual(entities.list_records(c, "publish_metric"), [])

    def test_external_post_metrics_keep_observations_distinct_and_nullable(self):
        data = {"script_id": self.script, "script_version": 1, "platform": "bilibili", "external_id": "published",
                "published_url": "https://www.bilibili.com/video/published", "source_url": self.url,
                "provenance": "隔离测试用授权观测", "observed_at": self.at, "metrics": {"views": 0}}
        with self.store.tx() as c:
            saved = entities.record(c, "publish_metric", data)
            self.assertEqual(entities.record(c, "publish_metric", data), saved)
            self.assertIsNone(saved["published_at"])
            self.assertEqual(saved["metrics"]["views"], 0)
            self.assertIsNone(saved["metrics"]["likes"])
            for invalid in (dict(data, platform="webintel"), dict(data, observed_at="2020-01-01"),
                            dict(data, published_at=self.at+10), dict(data, observed_at=float("inf")),
                            dict(data, source_url=""), dict(data, source_url="https://a:b@sample.org"),
                            dict(data, published_url="https://bilibili.com.example.org/1"),
                            dict(data, published_url="https://www.bilibili.com/video/different"),
                            dict(data, published_url="https://www.bilibili.com/"),
                            dict(data, provenance=" "), dict(data, metrics={"views": True}),
                            dict(data, metrics={"views": None}), dict(data, metrics={"views": 2}),
                            dict(data, metrics={"other": 1}), dict(data, script_version=7)):
                with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                    entities.record(c, "publish_metric", invalid)
            two = entities.record(c, "publish_metric", dict(data, observed_at=self.at+20, metrics={"views": 9}))
            self.assertNotEqual(two["id"], saved["id"])
            jobs.change(c, self.script, "review", "人工保存草稿", {"draft": self.draft, "version": 2})
            with self.assertRaisesRegex(ValueError, "其他脚本版本"):
                entities.record(c, "publish_metric", dict(data, observed_at=self.at+40, script_version=2))
        with self.store.connect() as c:
            self.assertEqual(entities.list_records(c, "publish_metric"), [two, saved])
            self.assertEqual(c.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 3)
            self.assertFalse(c.execute("PRAGMA foreign_key_check").fetchall())

    def test_empty_and_read_only_entities(self):
        with self.store.tx() as c:
            for kind in set(entities.READ_KINDS) - set(entities.WRITE_KINDS):
                with self.subTest(kind=kind), self.assertRaises(ValueError):
                    entities.record(c, kind, {})
            with self.assertRaises(ValueError):
                entities.list_records(c, "unknown")


class EntityMigrationTests(unittest.TestCase):
    def test_old_schema_recovers_only_existing_draft_and_then_tracks_new_versions(self):
        c = sqlite3.connect(":memory:")
        self.addCleanup(c.close)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        c.executescript(store.SCHEMA + taxonomy.SCHEMA)
        source = "https://source.example/article"
        c.execute("INSERT INTO raw_content(id,platform,external_id,body,first_seen,last_seen) VALUES(?,?,?,?,?,?)",
                  ("c1", "webintel", "article1", store.pack({"url": source}), 10, 12))
        inp = {"content_id": "c1", "business_id": "historical", "input_version": "2"}
        draft = {"text": "历史正文", "content_id": "c1", "source_url": source, "duration_seconds": 15}
        output = {"version": 3, "draft": draft, "provider": "manual"}
        c.execute("INSERT INTO tasks(id,kind,state,input,output,created,due,ended) VALUES(?,?,?,?,?,?,?,?)",
                  ("t1", "script", "success", store.pack(inp), store.pack(output), 12, 12, 80))
        c.execute("INSERT INTO logs(task,at,state,message) VALUES('t1',70,'review','人工保存草稿')")
        c.executescript(entities.SCHEMA)
        c.executescript(entities.SCHEMA)
        saved, = entities.list_records(c, "script")
        self.assertEqual((saved["version"], saved["text"], saved["saved_at"]), (3, draft["text"], 70))
        jobs.change(c, "t1", "review", "人工保存草稿", dict(output, version=4, draft=dict(draft, text="新版本")))
        history = entities.list_records(c, "script")
        self.assertEqual([(s["version"], s["text"]) for s in history], [(4, "新版本"), (3, "历史正文")])
        row, = entities.list_records(c, "content_item")
        self.assertEqual(row["id"], "c1")
        for field in ("author", "snapshot_id", "data_quality_status", "metrics", "industry_categories", "keyword_tags"):
            self.assertIsNone(row[field])
        self.assertEqual(entities.list_records(c, "storyboard"), [])
        self.assertEqual(entities.list_records(c, "publish_metric"), [])
        self.assertFalse(c.execute("PRAGMA foreign_key_check").fetchall())
