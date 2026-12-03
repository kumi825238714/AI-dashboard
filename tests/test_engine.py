import concurrent.futures
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib import error, request

from intelligence import catalog, jobs, model, service
from intelligence.store import Store, config, keywords, stamp, task_row

class EngineTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store=Store(Path(self.tmp.name)/"db")
        self.at=stamp()-120
        self.item={"external_id":"fixture","title":"Codex 教学（测试）","url":"https://www.bilibili.com/video/fixture",
                   "metrics":{"views":100,"likes":0,"favorites":10},"raw":{"test":True},"analysis":{}}
    def enqueue(self,kind,data,parents=()):
        with self.store.tx() as c:
            return jobs.create(c,kind,data,parents)
    def row(self,tid):
        with self.store.connect() as c:
            return task_row(c,c.execute("select * from tasks where id=?",(tid,)).fetchone(),True)
    def snapshot(self,at=None,item=None):
        data={"platform":"bilibili","source_url":"https://www.bilibili.com","provenance":"隔离测试",
              "records":[item or self.item],"observed_at":at or self.at}
        tid=self.enqueue("import",data)
        with patch("intelligence.jobs.importlib.import_module") as module:
            module.return_value.normalize_record.side_effect=lambda v:v
            jobs.run_one(self.store)
        return tid
    def test_same_import_keeps_two_observations_and_question_count(self):
        items=[dict(self.item,raw={"observed_at":self.at+i},analysis={"demand_signals":[
            {"category":"操作障碍","sample_count":3,"sources":["question-one","question-two","question-three"]}]}) for i in (0,15)]
        tid=self.enqueue("import",{"platform":"bilibili","provenance":"isolated test","observed_at":self.at,
                                  "source_url":self.item["url"],"records":items})
        with patch("intelligence.jobs.importlib.import_module") as m:
            m.return_value.normalize_record.side_effect=lambda r:r
            jobs.run_one(self.store)
        self.assertEqual(self.row(tid)["output"]["snapshots_added"],2)
        market=self.enqueue("market",{},[tid]);jobs.run_one(self.store)
        demand=self.row(market)["output"]["demand"][0]
        self.assertEqual((demand["observations"],demand["distinct_content"]),(3,1))

    def test_retry_recovers_same_task_and_dependency(self):
        parent=self.enqueue("collect",{"platform":"bilibili","scope":"hot"})
        child=self.enqueue("trend",{},[parent])
        with patch("intelligence.jobs.importlib.import_module") as m:
            m.return_value.collect.return_value={"status":"failed","items":[],"source_url":self.item["url"],"response":{"error":1},"message":"test"}
            jobs.run_one(self.store);jobs.run_one(self.store)
            self.assertEqual(self.row(child)["state"],"blocked")
            with self.store.tx() as c:
                self.assertEqual(jobs.retry(c,parent),parent)
                self.assertEqual(jobs.retry(c,parent),parent)
            m.return_value.collect.return_value={"status":"success","items":[self.item],"source_url":self.item["url"],"response":{},"message":"success"}
            jobs.run_one(self.store);jobs.run_one(self.store)
        self.assertEqual(self.row(child)["state"],"success")
        self.assertEqual(len(self.row(parent)["prior_attempts"]),1)
        with self.store.connect() as c:self.assertEqual(c.execute("select count(*) from tasks").fetchone()[0],2)

    @patch.dict(os.environ, {"INTEL_MODEL_MODE": "online"})
    def test_approved_generation_resumes_once_after_all_dependencies_recover(self):
        self.snapshot()
        with self.store.connect() as c:
            cid = c.execute("select id from raw_content").fetchone()[0]
        data = {"content_id": cid, "business_id": "dependency", "input_version": "1"}
        parents = [self.enqueue("collect", {"platform": "bilibili", "scope": "hot"}) for _ in range(2)]
        children = {kind: self.enqueue(kind, data, parents) for kind in ("script", "seedance_prompt")}
        pending = self.enqueue("script", dict(data, input_version="2"), parents)
        rejected = self.enqueue("seedance_prompt", dict(data, input_version="2"), parents)
        with self.store.tx() as c:
            for child in children.values():
                jobs.review(c, child, True)
            jobs.review(c, rejected, False)

        calls = []
        call_lock = threading.Lock()

        def generate(prompt):
            with call_lock:
                calls.append(prompt)
            draft = {"text": "测试草稿", "content_id": cid, "source_url": self.item["url"], "duration_seconds": 30}
            return {"provider": "openai", "usage": {"input_tokens": 20, "output_tokens": 10}, "text": json.dumps(draft)}

        with patch("intelligence.jobs.importlib.import_module") as module:
            result = {"status": "failed", "items": [], "source_url": self.item["url"], "response": {}, "message": "fixture"}
            module.return_value.collect.return_value = result
            for parent in parents:
                self.assertEqual(jobs.run_one(self.store), parent)
            self.assertIsNone(jobs.run_one(self.store, generate=generate))
            dedup = {}
            for kind, child in children.items():
                row = self.row(child)
                self.assertEqual(row["state"], "blocked")
                self.assertEqual(row["logs"][-1]["message"], "依赖任务未成功")
                self.assertIsNone(row["started"])
                dedup[kind] = row["dedup"]

            with self.store.tx() as c:
                jobs.retry(c, parents[0])
            module.return_value.collect.return_value = dict(result, status="success")
            self.assertEqual(jobs.run_one(self.store), parents[0])
            unrelated = self.enqueue("trend", {})
            self.assertEqual(jobs.run_one(self.store, generate=generate), unrelated)
            self.assertEqual(self.row(unrelated)["state"], "success")
            for child in children.values():
                self.assertEqual(self.row(child)["state"], "blocked")
            self.assertEqual(calls, [])
            with self.store.tx() as c:
                self.assertEqual(c.execute("select count(*) from cost_ledger").fetchone()[0], 0)
                jobs.retry(c, parents[1])
            module.return_value.collect.return_value = dict(result, status="partial")
            self.assertEqual(jobs.run_one(self.store), parents[1])
            self.assertEqual(self.row(parents[1])["state"], "partial")

        unrelated = self.enqueue("trend", {})
        ready = threading.Barrier(4)

        def run_concurrently():
            ready.wait(timeout=5)
            return jobs.run_one(self.store, generate=generate)

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            workers = [pool.submit(run_concurrently) for _ in range(4)]
            self.assertCountEqual([worker.result() for worker in workers], [*children.values(), unrelated, None])
        self.assertEqual(self.row(unrelated)["state"], "success")
        self.assertIsNone(jobs.run_one(self.store, generate=generate))
        self.assertEqual(len(calls), len(children))
        self.assertEqual(self.row(pending)["state"], "approval")
        self.assertEqual(self.row(rejected)["state"], "rejected")
        for kind, child in children.items():
            self.assertEqual(self.enqueue(kind, data, list(reversed(parents))), child)
            row = self.row(child)
            self.assertEqual(row["state"], "review")
            self.assertEqual(row["dedup"], dedup[kind])
            self.assertCountEqual(row["dependencies"], parents)
            self.assertEqual(row["prior_attempts"], [])
            self.assertEqual(sum(log["message"] == "管理员通过" for log in row["logs"]), 1)
            self.assertEqual(sum(log["state"] == "running" for log in row["logs"]), 1)
        with self.store.connect() as c:
            ledger = c.execute("select task, state, actual_usd from cost_ledger").fetchall()
            self.assertCountEqual([row["task"] for row in ledger], children.values())
            for row in ledger:
                self.assertEqual(row["state"], "measured")
                self.assertGreater(row["actual_usd"], 0)
            self.assertEqual(c.execute("select count from usage where kind='model_attempt'").fetchone()[0], len(children))

    def test_started_generation_with_dependency_error_does_not_resume(self):
        parent = self.snapshot()
        with self.store.tx() as c:
            cid = c.execute("select id from raw_content").fetchone()[0]
            data = {"content_id": cid, "business_id": "dependency", "input_version": "1"}
            before_reserve = jobs.create(c, "script", data, [parent])
            after_reserve = jobs.create(c, "seedance_prompt", data, [parent])
            for child in (before_reserve, after_reserve):
                jobs.review(c, child, True)

        def generate(_):
            raise jobs.Blocked("依赖任务未成功")

        with patch("intelligence.jobs.draft_context", side_effect=jobs.Blocked("依赖任务未成功")):
            self.assertEqual(jobs.run_one(self.store, generate=generate), before_reserve)
        self.assertEqual(jobs.run_one(self.store, generate=generate), after_reserve)
        blocked = {child: self.row(child) for child in (before_reserve, after_reserve)}
        for row in blocked.values():
            self.assertEqual(row["state"], "blocked")
            self.assertIsNotNone(row["started"])
            self.assertEqual(row["logs"][-1]["message"], "依赖任务未成功")
        with self.store.tx() as c:
            ledger = [dict(row) for row in c.execute("select * from cost_ledger")]
            self.assertEqual([row["task"] for row in ledger], [after_reserve])
            for child in blocked:
                with self.assertRaisesRegex(ValueError, "非生成任务"):
                    jobs.retry(c, child)

        unrelated = self.enqueue("trend", {})
        self.assertEqual(jobs.run_one(self.store, generate=generate), unrelated)
        self.assertIsNone(jobs.run_one(self.store, generate=generate))
        self.assertEqual({child: self.row(child) for child in blocked}, blocked)
        with self.store.connect() as c:
            self.assertEqual([dict(row) for row in c.execute("select * from cost_ledger")], ledger)

    def test_seed_and_empty_stays_empty(self):
        with self.store.connect() as c:
            terms=keywords(c)
        self.assertEqual(len({k["category"] for k in terms}),6)
        for k in terms:
            self.store.delete_keyword(k["id"])
        with Store(self.store.path).connect() as c:
            self.assertEqual(keywords(c),[])
    def test_fresh_terms_used_by_queued_collection_and_analysis(self):
        kid=self.store.set_keyword({"term":"新词旧名","category":"行业","subcategory":"工具"})
        t=self.enqueue("collect",{"scope":"keyword","platform":"bilibili","keyword_id":kid})
        self.store.set_keyword({"term":"新词新名","synonyms":["Codex"],"category":"行业","subcategory":"工具","excludes":["招聘"]},kid)
        with patch("intelligence.jobs.importlib.import_module") as module:
            module.return_value.collect.return_value={"items":[self.item],"status":"success","source_url":self.item["url"],"message":"test","response":{"test":True}}
            jobs.run_one(self.store)
            self.assertEqual(module.return_value.collect.call_args.args[0]["query"],"新词新名")
        r=self.enqueue("trend",{},[t]);jobs.run_one(self.store)
        self.assertIn("新词新名",[x["term"] for x in self.row(r)["output"]["topics"]])
        self.store.delete_keyword(kid)
        r=self.enqueue("trend",{});jobs.run_one(self.store)
        self.assertNotIn("新词新名",[x["term"] for x in self.row(r)["output"]["topics"]])
    def test_idempotence_rates_and_backfill(self):
        t=self.snapshot();self.assertEqual(t,self.snapshot())
        self.snapshot(self.at+80,dict(self.item,metrics={"views":200,"likes":30}))
        self.snapshot(self.at+40,dict(self.item,metrics={"views":150,"likes":10}))
        self.snapshot(self.at+40,dict(self.item,metrics={"views":150,"likes":12}))
        with self.store.connect() as c:
            self.assertEqual(c.execute("select count(*) from raw_content").fetchone()[0],1)
            ss=list(c.execute("select * from metric_snapshot order by at"))
        self.assertEqual(len(ss),3)
        first=json.loads(ss[0]["derived"]);last=json.loads(ss[2]["derived"])
        self.assertEqual(first["rates"]["likes_per_view"],0)
        self.assertIsNone(first["rates"]["interactions_per_view"])
        self.assertEqual(last["change"]["likes"],20)
        self.assertEqual(last["window_seconds"],40)
    def test_failure_keeps_prior_content(self):
        t=self.snapshot()
        bad=self.enqueue("collect",{"scope":"hot","platform":"bilibili"})
        with patch("intelligence.jobs.importlib.import_module") as m:
            m.return_value.collect.return_value={"items":[],"response":None,"source_url":None,"status":"blocked","message":"授权"}
            jobs.run_one(self.store)
        dep=self.enqueue("topics",{},[bad]);jobs.run_one(self.store)
        self.assertEqual(self.row(dep)["state"],"blocked")
        with self.store.connect() as c:
            f=next(x for x in service.overview(c)["sources"] if x["platform"]=="bilibili")
            self.assertTrue(f["stale"]);self.assertEqual(f["content_count"],1)
        self.assertTrue(self.row(t)["logs"])
    def test_tick_idempotent_due_and_claim_is_exclusive(self):
        with self.store.connect() as c:
            cfg=config(c)
        cfg["platforms"]["bilibili"]["enabled"]=True;self.store.configure(cfg)
        jobs.tick(self.store,self.at);jobs.tick(self.store,self.at)
        with self.store.connect() as c:
            self.assertEqual(c.execute("select count(*) from tasks where dedup like 'timer:bilibili:hot:%'").fetchone()[0],1)
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            ids=[r[0] for r in pool.map(lambda _:jobs.claim(self.store),range(8))]
        self.assertEqual(len(ids),len(set(ids)))
    def test_model_approval_dedup_budget_and_schema(self):
        self.snapshot()
        with self.store.connect() as c:
            cid=c.execute("select id from raw_content").fetchone()[0]
        data={"content_id":cid,"business_id":"T","input_version":"v1","params":{"duration_seconds":20}}
        t=self.enqueue("script",data);self.assertEqual(t,self.enqueue("script",data))
        self.assertIsNone(jobs.run_one(self.store));self.assertEqual(self.row(t)["state"],"approval")
        with self.store.tx() as c:jobs.review(c,t,True)
        def gen(_):
            return {"provider":"openai","model":"test","usage":{"input_tokens":20,"output_tokens":10},"text":json.dumps({"text":"测试用草稿","content_id":cid,"source_url":self.item["url"],"duration_seconds":20})}
        jobs.run_one(self.store,generate=gen);self.assertEqual(self.row(t)["state"],"review")
        with self.store.tx() as c:
            jobs.review(c,t,True)
            self.assertEqual(c.execute("select count(*) from cost_ledger").fetchone()[0],1)
        invalid=self.enqueue("script",dict(data,input_version="v2"))
        with self.store.tx() as c:jobs.review(c,invalid,True)
        jobs.run_one(self.store,generate=lambda _:dict(gen(""),text="{}"))
        self.assertEqual(self.row(invalid)["state"],"failed")
        with self.store.tx() as c:
            with self.assertRaisesRegex(ValueError, "非生成任务"):
                jobs.retry(c, invalid)
        with self.store.connect() as c:cfg=config(c)
        cfg["daily_model_usd"]=0;self.store.configure(cfg)
        denied=self.enqueue("script",dict(data,input_version="v3"))
        with self.store.tx() as c:jobs.review(c,denied,True)
        jobs.run_one(self.store,generate=gen)
        self.assertEqual(self.row(denied)["state"],"blocked")
    def test_platform_links_and_null_denominators(self):
        self.snapshot(item=dict(self.item,url="https://example.org"))
        with self.store.connect() as c:self.assertEqual(c.execute("select count(*) from raw_content").fetchone()[0],0)
        rates=jobs.insights.snapshot_metrics({"views":0,"likes":1},None,self.at,None)["rates"]
        self.assertTrue(all(v is None for v in rates.values()))
    def test_pool_creates_only_one_set_of_followups(self):
        self.snapshot(item=dict(self.item,metrics={"favorites":180}))
        self.snapshot(self.at+20,dict(self.item,metrics={"favorites":190}))
        with self.store.connect() as c:
            self.assertEqual(set(json.loads(r[0])["tracking_hour"] for r in c.execute("select input from tasks where dedup like 'track:%'")),{1,6,24})
            self.assertEqual(c.execute("select count(*) from tasks where dedup like 'track:%'").fetchone()[0],3)

