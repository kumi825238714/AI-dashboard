// Node 20+. Full workflows write to a disposable local acceptance database.
// Reader checks accept the default local workbench or --require-role-login viewer service.
// node checks/dashboard14_browser.mjs http://127.0.0.1:PORT --reader-only
// node checks/dashboard14_browser.mjs http://127.0.0.1:PORT /path/to/acceptance/access.json [overview.png]
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {access, mkdir, mkdtemp, readFile, readdir, rm, writeFile} from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {setTimeout as sleep} from 'node:timers/promises';

const args=process.argv.slice(2);
const [originArg, accessFile, screenshotPath] = args[0]?.startsWith('--')
  ? [process.env.DASHBOARD_URL,...args] : args;
const opsTest=accessFile==='--ops-test';
const readerOnly=accessFile==='--reader-only'||opsTest;
if (!originArg || !accessFile) throw new Error('请提供本地看板地址，以及 --reader-only 或专用验收角色文件路径');
const origin = new URL(originArg);
assert(['127.0.0.1','localhost','[::1]'].includes(origin.hostname) && origin.protocol === 'http:'
  && !origin.username && !origin.password && !origin.hash && !origin.search && origin.pathname==='/', '只运行本地验收服务');
if(!readerOnly)await access(accessFile);
const application = process.env.CHROME_BIN || (process.platform === 'darwin'
  ? '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' : 'chromium');
