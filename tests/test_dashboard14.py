import json
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import NAMESPACE_OID, uuid5

from intelligence import dashboard14 as dashboard, events, hotspot_video, jobs, service, store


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
                        {"content_type":"anything"},
                        {"min_score":"nan"},{"quality":"unknown"},{"platform":"private_site"}):
            with self.assertRaises(ValueError):
                dashboard.list_view(self.c,options)

    def test_hotspot_video_views_preserve_zero_missing_and_each_permalink(self):
        training = dict(self.post("110","AI 实战课程入门",impressions=801,views=0,likes=55,comments=7,shares=9,favorites=0),
                        author="实战课堂",published_at="2026-06-02T08:00:00+08:00",
                        cover="http://p3-sign.douyinpic.com/frame.jpg")
        industry = dict(self.post("120","智能工厂改造",likes=0,hot_level=600),description="采用人工智能预测设备故障")
        sport = dict(self.post("130","球赛比分通报",views=40,likes=0),author="AI 热点账号")
        topic = dict(self.post("140","AI 行业融资盘点",hot_level=500),content_type="hot_topic")
        self.observe([training,industry,sport,topic], self.at-5)
        def rows(view, **kwargs):
            return dashboard.list_view(self.c,dict(view=view,**kwargs),export=True)["items"]
        self.assertEqual(len(rows("overview")),4)
        self.assertEqual(len(rows("all")),3)
        self.assertEqual(len(rows("ai_all")),2)
        self.assertEqual(len(rows("ai_all",content_type="video")),2)
        education, = rows("education")
        video, = education["videos"]
        self.assertEqual(video["metrics"],{k:training["metrics"][k] for k in hotspot_video.COUNTERS})
        self.assertEqual(video["cover"],"https://p3-sign.douyinpic.com/frame.jpg")
        self.assertEqual((video["original_url"],video["title"],video["author"],video["published_at"],video["platform"]),
                         (training["url"],training["title"],training["author"],training["published_at"],"douyin"))
        self.assertEqual(dashboard.detail(self.c,education["id"])["card"]["videos"],[video])
        self.assertEqual(service.history(self.c,video["content_id"])["video"]["metrics"],video["metrics"])
        unknown, = rows("ai_all",q="智能工厂")[0]["videos"]
        self.assertIsNone(unknown["metrics"]["impressions"])
        self.assertIsNone(unknown["metrics"]["views"])
        self.assertEqual(unknown["metrics"]["likes"],0)

    def test_merged_event_retains_separate_videos_and_platform_filters(self):
        self.observe([self.post("150","AI 视频生成与剪辑教程",views=23,likes=4)],self.at-4)
        other = dict(self.post("av166","南方城市天气预报",impressions=90,likes=3),url="https://www.bilibili.com/video/av166/")
        self.observe([other],self.at-3,"bilibili")
        ids = [r[0] for r in self.c.execute("select id from raw_content")]
        events.decision(self.c,"merge",*ids)
        events.rebuild(self.c,store.config(self.c))
        def videos(**filters):
            return [v for r in dashboard.list_view(self.c,filters)["items"] for v in r["videos"]]
        both = videos(view="all")
        self.assertEqual([v["platform"] for v in both],["douyin","bilibili"])
        self.assertEqual([v["metrics"]["views"] for v in both],[23,None])
        self.assertEqual([v["metrics"]["impressions"] for v in both],[None,90])
        self.assertEqual(videos(platform="bilibili",q="天气预报"),both[1:])
        self.assertEqual(videos(view="ai_all"),both[:1])
        self.assertEqual(videos(view="education"),both[:1])
        self.assertEqual(dashboard.list_view(self.c,{"view":"all"})["video_total"],2)
        selected = dashboard.list_view(self.c,{"view":"education"})
        self.assertEqual(selected["video_total"],1)
        detail = dashboard.detail(self.c,selected["items"][0]["id"],view="education")
        self.assertEqual(detail["card"]["videos"],both[:1])
        self.assertEqual([x["platform"] for x in detail["sources"]],["douyin"])
        self.assertEqual(dashboard.list_view(self.c,dict(view="education",q="天气预报"))["total"],0)
        self.assertEqual(dashboard.list_view(self.c,dict(view="all",platform="bilibili"))["items"][0]["title"],other["title"])
        self.assertEqual(dashboard.list_view(self.c,dict(view="ai_all",platform="bilibili"))["total"],0)

    def test_refresh_keeps_supplied_share_link_but_never_copies_old_counts(self):
        original = "https://v.douyin.com/abcd1234/"
        first = dict(self.post("160","AI 工具实战课",views=12,impressions=101),original_url=original,url_kind="original")
        self.observe([first],self.at-100)
        refresh = dict(self.post("160",first["title"],likes=3),url_kind="canonical_from_id")
        self.observe([refresh],self.at-1)
        video = dashboard.list_view(self.c,{"view":"all"})["items"][0]["videos"][0]
        self.assertEqual(video["original_url"],original)
        self.assertIsNone(video["metrics"]["impressions"])
        self.assertIsNone(video["metrics"]["views"])
        self.assertEqual(video["metrics"]["likes"],3)
        self.assertEqual(service.content(self.c)[0]["video"]["original_url"],original)
        self.assertEqual(video["observed_at"],self.at-1)

    def test_video_links_only_use_the_correct_platform_work(self):
        url = "https://www.bilibili.com/video/av42/?p=2"
        self.assertEqual(hotspot_video.permalink("bilibili","BV1aa411V7hB",
                         dict(original_url=url,video_id_alias="av42")),url)
        for bad in ("javascript:alert(1)", "https://www.douyin.com@evil.test/video/200",
                    "https://www.douyin.com/video/201", "https://www.douyin.com/share/billboard"):
            info = hotspot_video.card("c","douyin","200",dict(original_url=bad,cover="https://127.0.0.1/a"),{})
            self.assertEqual(info["original_url"],"https://www.douyin.com/video/200")
            self.assertIsNone(info["cover"])
