import tempfile
import unittest
from pathlib import Path
from intelligence import articles, jobs
from intelligence.store import Store, config


class ArticleDeskTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.store = Store(Path(root.name) / "test.sqlite")

    def test_manual_authorized_reprint_and_origin_are_one_desk_entry(self):
        url = "https://example.test/lesson"
        repost = "https://example.net/repost"
        records = [{"url": repost, "title": "转述 Codex 更新", "original_url": url + "?utm_medium=article"},
                   {"url": url, "title": "Codex 更新", "published_at": "2026-01-01T00:00:00Z"}]
        with self.store.tx() as c:
            task = jobs.create(c, "import", {"platform":"webintel", "records": records, "source_url":url,
                               "observed_at":"2026-01-02T00:00:00Z", "provenance":"隔离契约测试"})
        self.assertEqual(jobs.run_one(self.store), task)
        with self.store.connect() as c:
            row, = articles.desk(c)
            self.assertEqual(row["url"], url)
            self.assertEqual(row["coverage_count"], 2)
            self.assertEqual(row["categories"][0]["term"], "Codex")
            self.assertEqual(c.execute("select count(*) from source_evidence").fetchone()[0], 1)

    def test_schedule_allowlist_and_legacy_settings(self):
        with self.store.tx() as c:
            cfg = config(c)
            self.assertEqual(cfg["web_monitor"]["sources"], [])
            with self.assertRaises(ValueError):
                jobs.create(c,"collect",{"platform":"webintel","scope":"feed","source":"https://localhost"})
        cfg["web_monitor"] = {"sources":["openai"],"minutes":60}
        self.store.configure(cfg)
        jobs.tick(self.store, at=1_720_000_000)
        jobs.tick(self.store, at=1_720_000_005)
        with self.store.connect() as c:
            self.assertEqual(c.execute("select count(*) from tasks where json_extract(input,'$.platform')='webintel'").fetchone()[0],1)