const temp = await mkdtemp(path.join(os.tmpdir(),'edu14-chrome-'));
const downloads=path.join(temp,'downloads');
await mkdir(downloads);
const report={checks:[]};
const navigationContract=JSON.parse(await readFile(new URL('./dashboard14_navigation.json',import.meta.url),'utf8'));
let browser, exitPromise, active='启动隔离 Chrome';
try {
  browser=spawn(application, ['--headless=new','--remote-debugging-pipe','--no-first-run','--disable-sync',
    '--disable-default-apps','--disable-background-networking','--disable-component-update','--disable-extensions',
    '--disable-client-side-phishing-detection','--no-default-browser-check','--window-size=1536,960',
    '--disable-background-timer-throttling','--disable-renderer-backgrounding','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1', '--user-data-dir='+path.join(temp,'profile'),'about:blank'],
    {stdio:['ignore','ignore','ignore','pipe','pipe']});
  exitPromise=new Promise(resolve=>{browser.once('close',resolve);browser.once('error',resolve)});
  const pending=new Map();
  let id=0, session, buffer='', closed=false;
  const exceptions=[];
  browser.stdio[4].setEncoding('utf8');
  browser.stdio[4].on('data',chunk=>{
    buffer+=chunk;
    let pos;
    while((pos=buffer.indexOf('\0'))!==-1){
      const msg=JSON.parse(buffer.slice(0,pos));buffer=buffer.slice(pos+1);
      const job=pending.get(msg.id);
      if(job){pending.delete(msg.id);clearTimeout(job.timer);msg.error?job.reject(new Error(msg.error.message)):job.resolve(msg.result)}
      if(opsTest && msg.method==='Network.loadingFailed'&&msg.params.type==='Script')exceptions.push('脚本加载失败 '+msg.params.errorText);
      if(opsTest && msg.method==='Network.responseReceived'&&msg.params.type==='Script'&&msg.params.response.status>=400)exceptions.push(msg.params.response.url+' '+msg.params.response.status);
      if(msg.method==='Runtime.exceptionThrown') exceptions.push((msg.params.exceptionDetails.exception?.description||msg.params.exceptionDetails.text).split('\n')[0].slice(0,140));
    }
  });
  function disconnect(){
    closed=true;
    for(const job of pending.values()){clearTimeout(job.timer);job.reject(new Error('Chrome 调试管道已关闭'))}
    pending.clear();
  }
  browser.once('error',disconnect);browser.once('close',disconnect);browser.stdio[3].on('error',disconnect);
  function send(method,params={},sid){
    if(closed)throw new Error('Chrome 进程已退出');
    return new Promise((resolve,reject)=>{
      const key=++id;
      const timer=setTimeout(()=>{pending.delete(key);reject(new Error('Chrome 协议超时 '+method))},30000);
      pending.set(key,{resolve,reject,timer});
      browser.stdio[3].write(JSON.stringify({id:key,method,params,sessionId:sid})+'\0');
    });
  }
  const tab=(method,params={})=>send(method,params,session);
  const target=await send('Target.createTarget',{url:'about:blank'});
  session=(await send('Target.attachToTarget',{targetId:target.targetId,flatten:true})).sessionId;
  await Promise.all([tab('Runtime.enable'),tab('Page.enable'),tab('DOM.enable'),
    send('Browser.setDownloadBehavior',{behavior:'allow',downloadPath:downloads})]);
  async function run(fn,...args){
    const expression='('+fn.toString()+')(...'+JSON.stringify(args)+')';
    const ret=await tab('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true,userGesture:true});
    if(ret.exceptionDetails)throw new Error(ret.exceptionDetails.exception?.description || ret.exceptionDetails.text);
    return ret.result.value;
  }
  async function until(label,fn,timeout=25000){
    const start=Date.now();let value;
    while (Date.now()-start<timeout){
      value=await fn();if(value)return value;
      await sleep(100);
    }
    const hint=await run(()=>document.querySelector('#prod-error')?.textContent||document.querySelector('#loginerr')?.textContent||
      document.querySelector('#workspace .error')?.textContent||'');
    const status=await run(()=>({title:document.title,ready:document.readyState,loginHidden:document.querySelector('#login')?.hidden,step:document.body?.dataset.step,
      view:document.querySelector('#workspace h1')?.textContent,problem:document.querySelector('#modal .error,#workspace .error')?.textContent,toast:document.querySelector('#toast')?.textContent}));
    throw new Error(label+'超时 '+JSON.stringify(status)+' '+exceptions.join(' / ')+(hint?'，页面反馈 '+hint.slice(0,160):''));
  }
  const ready=(selector)=>until(selector,()=>run(s=>Boolean(document.querySelector(s)),selector));
  const click=async(selector)=>{
    await ready(selector);
    assert(await run(s=>{const e=document.querySelector(s); if(e.disabled||!e.getClientRects().length)return false;e.click();return true},selector),'控件不可操作 '+selector);
  };
  const set=async(selector,value,change=true)=>{
    await ready(selector);
    await run((s,v,dispatch)=>{const e=document.querySelector(s);e.value=v;if(dispatch)e.dispatchEvent(new Event('change',{bubbles:true}))},selector,value,change);
  };
  const textOf=selector=>run(s=>document.querySelector(s)?.textContent||'',selector);
  const rows=()=>run(()=>Array.from(document.querySelectorAll('.ops-rank tr[data-event]'),r=>r.dataset.event));
  const stage=async(name,action,{reader=false}={})=>{
    if(readerOnly && !reader)return;
    active=name;const result=await action();report.checks.push({name,...result});console.error('通过 '+name);
  };
  const originalPages=[
    'overview','all','education','models','tools','rising','potential','low_followers',
    'cross','competitors','demand','courses','topicAgent','videoStructures','topics',
    'seedance','production','retrospective','tasks'
  ];
  const nav=async(name,mode='link')=>{
    const [owner,title,subview=name]=navigationContract.routes[name];
    const link='a[href="#'+name+'"]';
    const sidebar='#nav '+link,subtab='#ops-subviews '+link;
    if(mode==='action')await run(async key=>action('nav',key),name);
    else if(mode==='direct'){
      await tab('Page.navigate',{url:origin.href+'#'+name});
      await reload();
    }else if(await run(s=>!!document.querySelector(s),sidebar)){
      if(await run(()=>innerWidth<=700&&!document.body.classList.contains('rail-open')))await click('#ops-menu');
      await run(s=>{const g=document.querySelector(s).closest('details');if(g)g.open=true;},sidebar);
      await click(sidebar);
    }else if(name===subview){
      if(!await run(s=>!!document.querySelector(s),subtab))await nav(owner);
      if(await run(s=>!!document.querySelector(s),subtab))await click(subtab);
      else await run(key=>{location.hash=key;},name);
    }else await run(key=>{location.hash=key;},name);
    await until('打开导航 '+name,()=>run((key,o,t,view)=>{
      const selected=document.querySelectorAll('#nav [aria-current="page"]'),tabs=document.querySelectorAll('#ops-subviews [aria-current="page"]');
      return location.hash==='#'+key&&document.querySelector('#nav').dataset.active===key&&
      selected.length===1&&selected[0].hash==='#'+o&&(!selected[0].closest('details')||selected[0].closest('details').open)&&
      tabs.length===1&&tabs[0].hash==='#'+view&&
      document.querySelector('#workspace h1')?.textContent===t && !document.querySelector('#workspace .error') &&
      !document.querySelector('#workspace [data-progress-loading]') &&
      !document.querySelector('#workspace')?.textContent.includes('读取失败');
    },name,owner,title,subview));
  };
  const reload=async()=>{
    const before=await run(()=>performance.timeOrigin);
    await tab('Page.reload',{ignoreCache:true});
    await until('完成刷新',()=>run(t=>document.readyState==='complete' && performance.timeOrigin!==t,before));
    await ready('.ops-nav-group a');
  };
  const switchRole='#session [data-action="logout"]';
  const localWorkbench=()=>run(()=>S.overview?.local_workbench===true&&S.overview.role==='admin');
  async function expectReader(){
    await ready('#layout:not([hidden]) #ops-filters');
    await until('本机访问状态',async()=>/只读查看|本机工作台/.test(await textOf('#session')));
    assert(await run(()=>document.querySelector('#login').hidden),'游客看到密钥输入页');
    if(await localWorkbench())assert(!await run(s=>Boolean(document.querySelector(s)),switchRole),'本机工作台仍提示切换角色');
    else assert(!await run(()=>Boolean(document.querySelector('[data-ops="preset-save"]'))),'游客看到写入操作');
  }
  async function chooseRole(){
    await click(switchRole);
    await ready('#login:not([hidden]) #keyfile');
  }
  if(opsTest){
    active='隔离业务页验收';
    await tab('Network.enable');
    const opsWidth=Number(process.env.OPS_TEST_WIDTH||412);
    await tab('Emulation.setDeviceMetricsOverride',{width:opsWidth,height:890,deviceScaleFactor:1,mobile:opsWidth<700});
    await tab('Page.navigate',{url:origin.href+'#videoCost'});
    await until('业务页面',async()=>{
      const result=await run(()=>[document.body?.dataset.passed,document.body?.dataset.problem]);
      if(exceptions.length||result[1])throw Error(exceptions.concat(result[1]||[]).join(' '));
      return result[0]==='yes';
    },25000);
  }else{
  await stage('首次打开与刷新均可免密进入本机看板',async()=>{
    const navigation=await tab('Page.navigate',{url:origin.href});if(navigation.errorText)throw new Error('导航失败 '+navigation.errorText);
    await expectReader();
    await reload();await expectReader();
    if(!await localWorkbench()){await chooseRole();await click('#guest-return');await expectReader();}
    return {page:await textOf('#workspace h1'),visibleRows:(await rows()).length};
  },{reader:true});
  await stage('侧栏分组、二级菜单顺序与折叠',async()=>{
    const sections=navigationContract.sections;
    if(readerOnly&&screenshotPath){
      const image=await tab('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});
      await writeFile(screenshotPath,Buffer.from(image.data,'base64'),{mode:0o600});
    }
    const groups=await run(()=>Array.from(document.querySelectorAll('#nav details.ops-nav-group'),group=>({
      title:group.querySelector('summary .ops-nav-label')?.textContent.trim(),
      number:group.querySelector('summary .ops-nav-number')?.textContent.trim(),
      items:Array.from(group.querySelectorAll('.navbtn'),item=>item.querySelector('.ops-nav-text')?.textContent.trim())
    })));
    assert.deepEqual(groups.map(g=>g.title),sections.map(([title])=>title));
    assert(await run(()=>document.querySelector('#nav > a.navbtn')?.hash==='#overview'&&
      document.querySelectorAll('#nav > a.navbtn').length===1&&!document.querySelector('#nav .ops-nav-tail').open));
    for(const [i,[title,items]] of sections.entries()){
      assert.equal(groups[i].number,i<sections.length-1?String(i+1).padStart(2,'0'):undefined);
      assert.deepEqual(groups[i].items,items,title+' 二级菜单');
    }
    const invalidItems=await run(()=>Array.from(document.querySelectorAll('#nav .navbtn')).filter(item=>{
      if(item.getAttribute('aria-disabled')==='true'){
        return item.hasAttribute('href')||!item.querySelector('.ops-nav-status')?.textContent.trim();
      }
      return !item.matches('a[href^="#"]')||item.hash.length<2;
    }).map(item=>item.textContent));
    assert.deepEqual(invalidItems,[],'可用入口需要路由，未开发入口需要状态说明并禁止跳转');
    const toggled=await run(()=>{
      const section=document.querySelector('#nav .ops-nav-number').closest('details');
      const summary=section.querySelector('summary'),first=section.querySelector('.navbtn');
      if(section.open)summary.click();
      summary.click();
      const shown=section.open&&first.getClientRects().length>0;
      summary.click();
      return shown&&!section.open&&!first.getClientRects().length;
    });
    assert(toggled,'热点与同行情报无法正常展开与收起');
    return {groups:groups.length,numberedItems:sections.slice(0,-1).flatMap(([,items])=>items).length};
  },{reader:true});
  await stage('手机展开导航并跳转后收起',async()=>{
    await tab('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});
    try{
      await click('#ops-menu');
      assert(await run(()=>{
        const rail=document.querySelector('#nav');
        return document.querySelector('#ops-menu').getAttribute('aria-expanded')==='true' &&
          rail.getClientRects().length>0 && rail.scrollWidth<=rail.clientWidth+1;
      }),'手机导航无法展开或横向溢出');
      await tab('Input.dispatchKeyEvent',{type:'keyDown',key:'Escape',code:'Escape',windowsVirtualKeyCode:27});
      await tab('Input.dispatchKeyEvent',{type:'keyUp',key:'Escape',code:'Escape',windowsVirtualKeyCode:27});
      assert(await run(()=>!document.body.classList.contains('rail-open')&&document.activeElement.id==='ops-menu'),'Escape 未收起抽屉或恢复焦点');
      for(const name of ['overview','centerAI','news','videoStructures','manualLibrary','fusion','hotspotReference','topics','seedance','production','editPlan','shootPlan','retrospective','ownAccounts','adPotential','tasks','keywords','governance']){
        await nav(name);
        assert(await run(()=>document.querySelector('#ops-menu').getAttribute('aria-expanded')==='false' &&
          !document.querySelector('#nav').getClientRects().length),'手机选择 '+name+' 后仍显示导航');
        for(const theme of ['dark','light']){
          if(await run(()=>document.documentElement.dataset.theme)!==theme)await click('#ops-theme');
          assert(await run(()=>{
            const tabs=document.querySelector('#ops-subviews');
            return document.documentElement.scrollWidth<=innerWidth&&tabs.scrollWidth<=tabs.clientWidth&&
              [...tabs.children].every(a=>a.getBoundingClientRect().right<=innerWidth);
          }),name+' '+theme+' 手机子标签横向溢出');
        }
      }
      await nav('rising');
      if(screenshotPath){const shot=await tab('Page.captureScreenshot',{format:'png'});await writeFile(screenshotPath+'.mobile.png',Buffer.from(shot.data,'base64'),{mode:0o600});}
    }finally{
      await tab('Emulation.clearDeviceMetricsOverride');
    }
    await nav('overview');await expectReader();
    return {width:390,opened:'rising'};
  },{reader:true});
  await stage('本机游客打开原创选题和结构库',async()=>{
    await nav('topicAgent');await click('[data-agent-action="tab"][data-id="cards"]');
    await until('已保存选题列表',()=>run(()=>document.querySelector('#workspace h2')?.textContent==='已保存选题'));
    const topicCount=await run(()=>document.querySelectorAll('#workspace [data-prod-open]').length);
    if(topicCount){
      await click('#workspace [data-prod-open]');await ready('.agent-card');
      if(!await localWorkbench())assert(!await run(()=>!!document.querySelector('[data-prod-action="edit_topic"]')));
      await click('#close');
    }
    await nav('videoStructures');await click('[data-agent-action="tab"][data-id="reports"]');
    await until('已保存结构报告列表',()=>run(()=>document.querySelector('#workspace h2')?.textContent==='已保存结构报告'));
    const reportCount=await run(()=>document.querySelectorAll('#workspace [data-agent-action="report"]').length);
    if(reportCount){
      await click('#workspace [data-agent-action="report"]');await ready('.agent-report');
      assert((await textOf('.agent-report')).includes('原创改编'));
      await click('#close');
    }
    await nav('overview');
    return {visible_topic_records:topicCount,visible_structure_reports:reportCount};
  },{reader:true});
  await stage('游客打开短视频编剧和 Seedance 提示词工作台',async()=>{
    await nav('topics');await ready('.studio-entry');
    assert((await textOf('#workspace')).includes('短视频编剧 Agent'));
    await nav('seedance');await ready('.studio-entry');
    const page=await textOf('#workspace');
    assert(page.includes('Seedance 提示词 Agent')&&page.includes('已验证模型档位'));
    const models=await run(async()=>{
      const res=await fetch('/api/seedance/studio',{headers:{'X-Local-Dashboard':'view'},credentials:'omit'});
      if(!res.ok)throw new Error('游客读取档位失败');return (await res.json()).models.length;
    });
    if(!models)assert(page.includes('尚无可用的已验证模型'));
    await nav('overview');return {verifiedModels:models};
  },{reader:true});
  await stage('全部历史路由、唯一归属、顶部子标签及刷新复核',async()=>{
    for(const retired of ['scripts','structureTemplates','originalScripts','scriptHistory','scriptFavorites']){
      await tab('Page.navigate',{url:origin.href+'#'+retired});
      await reload();
      await until('旧入口回到总览 '+retired,()=>run(()=>location.hash==='#overview'&&
        document.querySelector('#workspace h1')?.textContent==='数据总览'&&!!document.querySelector('.prod-queue')));
    }
    const links=Object.keys(navigationContract.routes);
    for(const key of links){
      await nav(key);
      await nav(key,'action');
      await nav(key,'direct');
      assert(await run(()=>document.documentElement.scrollWidth<=innerWidth),key+' 桌面横向溢出');
      if(key==='videoSearch'){
        await ready('#ref-results h2');
        assert.match(await textOf('#ref-results h2'),/^推荐视频/);
        assert.equal(await run(()=>document.querySelectorAll('.ref-examples [data-ref="example"]').length),5);
      }
      if(['hotspotReference','motionRef','structureReference','styleReference'].includes(key)){
        await ready('[data-reference-shelf] a[href="#videoSearch"]');
      }
      if(key==='scriptAnalysis'||key==='frameAnalysis'){
        assert.equal(await textOf('#workspace h2'),'已保存结构报告');
        const report='#workspace [data-agent-action="report"]';
        if(await run(s=>!!document.querySelector(s),report)){
          await click(report);await ready('.agent-report');
          const dimensions=await run(()=>Array.from(document.querySelector('.agent-report table').querySelectorAll('tbody td:first-child'),td=>td.textContent));
          assert(dimensions.includes(key==='scriptAnalysis'?'叙事结构':'画面变化频率'),key+' 缺少报告维度 '+dimensions);
          assert(!dimensions.includes(key==='scriptAnalysis'?'画面变化频率':'叙事结构'),key+' 混入其他维度 '+dimensions);
          await click('#close');
        }
      }
      console.error('通过 历史路由 #'+key+'（入口、action、直达刷新）');
    }
    await nav('centerAll');await reload();await expectReader();
    assert(await run(()=>document.querySelector('#nav [aria-current="page"]').hash==='#centerAI'&&document.querySelector('#ops-subviews [aria-current="page"]').hash==='#centerAll'));
    await nav('all');await nav('overview');
    return {shortcuts:links.length};
  },{reader:true});
  await stage('热点中心三个分类的逐条原视频、指标与跳转',async()=>{
    const counts={};
    for(const [key,view] of [['centerAll','all'],['centerAIAll','ai_all'],['centerAI','education']]){
      await nav(key);
      await ready('.hot-list, .ops-grid .ops-empty');
      await until('视频结果 '+view,()=>run(v=>document.querySelector('#workspace').dataset.dashboardView===v&&
        document.querySelector('[data-video-total]')&&
        ([...document.querySelectorAll('.hot-list tbody tr')].every(row=>row.querySelector('[data-video]'))),view));
      const result=await run(async v=>{
        const response=await fetch('/api/dashboard?view='+v,
          {headers:{'X-Local-Dashboard':'view'}});
        const data=await response.json(),expected=data.items.flatMap(row=>row.videos);
        const cards=[...document.querySelectorAll('.hot-list [data-video]')];
        return {count:data.video_total,ok:document.querySelector('[data-video-total]').dataset.videoTotal===data.video_total.toLocaleString('zh-CN')&&
          expected.every(video=>v==='all'||video.scope===v||(v==='ai_all'&&video.scope==='education'))&&
          cards.length===expected.length&&cards.every((card,i)=>{
          const video=expected[i],link=card.querySelector('a'),metrics=card.querySelectorAll('[data-metric]');
          return card.dataset.video===video.content_id&&link?.href===new URL(video.original_url).href&&
            link.target==='_blank'&&link.rel.includes('noopener')&&metrics.length===6&&[...metrics].every(cell=>{
              const value=video.metrics[cell.dataset.metric];
              return cell.textContent===(value==null?'暂无数据':value.toLocaleString('zh-CN'));
            });
        })};
      },view);
      assert(result.ok,key+' 视频信息须与接口逐条对应');counts[view]=result.count;
      if(key==='centerAIAll'&&readerOnly&&screenshotPath){
        const image=await tab('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});
        await writeFile(screenshotPath+'.hotspots.png',Buffer.from(image.data,'base64'),{mode:0o600});
      }
    }
    assert(counts.all>=counts.ai_all&&counts.ai_all>=counts.education,'视频范围应逐级包含');
    await nav('overview');return counts;
  },{reader:true});
  await stage('检索参考、核对原链接与七维拆解',async()=>{
    await nav('videoSearch');
    await ready('#ref-results h2');
    await set('#ref-query','',false);
    await click('#ref-form [type="submit"]');
    await until('展示全库候选',()=>run(()=>document.querySelector('#ref-results h2') && !document.querySelector('#ref-results').hasAttribute('aria-busy') && !document.querySelector('#ref-feedback').textContent));
    const count=await run(()=>document.querySelectorAll('.ref-result').length);
    if(count){
      const sources=await run(async()=>{
        const response=await fetch('/api/references/search?q=',{headers:{'X-Local-Dashboard':'view'}});
        if(!response.ok)throw Error('参考来源接口读取失败');
        const data=await response.json(),cards=[...document.querySelectorAll('.ref-result')];
        const invalid=cards.filter(card=>{
          const id=card.querySelector('[data-video]')?.dataset.video,item=data.items.find(v=>v.content_id===id);
          if(!item)return true;
          const url=new URL(item.original_url),link=card.querySelector('.hot-video-links a');
          // Retain original source URLs, including authorized legacy HTTP video links.
          return !['http:','https:'].includes(url.protocol)||!!url.username||!!url.password||link?.href!==url.href||
            link.target!=='_blank'||!link.rel.includes('noopener')||card.querySelectorAll('[data-metric]').length!==6||
            !card.querySelector('.ref-reason')?.textContent.includes(item.reason||'暂无数据');
        }).map(card=>card.querySelector('[data-video]')?.dataset.video);
        return {ok:cards.length===data.items.length&&!invalid.length,invalid};
      });
      assert(sources.ok,'参考卡必须与来源接口逐条对应 '+JSON.stringify(sources));
      await click('.ref-result [data-ref="analysis"]');
      await ready('.ref-analysis[data-loaded="yes"]');
      assert(await run(()=>{
        const box=document.querySelector('.ref-analysis[data-loaded="yes"]');
        return !!box.querySelector('.ref-vision-state')&&box.querySelectorAll('section').length===(box.dataset.state==='success'?7:0);
      }));
      if(readerOnly&&screenshotPath){
        const image=await tab('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});
        await writeFile(screenshotPath+'.references.png',Buffer.from(image.data,'base64'),{mode:0o600});
      }
    }
    assert(await run(()=>['hotspotReference','motionRef','structureReference','styleReference','manualLibrary']
      .every(hash=>document.querySelector('#ref-boxes a[href="#'+hash+'"]'))));
    await nav('overview');return {count};
  },{reader:true});
  await stage('各平台独立前20与五种排序',async()=>{
    await nav('centerAll');await ready('.hot-list[data-ranking=heat]');
    const stats={};
    for(const sort of ['likes','shares','comments','favorites','growth','heat']){
      await set('#ops-sort',sort);
      await ready('.hot-list[data-ranking="'+sort+'"]');
      const res=await run(async key=>{
        const resp=await fetch('/api/dashboard/export?view=all&sort='+key,{headers:{'X-Local-Dashboard':'view'}});
        const data=await resp.json();
        return data.boards.map(b=>{
          const rows=data.items.filter(r=>r.ranking.platform===b.platform);
          const cards=[...document.querySelectorAll('[data-board="'+b.platform+'"] tr[data-work]')];
          return {platform:b.platform,count:cards.length,ok:cards.length===Math.min(20,b.eligible)&&cards.length===rows.length&&
            rows.every((row,i)=>row.ranking.sort===key&&row.ranking.rank===i+1&&Number.isFinite(row.ranking.value)&&
              (!i||rows[i-1].ranking.value>=row.ranking.value)&&row.video_id===cards[i].dataset.work&&
              Number(cards[i].querySelector('.ops-rank-number').textContent)===i+1)};
        });
      },sort);
      assert(res.length===3&&res.every(b=>b.ok),'平台排名或导出不一致 '+sort);
      stats[sort]=Object.fromEntries(res.map(b=>[b.platform,b.count]));
    }
    await click('[data-ops=board][data-id=bilibili]');
    await until('定位到 B 站榜单',()=>run(()=>document.querySelector('[data-board=bilibili] tr')?.getAttribute('aria-selected')==='true'));
    await nav('overview');return stats;
  },{reader:true});
  if(readerOnly)await stage('游客访问全部核心页面',async()=>{
    for(const page of originalPages)await nav(page);
    return {pages:originalPages.length};
  },{reader:true});
  await stage('主动切换并使用专用角色文件登录',async()=>{
    if(await localWorkbench())return {mode:'local-workbench'};
    await chooseRole();
    await set('#keyrole','admin');
    const dom=await tab('DOM.getDocument');
    const file=await tab('DOM.querySelector',{nodeId:dom.root.nodeId,selector:'#keyfile'});
    await tab('DOM.setFileInputFiles',{nodeId:file.nodeId,files:[path.resolve(accessFile)]});
    await ready('#layout:not([hidden]) #ops-filters');
    assert((await textOf('#session')).includes('管理员'));
    await reload();await ready('#layout:not([hidden]) #ops-filters');
    assert((await textOf('#session')).includes('管理员'),'管理员刷新后角色发生变化');
    return {};
  });
  await stage('全部核心运营导航均能打开',async()=>{
    for(const link of originalPages)await nav(link);
    return {pages:originalPages.length};
  });
  await stage('日夜切换与刷新',async()=>{
    await nav('overview');
    const mode=()=>run(()=>document.documentElement.dataset.theme);
    const start=await mode();await click('#ops-theme');const changed=await mode();
    assert(start!==changed);await reload();await ready('#ops-filters');assert.equal(await mode(),changed);
    await click('#ops-theme');assert.equal(await mode(),start);
    if(screenshotPath){
      await ready('#ops-detail .ops-inspector');
      await tab('Emulation.setDeviceMetricsOverride',{width:1536,height:960,deviceScaleFactor:1,mobile:false});
      const image=await tab('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});
      await writeFile(screenshotPath,Buffer.from(image.data,'base64'),{mode:0o600});
    }
    return {};
  });
  let allIds, exportCount, presetId;
  const presetName='浏览器验收 · '+new Date().toISOString();
  await stage('25 条分页与完整筛选导出',async()=>{
    await nav('overview');await ready('.ops-rank tr[data-event]');
    const first=await rows();assert.equal(first.length,25);
    await click('[data-ops="next"]');
    const second=await until('下一页',async()=>{const ids=await rows();return ids.length&&ids[0]!==first[0]&&ids});
    assert(second.length<=25&&!second.some(id=>first.includes(id)));
    await click('[data-ops="export"]');
    const download=await until('浏览器导出文件',async()=>(await readdir(downloads)).find(f=>f.endsWith('.json')));
    const doc=JSON.parse(await readFile(path.join(downloads,download),'utf8'));
    await rm(path.join(downloads,download));
    assert(doc.items.length>25 && doc.items.length===doc.total);
    assert.deepEqual(doc.items.slice(0,25).map(r=>r.id),first);
    assert.deepEqual(doc.items.slice(25,25+second.length).map(r=>r.id),second);
    exportCount=doc.total;allIds=doc.items;
    return {first:first.length,second:second.length,exported:exportCount};
  });
  let selected;
  await stage('七项筛选、保存与重新应用方案',async()=>{
    selected=allIds.find(r=>r.category==='A'&&r.title&&r.platforms.length&&!r.risks?.length&&r.total_score!=null);
    assert(selected,'验收库需要有实际来源、评分和分类的教培事件');
    for(const field of ['platform','window','q','category','lifecycle','min_score','quality'])await ready('#ops-filters [name="'+field+'"]');
    const choices={platform:selected.platforms[0],window:'all',q:selected.title.slice(0,24),category:selected.category,
      lifecycle:selected.lifecycle,min_score:String(Math.floor(selected.total_score)),quality:selected.quality};
    for(const [k,v] of Object.entries(choices))await set('#ops-filters [name="'+k+'"]',v,false);
    await run(()=>document.querySelector('#ops-filters').requestSubmit());
    await until('筛选命中实际选题',async()=>{const ids=await rows();return ids.length<25&&ids.includes(selected.id)});
    await click('[data-ops="preset-save"]');await set('#modal [name="name"]',presetName,false);
    await run(()=>document.querySelector('#modal form').requestSubmit());
    presetId=await until('保存方案',()=>run(n=>Array.from(document.querySelectorAll('[name=preset] option')).find(o=>o.textContent===n)?.value,presetName));
    await click('[data-ops=reset]');await until('重置筛选',async()=>(await rows()).length===25);
    await set('#ops-filters [name=preset]',presetId);
    await until('重新应用筛选',async()=>{const ids=await rows();return ids.length<25&&ids.includes(selected.id)});
    const previous=new Set(await readdir(downloads));
    await click('[data-ops="export"]');
    const filteredFile=await until('已应用方案的导出文件',async()=>(await readdir(downloads)).find(f=>f.endsWith('.json')&&!previous.has(f)));
    const filtered=JSON.parse(await readFile(path.join(downloads,filteredFile),'utf8'));
    assert.deepEqual(filtered.items.map(r=>r.id),await rows());
    assert(filtered.items.every(r=>r.category===choices.category&&r.platforms.includes(choices.platform) &&
      r.lifecycle===choices.lifecycle && r.total_score>=Number(choices.min_score) && r.quality===choices.quality));
    return {category:selected.category,platform:selected.platforms[0],matching:filtered.total,exported:filtered.items.length};
  });
  await stage('原始证据抽屉及趋势时间窗',async()=>{
    await click('[data-ops=detail][data-id="'+selected.id+'"]');
    await click('[data-ops=tab][data-id=sources]');
    await click('#ops-detail [data-action=evidence]');
    await until('原始响应 SHA-256',()=>run(()=>/SHA-256\s+[a-f0-9]{64}/i.test(document.querySelector('#modalBody')?.textContent || '')));
    await click('#close');
    await click('[data-ops=tab][data-id=trend]');
    await set('#ops-window','all');await until('全时窗',()=>run(()=>document.querySelector('#ops-window')?.value==='all'));
    await click('[data-ops=tab][data-id=score]');await ready('#ops-detail .ops-detail-scroll');return {};
  });
  let eventId, promptId;
  const prod=(action)=>'[data-prod-action="'+action+'"]';
  const controls=async(action,next)=>{
    await until('制作操作就绪 '+action,()=>run(s=>{let b=document.querySelector(s);return b&&!b.disabled&&document.querySelector('#prod-panel')?.getAttribute('aria-busy')!=='true'},prod(action)));
    await click(prod(action));if(next)await ready(prod(next));
  };
  await stage('实际选题、口播实测、两次审核与提示词可行性',async()=>{
    eventId=selected.id;
    await click('[data-ops="produce"]');
    await ready('#prod-panel');
    const canStart=()=>run(()=>!!document.querySelector('[data-prod-action="generate_topics"]') &&
       document.querySelector('[data-prod-stage="topics"] small')?.textContent==="0");
    if(!await canStart()){
      await click('#close');await click('[data-ops=reset]');await nav('education');
      const candidates=await rows();
      let found=false;
      for (const id of candidates){
        await click('tr[data-event="'+id+'"] [data-ops=detail]');
        await click('[data-ops=produce][data-id="'+id+'"]');await ready('#prod-panel');
        if(await canStart()){eventId=id;found=true;break}
        await click('#close');
      }
      assert(found,'隔离库首页没有尚未生产且可用的真实教培热点');
    }
    await controls('generate_topics','accept');await controls('accept','generate_script');
    await set('#prod-duration','15',false);await controls('generate_script','submit_script');
    const script=await run(()=>document.querySelector('#prod-text')?.value||'');
    assert(script.trim().length>10,'生成的口播脚本为空');
    assert(await run(()=>document.querySelector('[data-prod-action="submit_script"]').disabled));
    await controls('measure_script');await controls('submit_script','approve');
    await controls('approve','generate_storyboard');await controls('generate_storyboard','approve_board');
    const count=await run(()=>document.querySelectorAll('[data-board-shot]').length);
    assert(count>0,'分镜没有列出审核过的镜头');
    await controls('approve_board','generate_prompt');await controls('generate_prompt');await ready('[data-prompt-check]');
    promptId=await run(()=>document.querySelector('#prod-select').value);
    const canCopy=await run(()=>!!document.querySelector('[data-prod-action="copy_prompt"]'));
    if(!canCopy)assert(!await run(()=>!!document.querySelector('[data-prod-action="plan"]')));
    return {event:eventId,duration:15,shots:count,scriptCharacters:script.length,canCopy};
  });
  await stage('刷新后核对提示词版本与筛选方案',async()=>{
    await click('#close');await nav('seedance');await reload();await nav('seedance');
    const record='[data-prod-open="'+eventId+'"][data-item="'+promptId+'"]';
    await click(record);await ready('[data-prompt-check]');
    await click('#close');await nav('all');await ready('#ops-filters [name=preset]');
    assert(await run((id,n)=>Array.from(document.querySelectorAll('[name=preset] option')).some(o=>o.value===id&&o.textContent===n),presetId,presetName));
    return {};
  });
  await stage('原创选题 Agent 的单卡收藏、编辑及采纳',async()=>{
    await nav('topicAgent');
    await click('[data-agent-action="priority"]');await ready('.agent-result');
    await click('[data-agent-action="tab"][data-id="cards"]');
    const selector='#workspace [data-prod-open="'+eventId+'"][data-item]';
    await ready(selector);
    const items=await run(q=>Array.from(document.querySelectorAll(q),b=>b.dataset.item),selector);
    assert(items.length>=3);
    const second=items[1];await click(selector+'[data-item="'+second+'"]');await ready('.agent-card');
    await click('[data-prod-action="favorite_topic"]');
    await until('选题已收藏',()=>run(()=>document.querySelector('[data-prod-action="favorite_topic"]')?.textContent.includes('取消')));
    await click('.agent-extra-edit summary');
    const core='课堂练习只核对一项可回溯的输入。';
    await set('[data-agent-field="core_point"]',core,false);await click('[data-prod-action="edit_topic"]');
    await until('原创卡已保存',()=>run(v=>document.querySelector('.agent-card')?.textContent.includes(v),core));
    await controls('accept','generate_script');await set('#prod-duration','10',false);
    await controls('generate_script','submit_script');
    assert((await run(()=>document.querySelector('#prod-text').value)).length>0);
    await click('#close');
    await click('[data-agent-action="tab"][data-id="courses"]');await ready('#workspace [data-agent-action="course"]');
    return {event_id:eventId,topic_id:second,script_seconds:10};
  });
  await stage('视频拆解报告归档与重新打开',async()=>{
    await nav('videoStructures');
    const analyze='#workspace [data-agent-action="analyze"]';
    await ready(analyze);
    const contentId=await run(q=>document.querySelector(q).dataset.id,analyze);
    await click(analyze+'[data-id="'+contentId+'"]');await ready('.agent-report');
    const reportTitle=await textOf('.agent-report h3');
    assert(reportTitle && (await textOf('.agent-report')).includes('结构维度'));
    assert((await textOf('.agent-report')).includes('原创改编'));
    await click('#close');await click('[data-agent-action="tab"][data-id="reports"]');
    await ready('#workspace [data-agent-action="report"]');
    await reload();await nav('videoStructures');await click('[data-agent-action="tab"][data-id="reports"]');
    await ready('#workspace [data-agent-action="report"]');
    const reportButton=await run(title=>Array.from(document.querySelectorAll('#workspace tr')).find(row=>
      row.querySelector('a')?.textContent===title)?.querySelector('[data-agent-action="report"]')?.dataset.id,reportTitle);
    assert(reportButton,'重新加载后未找到已保存的报告');
    await click('[data-agent-action="report"][data-id="'+reportButton+'"]');await ready('.agent-report');
    assert.equal(await textOf('.agent-report h3'),reportTitle);
    await click('#close');return {content_id:contentId,report_id:reportButton,title:reportTitle};
  });
  await stage('管理员结束操作后返回本机看板',async()=>{
    await nav('overview');if(!await localWorkbench()){await chooseRole();await click('#guest-return');}
    await expectReader();await reload();await expectReader();
    return {};
  });
  }
  assert.deepEqual(exceptions,[],'页面发生未处理的 JS 异常');
  console.log(JSON.stringify(report,null,2));
} catch(err) {
  console.error('浏览器验收中断 · '+active+' · '+err.message);
  process.exitCode=1;
} finally {
  if(browser&&browser.exitCode===null){browser.kill('SIGTERM');await Promise.race([exitPromise,sleep(1700)]);if(browser.exitCode===null)browser.kill('SIGKILL')}
  if(exitPromise)await exitPromise;
  await rm(temp,{recursive:true,force:true,maxRetries:3});
}
