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
        self.assertEqual(set(result), {"generated_at", "sources", "items", "keywords", "news","hotspots","competitors"})
        self.assertEqual(result["competitors"], [])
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

    def evidence(self, con, task, platform, source_url, *, key=None, kind="collect", status="success"):
        inputs = {"platform": platform, "source": key}
        con.execute("INSERT INTO tasks(id,kind,state,input,created,due) VALUES(?,?,?,?,0,0)",
                    (task, kind, status, pack(inputs)))
        con.execute("INSERT INTO source_evidence VALUES(?,?,?,?,2,'{}','hash')", (task, task, platform, source_url))
        con.execute("INSERT INTO collection_status VALUES(?,?,?,?,'',1,2,?)", (task, platform, "feed", status, task))

    def save_observation(self, con, task, platform, body, analysis):
        ext = body["external_id"]
        self.add_item(con, platform, ext, body, [(2, {})])
        key = platform + ":" + ext
        con.execute("UPDATE metric_snapshot SET evidence=?,analysis=? WHERE content=?", (task, pack(analysis), key))
        snapshot = con.execute("SELECT id FROM metric_snapshot WHERE content=?", (key,)).fetchone()[0]
        return {"content_id": key, "snapshot_id": snapshot, "evidence_id": task, "category": "A"}

    def test_news_requires_eligible_publication_and_exact_source(self):
        source = {"url": "https://model.test/news", "host": "model.test", "label": "模型动态",
                  "source_type": "official_news", "public_ai": True, "publisher_id": "model"}
        with patch.dict(public_export.SOURCES, {"model": source}), self.store.tx() as con:
            for task, url, kind, status in [("feed", source["url"], "collect", "partial"),
                                            ("manual", source["url"], "import", "success"),
                                            ("wrong_feed", "https://other.test/news", "collect", "success"),
                                            ("unavailable", source["url"], "collect", "failed")]:
                self.evidence(con, task, "webintel", url, key="model", kind=kind, status=status)
            self.evidence(con, "legacy", "webintel", public_export.SOURCES["github_codex"]["url"], key="github_codex")
            base = {"url": "https://model.test/news/v1?access_token=PRIVATE#fragment", "title": "千问大模型发布",
                    "source_type": "official_news", "credibility": "first_party", "source_id": "model",
                    "publisher_id": "model", "published_date": "2026-11-30", "description": "PRIVATE"}
            analysis = {"matched_terms": ["千问"], "education_categories":
                        [{"category": "模型", "subcategory": "通用", "internal": "PRIVATE"}]}
            for ext, task, updates in [("ok", "feed", {}), ("empty", "feed", {"title": "足球决赛"}),
                                       ("other", "feed", {"url": "https://model.test.evil/news/v1"}),
                                       ("wrong_domain", "feed", {"url": "https://other.test/news/v1"}),
                                       ("codex", "feed", {"title": "Codex 与千问 AI"}),
                                       ("unverified", "feed", {"credibility": "待核验"}),
                                       ("publisher", "feed", {"publisher_id": "other"}), ("imp", "manual", {}),
                                       ("wrong", "wrong_feed", {}), ("failed", "unavailable", {}),
                                       ("legacy", "legacy", {"title": "AI 模型", "source_id": "github_codex",
                                            "publisher_id": "openai", "source_type": "official_release",
                                            "url": "https://github.com/openai/codex/releases/tag/v1"})]:
                self.save_observation(con, task, "webintel", dict(base, external_id=ext, **updates), analysis)
        with patch.dict(public_export.SOURCES, {"model": source}):
            result = public_export.build_snapshot(self.db)
        self.assertEqual(result["news"], [{"title": "千问大模型发布", "url": "https://model.test/news/v1",
            "source": "模型动态", "source_type": "official_news", "published_at": None,
            "published_date": "2026-11-30", "last_seen": 2, "categories": [{"category": "模型", "subcategory": "通用"}],
            "matched_terms": ["千问"]}])
        self.assertNotIn("PRIVATE", json.dumps(result))

    def test_public_social_news_and_cards_share_current_verified_evidence(self):
        source = "https://api.bilibili.com/x/web-interface/view"
        video = "BV1fmKc6DEWk"
        def content(vid, title):
            return {"external_id": vid, "title": title, "url": f"https://www.bilibili.com/video/{vid}/"}
        with self.store.tx() as con:
            self.evidence(con, "b", "bilibili", source)
            self.evidence(con, "wrong", "bilibili", "https://api.bilibili.com.evil/x/web-interface/view")
            good = self.save_observation(con, "b", "bilibili", content(video, "零基础 AI 教程"), {})
            excluded = self.save_observation(con, "b", "bilibili", content("av2", "春季招聘 training workshop"), {})
            self.save_observation(con, "b", "bilibili", dict(content("av3", "AI"), url=content("av4", "")["url"]), {})
            self.save_observation(con, "wrong", "bilibili", content("av5", "AI"), {})
            self.save_observation(con, "b", "bilibili", dict(content("av6", "传统手工"), author="AI", description="https://ai.example.com"), {})
            self.save_observation(con, "b", "bilibili", content("av7", "使用Ｃｏｄｅｘ学习人工智能"), {})
            week = content("av8", "机器学习课程")
            week.update(published_date="2026-02-31")
            self.save_observation(con, "b", "bilibili", week, {})
            base = {"category": "A", "score": 81, "summary_source": good, "risks": []}
            cards = [dict(base, sources=refs) for refs in [[good], [good, excluded], [dict(good, snapshot_id=111)],
                                                            [dict(good, evidence_id="previous")]]]
            con.execute("""INSERT INTO tasks(id,kind,state,input,output,created,due,ended)
                           VALUES('classification','classify','success','{}',?,2,2,5)""", (pack({"cards": cards}),))
        snap = public_export.build_snapshot(self.db)
        self.assertEqual({r["title"] for r in snap["news"]}, {"零基础 AI 教程", "机器学习课程"})
        self.assertTrue(all(r["source"] == "哔哩哔哩" and r["published_date"] is None for r in snap["news"]))
        self.assertEqual([(h["title"], h["classified_at"], h["last_seen"]) for h in snap["hotspots"]],
                         [("零基础 AI 教程", 5, 2)])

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
