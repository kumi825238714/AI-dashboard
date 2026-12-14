"""Exercise the module 14 operator interface and its HTTP contract in an isolated Chrome profile."""
from functools import partial
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest

from tests.test_guest_lists import BrowserFixtureServer, CHROME, ROOT, QuietHandler


@unittest.skipUnless(Path(CHROME).is_file(), "需要 Chrome 或 Chromium")
class Dashboard14UITest(unittest.TestCase):
    def test_operations_filters_evidence_and_navigation(self):
        self.check_layout("390,844")

    def test_desktop_trends_and_ranking_visible(self):
        self.check_layout("1536,960")

    def check_layout(self, dimensions):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            page = (ROOT / "web/index.html").read_text().replace(
                '<script defer src="/production14.js">', '<script src="/fixture.js"></script><script defer src="/production14.js">')
            (folder / "index.html").write_text(page)
            (folder / "fixture.js").write_text(FIXTURE)
            for name in ("app.js", "style.css", "dashboard14.js", "dashboard14.css", "agents1516.js", "agents1516.css"):
                shutil.copyfile(ROOT / "web" / name, folder / name)
            (folder / "production14.css").write_text("")
            (folder / "production14.js").write_text(
                "window.Production14={queueHTML:()=>'<h2>待确认选题</h2>',bind:()=>{},"
                "open:id=>{document.body.dataset.production=id;},"
                "section:kind=>{document.querySelector('#workspace').textContent=kind;}};")
            handler = partial(QuietHandler, directory=folder)
            with BrowserFixtureServer(("127.0.0.1", 0), handler) as server:
                threading.Thread(target=server.serve_forever, daemon=True).start()
                try:
                    proc = subprocess.run([CHROME, "--headless", "--disable-gpu", "--disable-background-networking",
                                           "--no-first-run", f"--user-data-dir={folder}/profile",
                                           f"--window-size={dimensions}", "--virtual-time-budget=7500", "--dump-dom",
                                           f"http://127.0.0.1:{server.server_port}/#overview"],
                                          capture_output=True, text=True, timeout=30, check=True)
                finally:
                    server.shutdown()
            self.assertIn('data-dashboard-test="passed"', proc.stdout, proc.stdout[-2600:])


