import json
from pathlib import Path
import tempfile
import unittest

from intelligence import dashboard14, dashboard_workspace, events, jobs, store, video_ranking


class VideoRankingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = store.Store(Path(tmp.name)/"test.sqlite")
        with self.db.connect() as db:
            dashboard_workspace.initialize(db)
        self.at = store.stamp()-20

    @staticmethod
    def video(p,i,**metrics):
        key = str(1000+i)
        if p=="bilibili":
            key = "av"+key
        if p=="xiaohongshu":
            key = key.zfill(24)
        host = {"douyin":"www.douyin.com/video/","bilibili":"www.bilibili.com/video/",
                "xiaohongshu":"www.xiaohongshu.com/explore/"}[p]
        return {"content_type":"video","title":f"AI 编程教程 {p} 作品 {i}",
                "external_id":key,"url":"https://"+host+key,"metrics":metrics}

    def save(self,p,items,at,**extra):
        data = dict(platform=p,scope="keyword",query="热点",**extra)
        with self.db.tx() as c:
            tid = jobs.create(c,"collect",data)
            result = dict(items=items,observed_at=at,status="success",response=items,source_url="https://example.org")
            return jobs.record_collection(c,tid,data,result,store.config(c))[1]

    def test_all_views_rank_works_per_platform_before_any_pagination(self):
        platforms = ("douyin","xiaohongshu","bilibili")
        for p in platforms:
            self.save(p,[self.video(p,i,likes=0,shares=0,comments=0,favorites=i*20) for i in range(24)],self.at-3600)
            self.save(p,[self.video(p,i,likes=i,shares=23-i,comments=(i*5)%24,favorites=i*20) for i in range(24)],self.at)
        with self.db.connect() as c:
            for view in ("all","ai_all","education"):
                for sort in video_ranking.SORTS:
                    with self.subTest(view=view,sort=sort):
                        data = dashboard14.list_view(c,dict(view=view,sort=sort))
                        self.assertEqual((data["video_total"],data["pages"]),(60,1))
                        self.assertEqual([b["count"] for b in data["boards"]],[20]*3)
                        self.assertEqual(len({r["video_id"] for r in data["items"]}),60)
                        for p in platforms:
                            rows = [r for r in data["items"] if r["ranking"]["platform"]==p]
                            self.assertEqual([r["ranking"]["rank"] for r in rows],list(range(1,21)))
                            self.assertTrue(all(len(r["videos"])==1 and r["videos"][0]["original_url"] for r in rows))
                            expected = {"heat":23,"likes":23,"shares":0,"comments":19,"favorites":23,"growth":19}
                            self.assertTrue(rows[0]["title"].endswith(" "+str(expected[sort])))
                            vals = [r["ranking"]["value"] for r in rows]
                            self.assertEqual(vals,sorted(vals,reverse=True))
            page = dashboard14.list_view(c,dict(view="all",sort="likes",platform="douyin",q="作品 0"),export=True)
            self.assertEqual(page["video_total"],1)
            self.assertEqual(page["items"][0]["ranking"]["value"],0)
            self.assertEqual(len(page["boards"]),1)
            self.assertEqual(dashboard14.list_view(c,{"view":"overview"})["video_total"],72)

    def test_collection_validates_deduplicates_scopes_then_limits(self):
        p = "douyin"
        items = [self.video(p,i,likes=i,comments=100-i) for i in range(30)]
        items += [items[-1], dict(self.video(p,90,likes=120),title="冬季穿搭"),
                  dict(self.video(p,91,likes=119),url="https://example.org/bad"),
                  self.video(p,92,shares=100)]
        output = self.save(p,items,self.at,video_scope="education",video_sort="likes")
        self.assertEqual((output["received"],output["snapshots_added"],output["ranked"]),(34,20,20))
        with self.db.connect() as c:
            snapshots = c.execute("SELECT metrics,analysis FROM metric_snapshot ORDER BY id").fetchall()
            self.assertEqual([json.loads(m)["likes"] for m,a in snapshots],list(range(29,9,-1)))
            self.assertEqual([json.loads(a)["video_board"]["rank"] for m,a in snapshots],list(range(1,21)))
            self.assertEqual(len(json.loads(c.execute("SELECT response FROM source_evidence").fetchone()[0])),34)
            self.assertEqual(dashboard14.list_view(c,dict(view="education",sort="shares"))["items"],[])
            with self.assertRaises(ValueError):
                jobs.create(c,"collect",dict(platform=p,scope="hot",video_scope="all",video_sort="foo"))

    def test_growth_needs_comparable_sources_and_uses_elapsed_time(self):
        p = "douyin"
        options = dict(video_scope="all",video_sort="growth")
        baseline = self.save(p,[self.video(p,0,likes=3),self.video(p,1,likes=100)],self.at-7200,**options)
        self.assertEqual((baseline["ranked"],baseline["snapshots_added"]),(0,2))
        self.save(p,[self.video(p,2,likes=20)],self.at-1800)
        out = self.save(p,[self.video(p,0,likes=15,comments=100),self.video(p,1,likes=98),
                           self.video(p,2,likes=24),self.video(p,3,shares=10)],self.at,**options)
        self.assertEqual(out["ranked"],2)
        with self.db.connect() as c:
            ranked = dashboard14.list_view(c,dict(view="all",sort="growth"))["items"]
            self.assertEqual([r["ranking"]["value"] for r in ranked],[8,6])
            self.assertEqual(ranked[1]["ranking"]["fields"],["likes"])
            self.assertEqual(ranked[1]["ranking"]["change"],12)
            self.assertEqual(ranked[0]["ranking"]["seconds"],1800)
        self.assertIsNone(video_ranking.measure("likes",{"comments":5},10))
        self.assertIsNone(video_ranking.measure("heat",{"likes":None},10))
        self.assertIsNone(video_ranking.measure("growth",dict(likes=5),10,dict(at=10,metrics=dict(likes=1))))

    def test_merged_works_rank_and_open_independently(self):
        self.save("douyin",[self.video("douyin",1,likes=7),self.video("douyin",2,likes=40)],self.at)
        with self.db.tx() as c:
            ids = [r[0] for r in c.execute("select id from raw_content")]
            events.decision(c,"merge",*ids)
            events.rebuild(c,store.config(c))
        with self.db.connect() as c:
            data = dashboard14.list_view(c,dict(view="all",sort="likes"))
            first, second = data["items"]
            self.assertEqual(first["id"],second["id"])
            self.assertNotEqual(first["video_id"],second["video_id"])
            self.assertEqual([r["ranking"]["value"] for r in data["items"]],[40,7])
            path = "/api/dashboard/events/"+second["id"]
            detail = dashboard_workspace.read(c,path,dict(view=["all"],video_id=[second["video_id"]]))
            self.assertEqual([v["content_id"] for v in detail["sources"]],[second["video_id"]])
