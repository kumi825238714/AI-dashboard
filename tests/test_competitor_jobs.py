import json
from pathlib import Path
import secrets
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from intelligence import competitor_jobs, competitors, jobs, service
from intelligence.store import Store, stamp


class CompetitorJobTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name) / "test.sqlite")
        self.keys = {role: secrets.token_hex(16) for role in service.ROLES}
        self.server = service.LocalServer(("127.0.0.1", 0), self.store, self.keys)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def call(self, path, method="GET", data=None, role="viewer"):
        headers = {"Content-Type": "application/json"}
        if role:
            headers["Authorization"] = "Bearer " + self.keys[role]
        req = Request(f"http://127.0.0.1:{self.server.server_port}/api/" + path, method=method,
                      headers=headers, data=json.dumps(data).encode() if data is not None else None)
        with urlopen(req) as response:
            return json.load(response)

    def run_task(self, tid):
        with self.store.tx() as db:
            claimed = jobs.claim_created(db, tid)
        self.assertIsNotNone(claimed)
        jobs.run_claimed(self.store, claimed)
        task = self.call("tasks/" + tid)
        self.assertEqual(task["state"], "success", task.get("output"))
        return task["output"]

    def test_evidence_research_dedup_and_permissions_through_api(self):
        directory = "competitors/accounts"
        with self.assertRaises(HTTPError) as denied:
            self.call("competitors", role=None)
        self.assertEqual(denied.exception.code, 401)
        account_input = {"platform": "weibo", "external_id": "1234567", "name": "隔离测试账号"}
        with self.assertRaises(HTTPError) as denied:
            self.call(directory, "POST", account_input, "editor")
        self.assertEqual(denied.exception.code, 403)
        group = self.call("competitors/groups", "POST", {"name": "测试组"}, "admin")
        account = self.call(directory, "POST", dict(account_input, group_id=group["id"]), "admin")
        path = directory + "/" + account["id"]
        self.assertEqual(self.call("competitors?group=" + group["id"])["accounts"][0]["id"], account["id"])
        scan_input = {"kind": "competitor_scan", "input": {"account_id": account["id"]}}
        for day, likes in enumerate([10, 12, 9, 10, 11, 100]):
            key = "TestAb" + str(day)
            published = 1700000000 + day * 86400
            data = {"author_id": account["external_id"], "external_id": key, "title": "隔离测试作品",
                    "url": f"https://weibo.com/1234567/{key}", "published_at": published,
                    "observed_at": published + 1800, "provenance": "单元测试隔离样本",
                    "metrics": {"likes": likes}, "category": "AI基础"}
            self.assertTrue(self.call(path + "/observations", "POST", data, "admin")["inserted"])
        self.assertFalse(self.call(path + "/observations", "POST", data, "admin")["inserted"])
        scan_id = self.call("tasks", "POST", scan_input, "editor")["id"]
        scan = self.run_task(scan_id)
        self.assertEqual(len(scan["anomalies"]), 1)
        anomaly = scan["anomalies"][0]
        self.assertEqual((anomaly["external_id"], anomaly["sample_count"], anomaly["median"]), ("TestAb5", 5, 10))
        first = self.call(path)
        self.assertEqual(len(first["research_tasks"]), 1)
        child_id = first["research_tasks"][0]["id"]
        self.run_task(self.call("tasks", "POST", scan_input, "editor")["id"])
        self.assertEqual([r["id"] for r in self.call(path)["research_tasks"]], [child_id])
        with self.assertRaises(HTTPError) as invalid:
            self.call("tasks", "POST", {"kind": "competitor_research", "dependencies": [scan_id],
                      "input": {"account_id": account["id"], "external_id": "Unrelated"}}, "editor")
        self.assertEqual(invalid.exception.code, 400)
        self.call(path, "PUT", {"enabled": False}, "admin")
        self.assertEqual(self.call("tasks/" + child_id)["state"], "cancelled")
        self.call(path, "PUT", {"enabled": True}, "admin")
        resume_scan = next(t for t in self.call(path)["tasks"]
                           if t["kind"] == "competitor_scan" and t["state"] == "queued")
        self.run_task(resume_scan["id"])
        self.assertEqual(self.call("tasks/" + child_id)["state"], "queued")
        self.call(path, "PUT", {"outlier_ratio": 20}, "admin")
        self.assertEqual(self.call(path)["anomalies"], [])
        research = self.run_task(child_id)
        self.assertEqual(research["finding"], anomaly)
        self.assertEqual(research["source_scan"], scan_id)
        self.call(path, "DELETE", {}, "admin")
        self.assertEqual(self.call("competitors")["accounts"], [])
        self.assertEqual(self.call("tasks/" + child_id)["state"], "success")

    def test_registered_schedule_only_enqueues_free_collection(self):
        with self.store.tx() as c:
            accounts = {}
            for platform, author in [("weibo","125"), ("douyin","MS4-test"),
                                     ("xiaohongshu","abc123456789012345678901"), ("bilibili","989")]:
                accounts[platform] = competitors.add_account(c, {
                    "name":"隔离测试", "platform":platform, "external_id":author})["id"]
        now = stamp()
        jobs.tick(self.store, now)
        jobs.tick(self.store, now + 30)
        with self.store.tx() as c:
            rows = c.execute("""SELECT kind,input,state FROM tasks WHERE kind='competitor_scan'
                             OR json_extract(input,'$.competitor_id') IS NOT NULL""").fetchall()
            self.assertEqual(sum(r["kind"] == "competitor_scan" for r in rows), 4)
            self.assertEqual([json.loads(r["input"])["platform"] for r in rows if r["kind"] == "collect"], ["bilibili"])
            for p in ("xiaohongshu","douyin"):
                first = competitor_jobs.collect_account(c, accounts[p])
                self.assertEqual(first["state"], "approval")
                self.assertEqual(competitor_jobs.collect_account(c, accounts[p]), first)
                self.assertIsNone(jobs.claim_created(c, first["id"]))
                competitor_jobs.stop_pending(c, accounts[p])
                self.assertEqual(c.execute("SELECT state FROM tasks WHERE id=?", (first["id"],)).fetchone()[0], "cancelled")
            self.assertEqual(c.execute("SELECT count(*) FROM datax_calls").fetchone()[0], 0)
            self.assertEqual(c.execute("SELECT count(*) FROM cost_ledger").fetchone()[0], 0)

    def test_successful_free_collection_schedules_analysis_of_the_returned_author(self):
        path = "competitors/accounts"
        acct = self.call(path, "POST", {"name":"测试 UP 主", "platform":"bilibili", "external_id":"989"}, "admin")
        path += "/" + acct["id"]
        task = self.call(path + "/collect", "POST", {}, "admin")["id"]
        source = {"code": 0, "data": {"list": {"vlist": [
            {"bvid":"BV1ab411c7hL", "mid":989, "title":"隔离数据 AI 教程", "created":1700000000, "play":10}
        ]}}}
        with self.store.tx() as c:
            claimed = jobs.claim_created(c, task)
        jobs.run_claimed(self.store, claimed, fetch=lambda url: source)
        result = self.call("tasks/" + task)
        self.assertEqual(result["state"], "success", result["output"])
        with self.store.connect() as db:
            row = db.execute("""SELECT t.id FROM tasks t JOIN deps d ON t.id=d.task
                                WHERE d.parent=? AND t.kind='competitor_scan'""", (task,)).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(self.run_task(row["id"])["count"], 1)
        work = self.call(path)["items"][0]
        self.assertEqual(work["evidence"]["task_id"], task)
        self.assertEqual(work["metrics"]["views"], 10)
