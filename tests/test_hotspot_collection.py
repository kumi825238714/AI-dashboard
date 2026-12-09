import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from intelligence import bilibili, dashboard14, dashboard_workspace, douyin, jobs, store, xiaohongshu


class HotspotCollectionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = store.Store(Path(tmp.name) / "scope.sqlite")
        self.feed = {"code":0, "data":{"list":[
            {"bvid":"BV1fmKc6DEWk", "title":"足球联赛精彩进球"},
            {"bvid":"BV1PwxK64E8s", "title":"人工智能行业融资新闻"},
            {"bvid":"BV1aa411V7hB", "title":"零基础学习 ChatGPT 教程"},
        ]}}
        for record in self.feed["data"]["list"]:
            record["stat"] = {"like":10,"share":5}

    def test_scoped_collectors_filter_before_storage_and_keep_original_evidence(self):
        with self.db.tx() as c:
            unrelated = jobs.create(c, "collect", {"platform":"bilibili","scope":"hot"})
        with patch.object(jobs, "network", return_value=lambda url:self.feed):
            for view, expected in (("education",1),("ai_all",2),("all",3)):
                result = dashboard_workspace.write(self.db,"POST","/api/dashboard/collect-videos",{"view":view},"editor")
                self.assertEqual((result["state"],result["count"]),("success",expected))
                with self.db.connect() as c:
                    self.assertEqual(c.execute("SELECT count(*) FROM raw_content").fetchone()[0],expected)
                    row = c.execute("SELECT output FROM tasks WHERE id=?",(result["task"],)).fetchone()
                    output = json.loads(row[0])
                    self.assertEqual((output["received"],output["filtered"]),(3,3-expected))
                    self.assertIn("rid=0&",output["source_url"])
                    evidence = c.execute("SELECT * FROM source_evidence WHERE task=?",(result["task"],)).fetchone()
                    self.assertEqual(json.loads(evidence[5]),self.feed)
        with self.db.connect() as c:
            self.assertEqual(c.execute("SELECT state FROM tasks WHERE id=?",(unrelated,)).fetchone()[0],"queued")
            self.assertEqual(c.execute("SELECT count(*) FROM datax_calls").fetchone()[0],0)
            rows = dashboard14.list_view(c,{"view":"all"})["items"]
            self.assertEqual([r["title"] for r in rows],[r["title"] for r in self.feed["data"]["list"]])
            self.assertEqual([dashboard14.list_view(c,dict(view=view))["video_total"]
                              for view in ("all","ai_all","education")],[3,2,1])
        self.assertIn("rid=188&",bilibili._endpoint({"scope":"hot","public_ai_only":True}))
        self.assertIn("rid=0&",bilibili._endpoint({"scope":"hot"}))

    def test_no_matches_or_failed_source_never_substitute_general_videos(self):
        task = {"platform":"bilibili","scope":"hot","video_scope":"education"}
        jobs.run_free(self.db,"collect",task,fetch=lambda url:self.feed)
        empty = jobs.run_free(self.db,"collect",task,fetch=lambda url:{"code":0,"data":{"list":self.feed["data"]["list"][:2]}})
        blocked = jobs.run_free(self.db,"collect",task,fetch=lambda url:{"code":-352,"message":"blocked"})
        self.assertEqual((empty["state"],empty["count"]),("success",0))
        self.assertEqual((blocked["state"],blocked["count"]),("blocked",0))
        with self.db.connect() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM metric_snapshot").fetchone()[0],1)
            self.assertEqual(dashboard14.list_view(c,{"view":"education"})["video_total"],1)

    def test_import_original_ranking_preserves_observation_rank_and_hash(self):
        data = dict(platform="bilibili",records=self.feed["data"]["list"],source_response=self.feed,
                    source_url=bilibili._endpoint({"scope":"hot"}),observed_at=store.stamp()-120,
                    provenance="本地测试副本的原始公开榜单")
        with self.db.tx() as c:
            task = jobs.create(c,"import",data)
            job = jobs.claim_created(c,task)
        with patch.object(jobs, "network", side_effect=AssertionError("unexpected external call")):
            jobs.run_claimed(self.db,job)
        with self.db.tx() as c:
            self.assertEqual(jobs.create(c,"import",data),task)
            self.assertEqual(c.execute("SELECT sha256 FROM source_evidence WHERE task=?",(task,)).fetchone()[0],
                             store.digest(self.feed))
            rows = dashboard14.list_view(c,dict(view="all"))["items"]
            self.assertEqual([(r["videos"][0]["ranking_position"],r["last_seen"]) for r in rows],
                             [(i,data["observed_at"]) for i in (1,2,3)])

    def test_route_rejects_invalid_params_and_concurrent_requests(self):
        path = "/api/dashboard/collect-videos"
        with self.assertRaises(PermissionError):
            dashboard_workspace.write(self.db,"POST",path,{"view":"all"},"viewer")
        for body in ({},{"view":"abc"},{"view":"education","platform":"webintel"},{"view":"all","sort":"unknown"}):
            with self.assertRaises(ValueError):
                dashboard_workspace.write(self.db,"POST",path,body,"editor")
        with self.assertRaises(ValueError):
            jobs.run_free(self.db,"collect",{"platform":"douyin","scope":"hot","video_scope":"all"})
        with self.db.tx() as c:
            task = jobs.create(c,"collect",{"platform":"bilibili","scope":"hot","video_scope":"all"})
            jobs.claim_created(c,task)
        with self.assertRaisesRegex(ValueError,"正在采集"):
            dashboard_workspace.write(self.db,"POST",path,{"view":"all"},"admin")

    def test_paid_tasks_remain_pending_with_video_specific_sources(self):
        with self.db.tx() as c:
            for platform, scope, module, mode in (("douyin","hot",douyin,{"board":"high_like"}),
                    ("xiaohongshu","keyword",xiaohongshu,{"type":"video","sort":"popular"})):
                args = dict(platform=platform, scope=scope, video_scope="ai_all", query="人工智能")
                task = jobs.create(c,"collect",args)
                state, data = c.execute("SELECT state,input FROM tasks WHERE id=?",(task,)).fetchone()
                self.assertEqual(state,"approval")
                endpoint, params = module.datax_request(json.loads(data))
                self.assertTrue(mode.items() <= params.items())
                self.assertNotIn("trends.list",endpoint)
            for platform, scope, view in (("xiaohongshu","hot","all"),("douyin","comments","education"),
                                           ("bilibili","hot","other")):
                with self.assertRaises(ValueError):
                    jobs.create(c,"collect",dict(platform=platform,scope=scope,video_scope=view))