class ModelTests(unittest.TestCase):
    @patch.dict(os.environ,{"OPENAI_API_KEY":"fixture","INTEL_MODEL_MODE":"auto","KIMI_LOCAL_URL":"http://127.0.0.1:8000/v1"},clear=True)
    def test_route(self):
        def transport(url,body,key,local=False):
            if local:
                self.assertIn("127.0.0.1",url);self.assertIsNone(key)
                return {"choices":[{"message":{"content":"fixture"}}]}
            self.assertEqual(body["model"],"gpt-6.2-sol");self.assertEqual(body["tools"],[])
            return {"output":[{"content":[{"type":"output_text","text":"fixture"}]}]}
        self.assertEqual(model.generate("test",transport=transport,probe=lambda:True)["provider"],"openai")
        self.assertEqual(model.generate("test",transport=transport,probe=lambda:False)["provider"],"kimi_local")
        with patch.dict(os.environ,{"KIMI_LOCAL_URL":"https://api.moonshot.cn/v1"}):
            with self.assertRaises(model.Unavailable):model.generate("test",transport=transport,probe=lambda:False)

class HttpTests(unittest.TestCase):
    def test_roles_and_host(self):
        with tempfile.TemporaryDirectory() as d:
            keys=service.load_keys(Path(d)/"keys")
            server=service.LocalServer(("127.0.0.1",0),Store(Path(d)/"db"),keys)
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            base=f"http://127.0.0.1:{server.server_port}/api/"
            def call(p,method="GET",body=None,role=None,extra=None):
                h={"Content-Type":"application/json",**(extra or {})}
                if role:h["Authorization"]="Bearer "+keys[role]
                req=request.Request(base+p,headers=h,method=method,data=json.dumps(body).encode() if body is not None else None)
                try:
                    with request.urlopen(req) as r:return r.status,json.load(r)
                except error.HTTPError as e:
                    with e:return e.code,json.load(e)
            try:
                self.assertEqual(call("overview")[0],401)
                local={"X-Local-Dashboard":"view","Sec-Fetch-Site":"same-origin"}
                self.assertEqual(call("overview",extra=local)[1]["role"],"viewer")
                self.assertEqual(call("dashboard",extra=local)[0],200)
                self.assertEqual(server.sessions,{})
                self.assertEqual(call("overview",role="editor",extra=local)[1]["role"],"editor")
                self.assertEqual(call("tasks","POST",{"kind":"daily"},extra=local)[0],401)
                self.assertEqual(call("audit",extra=local)[0],404)
                for foreign in ({"Sec-Fetch-Site":"cross-site"},{"Forwarded":"for=192.0.2.1"},
                                {"Origin":"http://elsewhere.test"},{"Authorization":"Bearer invalid"}):
                    self.assertEqual(call("overview",extra={**local,**foreign})[0],401)
                self.assertEqual(call("overview",role="viewer")[0],200)
                self.assertEqual(call("overview",role="admin",extra={"Host":"example.org"})[0],403)
                self.assertEqual(call("tasks","POST",{"kind":"daily"},"viewer")[0],403)
                self.assertEqual(call("tasks","POST",{"kind":"daily"},"editor")[0],200)
                self.assertEqual(call("settings","PUT",{},"editor")[0],403)
                self.assertEqual(call("tasks","POST",{"kind":"daily"},"admin",{"Origin":"https://elsewhere.test"})[0],403)
                self.assertEqual(call("audit",role="admin")[1][0]["action"],"POST")
                src="https://www.bilibili.com/video/BV1fmKc6DEWk/"
                entered=call("tasks","POST",{"kind":"import","input":{"platform":"bilibili","records":[{"bvid":"BV1fmKc6DEWk","title":"Codex 零基础教程（隔离测试）"}],
                      "source_url":src,"observed_at":stamp(),"provenance":"temporary test database"}},"admin")
                self.assertEqual(entered[0],200)
                while jobs.run_one(server.store):pass
                cid=call("content",role="viewer")[1][0]["id"]
                draft=call("tasks","POST",{"kind":"script","input":{"content_id":cid,"input_version":"1","business_id":"isolated"}},"editor")[1]["id"]
                # A human can author a draft without incurring a model charge.
                fields={"content_id":cid,"source_url":src,"duration_seconds":15,"text":"人工测试草稿"}
                self.assertEqual(call("tasks/"+draft+"/draft","POST",{"draft":fields,"version":0},"editor")[0],200)
                self.assertEqual(call("tasks/"+draft+"/draft","POST",{"draft":fields,"version":0},"editor")[0],400)
                self.assertEqual(call("tasks/"+draft+"/review","POST",{"approve":True},"editor")[0],403)
                self.assertEqual(call("tasks/"+draft+"/review","POST",{"approve":True},"admin")[0],200)
                receipt=call("tasks/"+draft,role="viewer")[1]
                self.assertEqual(receipt["output"]["draft"],fields)
                self.assertIsNone(receipt["cost"])
                payload={"input":{"content_id":cid,"business_id":"chain","input_version":"1","params":{"duration_seconds":15}}}
                self.assertEqual(call("creation-pipeline","POST",payload,"viewer")[0],403)
                code,chain=call("creation-pipeline","POST",payload,"editor")
                self.assertEqual(code,200)
                self.assertEqual(call("creation-pipeline","POST",payload,"editor")[1],chain)
                script,prompt=chain["script"],chain["seedance_prompt"]
                self.assertEqual(call("tasks/"+prompt,role="viewer")[1]["dependencies"],[script])
                self.assertEqual(call("tasks/"+prompt+"/draft","POST",{"draft":fields,"version":0},"editor")[0],200)
                self.assertEqual(call("tasks/"+prompt+"/review","POST",{"approve":True},"admin")[0],400)
                self.assertEqual(call("tasks/"+script+"/draft","POST",{"draft":fields,"version":0},"editor")[0],200)
                for child in (script,prompt):
                    self.assertEqual(call("tasks/"+child+"/review","POST",{"approve":True},"admin")[0],200)
                    self.assertIsNone(call("tasks/"+child,role="viewer")[1]["cost"])
            finally:
                server.shutdown();server.server_close();thread.join()
