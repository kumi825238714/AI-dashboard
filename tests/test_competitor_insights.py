"""Deterministic tests with nonproduction, user-authored evidence fixtures."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from intelligence import competitors, competitor_insights as insights, jobs, store, xiaohongshu


class CompetitorInsightsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = store.Store(Path(tmp.name) / "comp.sqlite")
        with db.connect() as c:
            c.executescript(competitors.SCHEMA)
        tx = db.tx()
        self.c = tx.__enter__()
        self.addCleanup(tx.__exit__, None, None, None)
        self.at = int(time.time())-30*86400
        self.cfg = store.config(self.c)

    def account(self, p, user, **settings):
        return competitors.add_account(self.c, {"platform":p,"external_id":user,"name":"样本培训", "min_samples":2, **settings})

    def native(self, p, item, seconds=0, scope="snapshot", target=None):
        d = {"platform":p,"scope":scope,"target":target or item["external_id"]}
        tid = jobs.create(self.c,"collect",d)
        at = self.at+seconds
        with patch.object(jobs,"stamp",return_value=at):
            _, out = jobs.record_collection(self.c,tid,d,{"items":[item],"response":{"fixture":True},
                     "status":"success","observed_at":at,"source_url":"https://example.org/fixture"},self.cfg)
        return out["evidence"]

    def manual(self, ac, ext, day, obs, metric, **values):
        url = f"https://weibo.com/{ac['external_id']}/{ext}"
        src = dict(author_id=ac["external_id"],external_id=ext,url=url,observed_at=self.at+obs*86400,
                   published_at=self.at+day*86400,title=f"教程 {ext}", metrics=metric,provenance="隔离测试材料")
        return competitors.add_observation(self.c,ac["id"],dict(src,**values))

    def test_legacy_author_only_and_exact_snapshot_binding(self):
        ac = self.account("douyin","123")
        def item(ext, author):
            u = "https://www.douyin.com/video/"+ext
            raw = {"id":ext,"author":author,"url":u,"type":"video","title":"示例 AI 教程","metrics":{"likes":0}}
            return dict(external_id=ext,url=u,title=raw["title"],author="样本培训",content_type="video",
                        raw=raw,metrics={"likes":0})
        eid = self.native("douyin",item("10001",{"id":"123","name":"样本培训"}))
        self.native("douyin",item("10002",{"id":"234","name":"样本培训"}))
        self.native("douyin",item("10003",{"name":"样本培训"}))
        result = insights.detail(self.c,ac["id"])
        only, = result["items"]
        self.assertEqual((only["external_id"],only["evidence"]["id"],only["metrics"]["likes"]),("10001",eid,0))
        self.assertIsNone(only["price"])
        self.assertIsNone(only["cover_style"])
        self.assertIsNone(only["real_questions"])
        self.assertEqual(result["follower_history"],[])
        self.assertIsNone(result["frequency"]["posts_per_week"])
        self.assertEqual(insights.author_ids("bilibili",{"owner":{"mid":37}}),{"37"})
        self.assertEqual(insights.author_ids("bilibili",{"mid":38},{"author_id":"999"}),{"38"})
        self.assertEqual(insights.author_ids("douyin",{"author":{"sec_uid":"abc","uid":123}}),{"abc","123"})
        self.assertEqual(insights.author_ids("xiaohongshu",{"note_card":{"user":{"userId":"native-id"}}}),{"native-id"})
        self.assertEqual(insights.author_ids("xiaohongshu",{"user":{"id":"ABCD"}}),{"abcd"})
        self.assertFalse(insights.author_ids("douyin",{"approximate":[{"field":"author.id"}],"author":{"id":"12"}}))

    def test_anomaly_uses_prior_distinct_works_and_freezes_observed_comparison(self):
        group = competitors.add_group(self.c, {"name":"同组样本"})
        ac = self.account("weibo","123", group_id=group["id"])
        self.manual(ac,"one",0,1,{"shares":10, "followers":0},category="AI 工具")
        self.manual(ac,"two",1,2,{"shares":30, "followers":5},category="AI 工具")
        high = self.manual(ac,"three",2,3,{"shares":60},price={"amount":0,"currency":"CNY","unit":"每期"},
                           real_questions=["找不到适合的教程怎么办？"],category="AI 工具")
        self.manual(ac,"one",0,5,{"shares":10000,"followers":7},category="AI 工具")
        self.manual(ac,"three",2,7,{"shares":90},price={"amount":15,"currency":"CNY","unit":"每期"},category="AI 工具")
        other = self.account("weibo","555", group_id=group["id"])
        self.manual(other,"p",0,1,{"shares":20},category="AI 工具")
        ungrouped = self.account("weibo","777")
        self.manual(ungrouped,"a",0,1,{"shares":20},category="AI 工具")
        standalone = insights.detail(self.c,ungrouped["id"])["summary"]
        self.assertIsNone(standalone["competition"])
        self.assertEqual(standalone["category_coverage"][0]["sample_count"],1)
        detail = insights.detail(self.c,ac["id"])
        found, = detail["anomalies"]
        self.assertEqual((found["external_id"],found["metric"],found["ratio"],found["median"]),("three","shares",3,20))
        self.assertEqual([p["value"] for p in found["baseline"]],[10,30])
        self.assertEqual(found["evidence"]["id"],high["id"])
        self.assertEqual(insights.research(self.c,ac["id"],"three"),found)
        self.assertEqual([(r["followers"],r["change"]) for r in detail["follower_history"]],[(0,None),(5,5),(7,2)])
        newest = detail["items"][0]
        self.assertEqual([r["price"]["amount"] for r in newest["history"]],[15,0])
        self.assertEqual(detail["frequency"]["posts_per_week"],7)
        self.assertEqual(detail["summary"]["questions"][0]["sample_count"],1)
        self.assertEqual(detail["summary"]["competition_samples"][0]["account_count"],2)
        self.assertTrue(detail["summary"]["unmet_demand"])

    def test_no_future_peer_no_self_comparison_and_no_zero_median(self):
        ac=self.account("weibo","888")
        self.manual(ac,"aa",0,1,{"likes":0})
        self.manual(ac,"aa",0,2,{"likes":0})
        self.manual(ac,"cc",2,3,{"likes":500})
        self.manual(ac,"bb",1,8,{"likes":2})
        self.assertEqual(insights.detail(self.c,ac["id"])["anomalies"],[])
        self.manual(ac,"dd",1,2,{"likes":0})
        with self.assertRaises(LookupError):
            insights.research(self.c,ac["id"],"cc")

    def test_late_entry_is_only_available_after_server_recording(self):
        ac = self.account("weibo","330")
        self.manual(ac,"a",0,1,{"likes":10})
        high = self.manual(ac,"high",3,4,{"likes":100})
        late = self.manual(ac,"b",1,2,{"likes":20})
        data = competitors.manual_observations(self.c, ac["id"])
        # Imported observations may have been measured well before receipt.
        for row in data:
            day = 5 if row["id"] == late["id"] else 4
            row["recorded_at"] = self.at + day * 86400
        with patch.object(competitors,"manual_observations",return_value=data):
            before = insights.detail(self.c,ac["id"])
            self.assertEqual(before["anomalies"],[])
            self.assertEqual(before["items"][0]["evidence"]["collected_at"],self.at+4*86400)
        newest = self.manual(ac,"high",3,6,{"likes":120})
        fresh = dict(newest, recorded_at=self.at+6*86400)
        with patch.object(competitors,"manual_observations",return_value=[*data, fresh]):
            anomaly = insights.research(self.c,ac["id"],"high")
        self.assertEqual(anomaly["evidence"]["id"],newest["id"])
        self.assertNotEqual(anomaly["evidence"]["id"],high["id"])
        self.assertEqual(anomaly["sample_count"],2)

    def test_note_question_links_its_own_evidence(self):
        author="9"*24
        nid="e"*24
        ac=self.account("xiaohongshu",author)
        note=xiaohongshu.normalize_record({"note_id":nid,"title":"AI 入门","type":"normal","user":{"user_id":author}})
        self.native("xiaohongshu",note)
        comm=xiaohongshu.datax_comment({"id":"c7","post_id":nid,"text":"学不会怎么学？"},
                                       {"target":nid,"scope":"comments"},"https://example.org/fixture")
        eid=self.native("xiaohongshu",comm,1,"comments",nid)
        detail=insights.detail(self.c,ac["id"])
        self.assertEqual([r["external_id"] for r in detail["items"]],[nid])
        q, = detail["summary"]["questions"]
        self.assertEqual(q["evidence"][0]["id"],eid)
        self.assertEqual(q["question"],"学不会怎么学？")
