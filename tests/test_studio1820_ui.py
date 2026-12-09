"""Exercise script and prompt controls in Chrome with isolated, explicitly synthetic HTTP fixtures."""
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest

from tests.test_guest_lists import CHROME, ROOT, QuietHandler


@unittest.skipUnless(Path(CHROME).is_file(), "需要 Chrome 或 Chromium")
class ProductionStudioUI(unittest.TestCase):
    def test_script_prompt_pipeline_and_guest_gates(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for src in (ROOT / "web").iterdir():
                shutil.copy(src, root)
            index = root / "index.html"
            index.write_text(index.read_text().replace('<script defer src="/agents1516.js">',
                '<script src="/studio-test.js"></script><script defer src="/agents1516.js">'))
            (root / "studio-test.js").write_text(FIXTURE)
            with ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietHandler, directory=root)) as server:
                threading.Thread(target=server.serve_forever, daemon=True).start()
                try:
                    proc = subprocess.run([CHROME, "--headless", "--disable-gpu", "--disable-background-networking",
                        "--no-first-run", f"--user-data-dir={root}/profile", "--window-size=420,860",
                        "--virtual-time-budget=15000", "--dump-dom", f"http://127.0.0.1:{server.server_port}/#scripts"],
                        capture_output=True, text=True, timeout=30, check=True)
                finally:
                    server.shutdown()
            self.assertIn('data-studio-check="passed"', proc.stdout, proc.stdout[-2500:])


