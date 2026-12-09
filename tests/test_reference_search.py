"""Reference discovery, independent collection and dashboard contracts on disposable data."""
import hashlib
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

from intelligence import ai_scope, reference_watch, jobs, reference_analysis, reference_schedule as schedule, reference_search as search, service, store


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
                self.assertEqual(search.search(c,"开头三秒")["items"][0]["status"],"candidate")
            c.execute("UPDATE collection_status SET status='failed'")
            self.assertFalse(search.search(c,"")["items"])

    @staticmethod
    def site(db, *, action, platform, query, limit):
        assert action=="search" and limit==20
        ext={"douyin":"12345","bilibili":"BV1234567890","xiaohongshu":"a"*24}[platform]
        url=ai_scope.social_url(platform,ext,"video")
        item=dict(title="知识科普",external_id=ext,original_url=url,metrics={"views":0,"likes":"5万"})
        return dict(state="success",items=[item,item,dict(item,original_url="https://invalid.example/")],
                    source_url="https://www."+platform+".com/search",message="网页卡片")

    def test_three_websites_partial_blocked_and_preserving_prior_results(self):
        requested=[]
        def send(db,**kwargs):
            requested.append(kwargs["platform"])
            return dict(state="blocked",message="请登录") if kwargs["platform"]=="xiaohongshu" else self.site(db,**kwargs)
        with self.db.tx() as c:
            unrelated=jobs.create(c,"collect",dict(platform="bilibili",scope="hot"))
        q="近期热门的知识科普类视频"
        state=schedule.start(self.db,q,send=send,background=False)
        self.assertEqual(requested,["douyin","xiaohongshu","bilibili"])
        self.assertEqual((state["last_run"]["state"],state["last_run"]["count"]),("partial",2))
        state=schedule.start(self.db,q,send=lambda *a,**k:dict(state="blocked",message="请登录"),background=False)
        self.assertEqual(state["last_run"]["state"],"blocked")
        with self.db.connect() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM reference_page").fetchone()[0],6)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM datax_calls").fetchone()[0],0)
            self.assertEqual(c.execute("SELECT id FROM tasks WHERE state='queued'").fetchone()[0],unrelated)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM reference_hit").fetchone()[0],2)
            self.assertEqual(search.search(c,q)["total"],2)

    def test_web_hit_keeps_unknown_dates_and_unknown_metrics_separate_from_zero(self):
        for _ in range(2):
            state=schedule.start(self.db,"近期动效",platform="douyin",send=self.site,background=False)
            self.assertEqual(state["last_run"]["count"],1)
        with self.db.connect() as c:
            row=search.search(c,"近期动效")["items"][0]
            self.assertEqual(row["vision_state"],"idle")
            self.assertEqual(row["metrics"]["views"],0)
            self.assertIsNone(row["metrics"]["likes"])
            self.assertIn("发布时间待核对",row["reason"])
            self.assertEqual(c.execute("SELECT COUNT(*) FROM metric_snapshot").fetchone()[0],1)

    def test_hourly_manual_dedup_pause_recover_without_catchup(self):
        send = self.site
        self.assertIsNone(schedule.start(self.db,send=send,background=False)["last_run"])
        with self.db.tx() as c:
            schedule.settings(c,True,"AI 教培")
        state = schedule.start(self.db,send=send,background=False)
        last = state["last_run"]
        self.assertEqual((last["state"],last["trigger_kind"],last["count"]),("success","hourly",3))
        self.assertAlmostEqual(state["next_at"]-last["started_at"],3600)
        self.assertEqual(schedule.start(self.db,send=send,background=False),state)
        with self.db.tx() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM tasks").fetchone()[0],3)
            c.execute("UPDATE reference_schedule SET next_at=0")
        self.assertEqual(schedule.start(self.db,send=send,background=False)["last_run"]["id"],last["id"]+1)
        with self.db.tx() as c:
            schedule.settings(c,False,"AI 教培")
        run, state = schedule._claim(self.db,"开头三秒")
        self.assertTrue(state["running"])
        self.assertIsNone(state["next_at"])
        self.assertEqual(schedule.start(self.db,"开头三秒",send=send),state)
        with self.assertRaises(ValueError):
            schedule.start(self.db,"别的需求",send=send)
        with self.db.tx() as c:
            c.execute("UPDATE reference_run SET started_at=0 WHERE id=?",(run,))
        self.assertEqual(schedule.start(self.db,send=send,background=False)["last_run"]["state"],"failed")
        state = schedule.start(self.db,"知识科普",send=send,background=False)
        self.assertEqual((state["enabled"],state["last_run"]["count"]),(False,3))
        self.assertIsNone(state["next_at"])

    def test_extension_credential_only_works_for_bound_browser_queue(self):
        from concurrent.futures import ThreadPoolExecutor
        from intelligence import reference_local, reference_primary
        keys = {r:secrets.token_hex() for r in service.ROLES}
        server = service.LocalServer(("127.0.0.1",0), self.db, keys)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        secret=secrets.token_hex(32)
        fingerprint=hashlib.sha256(secret.encode()).hexdigest()
        def send(path,data,token=secret,admin=False):
            headers={"X-Reference-Client":token,"Content-Type":"application/json"}
            if admin:
                headers["Authorization"]="Bearer "+keys["admin"]
            req=Request(f"http://127.0.0.1:{server.server_port}/api/references/"+path,
                        data=store.pack(data).encode(),headers=headers)
            with urlopen(req,timeout=4) as r:
                return json.load(r)
        with self.assertRaises(HTTPError):
            send("next",{})
        self.assertTrue(send("browser",{"primary":True,"fingerprint":fingerprint},admin=True)["primary"])
        for path,data,token in [("next",{},fingerprint),("next",{},secrets.token_hex(32)),
                                ("browser",{"primary":False},secret),("collect",{"query":"测试"},secret),
                                ("watch",{},secret),("credential",{},secret)]:
            with self.assertRaises(HTTPError) as error:
                send(path,data,token)
            self.assertIn(error.exception.code,(401,403))
        # Simulate a server restart. The public fingerprint alone cannot claim work.
        link=reference_primary.channel(Path(self.db.path).parent)
        link.select(None)
        self.assertEqual(reference_primary.authorize(self.db,secret),fingerprint)
        link.poll(fingerprint,0)
        with ThreadPoolExecutor(1) as pool:
            future=pool.submit(reference_local.request,self.db,action="search",platform="bilibili",query="动效",limit=20)
            task=send("next",{})
            self.assertEqual(task["job"]["query"],"动效")
            self.assertNotIn(secret,str(task))
            self.assertTrue(send("reply",{"id":task["id"],"result":{"state":"success"}})["accepted"])
            self.assertEqual(future.result(2)["state"],"success")
        send("browser",{"primary":False},admin=True)
        with self.assertRaises(HTTPError):
            send("next",{})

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
                ("settings",dict(enabled=True,query="  "),"editor",400),
                ("watch",{},"editor",403),("credential",{},"editor",403),("browser",{},"viewer",403),
                ("sound",{},"viewer",403),("sound",{},"editor",400),
                ("open",{"platform":"douyin","url":"https://evil.example/"},"editor",400),
                ("settings",dict(enabled=1,query=""),"editor",400),("boxes",{},"viewer",403)):
            with self.subTest(path=path),self.assertRaises(HTTPError) as ex:
                call(path,data,role)
            self.assertEqual(ex.exception.code,code)
        self.assertFalse(call("status")["enabled"])
        self.assertTrue(call("settings",dict(enabled=True,query="家庭教育"),"editor")["enabled"])
        self.assertEqual(call("search")["query"],"家庭教育")
        self.assertEqual(call("search?q=")["total"],len(self.records))
        row = call("search?"+urlencode({"q":"AI 动画"}))["items"][0]
        self.assertEqual(call("search?watched=1")["total"],0)
        pinned=call("search?"+urlencode({"work":row["content_id"]}))
        self.assertEqual([r["content_id"] for r in pinned["items"]],[row["content_id"]])
        detail = call("analysis/"+row["content_id"])
        self.assertEqual(detail["dimensions"],[])
        self.assertEqual(detail["vision"]["state"],"idle")
        self.assertEqual(detail["snapshot_id"],row["snapshot_id"])
        for box in ("motion","style","hotspot","structure"):
            saved = call("boxes",dict(action="save",box=box,content_id=row["content_id"],snapshot_id=row["snapshot_id"],
                                      reason=row["reason"]),"editor")
            self.assertEqual(saved["item"]["original_url"],row["original_url"])
            self.assertEqual(saved["item"]["analysis_version"],reference_watch.VERSION)
        self.assertEqual([len(items) for items in call("boxes").values()],[1,1,1,1])
        with self.db.connect() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM audit WHERE resource LIKE '/api/references/%'").fetchone()[0],5)
