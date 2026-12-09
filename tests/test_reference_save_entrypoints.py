"""Exercise real reference HTTP routes and all UI entrypoints on disposable /tmp data."""
import json
import secrets
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from intelligence import jobs, ops_fusion, service
from intelligence.store import pack, stamp
from tests.test_guest_lists import CHROME, ROOT
from tests import test_reference_boxes


class ReferenceEntrypointsTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="reference-entrypoints-",dir="/tmp")
        self.addCleanup(self.temp.cleanup)
        # The production fixture also creates its SQLite under this unique /tmp directory.
        temp_patch=patch.object(tempfile,"tempdir",self.temp.name)
        temp_patch.start();self.addCleanup(temp_patch.stop)
        self.fixture=test_reference_boxes.ReferenceBoxesTest()
        self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        self.store=self.fixture.project.store
        self.keys={r:secrets.token_hex() for r in service.ROLES}
        self.server=service.LocalServer(("127.0.0.1",0),self.store,self.keys)
        threading.Thread(target=self.server.serve_forever,daemon=True).start()
        self.addCleanup(self.server.server_close);self.addCleanup(self.server.shutdown)
        self.base=f"http://127.0.0.1:{self.server.server_port}"

    def call(self,path,body=None,role="editor"):
        request=Request(self.base+"/api/"+path,data=pack(body).encode() if body is not None else None,
                        headers={"Authorization":"Bearer "+self.keys[role],"Content-Type":"application/json"})
        with urlopen(request,timeout=10) as response:
            return json.load(response)

    def test_real_http_atomic_save_sync_and_roles(self):
        cid=self.fixture.cid
        saved=self.call("references/boxes",dict(action="save",boxes=["hotspot","motion"],content_id=cid,
                                                clip_start_sec=0,clip_end_sec=2,reason="HTTP 人工备注"))
        self.assertEqual(set(saved["items"]),{"hotspot","motion"})
        self.assertIsNone(saved["items"]["hotspot"]["extracted"]["learner_questions"])
        self.assertEqual(self.call("references/boxes",role="viewer")["motion"][0]["clip_end_sec"],2)
        for role,body,code in (("viewer",dict(action="save",box="style",content_id=cid),403),
                               ("viewer",dict(action="sync",content_id=cid),403),
                               ("editor",dict(action="save",boxes=["style","unknown"],content_id=cid),400),
                               ("editor",dict(action="save",boxes=["style"],content_id=cid,clip_start_sec=5,clip_end_sec=2),400)):
            with self.subTest(role=role,body=body),self.assertRaises(HTTPError) as error:
                self.call("references/boxes",body,role)
            self.assertEqual(error.exception.code,code)
        self.assertEqual(self.call("references/boxes")["style"],[])
        self.fixture.analysis.return_value["dimensions"][0].update(status="verified",summary="真实测量更新",evidence=["0 秒 · 图卡"])
        synced=self.call("references/boxes",dict(action="sync",content_id=cid))
        self.assertTrue(synced["synced"])
        self.assertEqual(synced["items"]["motion"]["reason"],"HTTP 人工备注")
        self.assertEqual(synced["items"]["motion"]["status"],"observed")

    @unittest.skipUnless(Path(CHROME).is_file(),"需要 Chrome 或 Chromium")
    def test_real_browser_all_entrypoints_modal_and_project_binding(self):
        script=self.fixture.project.script()["scripts"][0]
        cid=self.fixture.cid
        with self.store.tx() as c:
            c.execute("UPDATE raw_content SET body=json_set(body,'$.duration_seconds',20,'$.title','AI 提示词零基础实操教程')")
            c.execute("UPDATE reference_schedule SET query=''")
            c.execute("UPDATE metric_snapshot SET metrics=json_set(metrics,'$.views',9000,'$.likes',100)")
            c.execute("UPDATE video_structure_policy SET min_samples=2")
            task=jobs.create(c,"import",dict(platform="bilibili",observed_at=stamp()-10,source_url="https://www.bilibili.com/video/BV1fmKc6DEWm/",provenance="隔离 UI 测试记录",records=[dict(bvid="BV1fmKc6DEWm",title="AI 提示词入门示例",view=1)]))
        jobs.run_one(self.store)
        with self.store.tx() as c:
            c.execute("UPDATE metric_snapshot SET metrics=json_set(metrics,'$.views',1) WHERE content<>?",(cid,))
            report=dict(id="entry-report",content_id=cid,version=1,snapshot_id=self.fixture.sid,title="隔离测试结构报告",platform="bilibili",external_id="BV1fmKc6DEWk",url=self.fixture.project.url,observed_at=stamp()-20,created_at=stamp(),performance=dict(metric="views",value=9000,percentile=100,sample_size=2),scope={},dimensions=[],evidence=[],templates=[],adaptation=[])
            c.execute("INSERT INTO video_structure_report VALUES(?,?,?,?,?,?,?)",("entry-report",cid,1,task,"ui-report",stamp(),pack(report)))
            c.execute("INSERT INTO ops_script_favorite VALUES(?,?,?)",(script["id"],script["version"],stamp()))
            watch_report=dict(summary="隔离 UI 测试全片记录",duration=20,segments=[dict(start=0,end=20,summary="隔离 UI 测试分段",readings=[])],annotations={},dimensions=[
                dict(key=k,status="verified" if k=="motion" else "missing",summary="观察到图卡切换" if k=="motion" else "缺少对应证据",evidence=["1 秒 · 图卡"] if k=="motion" else [])
                for k in ("motion","lighting","visual","script","voice","music","appeal")])
            c.execute("""INSERT INTO reference_watch(id,content,snapshot_id,provider,model,started_at,updated_at,state,message,
                approved,identity,duration,frame_count,frame_digest,calls,expected,report) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                ("entry-watch",cid,self.fixture.sid,"codex","gpt-6.2-astra",stamp(),stamp(),"success","隔离 UI 测试记录",1,"fixture",20,21,"fixture",1,1,pack(watch_report)))
            project=ops_fusion.write(c,"fusion",dict(action="create_project",title="隔离 UI 原创项目",idea="独立案例练习"),"editor")
        web=Path(self.temp.name)/"web"
        shutil.copytree(ROOT/"web",web)
        settings=dict(keys=self.keys,cid=cid,script=script["id"],version=script["version"],project=project["id"])
        app=web/"app.js"
        app.write_text("window.entryFixture="+pack(settings)+";\n"+BROWSER+app.read_text())
        with patch.object(service,"WEB",web):
            for width in (390,1440):
                with self.subTest(width=width):
                    proc=subprocess.run([CHROME,"--headless","--disable-gpu","--disable-background-networking","--no-first-run",
                        f"--user-data-dir={self.temp.name}/chrome-{width}",f"--window-size={width},1000","--virtual-time-budget=18000","--dump-dom",self.base+"/#overview"],
                        capture_output=True,text=True,timeout=45,check=True)
                    self.assertTrue('data-reference-entrypoints="passed"' in proc.stdout,proc.stdout[-2800:])


BROWSER=r"""
(()=>{
const cfg=window.entryFixture,originalFetch=window.fetch.bind(window);let role="editor",writes=[],emptyProjects=false;
window.fetch=async(url,opts={})=>{
  // Isolate the empty-project presentation branch; all saves and bindings below use real HTTP.
  if(emptyProjects&&url==='/api/ops/fusion'&&(!opts.method||opts.method==='GET'))return new Response(JSON.stringify({projects:[]}),{status:200});
  if(String(url).startsWith('/api/')){
    opts={...opts,headers:{...opts.headers,Authorization:'Bearer '+cfg.keys[role]}};
    if(opts.method==='POST')writes.push({url,body:JSON.parse(opts.body||'{}')});
  }
  return originalFetch(url,opts);
};
const sleep=()=>new Promise(r=>setTimeout(r,25));
const assert=(value,label)=>{if(!value)throw Error(label);};
async function until(fn,label){for(let i=0;i<240;i++){if(fn())return;await sleep();}throw Error('等待失败：'+label+' '+(document.querySelector('.ref-analysis')?.textContent||''));}
window.addEventListener('load',async()=>{
  try{
    await until(()=>window.ReferenceShelves&&document.querySelector('#workspace [data-reference-save]'),'主榜');
    const nav=async(key,selector)=>{await action('nav',key);await until(()=>document.querySelector(selector),key);};
    const close=()=>document.querySelector('.ref-save-dialog [data-close]')?.click();
    let b=document.querySelector('#workspace [data-reference-save]');assert(!b.disabled,'主榜编辑角色入口');b.click();
    await until(()=>document.querySelector('.ref-save-form'),'主榜弹窗');close();
    const detail=document.querySelector('[data-ops="detail"]');detail.click();
    await until(()=>document.querySelector('#ops-detail [data-reference-save]'),'详情入口');
    await nav('centerAI','.hot-video');assert(document.querySelector('.hot-list [data-reference-save]'),'Top20 视频入口');
    await nav('topicAgent','[data-agent-action="tab"]');
    const pool=document.querySelector('#agent-filters [name="pool"]');pool.value='';document.querySelector('#agent-filters').requestSubmit();
    await until(()=>document.querySelector('#workspace [data-reference-save]'),'热点候选入口');
    await nav('videoStructures','[data-agent-action="tab"]');
    await until(()=>document.querySelector('#workspace [data-reference-save]'),'结构候选入口');
    document.querySelector('[data-agent-action="tab"][data-id="reports"]').click();
    await until(()=>document.querySelector('[data-agent-action="report"]'),'结构报告库');
    document.querySelector('[data-agent-action="report"]').click();
    await until(()=>document.querySelector('#modal .agent-report [data-reference-save]'),'报告入口');
    document.querySelector('#modal .agent-report [data-reference-save]').click();await until(()=>document.querySelector('.ref-save-form'),'报告弹窗');
    assert(document.querySelector('.ref-save-form [value="structure"]').checked&&document.querySelector('.ref-save-form [value="motion"]').disabled,'报告仅允许结构');close();document.querySelector('#modal').close();
    for(const key of ['scripts','scriptHistory','scriptFavorites']){
      await nav(key,'#workspace table, #workspace .library-grid');await until(()=>document.querySelector('#workspace [data-reference-save]'),key+' 无侵入入口');
      document.querySelector('#workspace [data-reference-save]').click();await until(()=>document.querySelector('.ref-save-form'),key+' 弹窗');
      assert(document.querySelector('.ref-save-form [value="structure"]').checked,'脚本预选结构');close();
    }
    await nav('videoSearch','#ref-form');
    await until(()=>document.querySelector('.ref-result'),'搜索结果');
    document.querySelector('[data-ref="analysis"]').click();
    await until(()=>document.querySelector('.ref-analysis [data-reference-save]'),'全片拆解入口');
    document.querySelector('[data-ref="save"]').click();await until(()=>document.querySelector('.ref-save-form'),'搜索归集');
    let f=document.querySelector('.ref-save-form');
    for(const el of f.querySelectorAll('[name="boxes"]'))el.checked=['hotspot','motion'].includes(el.value);
    f.elements.clip_start_sec.value='1';f.elements.clip_end_sec.value='4';f.elements.reason.value='<img src=x>人工备注';
    f.querySelector('[value="project"]').click();f.elements.project_id.value=cfg.project;
    f.requestSubmit();f.requestSubmit();
    await until(()=>!document.querySelector('.ref-save-dialog'),'保存并绑定');
    const saved=writes.filter(w=>w.url==='/api/references/manual');assert(saved.length===1&&saved[0].body.boxes.length===2&&saved[0].body.manual,'单次原子多框保存及防重');
    assert(saved[0].body.project_id===cfg.project,'同一请求原子绑定项目');
    const fusion=await api('ops/fusion?project_id='+cfg.project);assert((fusion.data||fusion).project.references.motion,'项目中可读冻结参考');
    await nav('motionRef','[data-reference-shelf="motion"]');await until(()=>document.querySelector('[data-sync]'),'动效货架');
    assert(document.querySelector('[data-reference-shelf]').textContent.includes('1–4 秒'),'时间段标签');
    assert(!document.querySelector('[data-reference-shelf] img[src="x"]'),'备注安全转义');
    document.querySelector('[data-sync]').click();await until(()=>writes.some(w=>w.body.action==='sync'),'同步按钮');
    const article=await ReferenceShelves.openSaveModal({content_id:cfg.cid,carrier_type:'article',duration_seconds:20});
    assert(article.querySelector('[value="hotspot"]').checked&&article.querySelector('[value="motion"]').disabled,'资讯维度锁定');close();
    const modal=await ReferenceShelves.openSaveModal({content_id:cfg.cid,carrier_type:'video',duration_seconds:20});f=modal.querySelector('form');
    if(window.innerWidth>600)document.documentElement.dataset.theme='dark';
    f.elements.clip_start_sec.value='5';f.elements.clip_end_sec.value='2';f.requestSubmit();assert(f.querySelector('[role="alert"]').textContent.includes('开始'),'时间范围校验');
    assert(modal.scrollWidth<=modal.clientWidth+1,'弹窗移动端无溢出');close();
    emptyProjects=true;
    const empty=await ReferenceShelves.openSaveModal({content_id:cfg.cid,carrier_type:'video',duration_seconds:20});
    assert(empty.querySelector('[value="project"]').disabled&&empty.textContent.includes('暂无原创项目，将先存入公共参考池'),'无项目降级提示');close();emptyProjects=false;
    const failed=await ReferenceShelves.openSaveModal({content_id:cfg.cid,carrier_type:'video',duration_seconds:20});f=failed.querySelector('form');
    f.querySelector('[value="project"]').click();f.elements.project_id.options[1].value='missing-project';f.elements.project_id.value='missing-project';f.requestSubmit();
    await until(()=>f.querySelector('[role="alert"]').textContent.includes('保存失败'),'绑定失败原子回滚');close();
    role='viewer';await refresh();await ReferenceShelves.openSaveModal({content_id:cfg.cid});assert(document.querySelector('.ref-login-dialog [name="token"]'),'只读角色打开登录衔接');
    assert([...document.querySelectorAll('#workspace [data-reference-save]')].every(b=>!b.disabled),'只读入口可点击引导');
    document.querySelector('.ref-login-dialog [data-cancel]').click();
    document.body.dataset.referenceEntrypoints='passed';
  }catch(e){document.body.dataset.referenceEntrypoints='failed';document.body.append('UI 测试失败 '+e.stack);}
});
})();
"""