FIXTURE = """
const fixtureShot={shot_id:"shot1",role:"钩子",core_point:"隔离测试核心",source_ids:["fixture-source"],asset_ids:[],
 start_ms:0,end_ms:11000,narration:"先读原文。",subtitle:"先读原文。",visual:"自制图卡",action:"圈出一句话",
 transition:"直接切换",sound:"翻页音",material_source:"自制示意图",independent_generation:true,narration_sha256:"fixture"};
const base={id:"topic-x",title:"隔离测试选题",version:1,history:[],current:true,state:"accepted"};
const fixtureState={topics:[base],scripts:[],storyboards:[],prompts:[],plans:[],sources:[],allow_script:true,title:"本机隔离UI测试",
 event_id:"ev",revision:1,durations:[5,10,15,20,25,30]};
const capability={model_id:"fixture-only-model",label:"隔离验证档位",capabilities:[{duration_ms:11000,mode:"text_to_video",ratio:"9:16",resolution:"test",native_audio:false,max_references:0}]};
let fixtureRole="admin",available=false,validExport=true,clip="",requests=[],reads=[];
const registry=()=>({models:available?[capability]:[],assets:[]});
Object.defineProperty(navigator,"clipboard",{value:{writeText:async s=>{clip=s}}});
const freeze=structuredClone;
function save(record,changes){record.history.push(freeze({...record,history:undefined}));Object.assign(record,changes,{version:record.version+1});}
function stampData(b){
 const s=fixtureState.scripts[0],board=fixtureState.storyboards[0];
 if(b.action==="generate_script"){
   fixtureState.scripts=[{...base,history:[],id:"script-x",topic_id:base.id,state:"draft",format_version:"fixture",duration_seconds:b.duration_seconds,
    core_point:fixtureShot.core_point,target_platform:b.target_platform,script_type:b.script_type,creative_brief:b.creative_brief,target_audience:b.target_audience,shots:[freeze(fixtureShot)],timings:[],
    validation:{timeline_ok:true,measured_ok:false,can_submit:false,issues:[{field:"shots[0].narration",message:"待实测"}]}}];
 }
 if(b.action==="edit_script")save(s,{shots:[{...s.shots[0],...b.patch}]});
 if(b.action==="regenerate_script")save(s,{shots:[{...s.shots[0],action:"定格在原文上"}]});
 if(b.action==="resize_script")save(s,{duration_seconds:b.duration_seconds,shots:[{...s.shots[0],end_ms:b.duration_seconds*1000}]});
 if(b.action==="measure_script")Object.assign(s,{timings:[{shot_id:"shot1",duration_ms:1720,method:"local_tts"}],validation:{timeline_ok:true,measured_ok:true,can_submit:true,issues:[]}});
 if(b.action==="submit_script")s.state="review";
 if(b.action==="review_script")s.state=b.approve?"approved":"rejected";
 if(b.action==="generate_storyboard")fixtureState.storyboards=[{...base,history:[],id:"board-x",script_id:s.id,script_version:s.version,shots:freeze(s.shots),state:"draft"}];
 if(b.action==="review_storyboard")board.state=b.approve?"approved":"rejected";
 if(b.action==="generate_prompt"){
  const ok=available&&b.options.model_id===capability.model_id;
  fixtureState.prompts=[{...base,history:[],id:"prompt-x",storyboard_id:board.id,script_id:s.id,storyboard_version:1,script_version:s.version,
   state:"draft",duration_seconds:s.duration_seconds,package:{ready:ok,options:b.options,model_parameters:{},checks:ok?[]:[{field:"model_id",message:"缺少档位",fix:"请登记有效记录"}],
    full_prompt:"全片测试 <svg>",global_prompt:"测试风格 <svg>",shot_prompts:[{prompt:"镜头文本",start_ms:0,end_ms:11000}],
    postproduction:{subtitles:[{start_ms:0,end_ms:11000,text:"先读原文。"}]},segments:[],assets:[],frame_references:[]}}];
 }
 if(b.action==="plan")fixtureState.plans=[{...base,id:"plan-x",state:"planned",prompt_id:"prompt-x",owner:b.owner,due_date:b.due_date}];
 fixtureState.revision++;
}
window.fetch=async(path,opt={})=>{
 const u=new URL(path,location.href), k=u.pathname.slice(5), body=opt.body?JSON.parse(opt.body):null;
 let result=[],status=200;
 if(k==="overview")result={role:fixtureRole,budget:{},settings:{},sources:[]};
 if(k==="seedance/studio")result=registry();
 if(k==="governance/records/script"&&location.hash==="#scriptHistory")result=Array.from({length:26},(_,i)=>({
   id:"history",version:26-i,text:"隔离版本 <img> "+(26-i),duration_seconds:11,saved_at:26-i,source_url:"javascript:alert(1)"}));
 if(k==="dashboard/production")result=Object.fromEntries(Object.entries(fixtureState).filter(([,v])=>Array.isArray(v)).map(([k,v])=>[k,v.map(x=>({...x,event_id:"ev",event_title:"隔离数据"}))]));
 if(k==="dashboard/events/ev/production"){if(body){requests.push(body);stampData(body);}result=fixtureState;}
 if(k==="dashboard/events/ev/prompts/prompt-x/export"){
   reads.push(u.searchParams.get("version"));status=validExport?200:400;
   result=validExport?fixtureState.prompts[0].package:{error:"模型验证已过期"};
 }
 return {ok:status===200,status,json:async()=>freeze(result)};
};
window.addEventListener("load",async()=>{
 const one=s=>document.querySelector(s), click=s=>one(s).click(), btn=a=>one('[data-prod-action="'+a+'"]'),
  wait=async(f,label)=>{for(let i=0;i<140;i++){if(f())return;await new Promise(r=>setTimeout(r,10));}throw Error("超时 "+label)},
  check=(x,msg)=>{if(!x)throw Error(msg);},
  run=async(a)=>{const n=requests.length;btn(a).click(); await wait(()=>requests.length>n&&!!one('#prod-panel:not([aria-busy=true])'),a);};
 try{
  await wait(()=>one("[data-studio-launch]"),"脚本入口");click("[data-studio-launch]");await wait(()=>btn("generate_script"),"生成入口");
  click('[data-duration-for="prod-duration"][value="5"]');check(one("#prod-duration").value==="5","时长快捷");
  one("#prod-duration").value="11";one('[data-key=target_platform]').value="bilibili";await run("generate_script");
  check(requests.at(-1).duration_seconds===11&&requests.at(-1).target_platform==="bilibili","自定义时长与平台");
  check(btn("submit_script").disabled&&one("[data-script-validation]").textContent.includes("待实测"),"无实测锁定");
  one('[data-script-shot] [data-key=visual]').value="新的画面";btn("measure_script").click();
  await wait(()=>one("#prod-error").textContent.includes("未保存"),"保留未保存输入");check(!requests.some(r=>r.action==="measure_script"),"未误测旧版");
  await run("save_script_shot");check(requests.at(-1).patch.visual==="新的画面","局部修改");
  await run("regenerate_shot");check(requests.at(-1).shot_index===0,"局部重做");
  one("#studio-resize").value=13;await run("resize_script");check(one("#studio-resize").value==="13","延长");
  check(!!one("[data-prod-compare]")&&one("[data-prod-diff]").textContent.includes("新的画面"),"时轴版本比对");
  await run("measure_script");check(!btn("submit_script").disabled&&one("#prod-panel").textContent.includes("1.72 秒"),"实测就绪");
  await run("submit_script");await run("approve");await run("generate_storyboard");check(!btn("generate_prompt"),"分镜审核门禁");
  await run("approve_board");await run("generate_prompt");check(!btn("copy_prompt")&&!btn("plan")&&one("[data-prompt-check]").textContent.includes("请登记有效记录"),"能力不足阻断");
  available=true;click('[data-prod-open="ev"][data-stage="storyboards"]');await wait(()=>one("#studio-model")?.value===capability.model_id,"档位");
  await run("generate_prompt");check(btn("copy_prompt")&&!one("#prod-panel svg"),"仅已验证档位，输出转义");
  btn("copy_prompt").click();await wait(()=>clip.includes("素材清单"),"完整复制");check(reads[0]==="1","导出前按版本复验");
  validExport=false;clip="";btn("copy_prompt").click();await wait(()=>one("#prod-error").textContent.includes("已过期"),"复验失败");
  check(clip===""&&!btn("copy_prompt")&&!btn("plan"),"失效阻止复制和排期");click("#close");fixtureRole="viewer";await action("nav","seedance");await refresh();
  click('#workspace [data-prod-open][data-stage="prompts"]');await wait(()=>one("[data-prompt-check]"),"游客可读");
  check(!btn("plan")&&!btn("generate_prompt"),"游客无制作按钮");
  check(document.documentElement.scrollWidth<=innerWidth,"移动宽度");click("#close");
  await action("nav","scriptHistory");
  check(document.querySelectorAll("[data-script-history] tbody tr").length===25&&!one(".studio-entry"),"历史脚本独立分页");
  click("[data-script-history] summary");
  check(one("[data-script-history] pre").textContent.includes("<img> 26")&&!one("[data-script-history] img, [data-script-history] a")&&Dashboard14.editing(),"保留展开内容与安全转义");
  click('[data-prod-page="2"]');await wait(()=>one('[data-script-history="2"]'),"下一页");
  await refresh();
  check(one('[data-script-history="2"] pre').textContent.endsWith(" 1"),"刷新保留脚本页码");
  document.body.dataset.studioCheck="passed";
 }catch(e){document.body.append("验收失败 "+e.message+" "+e.stack);}
});
"""
