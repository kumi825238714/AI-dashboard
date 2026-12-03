import json
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import NAMESPACE_OID, uuid5

from intelligence import dashboard14 as dashboard, jobs, store


class DashboardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = store.Store(Path(tmp.name) / "test.sqlite")
        tx = db.tx()
        self.c = tx.__enter__()
        self.addCleanup(tx.__exit__,None,None,None)
        yesterday = datetime.fromtimestamp(time.time(),dashboard.SHANGHAI)-timedelta(days=1)
        self.at = yesterday.replace(hour=0, minute=10, second=0, microsecond=0).timestamp()
        clock = patch.object(dashboard, "stamp", return_value=self.at)
        clock.start()
        self.addCleanup(clock.stop)

    def observe(self, rows, at, platform="douyin"):
        payload = {"platform":platform,"scope":"hot"}
        tid = jobs.create(self.c,"collect",payload)
        result = dict(status="success",items=rows,observed_at=at,source_url="https://example.org/feed",
                      response={"test":True})
        with patch.object(jobs, "stamp", return_value=at):
            jobs.record_collection(self.c,tid,payload,result,store.config(self.c))

    def post(self, ext, title, **metrics):
        return {"external_id":ext,"title":title,"url":"https://www.douyin.com/video/"+ext,
                "metrics":metrics,"content_type":"video","raw":{"title":title,"id":ext}}

    def test_native_growth_requires_two_observations_and_independent_like_peers(self):
        a, b, single = "RAG 零基础 AI 训练营报名", "AI 编程初学者工具路线", "今日财经市场报告"
        self.observe([self.post("100",a,likes=10),self.post("200",b,likes=10)], self.at-3601)
        self.observe([self.post("100",a,likes=25,followers=3,favorites=180),
                      self.post("200",b,likes=10),self.post("300",single,likes=9999)], self.at-1)
        self.c.execute("PRAGMA query_only=ON")
        rows = dashboard.list_view(self.c,{"window":"all"},export=True)
        indexed = {r["title"]:r for r in rows["items"]}
        self.assertEqual(indexed[a]["growth_percentile"],100)
        self.assertEqual(indexed[b]["growth_percentile"],0)
        self.assertIsNone(indexed[single]["growth_percentile"])
        self.assertEqual([r["title"] for r in dashboard.list_view(self.c,{"view":"rising"})["items"]],[a])
        self.assertEqual([r["title"] for r in dashboard.list_view(self.c,{"view":"low_followers"})["items"]],[a])
        found = dashboard.detail(self.c,indexed[a]["id"],"all")
        self.assertEqual(found["score"]["mode"],"preview")
        self.assertEqual(found["real_questions"],[])
        self.assertIsNone(found["card"]["demand"])
        likes, = [s for s in found["trend"] if s["metric"]=="likes"]
        self.assertEqual([p["value"] for p in likes["points"]],[10,25])
        self.assertEqual((likes["growth"]["change"],likes["growth"]["window"],likes["sample_size"]),(15,"1h",2))
        self.assertTrue(all(p["snapshot_id"] and p["evidence_id"] for p in likes["points"]))
        self.assertIsNone(dashboard.detail(self.c,indexed[a]["id"],"today")["card"]["growth_percentile"])
        self.assertEqual(rows["kpis"]["today"],1)
        self.assertEqual(sum(p["count"] for p in rows["trend"]),3)

    def test_page_export_and_shanghai_filters_preserve_the_same_set(self):
        batch = [self.post(str(i+1000),uuid5(NAMESPACE_OID,str(i)).hex) for i in range(27)]
        self.observe(batch[:1],self.at-1200)
        self.observe(batch[1:],self.at-300)
        filters={"platform":"douyin","window":"today","category":"E"}
        first=dashboard.list_view(self.c,filters)
        second=dashboard.list_view(self.c,dict(filters,page=2))
        exported=dashboard.list_view(self.c,filters,export=True)
        self.assertEqual((len(first["items"]),len(second["items"]),len(exported["items"])),(25,1,26))
        self.assertEqual(first["items"]+second["items"],exported["items"])
        self.assertEqual(exported["distribution"]["platform"],[{"label":"douyin","count":26}])
        self.assertEqual(dashboard.list_view(self.c,dict(filters,window="1d"))["total"],27)
        self.assertEqual(dashboard.list_view(self.c,{"q":batch[0]["title"][:12]})["total"],1)
        self.assertEqual(dashboard.list_view(self.c,{"view":"cross"})["total"],0)
        with self.assertRaises(LookupError):
            dashboard.detail(self.c,"absent")

    def test_stored_score_matches_current_card_and_metadata_tracks_exact_evidence(self):
        doc=self.post("282","零基础学习 AI 提示词实操",likes=0)
        self.observe([doc],self.at-70)
        row,=dashboard.list_view(self.c,{})["items"]
        detail=dashboard.detail(self.c,row["id"])
        ref=detail["sources"][0]
        self.c.execute("""CREATE TABLE dashboard_event_meta(event_id PRIMARY KEY,favorite,note,verified_at,
                           verified_snapshot_id,verified_content_id,verified_evidence_id)""")
        self.c.execute("INSERT INTO dashboard_event_meta VALUES(?,?,?,?,?,?,?)",
                       (row["id"],1,"已查看原文",self.at,ref["snapshot_id"],ref["content_id"],ref["evidence_id"]))
        from intelligence import hotspots,value_scoring
        task=jobs.create(self.c,"score",{})
        value_scoring.calculate(self.c,task,hotspots.cards(self.c,at=self.at),self.at)
        result=dashboard.detail(self.c,row["id"])
        self.assertTrue(result["card"]["favorite"] and result["card"]["verified_current"])
        self.assertEqual(result["score"]["run_id"],task)
        self.observe([doc],self.at-1)
        newer=dashboard.detail(self.c,row["id"])
        self.assertFalse(newer["card"]["verified_current"])
        self.assertEqual(newer["score"]["mode"],"preview")
        json.dumps(newer,allow_nan=False)

    def test_sorts_and_filters_are_validated(self):
        for options in ({"view":"invented"},{"sort":"temperature"},{"window":"1year"},{"page":0},
                        {"min_score":"nan"},{"quality":"unknown"},{"platform":"private_site"}):
            with self.assertRaises(ValueError):
                dashboard.list_view(self.c,options)
