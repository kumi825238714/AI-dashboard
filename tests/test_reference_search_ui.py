"""Reference search UI with real dashboard helpers and isolated HTTP responses."""
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

from tests.test_guest_lists import CHROME, ROOT


@unittest.skipUnless(Path(CHROME).is_file(), "需要 Chrome 或 Chromium")
class ReferenceSearchUITest(unittest.TestCase):
    def test_search_analysis_and_save(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            # Keep the workbench layout and videoCard. Isolate the routes from the live dashboard.
            page = (ROOT / "web/index.html").read_text()
            page = re.sub(r'<script\b[^>]*></script>|<link\b[^>]*>', '', page)
            assets = ('style.css', 'dashboard14.css', 'reference_search.css', 'reference_search.js',
                      'operations.js', 'ops_audio.js', 'app.js')
            for name in assets:
                shutil.copyfile(ROOT / 'web' / name, folder / name)
            # Run from file:// with a scoped loopback location and an in-memory fetch stub.
            script = folder / "reference_search.js"
            script.write_text("(function(location){\n" + script.read_text() +
                              "\n})(window.fixtureLocation);")
            (folder / "fixture.js").write_text(FIXTURE)
            page = page.replace('</head>', ''.join(
                f'<link rel="stylesheet" href="{name}">' for name in assets if name.endswith('.css')) +
                '<script src="fixture.js"></script><script defer src="reference_search.js"></script>'
                '<script defer src="operations.js"></script><script defer src="ops_audio.js"></script>'
                '<script defer src="app.js"></script></head>')
            (folder / "index.html").write_text(page)
            for width in (390, 1440):
                with self.subTest(width=width):
                    proc = subprocess.run(
                        [CHROME, "--headless", "--disable-gpu", "--disable-background-networking",
                         "--no-first-run", f"--user-data-dir={folder}/profile-{width}",
                         f"--window-size={width},900", "--virtual-time-budget=7500", "--dump-dom",
                         (folder / 'index.html').as_uri() + '#videoSearch'],
                        capture_output=True, text=True, timeout=30, check=True)
                    self.assertIn('data-reference-test="passed"', proc.stdout, proc.stdout[-1800:])


FIXTURE = r"""
(()=>{
let pageKey="videoSearch";
window.Dashboard14={route:k=>{pageKey=k||"videoSearch";return ["musicAnalysis","voiceAnalysis"].includes(k)?"localOps":"referenceSearch"},
  menuKey:()=>pageKey,navigation:()=>{},handles:()=>true,show:view=>view==="localOps"?LocalOps.show(pageKey,pageKey):ReferenceSearch.show(),editing:()=>ReferenceSearch.editing()};
let role="viewer",writes=[],queries=[],saved={motion:[],style:[],structure:[],hotspot:[]},first=true;
let reviewed=true,soundError=true,staleWatch=true,sound=null;
window.fixtureLocation=new URL("http://127.0.0.1:8080/#videoSearch");
// Chrome virtual time may finish before native file I/O. Use only the known three synthetic bytes.
window.FileReader=class {
  readAsDataURL(file){
    if(file.size!==3)throw Error("不应读取未核对的文件");
    this.result="data:application/octet-stream;base64,"+btoa("ABC");
    queueMicrotask(()=>this.onload());
  }
};
let status={browser:{available:true,platforms:[]},providers:[{id:"codex",model:"gpt-6.2-astra",configured:true},{id:"kimi",model:"kimi-k3.1-pro-highspeed",configured:true}],
  vision:{codex_remaining:8,remaining:8,max_calls:12,max_seconds:180,step:1},query:"教培",enabled:false,running:false,last_run:null,next_at:null};
const item={content_id:"bilibili:one",snapshot_id:5,title:"参考 <img>",platform:"bilibili",observed_at:5,
  cover:"javascript:alert(1)",original_url:"https://www.bilibili.com/video/BV1",metrics:{impressions:null,views:0},
  matched:["动画"],reason:"标题 <img>",suggested_boxes:["motion"],status:"candidate"};
window.fetch=async(url,opts)=>{
  const u=new URL(url,"http://localhost"),key=u.pathname.slice(5),p=u.searchParams,body=JSON.parse(opts.body||"{}");
  let result,ok=true;
  if(opts.method==="POST")writes.push({key,...body});
  if(key==="overview")result={role};
  else if(key==="ops/voiceAnalysis"||key==="ops/musicAnalysis")result={items:[],videos:[
    {id:"other",title:"其他作品",platform:"douyin"},{id:item.content_id,title:item.title,platform:item.platform}],total:0,page:1,pages:1};
  else if(key==="references/search"){
    queries.push(p);
    result={query:p.get("q")??status.query,intent:{recent:true,days:7,topics:["教培"],dimensions:["动效"]},total:1,
      items:[{...item,author:p.get("platform")||"测试账号"}],notice:"数据受限，保留历史记录"};
  }else if(key==="references/status") {
    if(status.running)status={...status,running:false,last_run:{state:"partial",ended_at:7,count:1,message:"仅热榜可用"}};
    result=status;
  }else if(key==="references/settings")result=status={...status,...body,next_at:200};
  else if(key==="references/collect")result=status={...status,running:true};
  else if(key==="references/analysis/bilibili%3Aone"||key==="references/sound"){
    if(key==="references/sound"){
      if(url!=="http://127.0.0.1:8080/api/references/sound"||opts.redirect!=="error"||opts.mode!=="same-origin")throw Error("非本机调用");
      if(soundError){soundError=false;return {ok:false,status:400,json:async()=>({error:"禁止泄露本地文件名"})};}
      sound={model:"Mac <img>",windows:5,duration:5,first:0,last:5,observations:[
        {start:0,end:1.25,label:"说话声 <img>",confidence:.875},{start:2,end:3,label:"环境音",confidence:0}]};
    }
    result=!reviewed?{...item,vision:{state:"idle"},dimensions:[]}:{...item,vision:{state:"success",id:"watch-1",local_sound:sound,duration:5,frame_count:6,segments:[{start:0,end:5,summary:"橙色方形移动"}]},dimensions:["动效","光影","画面","脚本","配音","爆款音乐","爆款原因"].map((label,i)=>({
      label,key:i===4?"voice":i===5?"music":"other",basis:i===4?"画面字幕线索":i===5?"网页标注":null,
      status:["verified","inferred","missing"][i%3],summary:"<img>",evidence:["标题 <img>"],advice:"请核实"}))};
    if(key==="references/sound"&&staleWatch){result.vision.id="stale";staleWatch=false;}
  }else if(key==="references/watch")result={...item,vision:{state:"blocked",message:"缺少片尾"},dimensions:[]};
  else if(key==="references/boxes"&&opts.method==="GET")result=saved;
  else if(key==="references/boxes"&&body.action==="save"){
    if(body.box==="style"&&first){first=false;ok=false;result={error:"暂时不可用"};}
    else{saved[body.box].push(item);result={saved:true};}
  }else throw Error("未预期请求 "+url);
  return {ok,status:ok?200:503,json:async()=>result};
};
window.addEventListener("load",async()=>{
  const one=s=>document.querySelector(s),all=s=>document.querySelectorAll(s),btn=a=>one('[data-ref="'+a+'"]');
  const tick=(ms=10)=>new Promise(r=>setTimeout(r,ms)),assert=(ok,msg)=>{if(!ok)throw Error(msg)};
  try{
    await tick();
    assert(all(".ref-examples button").length===5&&one("#ref-query").value==="教培","默认需求和示例");
    assert(!btn("save")&&!btn("toggle")&&!btn("collect")&&all(".ref-options input:disabled").length===4,"只读权限");
    assert(one('[data-metric="views"]').textContent==="0"&&one('[data-metric="impressions"]').textContent==="暂无数据","缺值与零");
    assert(one(".hot-video-links a").href===item.original_url,"原视频跳转");
    assert(!queries[0].has("q")&&one(".ref-summary").textContent.includes("近 7 天"),"首次读定时主题和近期窗口");
    one("#ref-query").value="";one("#ref-form").requestSubmit();await tick();
    assert(queries.at(-1).get("q")===""&&one("#ref-query").value==="","清空需求查询全库");
    btn("example").click();await tick();
    assert(queries.at(-1).get("q").includes("动效"),"示例触发搜索");
    one("#ref-platform").value="bilibili";one("#ref-platform").dispatchEvent(new Event("change"));await tick();
    assert(queries.at(-1).get("platform")==="bilibili","平台筛选");
    btn("analysis").click();await tick();
    assert(all(".ref-analysis section").length===7&&one(".ref-analysis").textContent.includes("推断"),"七维分析");
    assert(one(".ref-analysis").textContent.includes("画面字幕线索")&&one(".ref-analysis").textContent.includes("网页标注"),"独立标记声音证据");
    assert(!btn("sound")&&!one(".ref-sound")&&!btn("observation")&&one('.ref-analysis a[href="#musicAnalysis"]')&&one('.ref-analysis a[href="#voiceAnalysis"]'),"只读核验入口");
    assert(!one("#reference-search img")&&!writes.length&&ReferenceSearch.editing(),"防注入及只读拆解");
    assert(one(".ref-report-link").getAttribute("href").includes("reference=bilibili%3Aone"),"拆解直达链接");
    btn("recent-watches").click();await tick();
    assert(queries.at(-1).get("watched")==="1"&&!queries.at(-1).has("q"),"查看观片记录");
    btn("return-search").click();await tick();
    assert(!queries.at(-1).has("watched")&&queries.at(-1).get("q").includes("动效"),"恢复搜索需求");
    role="editor";await refresh();
    document.documentElement.dataset.theme="dark";
    assert(one('.ref-options [value="motion"]').checked,"已推荐动效");
    one('.ref-options [value="style"]').click();btn("save").click();btn("save").click();await tick();
    assert(writes.length===2&&writes[0].snapshot_id===5&&one(".ref-save-note").textContent.includes("暂时不可用"),"多选与防重");
    assert(one('.ref-options [value="motion"]').disabled&&!btn("save").disabled,"成功和失败分开处理");
    btn("save").click();await tick();
    assert(writes.length===3&&writes.at(-1).box==="style"&&one('a[href="#styleReference"] b').textContent==="1","只重试失败框");
    btn("toggle").click();await tick();
    assert(writes.at(-1).enabled&&btn("toggle").ariaChecked==="true","小时开关");
    btn("collect").click();await tick();assert(btn("collect").disabled,"采集中");
    await tick(2700);
    assert(one("#ref-status").textContent.includes("仅热榜可用")&&!btn("collect").disabled,"轮询与部分成功");
    assert(one("#reference-search").scrollWidth<=one("#reference-search").clientWidth+1,"页面溢出");
    btn("analysis").click();await tick();
    const fSound=one(".ref-sound form"),confirm=fSound.elements.same_edition,send=btn("sound");
    one(".ref-sound").open=true;
    const file=fSound.elements.file,beforeSound=writes.length;
    assert(file.type==="file"&&send.disabled&&confirm.disabled&&file.accept.includes(".aiff"),"仅选择本地原件");
    const choose=(name,size=3)=>{
      const transfer=new DataTransfer(),sample=new File(["ABC"],name);
      if(size!==3)Object.defineProperty(sample,"size",{value:size});
      transfer.items.add(sample);file.files=transfer.files;file.dispatchEvent(new Event("change",{bubbles:true}));
    };
    const until=async check=>{for(let i=0;i<100&&!check();i++)await tick();};
    choose("not-media.txt");assert(confirm.disabled&&send.disabled,"拒绝错误后缀");
    choose("oversize.wav",40*1024*1024+1);assert(confirm.disabled&&send.disabled,"拒绝过大原件");
    choose("empty.mov",0);assert(confirm.disabled&&send.disabled,"拒绝空文件");
    choose("private.MP4");assert(!confirm.disabled&&send.disabled,"先确认版本");
    confirm.click();choose("private.MOV");
    assert(!confirm.checked&&send.disabled&&writes.length===beforeSound,"换文件清除确认，无自动提交");
    confirm.click();send.click();send.click();
    await until(()=>!file.disabled);
    assert(writes.length===beforeSound+1&&one(".ref-sound .ref-message").textContent.includes("时长")&&
      !one(".ref-sound").textContent.includes("禁止泄露")&&!file.files.length&&send.disabled,"失败保留报告，清除本地文件");
    const sent=writes.at(-1);
    assert(sent.key==="references/sound"&&sent.content_id===item.content_id&&sent.snapshot_id===5&&
      sent.watch_id==="watch-1"&&sent.same_edition===true&&sent.file==="QUJD"&&sent.extension==="mov"&&
      Object.keys(sent).length===7,"仅提交获确认的本片标识、格式和文件内容");
    choose("private.m4a");confirm.click();send.click();
    await until(()=>!file.disabled);
    assert(!one(".ref-sound-evidence")&&one(".ref-sound .ref-message").textContent.includes("未能确认")&&
      all(".ref-analysis section").length===7,"拒绝其他观片记录的响应，保留原报告");
    choose("private.m4a");confirm.click();send.click();
    await until(()=>one(".ref-sound-evidence"));
    const evidence=one(".ref-sound-evidence");
    assert(evidence?.open&&evidence.textContent.includes("87.5%")&&evidence.textContent.includes("0%")&&
      evidence.textContent.includes("1.25 秒")&&!one(".ref-analysis img")&&all(".ref-analysis section").length===7,"声音时窗证据及安全转义");
    assert(one("#reference-search").scrollWidth<=one("#reference-search").clientWidth+1,"时窗证据页面溢出");
    role="viewer";await refresh();btn("analysis").click();await tick();
    assert(one(".ref-sound-evidence")&&!btn("sound"),"只读用户仅查看已存证据");
    fixtureLocation.hostname="example.invalid";role="editor";await refresh();btn("analysis").click();await tick();
    assert(!btn("sound"),"离开本机地址不开放原件选择");
    fixtureLocation.hostname="127.0.0.1";
    role="admin";reviewed=false;await refresh();btn("analysis").click();await tick();
    assert(!btn("sound")&&!all(".ref-analysis section").length&&btn("watch").disabled,"未看片无报告");
    const f=one(".ref-consent");
    assert(f.elements.provider.value==="codex","首选本机 Codex");
    f.elements.calls.value=2;f.elements.calls.dispatchEvent(new Event("input",{bubbles:true}));
    f.elements.rights.click();assert(btn("watch").disabled,"缺少调用审批");
    f.elements.paid.click();assert(!btn("watch").disabled,"允许单片拆解");
    btn("watch").click();await tick();
    assert(writes.at(-1).provider==="codex"&&writes.at(-1).approve_calls===2&&one(".ref-analysis").textContent.includes("缺少片尾"),"缺段不显示报告");
    reviewed=true;
    for(const key of ["voiceAnalysis","musicAnalysis"]){
      ReferenceSearch.clear();await action("nav","videoSearch");btn("analysis").click();await tick();
      const before=writes.length;
      one('[data-ref="observation"][data-page="'+key+'"]').click();await tick();
      assert(one("#modal").open&&one("#modal select").value===item.content_id&&writes.length===before,"核验表预选本片，无自动写入");
      one("#modal").close();
    }
    ReferenceSearch.clear();document.body.dataset.referenceTest="passed";
  }catch(e){document.body.append("测试失败 "+e.stack);}
});
})();
"""
