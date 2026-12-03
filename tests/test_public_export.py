import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from intelligence import public_export
from intelligence.store import Store, pack


class PublicExportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "data #1.sqlite"
        self.store = Store(self.db)

    def add_item(self, con, platform, ext, body, metrics=None):
        item = platform + ":" + ext
        con.execute("INSERT INTO raw_content(id,platform,external_id,body,first_seen,last_seen) VALUES(?,?,?,?,?,?)",
                    (item, platform, ext, pack(body), 1, 2))
        for when, values in metrics or []:
            con.execute("INSERT INTO metric_snapshot(content,at,metrics,derived,raw,analysis) VALUES(?,?,?,?,?,?)",
                        (item, when, pack(values), pack({"private": "PRIVATE"}), pack("PRIVATE"), pack("PRIVATE")))

    def test_selection_order_redaction_and_rates(self):
        nid = "654321001122334455667788"
        with self.store.tx() as con:
            body = {"title": "AI 图像 https://example.com/?xsec_token=PRIVATE", "author": {"name": "作者", "secret": "PRIVATE"},
                    "url": "https://example.com/?xsec_token=PRIVATE", "body": "PRIVATE", "source_url": "PRIVATE"}
            self.add_item(con, "xiaohongshu", nid, body, [(1, {"views": 10, "likes": 2, "secret": "PRIVATE"}),
                                                           (2, {"views": None, "likes": 0, "shares": "PRIVATE"})])
            self.add_item(con, "bilibili", "BV1fmKc6DEWk", {"title": "B 站"})
            self.add_item(con, "douyin", "1234567890123456789", {"title": "图文", "content_type": "image"})
            self.add_item(con, "other", "private", {"title": "PRIVATE"})
            con.execute("INSERT INTO tasks(id,kind,state,input,created,due) VALUES('task','collect','success','PRIVATE',0,0)")
            con.execute("INSERT INTO collection_status(task,platform,scope,status,message,count,at) VALUES('task','douyin','keyword','partial','PRIVATE',1,2)")
        result = public_export.build_snapshot(self.db)
        self.assertEqual(set(result), {"generated_at", "sources", "items", "keywords", "news","hotspots"})
        self.assertEqual(result["news"], [])
        self.assertNotIn("PRIVATE", json.dumps(result))
        by_platform = {item["platform"]: item for item in result["items"]}
        self.assertEqual(len(by_platform), 3)
        xhs = by_platform["xiaohongshu"]
        self.assertEqual(xhs["url"], "https://www.xiaohongshu.com/explore/" + nid)
        self.assertEqual(by_platform["douyin"]["url"], "https://www.douyin.com/note/1234567890123456789")
        self.assertEqual(by_platform["bilibili"]["url"], "https://www.bilibili.com/video/BV1fmKc6DEWk/")
        self.assertEqual(xhs["author"], "作者")
        latest, old = xhs["snapshots"]
        self.assertEqual(latest["metrics"]["likes"], 0)
        self.assertIsNone(latest["rates"]["likes_per_view"])
        self.assertEqual(old["rates"]["likes_per_view"], 0.2)
        self.assertEqual(set(old["metrics"]), set(public_export.METRICS))
        self.assertTrue(all(s["content_count"] == 1 for s in result["sources"]))
        self.assertEqual(result["sources"][0]["status"], "partial")
        self.assertEqual(set(result["keywords"][0]), {"term", "category", "subcategory"})

    def test_public_news_requires_first_party_collection_and_projects_latest_labels(self):
        source = public_export.SOURCES["github_codex"]
        release = "https://github.com/openai/codex/releases/tag/v1"
        body = {"url": release + "?access_token=PRIVATE#PRIVATE", "title": "Codex 更新",
                "source_type": "official_release", "credibility": "first_party", "source_id": "github_codex",
                "publisher_id": source["publisher_id"], "published_at": "2026-01-01T00:00:00Z",
                "description": "PRIVATE", "raw": "PRIVATE"}
        analysis = {"matched_terms": ["Codex"], "education_categories": [
            {"category": "开发工具", "subcategory": "编程助手", "internal": "PRIVATE"}], "topic_ideas": ["PRIVATE"]}
        with self.store.tx() as con:
            for task, kind, feed_url in [("feed", "collect", source["url"]), ("manual", "import", source["url"]),
                                         ("other-feed", "collect", "https://elsewhere.test/")]:
                con.execute("INSERT INTO tasks(id,kind,state,input,created,due) VALUES(?,?,?,?,0,0)",
                            (task, kind, "success", pack({"source": "github_codex"})))
                con.execute("INSERT INTO source_evidence VALUES(?,?,'webintel',?,2,'PRIVATE','PRIVATE')",
                            (task, task, feed_url))
            for ext, updates, evidence in [
                ("ok", {}, "feed"),
                ("manual", {"title": "PRIVATE"}, "manual"),
                ("wrong-feed", {"title": "PRIVATE"}, "other-feed"),
                ("wrong-host", {"url": "https://github.com.test/openai/codex/releases/tag/v1"}, "feed"),
                ("wrong-repo", {"url": "https://github.com/other/codex/releases/tag/v1"}, "feed"),
                ("unverified", {"credibility": "待核验"}, "feed"),
                ("authorized", {"source_type": "授权文章导入"}, "feed"),
                ("publisher", {"publisher_id": "elsewhere"}, "feed"),
            ]:
                self.add_item(con, "webintel", ext, dict(body, **updates), [(1, {}), (2, {})])
                content = "webintel:" + ext
                con.execute("UPDATE metric_snapshot SET evidence='feed', analysis=? WHERE content=? AND at=1",
                            (pack({"matched_terms": ["PRIVATE"]}), content))
                con.execute("UPDATE metric_snapshot SET evidence=?, analysis=? WHERE content=? AND at=2",
                            (evidence, pack(analysis), content))
        result = public_export.build_snapshot(self.db)
        self.assertEqual(result["items"], [])
        self.assertEqual(len(result["sources"]), 3)
        self.assertEqual(result["news"], [{
            "title": "Codex 更新", "url": release, "source": source["label"], "source_type": "official_release",
            "published_at": 1767225600, "last_seen": 2, "matched_terms": ["Codex"],
            "categories": [{"category": "开发工具", "subcategory": "编程助手"}],
        }])
        self.assertNotIn("PRIVATE", json.dumps(result))

    def test_empty_safe_link_for_unverified_id_and_no_implicit_creation(self):
        with self.store.tx() as con:
            self.add_item(con, "douyin", "../?access_token=PRIVATE",
                          {"title": "教程", "url": "https://www.douyin.com/video/12?signature=PRIVATE"})
        row = public_export.build_snapshot(self.db)["items"][0]
        self.assertIsNone(row["url"])
        missing = self.db.parent / "missing.sqlite"
        with self.assertRaises(sqlite3.OperationalError):
            public_export.build_snapshot(missing)
        self.assertFalse(missing.exists())

    def test_export_uses_one_read_transaction(self):
        connect = sqlite3.connect
        committed = []
        def open_reader(*args, **kwargs):
            con = connect(*args, **kwargs)
            with self.assertRaises(sqlite3.OperationalError):
                con.execute("CREATE TABLE unexpected_write(id)")
            def interleave(sql):
                if "FROM metric_snapshot" in sql and not committed:
                    with connect(self.db) as writer:
                        writer.execute("DELETE FROM keywords")
                    committed.append(True)
            con.set_trace_callback(interleave)
            return con
        with patch.object(public_export.sqlite3, "connect", side_effect=open_reader):
            before = public_export.build_snapshot(self.db)
        self.assertTrue(committed)
        self.assertTrue(before["keywords"])
        self.assertFalse(public_export.build_snapshot(self.db)["keywords"])
