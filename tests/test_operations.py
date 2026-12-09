"""Exercise the real loopback API and dashboard in a disposable Chrome profile."""
import json
import secrets
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from intelligence import operations, service, store
from tests.test_guest_lists import CHROME, ROOT


class OperationsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = store.Store(self.root / "test.sqlite")
        self.keys = {role:secrets.token_hex() for role in service.ROLES}
        server = service.LocalServer(("127.0.0.1", 0), self.db, self.keys)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.base = f"http://127.0.0.1:{server.server_port}/"

    def call(self, page, data=None, role="admin"):
        request = Request(self.base+"api/ops/"+page,headers={"Authorization":"Bearer "+self.keys[role],
            "Content-Type":"application/json"},data=json.dumps(data).encode() if data is not None else None)
        with urlopen(request) as resp:
            return json.load(resp)

    def test_all_routes_are_readable_and_protected(self):
        for key in operations.ROUTES:
            with self.subTest(page=key):
                self.assertIsInstance(self.call(key,role="viewer"),dict)
                with self.assertRaises(HTTPError) as denied:
                    self.call(key,{},role="viewer")
                self.assertEqual(denied.exception.code,403)
        with self.assertRaises(HTTPError) as denied:
            self.call("adCost",{},role="editor")
        self.assertEqual(denied.exception.code,403)
        with self.assertRaises(HTTPError) as invalid:
            self.call("roi?currency=CNY&currency=USD")
        self.assertEqual(invalid.exception.code,400)

    def test_01_receipts(self):
        self.browser("""
        for(const [key,amount] of [["videoCost","8"],["adCost","2"],["roi","15"]]){
          await go(key);
          click("add");
          await submit({date:"2025-01-10",project:"隔离验收",amount,source:"receipt-"+key});
          await wait(()=>text().includes("receipt-"+key));
        }
        check(text().includes("50.00%"),"ROI");
        await go("adCost");click("correct");await submit({amount:"4",reason:"账单更正"});
        await go("roi");check(text().includes("25.00%"),"更正重算");
        await go("videoCost");click("void");await submit({reason:"无效账单"});
        await go("roi");check(!text().includes("25.00%"),"缺项");
        """)
        self.assertTrue(all("source" not in r for r in self.call("roi",role="viewer")["items"]))

    def seed_video(self):
        from intelligence import jobs
        with self.db.tx() as c:
            payload = {"platform":"douyin","scope":"hot"}
            tid = jobs.create(c,"collect",payload)
            row = {"external_id":"100","title":"隔离样本","url":"https://www.douyin.com/video/100",
                   "content_type":"video","duration_seconds":15,"metrics":{},"raw":{"id":"100"}}
            result = dict(status="success",items=[row],observed_at=store.stamp()-100,
                          source_url="https://example.org/feed",response={"test":True})
            jobs.record_collection(c,tid,payload,result,store.config(c))
            return c.execute("SELECT id FROM content_item").fetchone()[0]

    def test_03_local_metadata(self):
        self.seed_video()
        self.browser("""
          await go("musicAnalysis");click("add");
          await submit({track:"隔离样本曲名",artist:"隔离样本署名",source:"测试清单"});
          check(text().includes("隔离样本曲名"),"登记曲目元数据");
          await go("motion");
          check(!!$('[data-local="measure"]'),"有来源可供抽样");
        """)

    def test_03_browser_video(self):
        import os,base64
        binary=os.environ.get("INTEL_FFMPEG") or shutil.which("ffmpeg")
        if not binary:
            self.skipTest("需要 FFmpeg 生成隔离测试画面")
        self.seed_video()
        video=self.root/"sample.webm"
        subprocess.run([binary,"-nostdin","-v","error","-f","lavfi","-i","testsrc2=size=96x64:rate=10:duration=2",
                        "-an","-c:v","libvpx-vp9",str(video)],check=True)
        encoded=base64.b64encode(video.read_bytes()).decode()
        self.browser("""
          await go("motion");click("measure");
          const transfer=new DataTransfer();
          transfer.items.add(new File([Uint8Array.from(atob("SAMPLE"),c=>c.charCodeAt(0))],"video.webm",{type:"video/webm"}));
          $("#modal form").elements.file.files=transfer.files;
          await submit({source:"隔离合成测试画面",confirm:true});
          check(text().includes("最大相邻帧差"),"动效");
          await go("lighting");check(text().includes("平均亮度"),"光影");
          await go("motionRef");check(text().includes("隔离样本"),"动效参考");
        """.replace("SAMPLE",encoded))
        self.assertEqual(self.call("motion")["total"],1)

    def test_04_favorite_is_versioned(self):
        with self.db.tx() as c:
            c.execute("INSERT INTO tasks(id,kind,state,input,created,due) VALUES('case','script','review','{}',1,1)")
            for version in (1,2):
                c.execute("INSERT INTO production_draft_version(task_id,version,saved_at,draft) VALUES(?,?,?,?)",
                          ("case",version,version,store.pack({"text":"隔离脚本"+str(version)})))
        entry=dict(action="star",id="case",version=1)
        self.call("scriptFavorites",entry,"editor")
        self.call("scriptFavorites",entry,"editor")
        rows=self.call("scriptFavorites",role="viewer")["items"]
        self.assertEqual([r["text"] for r in rows],["隔离脚本1"])
        self.call("scriptFavorites",dict(entry,action="unstar"))
        self.assertEqual(self.call("scriptFavorites")["total"],0)
        self.assertEqual(self.call("scriptFavorites?scope=all")["total"],2)
        with self.assertRaises(HTTPError):
            self.call("scriptFavorites",dict(entry,version=3))

    def test_06_recording_rights_and_duration(self):
        import wave, io, base64
        raw=io.BytesIO()
        with wave.open(raw,"wb") as wav:
            wav.setparams((1,2,8000,0,"NONE","NONE"))
            wav.writeframes(bytes(800)+bytes([255,127])*800+bytes(800))
        data=dict(action="upload",kind="effect",source="隔离测试",filename="test.wav",
                  wav=base64.b64encode(raw.getvalue()).decode())
        with self.assertRaises(HTTPError):
            self.call("takes",data)
        data["authorized"]=True
        key=self.call("takes",data,"editor")["id"]
        self.assertFalse(self.call("takes",data,"editor")["inserted"])
        self.assertEqual(self.call("takes?listen="+key)["wav"],data["wav"])
        self.assertNotIn("source",self.call("takes",role="viewer")["items"][0])
        with self.assertRaises(HTTPError) as denied:
            self.call("takes?listen="+key,role="viewer")
        self.assertEqual(denied.exception.code,403)
        with self.db.tx() as c:
            c.execute("INSERT INTO tasks(id,kind,state,input,created,due) VALUES('s','script','review','{}',1,1)")
            draft=dict(shots=[dict(shot_id="a",start_ms=0,end_ms=100),dict(shot_id="b",start_ms=100,end_ms=500)])
            c.execute("INSERT INTO production_draft_version(task_id,version,saved_at,draft) VALUES('s',1,1,?)",(store.pack(draft),))
        binding=dict(action="bind",id=key,script_id="s",version=1,shot_id="a")
        with self.assertRaises(HTTPError):
            self.call("takes",binding)
        self.call("takes",dict(binding,shot_id="b"))
        self.assertEqual(len(self.call("takes")["items"][0]["bindings"]),1)
        self.call("takes",dict(binding,shot_id="b",action="unbind"))
        self.call("takes",dict(action="revoke",id=key))
        with self.assertRaises(HTTPError):
            self.call("takes?listen="+key)

    def test_07_snapshots_and_backtest(self):
        account=dict(action="add",platform="bilibili",external_id="100",name="隔离账号",authorized=True)
        aid=self.call("ownAccounts",account)["id"]
        self.assertEqual(self.call("ownAccounts",account)["id"],aid)
        rows=[dict(date=f"2025-01-{i:02d}",followers=i*100,views=None) for i in range(1,8)]
        data=dict(action="record",account_id=aid,source="本地隔离测试",rows=rows)
        self.assertEqual(self.call("ownAccounts",data)["inserted"],7)
        self.assertEqual(self.call("ownAccounts",data)["unchanged"],7)
        self.assertEqual(self.call("ownAccounts",role="viewer"),{"private":True})
        f=self.call("accountForecast?account="+aid)["forecast"]
        self.assertEqual(f["followers"]["prediction"],800)
        self.assertGreater(f["followers"]["backtest_n"],0)
        self.assertIsNone(f["views"]["prediction"])
        with self.assertRaises(HTTPError):
            self.call("ownAccounts",dict(data,rows=[dict(date="2025-01-08",followers=0),dict(rows[0],followers=0)]))
        self.assertEqual(self.call("ownAccounts")["total"],7)
        self.call("ownAccounts",dict(data,action="correct",version=1,rows=[dict(rows[-1],followers=0)]))
        latest=self.call("ownAccounts")["latest"]
        self.assertEqual((latest["followers"],latest["version"]),(0,2))

    def test_07_browser(self):
        self.browser("""
          await go("ownAccounts");click("add");
          await submit({platform:"bilibili",external_id:"777",name:"本地测试账号",consent:true});
          click("record");await submit({date:"2025-01-02",followers:42,source:"隔离记录"});
          await go("accountForecast");check(text().includes("证据不足"),"单条不得外推");
        """)

    def ad_input(self):
        aid=self.call("ownAccounts",dict(action="add",platform="douyin",external_id="QA",name="隔离账号",authorized=True))["id"]
        return dict(action="observe",authorized=True,account_id=aid,title="隔离视频",work_id="123",
                    url="https://www.douyin.com/video/123",window="7",views="2000",leads="10",source="测试凭据",
                    project="隔离计划",currency="CNY",goal="10",cap="100")

    def test_08_approval_receipt_and_idempotency(self):
        form=self.ad_input()
        observed=self.call("adPotential",form,"editor")
        self.assertEqual(self.call("adPotential",form)["inserted"],False)
        cid=observed["id"]
        def change(page,action,version,**fields):
            return self.call(page,dict(action=action,id=cid,version=version,**fields))
        for key in (124,125,126):
            self.call("adPotential",dict(form,work_id=str(key),url=f"https://www.douyin.com/video/{key}",leads="5"))
        row=next(r for r in self.call("adPotential")["items"] if r["id"]==cid)
        self.assertEqual(row["potential"]["percentile"],100)
        with self.assertRaises(HTTPError):
            change("adExecution","prepare",1)
        change("adBudget","estimate",1,assumption="8",basis="隔离假设")
        change("adStrategy","draft",2,days=4,audience="课程学习者")
        change("adStrategy","submit",3)
        with self.assertRaises(HTTPError) as denied:
            self.call("adExecution",dict(action="approve",id=cid,version=4,note="越权"),"editor")
        self.assertEqual(denied.exception.code,403)
        change("adExecution","reject",4,note="更改周期")
        with self.assertRaises(HTTPError):
            change("adExecution","approve",4,note="过期")
        change("adStrategy","draft",5,days=3,audience="入门学习者")
        change("adStrategy","submit",6)
        change("adExecution","approve",7,note="仅供本地核对")
        change("adExecution","prepare",8)
        self.assertEqual(self.call("adCost")["total"],0)
        receipt=dict(date="2025-02-01",receipt="隔离回执",impressions="2000",clicks="100",leads="5",spend="55",revenue="110")
        with self.assertRaises(HTTPError):
            change("adReview","review",9,**dict(receipt,clicks="3000"))
        self.assertTrue(change("adReview","review",9,**receipt)["inserted"])
        self.assertFalse(change("adReview","review",9,**receipt)["inserted"])
        self.assertEqual(self.call("adCost")["total"],1)
        self.assertEqual(self.call("roi")["total"],2)
        result=next(r["result"] for r in self.call("adReview")["items"] if r["id"]==cid)
        self.assertEqual((result["roas"],result["cpl"]),("2.00","11.00"))
        self.assertEqual(self.call("adExecution",role="viewer"),{"private":True})
        with self.db.connect() as c:
            for table in ("cost_ledger","datax_calls","tasks"):
                self.assertEqual(c.execute("SELECT count(*) FROM "+table).fetchone()[0],0)

    def test_08_account_isolation_and_reconciliation(self):
        form=self.ad_input()
        def order(aid,project):
            cid=self.call("adPotential",dict(form,account_id=aid,project=project))["id"]
            for version,(page,action,data) in enumerate([
                ("adBudget","estimate",dict(assumption="12",basis="测试假设")),
                ("adStrategy","draft",dict(days=3,audience="入门")),
                ("adStrategy","submit",{}),
                ("adExecution","approve",dict(note="隔离审批")),
                ("adExecution","prepare",{})],start=1):
                self.call(page,dict(action=action,version=version,id=cid,**data))
            return cid
        aid=self.call("ownAccounts",dict(action="add",platform="douyin",external_id="QA2",name="第二账号",authorized=True))["id"]
        one=order(aid,"测试")
        two=order(form["account_id"],"测试")
        third=order(aid,"其他")
        receipt=dict(action="review",version=6,date="2025-02-01",receipt="同号",spend="12",revenue="18")
        for key in (one,two):
            self.call("adReview",dict(receipt,id=key))
        with self.assertRaises(HTTPError):
            self.call("adReview",dict(receipt,id=third))
        rows={r["id"]:r for r in self.call("adReview")["items"]}
        self.assertIn("少于目标",rows[one]["strategy"])
        entry=rows[one]["result"]["ledger"]["ad"]
        self.assertNotEqual(entry,rows[two]["result"]["ledger"]["ad"])
        with self.assertRaises(HTTPError):
            self.call("adCost",dict(action="void",id=entry,reason="禁止单边改账"))
        self.assertEqual(self.call("roi?currency=CNY")["summary"][0]["ad"],"24.00")
        amendment=dict(receipt,action="correctReview",id=one,version=7,spend="9",reason="凭据更正")
        with self.assertRaises(HTTPError):
            self.call("adReview",dict(amendment,date="2099-01-01"))
        self.assertEqual(self.call("roi?currency=CNY")["summary"][0]["ad"],"24.00")
        self.call("adReview",amendment)
        self.assertEqual(self.call("roi?currency=CNY")["summary"][0]["ad"],"21.00")
        self.assertEqual(next(r["result"] for r in self.call("adReview")["items"] if r["id"]==one)["roas"],"2.00")
        self.assertTrue(self.call("roi",role="viewer")["private"])

    def test_08_browser(self):
        self.call("adPotential",self.ad_input())
        self.browser("""
          await go("adBudget");click("estimate");await submit({assumption:"8",basis:"自填假设"});
          check(text().includes("80.00"),"情景预算");await go("adStrategy");click("draft");
          await submit({days:4,audience:"隔离受众"});click("submit");await submit({});
          await go("adExecution");click("approve");await submit({note:"内部验收"});
          click("prepare");await submit({});check(text().includes("未发送至广告平台"),"仅内部清单");
          await go("adReview");click("review");
          await submit({date:"2025-02-01",receipt:"隔离回执",spend:"40",revenue:"80",impressions:"100",clicks:"20",leads:"4"});
          check(text().includes("2.00"),"广告支出回报倍数");
        """)

    def test_navigation(self):
        self.browser('for(const key of '+json.dumps(list(operations.ROUTES))+'){await go(key);await go("scripts");await go(key,true);}',guest=True)

    def test_all_legacy_navigation(self):
        routes = json.loads((ROOT/"checks/dashboard14_navigation.json").read_text())["routes"]
        keys = json.dumps(list(routes))
        self.browser('for(const hash of [false,true])for(const key of '+keys+')await go(key,hash,false);',guest=True)

    def browser(self, steps, guest=False):
        if not Path(CHROME).is_file():
            self.skipTest("需要 Chrome")
        web = self.root/"web"
        shutil.copytree(ROOT/"web",web)
        script = """
window.addEventListener("load",async()=>{
 document.body.dataset.step="加载";
 const text=()=>$("#workspace").textContent;
 const routes=NAVIGATION;
 function check(v,msg){if(!v)throw Error(msg);}
 async function wait(fn){for(let i=0;i<200;i++){if(fn())return;await new Promise(r=>setTimeout(r,20));}
   throw Error("超时 "+location.hash+" "+text().slice(-180)+" "+$("#modalBody").textContent.slice(-120));}
 async function go(key,hash=false,local=true){
   document.body.dataset.step=key;
   const [owner,title,tab=key]=routes[key];
   if(hash){location.hash=key;await wait(()=>$("#nav").dataset.active===key&&(!local||$(".local-page"))&&$("#workspace h1")?.textContent===title);}
   else await action("nav",key);
   const selected=document.querySelectorAll("#nav [aria-current=page]"),tabs=document.querySelectorAll("#ops-subviews [aria-current=page]");
   check(location.hash==="#"+key&&(!local||!!$(".local-page"))&&selected.length===1&&selected[0].hash==="#"+owner&&
     (!selected[0].closest("details")||selected[0].closest("details").open)&&tabs.length===1&&tabs[0].hash==="#"+tab&&
     $("#workspace h1").textContent===title,key+" "+location.hash+" "+S.page+" "+$("#nav").dataset.active+" "+text().slice(-200));
 }
 function click(name){document.querySelector('[data-local="'+name+'"]').click();}
 async function submit(fields){
   document.body.dataset.step+="提交";const f=$("#modal form"),page=$(".local-page");
   for(const [k,v] of Object.entries(fields)){const el=f.elements[k];if(el.type==="checkbox")el.checked=v;else el.value=v;}
   check(f.reportValidity(),"表单无效");f.requestSubmit();
   await wait(()=>!$("#modal").open&&!page.isConnected&&$(".local-page"));
 }
 try{
   await wait(()=>$("#workspace h1")&&$(".local-page"));
   LOGIN
   STEPS
   document.body.dataset.passed="yes";
 }catch(e){document.body.dataset.problem=e.stack;}
});
"""
        login = "" if guest else "await login("+json.dumps(self.keys["admin"])+");check(admin(),'管理员');"
        with (web/"app.js").open("a") as js:
            routes = json.loads((ROOT/"checks/dashboard14_navigation.json").read_text())["routes"]
            js.write("\n"+script.replace("NAVIGATION",json.dumps(routes)).replace("LOGIN",login).replace("STEPS",steps))
        with patch.object(service,"WEB",web):
            result=subprocess.run(["node",ROOT/"checks"/"dashboard14_browser.mjs",self.base,"--ops-test"],
                                  capture_output=True,text=True,timeout=45)
        self.assertEqual(result.returncode,0,result.stderr)