FIXTURE = """
let role='editor', writes=[], calls=[], presets=[], favorite=false, note="";
const record={id:'ev',title:'测试 <img> 人工智能课堂',platforms:['bilibili'],first_seen:10,last_seen:20,
  total_score:76,category:'A',confidence:0.8,relevance:80,demand:null,growth_percentile:0,quality:'partial',
  lifecycle:'首次观测',last_success_at:20,risks:[],action:'人工核实',audience:['零基础学习者'],knowledge_points:[]};
const source={content_id:'bilibili:one',snapshot_id:2,evidence_id:'test-e',platform:'bilibili',
  original_url:'https://www.bilibili.com/video/av123',title:'隔离证据',observed_at:22,quality:'fresh'};
record.videos=[{...source,author:'原发布者 <img>',published_at:'2026-07-01T18:00:00Z',cover:'javascript:alert(1)',
  metrics:{impressions:null,views:0,likes:81,shares:7,comments:3,favorites:4}},
  {...source,content_id:'bilibili:two',title:'另一条原视频',original_url:'javascript:alert(1)',metrics:{impressions:123}}];
const options={platforms:['bilibili'],categories:['A','B','C','D','E'],windows:['all','today','1d','7d','30d'],
  lifecycles:['首次观测'],qualities:['fresh','partial'],sorts:['score','growth']};
window.fetch=async(url,opts={})=>{
  const u=new URL(url,location.origin),k=u.pathname.slice(5),p=u.searchParams,m=opts.method;
  const body=opts.body?JSON.parse(opts.body):{};let result=[];
  calls.push([k,p.toString()]);
  if(m!=='GET'){writes.push([k,m,body]);
    if(k==='dashboard/events/ev/favorite')favorite=body.enabled;
    if(k==='dashboard/events/ev/note')note=body.note;
    if(k==='dashboard/presets')presets=[{id:'pv',name:body.name,filters:body.filters}];
    result=k==='dashboard/collect-videos'?{state:'success',message:'完成测试采集'}:{};
  } else if(k==='overview')result={role,budget:{},settings:{},sources:[]};
  else if(k==='tasks')result=[{id:'cost-model',kind:'script',input:{},state:'success'}, {id:'no-model',kind:'script',input:{workflow:'dashboard_production'},state:'success'}];
  else if(k==='tasks/cost-model')result={id:'cost-model',kind:'script',input:{},state:'success',dependencies:[],logs:[],
    cost:{provider:'隔离测试',input_tokens:0,output_tokens:null,actual_usd:null,reserved_usd:0.002}};
  else if(k==='dashboard')result={items:p.get('q')==='空列表'?[]:[{...record,favorite,note}],total:p.get('q')==='空列表'?0:26,
    video_total:52,page:Number(p.get('page')||1),pages:2,options,kpis:{today:0,today_education:0,potential:1,total:26},
    distribution:{platform:[{label:'bilibili',count:2}]},trend:[{date:'2026-12-01',count:2},{date:'2026-12-02',count:4}]};
  else if(k==='dashboard/presets')result={items:presets};
  else if(k==='dashboard/events/ev')result={card:record,meta:{favorite,note},score:{mode:'preview',algorithm_version:'test-v1',policy_id:'policy-1',card_version:'card-1',missing:['growth'],
    factors:{relevance:{value:0,weight:25,effective_weight:50,evidence:[{...source,url:source.original_url,field:'title',quote:'测试引用 <img>'}]},
    acquisition:{value:null,weight:15,reason:'未找到报名资料',evidence:[]}},
    indicators:{platform_heat:{value:15,reason:'平台内样本',evidence:[{...source,url:source.original_url,sample_size:3}]}},confidence:0.4},sources:[source,{...source,original_url:'javascript:alert(1)'}],
    real_questions:[],trend:[{platform:'bilibili',metric:'views',growth_percentile:0,
    native_percentile:80,points:[{at:20,value:0,evidence_id:'e'}]}]};
  if(k==='dashboard'&&['all','education','ai_all'].includes(p.get('view'))){
    result.options={...options,sorts:['heat','likes','shares','comments','growth']};
    result.boards=[{platform:'bilibili',candidates:2,eligible:2,count:2,limit:20}];
    result.video_total=2;result.total=2;result.sort='heat';
    result.items=record.videos.map((v,i)=>({...record,title:v.title,video_id:v.content_id,videos:[v],
      ranking:{platform:'bilibili',rank:i+1,sort:'heat',fields:['likes','comments','favorites','shares'],value:95-i}}));
  }
  return {ok:true,status:200,json:async()=>result};
};
window.addEventListener('load',async()=>{
  const one=s=>document.querySelector(s), btn=k=>one('[data-ops="'+k+'"]'), tick=()=>new Promise(r=>setTimeout(r,10));
  const wait=async f=>{for(let i=0;i<100;i++){if(f())return;await tick();}throw Error('等待条件失败');};
  const check=(v,s)=>{if(!v)throw Error(s);};
  try {
    await wait(()=>one('#ops-detail h3'));check(one('#workspace h1').textContent==='数据总览','默认路由');
    const groups=[...document.querySelectorAll('#nav > details.ops-nav-group')];
    check(groups.length===6 && groups.slice(0,-1).reduce((n,g)=>n+g.querySelectorAll('.navbtn').length,0)===13,'分组和子菜单');
    check(one('#nav > a').hash==='#overview'&&!groups.at(-1).open&&groups.at(-1).classList.contains('ops-nav-tail'),'置顶总览和折叠后台');
    check(groups.map(g=>g.querySelector('.ops-nav-label').textContent).join('|')==='热点与同行情报|视频搜索与拆解|热点转原创|视频生产交付|账号复盘与投流|后台与采集配置','业务分组顺序');
    check(one('#ops-subviews').children.length===9&&one('#ops-subviews [aria-current="page"]').hash==='#overview','总览趋势胶囊');
    check(document.querySelectorAll('#nav [aria-current="page"]').length===1,'唯一选中项');
    check(one('.ops-stats strong').textContent==='0'&&one('#ops-trend-chart')&&!one('.ops-rank img'),'真实零、趋势、标题转义');
    check(!!(one('.ops-analytics').compareDocumentPosition(one('.ops-rank'))&Node.DOCUMENT_POSITION_FOLLOWING),'首页先展示趋势和平台分布');
    if(innerWidth>=1200)check(one('.ops-analytics').getBoundingClientRect().bottom<innerHeight&&one('.ops-rank').getBoundingClientRect().top<innerHeight&&
      one('#ops-detail h3').getBoundingClientRect().bottom<innerHeight,'桌面首屏趋势、分布、主榜、详情');
    check(!btn('merge')&&btn('note'),'编辑权限');
    one('#ops-menu').click();check(one('body').classList.contains('rail-open'),'手机导航');
    document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));check(!one('body').classList.contains('rail-open'),'Escape 收起导航');
    one('#ops-theme').click();check(localStorage.getItem('edu-dashboard-theme')==='dark','主题记忆');
    check(one('#ops-detail').textContent.includes('自有课程映射')&&one('#ops-detail').textContent.includes('未找到报名资料'),'无依据不匹配课程');
    one('[data-ops="tab"][data-id="score"]').click();
    check(one('#ops-detail').textContent.includes('实时预览')&&one('#ops-detail').textContent.includes('test-v1')&&
      one('#ops-detail').textContent.includes('policy-1')&&one('#ops-detail').textContent.includes('热度增长速度'),'评分来源版本和缺失项');
    check(one('#ops-detail tbody tr').cells[2].textContent==='25%'&&one('#ops-detail tbody tr').cells[3].textContent==='50%','配置及实际权重');
    const evidence=one('#ops-detail .ops-score-evidence');evidence.querySelector('summary').click();
    check(evidence.open && evidence.textContent.includes('测试引用 <img>')&&evidence.textContent.includes('快照 2')&&
      !evidence.querySelector('img')&&evidence.querySelector('a').href===source.original_url&&
      evidence.querySelector('[data-action=evidence]').dataset.id==='test-e','可验证评分证据和转义');
    one('[data-ops="tab"][data-id="detail"]').click();
    btn('favorite').click();await wait(()=>btn('favorite')?.textContent==='取消收藏');check(one('.ops-rank').textContent.includes('已收藏'),'主榜收藏同步');
    btn('note').click();one('#modal form').elements.note.value='已核对';
    one('#modal form').requestSubmit();await wait(()=>one('.ops-rank').textContent.includes('有备注')&&one('.ops-note')?.textContent==='已核对');
    one('[data-ops="tab"][data-id="sources"]').click();
    check(one('#ops-detail a').href==='https://www.bilibili.com/video/av123'&&!one('#ops-detail a[href^=javascript]'),'来源链接');
    btn('verify').click();await wait(()=>writes.some(x=>x[0].endsWith('/verify')&&x[2].snapshot_id===2));
    await wait(()=>one('[data-ops="tab"][data-id="trend"]'));
    one('[data-ops="tab"][data-id="trend"]').click();
    check(one('#ops-detail').textContent.includes('增长百分位 0')&&one('#ops-detail td:nth-child(2)').textContent==='0','独立时间序列和零');
    btn('produce').click();check(document.body.dataset.production==='ev','选题交接');
    const f=one('#ops-filters');f.elements.platform.value='bilibili';f.elements.q.value='工具';f.elements.min_score.value='0';f.requestSubmit();
    await wait(()=>calls.some(x=>x[0]==='dashboard' && new URLSearchParams(x[1]).get('q')==='工具' && new URLSearchParams(x[1]).get('min_score')==='0'));
    await wait(()=>one('#ops-detail h3'));btn('preset-save').click();const preset=one('#modal form');
    preset.elements.name.value='测试筛选';preset.requestSubmit();await wait(()=>one('[name=preset]'));
    check(writes.some(x=>x[0]==='dashboard/presets'&&x[2].filters.platform==='bilibili'),'保存筛选');
    btn('next').click();await wait(()=>one('.ops-pages span')?.textContent.includes('第 2'));
    check(one('.ops-rank-number').textContent==='26'&&one('.ops-rank').textContent.includes('1 个平台'),'跨页排名和来源平台数');
    const callsBefore=calls.filter(x=>x[0]==='dashboard/production').length;
    document.dispatchEvent(new CustomEvent('production14-saved',{detail:{event_id:'ev'}}));
    await wait(()=>calls.filter(x=>x[0]==='dashboard/production').length>callsBefore);
    await wait(()=>one('#ops-detail h3')&&one('#ops-filters').elements.q.value==='工具');
    one('#ops-filters').elements.q.value='未应用的变更';btn('export').click();
    await wait(()=>calls.some(x=>x[0]==='dashboard/export'&&new URLSearchParams(x[1]).get('q')==='工具'));
    await wait(()=>writes.some(x=>x[0]==='exports/json'&&x[2].filename==='热点数据-overview.json'));
    const f2=one('#ops-filters');f2.elements.q.value='空列表';f2.requestSubmit();await wait(()=>one('.ops-grid')?.textContent.includes('没有热点'));
    btn('reset').click();await wait(()=>one('#ops-detail h3'));
    await action('nav','centerAll');
    check(location.hash==='#centerAll'&&S.page==='all'&&one('#nav [aria-current="page"]').hash==='#centerAI'&&groups[0].open,'全网快捷入口');
    groups[0].open=false;await action('nav','centerAll');check(groups[0].open,'重复导航展开归属分组');
    await refresh();check(location.hash==='#centerAll'&&one('#workspace h1').textContent==='全网','刷新保留子菜单');
    for(const [key,view,label] of [['centerAll','all','全网'],['centerAIAll','ai_all','AI全网'],['centerAI','education','AI教培']]){
      await action('nav',key);
      check(S.page===view&&one('#workspace h1').textContent===label&&location.hash==='#'+key,'热点分类 '+key);
      check(one('#ops-subviews [aria-current="page"]').hash==='#'+key&&one('#nav [aria-current="page"]').hash==='#centerAI','热点分类归属 '+key);
      const cards=document.querySelectorAll('.hot-list .hot-video'), first=cards[0], second=cards[1];
      check(cards.length===2&&first.querySelector('a').href===source.original_url&&first.querySelector('a').target==='_blank'&&
        first.querySelector('a').rel.includes('noopener')&&!second.querySelector('a')&&!first.querySelector('img'),'原始链接和安全回退');
      check(first.textContent.includes('原发布者 <img>')&&first.textContent.includes('哔哩哔哩')&&first.textContent.includes('2026/7/2')&&
        first.closest('tr').textContent.includes('隔离证据')&&second.closest('tr').textContent.includes('另一条原视频'),'视频发布信息及上海时间');
      check([...first.querySelectorAll('dt')].map(x=>x.textContent).join()==='点赞量,评论量,收藏量,转发量,曝光量,播放量','视频指标');
      check([...first.querySelectorAll('dd')].map(x=>x.textContent).join()==='81,3,4,7,暂无数据,0'&&
        second.querySelector('[data-metric=impressions]').textContent==='123'&&second.querySelector('[data-metric=views]').textContent==='暂无数据','独立计数');
      check(first.scrollWidth<=first.clientWidth+1&&one('.hot-list').scrollWidth<=one('.hot-list').clientWidth+1,'视频卡片无横向溢出');
      const collect=btn('collect-videos');
      collect.click();
      await wait(()=>!collect.isConnected&&one('#ops-detail h3'));
      check(writes.some(([path,method,body])=>path==='dashboard/collect-videos'&&method==='POST'&&body.view===view&&body.platform==='all'&&body.sort==='heat'),'按当前范围采集 '+key);
      check(calls.some(([path,q])=>path==='dashboard/events/ev'&&new URLSearchParams(q).get('view')===view),'详情范围 '+key);
    }
    check(!document.querySelector('[name=content_type]')&&one('[data-video-total]').textContent.includes('2 条视频'),'视频范围及统计');
    check(one('#ops-sort').options.length===5&&one('[data-ops=board]').textContent.includes('2 / 20'),'五种榜单和平台数量');
    await action('nav','all');check(location.hash==='#all'&&one('#workspace h1').textContent==='全网','原有地址与快捷入口切换');
    await action('nav','tokenUsage');
    check(groups.at(-1).open&&one('#nav [aria-current="page"]').hash==='#tasks'&&one('#ops-subviews [aria-current="page"]').hash==='#tokenUsage','账单后台归属');
    check(one('#workspace [data-id="cost-model"]')&&!one('#workspace [data-id="no-model"]'),'只显示模型任务');
    await action('task','cost-model');
    check(one('#modalBody td:nth-child(2)').textContent==='0'&&one('#modalBody td:nth-child(3)').textContent==='—','实际零与用量缺失');
    one('#close').click();await action('nav','aiSpend');await action('task','cost-model');
    check(one('#modalBody td:nth-child(2)').textContent==='—'&&one('#modalBody td:nth-child(3)').textContent==='0.002','预留金额不等于实际支出');
    one('#close').click();
    await action('nav','rising');check(one('#workspace h1').textContent==='飙升榜'&&location.hash==='#rising','专项路由');
    check(!groups.at(-1).open&&one('#nav [aria-current="page"]').hash==='#overview'&&one('#ops-subviews [aria-current="page"]').hash==='#rising','趋势归属且后台收起');
    await action('nav','production');check(one('#workspace').textContent==='production','制作独立入口');
    check(Dashboard14.route('topicAgent')==='overview'&&Dashboard14.route('topics')==='overview','退场选题入口回退');
    await action('nav','collectionOverview');check(one('#workspace').textContent.includes('平台采集状态')&&one('#workspace').textContent.includes('每日行动'),'既有采集总览');
    role='viewer';await action('nav','overview');await refresh();
    check(!btn('note')&&!btn('preset-save')&&btn('produce')&&!btn('merge'),'只读权限');
    await action('nav','centerAIAll');check(!btn('collect-videos'),'游客看榜不触发采集');
    check(document.documentElement.scrollWidth<=innerWidth,'手机横向溢出');
    document.body.dataset.dashboardTest='passed';
  }catch(e){document.body.append('失败 '+e.message+' '+e.stack);}
});
"""
