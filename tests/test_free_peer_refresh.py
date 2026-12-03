import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from intelligence import competitor_jobs, competitors, free_peer_refresh, jobs
from intelligence.store import Store, stamp


class FreePeerRefreshTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name) / "test.sqlite")

    def account(self, c, platform, external_id, **options):
        return competitors.add_account(c, dict(platform=platform, external_id=external_id,
                                               name="隔离测试账号", **options))["id"]

    def test_only_free_peer_jobs_run_and_downstream_is_drained(self):
        with self.store.tx() as c:
            bili = self.account(c, "bilibili", "989")
            douyin = self.account(c, "douyin", "MS4-test")
            xhs = self.account(c, "xiaohongshu", "abc123456789012345678901")
            paid = [competitor_jobs.collect_account(c, aid)["id"] for aid in (douyin, xhs)]
            for task in paid:
                jobs.review(c, task, True)
            unrelated = jobs.create(c, "collect", {"platform": "bilibili", "scope": "account", "target": "989"})
            future = jobs.create(c, "competitor_scan", {"account_id": bili}, due=stamp() + 3600)
            paid_before = [dict(c.execute("SELECT * FROM tasks WHERE id=?", (t,)).fetchone()) for t in paid]
            wb = self.account(c, "weibo", "1234567", min_samples=2)
            for n, likes in enumerate((10, 12, 100)):
                observed = 1700000000 + n * 86400
                ext = "Abc" + str(n)
                competitors.add_observation(c, wb, {"external_id": ext, "author_id": "1234567", "title": "隔离测试",
                    "url": "https://weibo.com/1234567/" + ext, "published_at": observed, "observed_at": observed + 90,
                    "media_type": "text", "provenance": "公开来源测试记录", "metrics": {"likes": likes}})
        urls = []
        def fetch(url):
            urls.append(url)
            return {"code": 0, "data": {"list": {"vlist": [
                    {"bvid": "BV1ab411c7hL", "mid": 989, "title": "隔离数据 AI 教程", "created": 1700000000, "play": 10}
            ]}}}
        result = free_peer_refresh.run(self.store, fetch=fetch)
        tasks = result["tasks"]
        self.assertFalse(result["limit_reached"])
        self.assertEqual(result["counts"], {"success": 7})
        self.assertEqual(len(urls), 1)
        self.assertIn("/x/space/arc/search?mid=989", urls[0])
        self.assertEqual([r["account_id"] for r in tasks if r["kind"] == "collect"], [bili])
        self.assertEqual([r["account_id"] for r in tasks if r["kind"] == "competitor_research"], [wb])
        self.assertEqual(free_peer_refresh.run(self.store, fetch=fetch)["tasks"], [])
        self.assertEqual(len(urls), 1)
        with self.store.connect() as c:
            self.assertEqual([dict(c.execute("SELECT * FROM tasks WHERE id=?", (t,)).fetchone()) for t in paid],
                             paid_before)
            for task in (unrelated, future):
                self.assertEqual(c.execute("SELECT state FROM tasks WHERE id=?", (task,)).fetchone()[0], "queued")
            for table in ("cost_ledger", "datax_calls"):
                self.assertEqual(c.execute("SELECT count(*) FROM " + table).fetchone()[0], 0)

    def test_inactive_future_and_waiting_dependency_are_not_claimed(self):
        with self.store.tx() as c:
            paused = self.account(c, "bilibili", "112")
            archived = self.account(c, "bilibili", "113")
            later = self.account(c, "bilibili", "114")
            tasks = [competitor_jobs.collect_account(c, aid)["id"] for aid in (paused, archived)]
            competitors.update_account(c, paused, {"enabled": False})
            competitors.delete_account(c, archived)
            tasks.append(competitor_jobs.collect_account(c, later, due=stamp() + 7200)["id"])
            parent = jobs.create(c, "daily", {})
            waiting = jobs.create(c, "competitor_scan", {"account_id": later}, [parent])
            tasks.extend((parent, waiting))
        result = free_peer_refresh.run(self.store, fetch=lambda url: self.fail(url))
        self.assertEqual(result["counts"], {"success": 1})
        with self.store.connect() as c:
            for tid in tasks:
                self.assertEqual(c.execute("SELECT state FROM tasks WHERE id=?", (tid,)).fetchone()[0], "queued")

    def test_denied_endpoint_still_runs_local_scan(self):
        with self.store.tx() as c:
            self.account(c, "bilibili", "112")
        result = free_peer_refresh.run(self.store, fetch=lambda url: {"code": -352})
        self.assertEqual(result["counts"], {"blocked": 1, "success": 1})
        self.assertEqual(free_peer_refresh.run(self.store)["tasks"], [])

    def test_bounded_queue_resumes_the_remaining_free_work(self):
        with self.store.tx() as c:
            for owner in ("112", "113", "114"):
                self.account(c, "weibo", owner)
        with patch.object(free_peer_refresh, "MAX_TASKS", 2):
            first = free_peer_refresh.run(self.store)
            self.assertEqual((len(first["tasks"]), first["limit_reached"]), (2, True))
            second = free_peer_refresh.run(self.store)
            self.assertEqual((len(second["tasks"]), second["limit_reached"]), (1, False))
