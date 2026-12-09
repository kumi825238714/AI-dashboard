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

    def test_navigation(self):
        self.browser('for(const key of '+json.dumps(list(operations.ROUTES))+')await go(key);',guest=True)

    def browser(self, steps, guest=False):
        if not Path(CHROME).is_file():
            self.skipTest("需要 Chrome")
        web = self.root/"web"
        shutil.copytree(ROOT/"web",web)
        script = """
window.addEventListener("load",async()=>{
 document.body.dataset.step="加载";
 const text=()=>$("#workspace").textContent;
 function check(v,msg){if(!v)throw Error(msg);}
 async function wait(fn){for(let i=0;i<200;i++){if(fn())return;await new Promise(r=>setTimeout(r,20));}
   throw Error("超时 "+location.hash+" "+text().slice(-180)+" "+$("#modalBody").textContent.slice(-120));}
 async function go(key){
   document.body.dataset.step=key;await action("nav",key);
   check(location.hash==="#"+key&&!!$(".local-page")&&$("#nav [aria-current=page]").hash==="#"+key&&
     $("#workspace h1").textContent===$("#nav [aria-current=page] .ops-nav-text").textContent,key+" "+text().slice(-200));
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
            js.write("\n"+script.replace("LOGIN",login).replace("STEPS",steps))
        with patch.object(service,"WEB",web):
            result=subprocess.run(["node",ROOT/"checks"/"dashboard14_browser.mjs",self.base,"--ops-test"],
                                  capture_output=True,text=True,timeout=45)
        self.assertEqual(result.returncode,0,result.stderr)
