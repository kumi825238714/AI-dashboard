from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from intelligence import dashboard_workspace, dataxapi, douyin, jobs, store, video_collection, xiaohongshu


class VideoCollectionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = store.Store(Path(tmp.name) / "jobs.sqlite")

    def test_each_platform_has_its_own_job_and_only_bilibili_runs(self):
        with self.db.tx() as db:
            other = jobs.create(db, "collect", dict(platform="bilibili", scope="hot"))
        feed = {"code":0, "data":{"list":[
            {"bvid":"BV1fmKc6DEWk", "title":"足球联赛精彩进球", "stat":{"reply":500}},
            {"bvid":"BV1aa411V7hB", "title":"零基础学习 ChatGPT 教程", "stat":{"reply":72}},
        ]}}
        with patch.object(jobs, "network", return_value=lambda url:feed) as network:
            response = video_collection.collect(self.db, "education", "all", "comments")
        network.assert_called_once_with(self.db, "bilibili")
        by_platform = {item["platform"]:item for item in response["results"]}
        self.assertEqual(set(by_platform), {"douyin","xiaohongshu","bilibili"})
        self.assertEqual(by_platform["bilibili"]["count"], 1)
        self.assertEqual(by_platform["bilibili"]["state"], "success")
        with self.db.connect() as db:
            self.assertEqual(db.execute("SELECT state FROM tasks WHERE id=?", (other,)).fetchone()[0], "queued")
            self.assertEqual(db.execute("SELECT count(*) FROM datax_calls").fetchone()[0], 0)
            for name, result in by_platform.items():
                row = db.execute("SELECT state,input FROM tasks WHERE id=?", (result["task"],)).fetchone()
                self.assertEqual(row["state"], "success" if name == "bilibili" else "approval")
                self.assertEqual(json.loads(row["input"]), result["input"])
                self.assertEqual((result["input"]["video_scope"],result["input"]["video_sort"]),
                                 ("education","comments"))
        for name, api, order in (("douyin",douyin,"popular"),("xiaohongshu",xiaohongshu,"most_comments")):
            endpoint, params = api.datax_request(by_platform[name]["input"])
            dataxapi._params(endpoint, params)
            self.assertEqual((params["query"], params["sort"]), ("AI 教程", order))
            if name == "xiaohongshu":
                self.assertEqual(params["type"], "video")

    def test_paid_sources_describe_scope_and_never_run(self):
        with patch.object(jobs, "run_free", side_effect=AssertionError("unexpected request")):
            for sort in ("heat","likes","shares","comments","growth"):
                for platform, api in (("douyin",douyin),("xiaohongshu",xiaohongshu)):
                    for view in ("all","ai_all","education"):
                        result, = video_collection.collect(self.db, view, platform, sort)["results"]
                        self.assertEqual(result["state"], "approval")
                        self.assertEqual(result["count"], 0)
                        endpoint, params = api.datax_request(result["input"])
                        dataxapi._params(endpoint, params)
                        if view == "all" and platform == "douyin":
                            self.assertEqual(endpoint, "douyin.videos.trending")
                            self.assertEqual(params["board"], "high_like")
                        elif view == "all":
                            self.assertIn("关键词样本", result["message"])
                        elif view == "ai_all":
                            self.assertEqual(params["query"], "AI")
        with self.assertRaises(ValueError):
            douyin.datax_request(dict(scope="keyword", query="AI", sort="most_comments"))

    def test_only_admin_can_run_the_exact_previously_approved_video_task_once(self):
        task = video_collection.collect(self.db,"education","douyin","shares")["results"][0]["task"]
        path = "/api/dashboard/video-tasks/"+task+"/run"
        def run(role="admin", data=None):
            return dashboard_workspace.write(self.db,"POST",path,data or {},role)
        with self.assertRaises(PermissionError):
            run()
        with self.db.tx() as c:
            jobs.review(c, task, True)
            other = jobs.create(c,"collect",dict(platform="bilibili",scope="hot"))
        with self.assertRaises(PermissionError):
            run("editor")
        with self.assertRaises(ValueError):
            run(data={"sort":"heat"})
        result=dict(status="success",source_url="https://example.org",response={},items=[])
        with patch.object(jobs,"collect",return_value=result) as mock:
            self.assertEqual(run()["state"],"success")
            with self.assertRaises(ValueError):
                run()
            self.assertEqual(mock.call_count,1)
            self.assertEqual(mock.call_args.args[1],task)
        with self.db.connect() as c:
            self.assertEqual(c.execute("SELECT state FROM tasks WHERE id=?",(other,)).fetchone()[0],"queued")

    def test_pending_work_is_reused_across_double_clicks_and_approval(self):
        def request():
            return video_collection.collect(self.db, "all", "douyin", "shares")["results"][0]
        with ThreadPoolExecutor(2) as executor:
            a, b = list(executor.map(lambda _:request(), range(2)))
        self.assertEqual(a["task"], b["task"])
        self.assertNotEqual(a["reused"], b["reused"])
        with self.db.tx() as db:
            jobs.review(db, a["task"], True)
        self.assertEqual(request()["state"], "queued")
        with self.db.tx() as db:
            jobs.claim_created(db, a["task"])
        running = request()
        self.assertEqual((running["task"], running["state"]), (a["task"], "running"))
        with self.db.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM tasks").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT count(*) FROM datax_calls").fetchone()[0], 0)

    def test_partial_failure_and_validation(self):
        with patch.object(jobs, "run_free", side_effect=ValueError("该范围正在采集")):
            response = video_collection.collect(self.db, "all", "all", "heat")
        self.assertEqual({r["platform"]:r["state"] for r in response["results"]},
                         {"douyin":"approval","xiaohongshu":"approval","bilibili":"blocked"})
        self.assertIn("正在采集", response["message"])
        for args in (("overview","all","likes"), ("all","weibo","heat"), ("all","all","newest")):
            with self.assertRaises(ValueError):
                video_collection.collect(self.db, *args)
        with self.db.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM tasks").fetchone()[0], 2)
