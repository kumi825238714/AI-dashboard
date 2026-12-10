"""Verify the two production-agent views with a disposable browser and isolated API fixtures."""
from functools import partial
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest

from tests.test_guest_lists import BrowserFixtureServer, CHROME, ROOT, QuietHandler


@unittest.skipUnless(Path(CHROME).is_file(), "需要 Chrome 或 Chromium")
class ProductionAgentsUITest(unittest.TestCase):
    def test_read_only_and_editor_navigation_and_saves(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for source in (ROOT / "web").glob("*"):
                if source.suffix in (".js", ".css"):
                    shutil.copyfile(source, folder / source.name)
            page = (ROOT / "web/index.html").read_text().replace(
                '<script defer src="/agents1516.js">', '<script src="/fixture.js"></script><script defer src="/agents1516.js">')
            (folder / "index.html").write_text(page)
            (folder / "fixture.js").write_text(FIXTURE)
            with BrowserFixtureServer(("127.0.0.1", 0), partial(QuietHandler, directory=folder)) as server:
                threading.Thread(target=server.serve_forever, daemon=True).start()
                try:
                    proc = subprocess.run([CHROME, "--headless", "--disable-gpu", "--disable-background-networking",
                                           "--no-first-run", f"--user-data-dir={folder}/profile", "--window-size=420,840",
                                           "--virtual-time-budget=12000", "--dump-dom", f"http://127.0.0.1:{server.server_port}/#overview"],
                                          capture_output=True, text=True, timeout=30, check=True)
                finally:
                    server.shutdown()
            self.assertIn('data-agent-test="passed"', proc.stdout, proc.stdout[-2300:])


FIXTURE = """
const source={content_id:'c1',title:'隔离实训文章',url:'https://example.test/1',observed_at:100};
const evidence={score:{total_score:81,pool:'observe',confidence:0.71},questions:[{question:'这一步怎么做？',url:source.url,observed_at:1}],courses:[],competitors:[]};
const seed={id:'t1',title:'测试选题',topic_agent_version:'original-topic-v1',input_evidence:evidence,
  direction:'工具教学',core_point:'测试要点',target_problem:'初学问题',content_angle:'工具教学',audience:['入门'],
  recommended_duration:10,recommended_platforms:['bilibili'],required_assets:[],content_risks:[],claims_to_verify:[],difficulty:'低',
  hotspot_facts:[{text:'实训事实 <script>',source_id:'c1',url:source.url}],author_views:[],source_ids:['c1'],
  current:true,state:'pending',version:1,history:[],source};
const prod={event_id:'ev',revision:0,title:'真实输入测试',allow_script:true,durations:[5,10,15,20,25,30],sources:[source],
  input_evidence:evidence,topic_agent_version:'original-topic-v1',directions:['工具教学','课程获客'],available_directions:['工具教学'],
  topics:[],scripts:[],storyboards:[],prompts:[],plans:[]};
const post=[],courses=[];
let role='viewer',created=false;
const video={content_id:'c1',external_id:'v',platform:'bilibili',title:'可核实作品',observed_at:10,url:source.url,
  performance:{metric:'views',value:0,sample_size:12,percentile:91}};
const report={...video,id:'r1',version:1,created_at:10,scope:{levels:['标题'],missing:['没有完整视频']},
  dimensions:[{key:'opening',label:'开场',value:null,reason:'未取得',evidence_ids:[]}],templates:[
    {key:'tutorial',label:'教程演示',matched:true,evidence_ids:['p1'],structure:['用自制示例讲解'],reason:'标题含教程'}],
  adaptation:[{template:'tutorial',steps:['设计原创例子'],evidence_ids:['p1']}],evidence:[{id:'p1',kind:'title',label:'标题记录',url:source.url,observed_at:10}]};
const listing=(items)=>({items,page:1,pages:1,total:items.length});
window.fetch=async(path,opts={})=>{
  const url=new URL(path,location.href),k=url.pathname.slice(5),m=opts.method||'GET',b=opts.body?JSON.parse(opts.body):{};let out=[];
  if(m!=='GET')post.push([k,b]);
  if(k==='overview')out={role,budget:{},settings:{},sources:[]};
  if(k==='dashboard')out={items:[],page:1,pages:1,total:0,options:{},kpis:{},distribution:{},trend:[]};
  if(k==='dashboard/presets')out={items:[]};
  if(k==='dashboard/export')out=listing([{id:'ev',title:'测试热点',total_score:81,pool:'observe',platforms:['bilibili'],quality:'partial'}]);
  if(k==='dashboard/production')out={topics:prod.topics.map(r=>({...r,event_id:'ev'}))};
  if(k==='dashboard/events/ev/production'){
    if(m==='POST'){
      if(b.action==='generate_topics')prod.topics=[structuredClone(seed)];
      if(b.action==='edit_topic')Object.assign(prod.topics[0],{core_point:b.core_point,version:2});
      if(b.action==='favorite_topic')prod.topics[0].favorite=b.enabled;
      if(b.action==='set_topic')prod.topics[0].state=b.decision;
      if(b.action==='generate_script')prod.scripts=[{id:'s',topic_id:'t1',version:1,duration_seconds:b.duration_seconds,text:'脚本正文',current:true,state:'draft',history:[]}];
      prod.revision++;
    }out=prod;
  }
  if(k==='topic-agent/priority')out={eligible_count:0,created_events:0,created_topics:0,already_generated:0};
  if(k==='structures/candidates')out=listing([{...video,report_id:created?'r1':null}]);
  if(k==='structures/reports'){if(m==='POST'){created=true;out=report;}else out=listing(created?[report]:[]);}
  if(k==='structures/reports/r1')out=report;
  if(k==='production-courses'){if(m==='POST'){courses.push({...b,id:'co'});out=courses[0];}else out={items:courses};}
  if(k==='ops/fusion')out={projects:[],project:null,topics:[],courses,boxes:{hotspot:[],structure:[],motion:[],style:[]}};
  return {ok:true,status:200,json:async()=>structuredClone(out)};
};
window.addEventListener('load',async()=>{
 const $1=s=>document.querySelector(s), a=v=>$1('[data-agent-action="'+v+'"]'), ctl=v=>$1('[data-prod-action="'+v+'"]'),
   wait=async fn=>{for(let n=0;n<140;n++){if(fn())return;await new Promise(r=>setTimeout(r,10));}throw Error('等待页面变更');},
   check=(ok,reason)=>{if(!ok)throw Error(reason);}, close=()=>$1('#close').click();
 try{
   await wait(()=>$1('#workspace h1')?.textContent==='数据总览');
   check(['renderSkillMarkdown','show','clear','selectTab','editing','stateInputs','composition','fieldEditor','editedFields','generator','genArgs'].every(k=>typeof Agents1516[k]==='function'),'保留共享导出方法');
   await Production14.open('ev');await wait(()=>$1('#agent-input-evidence'));check(!ctl('generate_topics')&&$1('#agent-input-evidence').textContent.includes('这一步怎么做'),'只读输入');
   close();role='editor';await refresh();
   await Production14.open('ev');await wait(()=>ctl('generate_topics'));$1('#agent-count').value='3';$1('#agent-generator input').checked=true;
   check($1('#agent-generator input[value="课程获客"]').disabled,'课程方向的资料门禁');
   ctl('generate_topics').click();await wait(()=>$1('.agent-card'));check(post.some(([,b])=>b.count===3&&b.directions.includes('工具教学')),'生成参数');
   check($1('.agent-card').textContent.includes('实训事实 <script>')&&!$1('.agent-card script'),'事实与观点、转义');
   $1('[data-agent-field=core_point]').value='新的要点';ctl('edit_topic').click();await wait(()=>$1('.agent-card')?.textContent.includes('新的要点'));
   ctl('favorite_topic').click();await wait(()=>ctl('favorite_topic')?.textContent==='取消选题收藏');
   ctl('accept').click();await wait(()=>ctl('generate_script'));$1('#prod-duration').value='10';ctl('generate_script').click();await wait(()=>$1('#prod-text'));
   check($1('#prod-text').value==='脚本正文','交接脚本');close();await action('nav','videoStructures');
   $1('[data-agent-action=tab][data-id=candidates]').click();await wait(()=>a('analyze'));
   check($1('#workspace').textContent.includes('播放 0'),'候选保留零指标');
   a('analyze').click();await wait(()=>$1('.agent-report'));check($1('.agent-report').textContent.includes('没有完整视频')&&
     $1('.agent-report').textContent.includes('设计原创例子')&&$1('.agent-report').textContent.includes('未取得'),'报告范围与改编');
   const anchor=$1('[data-agent-action=ref]');anchor.click();check(document.activeElement.dataset.agentRef==='p1','原文证据关联');close();
   $1('[data-agent-action=tab][data-id=reports]').click();await wait(()=>a('report'));a('report').click();await wait(()=>$1('.agent-report'));close();
   role='viewer';await refresh();$1('[data-agent-action=tab][data-id=candidates]').click();await wait(()=>$1('#workspace').textContent.includes('高表现候选'));check(!a('analyze'),'只读结构库');
   for(const retired of ['topicAgent','topics']){await action('nav',retired);check(location.hash==='#overview'&&$1('#workspace h1').textContent==='数据总览','退场入口回退');}
   const local=a=>$1('[data-local="'+a+'"]');
   role='admin';await refresh();await action('nav','fusion');local('project-settings').click();await wait(()=>local('project-courses'));local('project-courses').click();await wait(()=>$1('[name=source_url]'));
   let f=$1('#modal form');check(!f.elements.source_url.required,'链接选填');f.elements.title.value='测试课程';f.elements.direction.value='工具';f.elements.keywords.value='测试工具';f.requestSubmit();
   await wait(()=>courses.length===1&&!$1('#modal').open);check(courses[0].source_url==='','无链接课程保存');
   local('project-new').click();await wait(()=>$1('[name=course_id]'));check($1('[name=course_id]').textContent.includes('测试课程'),'新项目可关联课程');close();
   local('project-settings').click();await wait(()=>local('project-courses'));local('project-courses').click();await wait(()=>$1('[name=course_edit_id]'));
   f=$1('#modal form');f.elements.course_edit_id.value='co';f.elements.course_edit_id.dispatchEvent(new Event('change'));check(f.elements.source_url.value==='','空链接编辑回填');close();
   role='viewer';await refresh();local('project-settings').click();await wait(()=>local('project-courses'));local('project-courses').click();await wait(()=>$1('#modal article'));check($1('#modal').textContent.includes('测试课程')&&!$1('#modal article a'),'只读课程不渲染空资料链接');close();
   check(document.documentElement.scrollWidth<=innerWidth,'手机溢出');document.body.dataset.agentTest='passed';
 }catch(e){document.body.append('失败 '+e.message+' '+e.stack);}
});
"""
