import tempfile
import json
import tarfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

from intelligence import jobs, public_refresh
from intelligence.store import Store


class PublicRefreshTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.archive = Path(temp.name) / "public.tar.gz"
        self.store = Store(Path(temp.name) / "db.sqlite")
        with self.store.tx() as db:
            self.unrelated = jobs.create(db, "collect", {"platform": "douyin", "scope": "hot"})
            db.execute("update tasks set state='queued' where id=?", (self.unrelated,))

    def test_only_new_free_jobs_run_and_classification_links_to_successful_inputs(self):
        requested = []

        def fetch(url):
            requested.append(url)
            if urlsplit(url).hostname != "api.bilibili.com":
                raise HTTPError(url, 503, "unavailable", {}, None)
            self.assertEqual(parse_qs(urlsplit(url).query)["order"], ["pubdate"])
            return {"code": 0, "data": {"result": [{
                "bvid": "BV1fmKc6DEWk", "title": "人工智能：入门实战课程",
                "description": "如何学习大语言模型", "type": "video"
            }]}}

        with patch("intelligence.provider.collect", side_effect=AssertionError("paid API")), \
             patch("intelligence.model.generate", side_effect=AssertionError("model API")):
            result = public_refresh.run(self.store, self.archive, "人工智能", fetch=fetch)
        allowed = {info["url"] for info in public_refresh.SOURCES.values() if info.get("public_ai")}
        self.assertTrue(allowed)
        self.assertEqual(set(requested[:-1]), allowed)
        self.assertEqual(result["classification"]["state"], "success")
        self.assertEqual(result["scoring"]["state"], "success")
        self.assertTrue(self.archive.is_file())
        with self.store.connect() as db:
            self.assertEqual(db.execute("select state from tasks where id=?", (self.unrelated,)).fetchone()[0], "queued")
            parent = db.execute("select parent from deps where task=?", (result["classification"]["task"],)).fetchall()
            self.assertEqual([row[0] for row in parent], [result["collections"][-1]["task"]])
            dependency = db.execute("select parent from deps where task=?", (result["scoring"]["task"],)).fetchone()
            self.assertEqual(dependency[0], result["classification"]["task"])
            self.assertEqual(db.execute("select count(*) from datax_calls").fetchone()[0], 0)
            self.assertEqual(db.execute("select count(*) from cost_ledger").fetchone()[0], 0)

    def test_no_observations_preserve_previous_release(self):
        def unavailable(url):
            raise HTTPError(url, 503, "unavailable", {}, None)
        self.archive.write_bytes(b"previous release")
        result = public_refresh.run(self.store, self.archive, "人工智能", fetch=unavailable)
        self.assertIsNone(result["classification"])
        self.assertIsNone(result["archive"])
        self.assertEqual(self.archive.read_bytes(), b"previous release")

    def test_blocked_search_is_kept_separate_from_filtered_ranking(self):
        def fetch(url):
            if urlsplit(url).path.endswith("/ranking/v2"):
                return {"code": 0, "data": {"list": [
                    {"bvid": "BV1fmKc6DEWk", "title": "人工智能入门教程"},
                    {"bvid": "BV113Z7YrEKL", "title": "本周球赛比分"},
                    {"bvid": "BV1S8ZCYsEB9", "title": "Codex 编程教程"},
                ]}}
            raise HTTPError(url, 412, "unavailable", {}, None)
        result = public_refresh.run(self.store, self.archive, "人工智能", fetch=fetch)
        search, ranking = result["collections"][-2:]
        self.assertEqual((search["state"], ranking["count"]), ("blocked", 1))
        with tarfile.open(self.archive) as release:
            data = json.load(release.extractfile("dashboard.json"))
        self.assertEqual([row["title"] for row in data["news"]], ["人工智能入门教程"])
        self.assertEqual([row["category"] for row in data["hotspots"]], ["A"])
        value = data["hotspots"][0]["value_score"]
        self.assertIsNotNone(value["total_score"])
        self.assertIn("growth", value["missing"])
        self.assertEqual(value["sources"], [data["hotspots"][0]["url"]])
