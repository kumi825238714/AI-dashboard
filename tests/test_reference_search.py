"""Reference discovery, independent collection and dashboard contracts on disposable data."""
import json
import secrets
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from unittest.mock import patch

from intelligence import jobs, reference_analysis, reference_schedule as schedule, reference_search as search, service, store


class DiscoveryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = store.Store(Path(tmp.name)/"reference.sqlite")
        with self.db.connect() as c:
            c.executescript(schedule.SCHEMA)
        self.books = [
            "人工智能动画短片，布光与转场案例", "知识科普", "冷知识，如何观察星星？", "家庭教育中亲子相处的三个误区 · 手绘画风",
            "课堂动效教程", "零基础人工智能公开课", "城市风光", "家庭教育的旧课", "日常摄影练习"
        ]
        self.records = [dict(bvid=f"BV{n:010d}", title=title, stat=dict(like=likes), owner={"name":"教师"},
                             pubdate=int(store.stamp()-86400*(40 if n==7 else 2)))
                        for n,(title,likes) in enumerate(zip(self.books,[19,0,7000,10,30,39,75,94,12]))]
        self.records[6]["owner"]["name"]="家庭教育教学科普"
        self.feed = dict(code=0, data=dict(result=self.records,list=self.records))

    def seed(self):
        result = jobs.run_free(self.db,"collect",{"platform":"bilibili","scope":"hot"},fetch=lambda _:self.feed)
        self.assertEqual(result["count"],len(self.records))

    def test_five_requests_filter_topic_evidence_time_and_real_links(self):
        self.seed()
        cases = (
            ("帮我找最近动效做得好的教培视频。", "motion", "motion", self.books[4]),
            ("帮我找光影效果出色的 AI 动画视频。", "lighting", "style", self.books[0]),
            ("帮我找近期热门的知识科普类视频。", "appeal", "hotspot", self.books[2]),
            ("帮我找开头三秒特别吸引人的视频。", "script", "structure", self.books[2]),
            ("帮我找适合家庭教育内容的视觉风格参考。", "visual", "style", self.books[3]))
        with self.db.connect() as c:
            for query,key,box,title in cases:
                with self.subTest(query=query):
                    data = search.search(c,query)
                    self.assertEqual(data["intent"]["keys"],[key])
                    self.assertTrue(data["items"])
                    first = data["items"][0]
                    self.assertEqual(first["title"],title)
                    self.assertEqual(first["suggested_boxes"],[box])
                    self.assertEqual(first["status"],"verified" if key=="appeal" else "candidate")
                    self.assertTrue(first["original_url"].startswith("https://www.bilibili.com/video/"))
                    self.assertIsNone(first["metrics"]["impressions"])
                    self.assertNotIn(self.books[6],[r["title"] for r in data["items"]])
            self.assertEqual(search.search(c,"近期家庭教育")["total"],1)
            self.assertEqual(search.search(c,"家庭教育")["total"],2)
            self.assertEqual(search.search(c,"摄影练习")["total"],1)
            self.assertEqual(search.search(c,"摄影练习","douyin")["total"],0)
            self.assertEqual(search.search(c,"无匹配主题")["total"],0)
            self.assertEqual(search.search(c,"近1天教培")["total"],0)
            self.assertEqual(search.search(c,"知识科普热门")["items"][-1]["status"],"candidate")
            self.assertEqual(search.search(c,"知识科普热门")["items"][-1]["metrics"]["likes"],0)
            self.assertEqual(search.keyword(search.intent("开头 3 秒特别吸引人")),"开头三秒")
            with patch.object(reference_analysis,"signals",return_value={"script":"简介第 8 秒进入新章节"}):
                self.assertEqual(search.search(c,"开头三秒")["total"],1)
            with patch.object(reference_analysis,"signals",return_value={"script":"前三秒字幕出现提问。"}):
                self.assertEqual(search.search(c,"开头三秒")["items"][0]["status"],"verified")
            c.execute("UPDATE collection_status SET status='failed'")
            self.assertFalse(search.search(c,"")["items"])

    def test_fallback_keeps_original_response_and_filters_before_ranking(self):
        requests = []
        def fetch(url):
            requests.append(url)
            return dict(code=-352) if "keyword=" in url else self.feed
        with self.db.tx() as c:
            unrelated = jobs.create(c,"collect",dict(platform="bilibili",scope="hot"))
            c.execute("UPDATE reference_schedule SET ranking=?", (store.pack({"days":60}),))
        state = schedule.start(self.db,"近期家庭教育",fetch=fetch,background=False)
        self.assertEqual(state["last_run"]["state"],"partial")
        self.assertEqual(state["last_run"]["count"],2)
        self.assertIn("order=pubdate",requests[0])
        self.assertIn("rid=0",requests[1])
        with self.db.connect() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM raw_content").fetchone()[0],2)
            raw = c.execute("SELECT response FROM source_evidence ORDER BY collected_at DESC LIMIT 1").fetchone()[0]
            self.assertEqual(json.loads(raw),self.feed)
            self.assertEqual(c.execute("SELECT id FROM tasks WHERE state='queued'").fetchall()[0][0],unrelated)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM datax_calls").fetchone()[0],0)
        state = schedule.start(self.db,"近期家庭教育",fetch=lambda _:dict(code=-352),background=False)
        self.assertEqual((state["last_run"]["state"],state["last_run"]["count"]),("blocked",0))
        with self.db.connect() as c:
            self.assertEqual(search.search(c,"家庭教育")["total"],2)

    def test_dimension_only_collection_excludes_unrelated_items_and_keeps_withheld_counts(self):
        self.records[0]["title"] = "日常记录"
        self.records[4].pop("stat")
        state = schedule.start(self.db,"动效",fetch=lambda _:self.feed,background=False)
        self.assertEqual(state["last_run"]["count"],1)
        with self.db.connect() as c:
            row = search.search(c,"动效")["items"][0]
            self.assertEqual(row["title"],self.books[4])
            self.assertIsNone(row["metrics"]["likes"])
            self.assertEqual(search.search(c,"热门")["total"],0)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM tasks").fetchone()[0],1)

    def test_hourly_manual_dedup_pause_recover_without_catchup(self):
        fetch = lambda _:self.feed
        self.assertIsNone(schedule.start(self.db,fetch=fetch,background=False)["last_run"])
        with self.db.tx() as c:
            schedule.settings(c,True,"AI 教培")
        state = schedule.start(self.db,fetch=fetch,background=False)
        last = state["last_run"]
        self.assertEqual((last["state"],last["trigger_kind"],last["count"]),("success","hourly",1))
        self.assertAlmostEqual(state["next_at"]-last["started_at"],3600)
        self.assertEqual(schedule.start(self.db,fetch=fetch,background=False),state)
        with self.db.tx() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM tasks").fetchone()[0],1)
            c.execute("UPDATE reference_schedule SET next_at=0")
        self.assertEqual(schedule.start(self.db,fetch=fetch,background=False)["last_run"]["id"],last["id"]+1)
        with self.db.tx() as c:
            schedule.settings(c,False,"AI 教培")
        run, state = schedule._claim(self.db,"开头三秒")
        self.assertTrue(state["running"])
        self.assertIsNone(state["next_at"])
        self.assertEqual(schedule.start(self.db,"开头三秒",fetch=fetch),state)
        with self.assertRaises(ValueError):
            schedule.start(self.db,"别的需求",fetch=fetch)
        with self.db.tx() as c:
            c.execute("UPDATE reference_run SET started_at=0 WHERE id=?",(run,))
        self.assertEqual(schedule.start(self.db,fetch=fetch,background=False)["last_run"]["state"],"failed")
        state = schedule.start(self.db,"知识科普",fetch=fetch,background=False)
        self.assertEqual((state["enabled"],state["last_run"]["count"]),(False,2))
        self.assertIsNone(state["next_at"])

    def test_real_http_search_analysis_save_and_read_only_access(self):
        self.seed()
        keys = {r:secrets.token_hex() for r in service.ROLES}
        server = service.LocalServer(("127.0.0.1",0), self.db, keys)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        def call(path, data=None, role="viewer"):
            headers = {"Authorization":"Bearer "+keys[role],"Content-Type":"application/json"}
            req = Request(f"http://127.0.0.1:{server.server_port}/api/references/"+path,
                          data=store.pack(data).encode() if data is not None else None,headers=headers)
            with urlopen(req,timeout=5) as response:
                return json.load(response)
        for path, data, role, code in (("settings",dict(enabled=True,query=""),"viewer",403),
                ("search?q=1&q=2",None,"viewer",400), ("search?platform=unknown",None,"viewer",400),
                ("search?q="+"a"*201,None,"viewer",400),("analysis/missing",None,"viewer",404),
                ("collect",dict(query=None),"editor",400),("collect",dict(platform="douyin",query=""),"editor",400),
                ("settings",dict(enabled=1,query=""),"editor",400),("boxes",{},"viewer",403)):
            with self.subTest(path=path),self.assertRaises(HTTPError) as ex:
                call(path,data,role)
            self.assertEqual(ex.exception.code,code)
        self.assertFalse(call("status")["enabled"])
        self.assertTrue(call("settings",dict(enabled=True,query="家庭教育"),"editor")["enabled"])
        self.assertEqual(call("search")["query"],"家庭教育")
        self.assertEqual(call("search?q=")["total"],len(self.records))
        row = call("search?"+urlencode({"q":"AI 动画"}))["items"][0]
        detail = call("analysis/"+row["content_id"])
        self.assertEqual(len(detail["dimensions"]),7)
        self.assertEqual(detail["snapshot_id"],row["snapshot_id"])
        for box in ("motion","style","hotspot","structure"):
            saved = call("boxes",dict(action="save",box=box,content_id=row["content_id"],snapshot_id=row["snapshot_id"],
                                      reason=row["reason"]),"editor")
            self.assertEqual(saved["item"]["original_url"],row["original_url"])
            self.assertEqual(saved["item"]["analysis_version"],reference_analysis.VERSION)
        self.assertEqual([len(items) for items in call("boxes").values()],[1,1,1,1])
        with self.db.connect() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM audit WHERE resource LIKE '/api/references/%'").fetchone()[0],5)
