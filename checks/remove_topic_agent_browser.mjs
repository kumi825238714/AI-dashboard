// Real Chrome CRUD against a disposable admin service, never the production port.
// node checks/remove_topic_agent_browser.mjs http://127.0.0.1:PORT /tmp/acceptance
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {mkdir,mkdtemp,writeFile,rm,realpath} from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {setTimeout as sleep} from 'node:timers/promises';

const [origin,output]=process.argv.slice(2),url=new URL(origin);
assert.equal(url.hostname,'127.0.0.1');assert.equal(url.protocol,'http:');
assert(url.port&&url.port!=='18746','需要隔离服务端口');
await mkdir(output,{recursive:true});
assert((await realpath(output)).startsWith('/private/tmp/')||(await realpath(output)).startsWith('/tmp/'));
const profile=await mkdtemp(path.join(os.tmpdir(),'retired-topics-ui-'));
const browser=spawn(process.env.CHROME_BIN||'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',[
  '--headless=new','--remote-debugging-pipe','--no-first-run','--disable-background-networking','--disable-extensions',
  '--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1',
  '--user-data-dir='+profile,'about:blank'],{stdio:['ignore','ignore','ignore','pipe','pipe']});
const exited=new Promise(resolve=>{browser.once('close',resolve);browser.once('error',resolve);});
let seq=0,buffer='',session;
const pending=new Map(),errors=[],csp=[],checks=[];
browser.stdio[4].setEncoding('utf8');
browser.stdio[4].on('data',chunk=>{
  buffer+=chunk;let pos;
  while((pos=buffer.indexOf('\0'))!==-1){
    const msg=JSON.parse(buffer.slice(0,pos));buffer=buffer.slice(pos+1);
    if(pending.has(msg.id)){const p=pending.get(msg.id);pending.delete(msg.id);clearTimeout(p.timer);msg.error?p.reject(Error(msg.error.message)):p.resolve(msg.result);}
    if(msg.method==='Runtime.exceptionThrown')errors.push(msg.params.exceptionDetails.exception?.description||msg.params.exceptionDetails.text);
    if(msg.method==='Runtime.bindingCalled'&&msg.params.name==='acceptanceCSP')csp.push(msg.params.payload);
  }
});
function send(method,params={},sessionId){return new Promise((resolve,reject)=>{
  const id=++seq,timer=setTimeout(()=>{pending.delete(id);reject(Error('CDP timeout '+method));},30000);
  pending.set(id,{resolve,reject,timer});browser.stdio[3].write(JSON.stringify({id,method,params,sessionId})+'\0');
});}
const tab=(method,params={})=>send(method,params,session);
async function run(fn,...args){
  const r=await tab('Runtime.evaluate',{expression:'('+fn.toString()+')(...'+JSON.stringify(args)+')',awaitPromise:true,returnByValue:true,userGesture:true});
  if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text);
  return r.result.value;
}
async function until(fn,label){
  for(let i=0;i<250;i++){if(await fn())return;await sleep(100);}
  throw Error('Timeout '+label+' '+await run(()=>document.querySelector('#modal .error,#workspace .error,#toast')?.textContent));
}
const ready=s=>until(()=>run(q=>!!document.querySelector(q),s),s);
const click=async s=>{await ready(s);assert(await run(q=>{const e=document.querySelector(q);if(e.disabled||!e.getClientRects().length)return false;e.click();return true;},s),'控件不可操作 '+s);};
const set=(s,v)=>run((q,value)=>{const e=document.querySelector(q);e.value=value;e.dispatchEvent(new Event('change',{bubbles:true}));},s,v);
const safety=async()=>{
  const result=await run(()=>({inlineStyles:document.querySelectorAll('[style]').length,overflow:document.documentElement.scrollWidth>innerWidth,
    deadLinks:document.querySelectorAll('a[href="#topicAgent"],a[href="#topics"]').length}));
  assert.deepEqual(result,{inlineStyles:0,overflow:false,deadLinks:0});
  assert.deepEqual(errors,[]);assert.deepEqual(csp,[]);
};
const shot=async name=>{
  await safety();const r=await tab('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});
  await writeFile(path.join(output,name+'.png'),Buffer.from(r.data,'base64'));
};
const nav=async key=>{
  await tab('Page.navigate',{url:origin+'/#'+key});
  const expected=['topicAgent','topics'].includes(key)?'overview':key;
  await until(()=>run(k=>location.hash==='#'+k&&document.querySelector('#nav').dataset.active===k&&
    !!document.querySelector('#workspace h1')&&!document.querySelector('#workspace [data-progress-loading],#workspace .error'),expected),'route '+key);
};
const courses=()=>run(async()=>(await api('production-courses')).items);
const openCourses=async()=>{
  await click('[data-local="project-settings"]');await click('[data-local="project-courses"]');await ready('#modal [name="source_url"]');
};
const save=async()=>{
  await click('#modal [type="submit"]');
  await until(()=>run(()=>!document.querySelector('#modal').open&&!document.querySelector('#workspace [data-progress-loading]')),'save');
};
try{
  const target=await send('Target.createTarget',{url:'about:blank'});
  session=(await send('Target.attachToTarget',{targetId:target.targetId,flatten:true})).sessionId;
  await tab('Runtime.enable');await tab('Page.enable');await tab('Runtime.addBinding',{name:'acceptanceCSP'});
  await tab('Page.addScriptToEvaluateOnNewDocument',{source:"document.addEventListener('securitypolicyviolation',e=>acceptanceCSP(JSON.stringify({directive:e.violatedDirective,blocked:e.blockedURI})));"});
  for(const width of [1440,390])for(const theme of ['light','dark']){
    const variant=width+'-'+theme;
    await tab('Emulation.setDeviceMetricsOverride',{width,height:960,deviceScaleFactor:1,mobile:width<700});
    await nav('overview');
    assert(await run(()=>S.overview.local_workbench===true&&S.overview.role==='admin'),'需要本机管理员隔离服务');
    await run(t=>{document.documentElement.dataset.theme=t;localStorage.setItem('edu-dashboard-theme',t);},theme);
    if(width<700)await click('#ops-menu');
    const items=await run(()=>{
      const group=[...document.querySelectorAll('#nav details')].find(g=>g.querySelector('.ops-nav-number')?.textContent==='03');
      group.open=true;
      return [...group.querySelectorAll('.navbtn')].map(a=>[a.hash,a.querySelector('.ops-nav-text').textContent]);
    });
    assert.deepEqual(items,[['#manualLibrary','手动保存库'],['#fusion','原创视频项目工作区']]);
    await shot('sidebar-'+variant);
    if(width<700)await click('#ops-menu');
    for(const retired of ['topicAgent','topics']){
      await nav(retired);
      const before=await run(()=>performance.timeOrigin);
      await tab('Page.reload',{ignoreCache:true});
      await until(()=>run(t=>document.readyState==='complete'&&performance.timeOrigin!==t,before),'reload complete');
      await until(()=>run(()=>location.hash==='#overview'&&document.querySelector('#workspace h1')?.textContent==='数据总览'&&
        document.querySelectorAll('#nav [aria-current="page"]').length===1&&document.querySelector('#nav [aria-current="page"]')?.hash==='#overview'),'retired refresh');
      await safety();
    }
    await nav('production');await ready('.studio-entry');
    assert(await run(()=>document.querySelector('#workspace').textContent.includes('短视频编剧 Agent')));
    await nav('fusion');await ready('[data-local="project-settings"]');await openCourses();
    const title='隔离无链接课程 '+variant+' '+Date.now();
    assert(await run(()=>{const f=document.querySelector('#modal form');return f.elements.source_url.value===''&&!f.elements.source_url.required;}));
    await set('[name="title"]',title);await set('[name="direction"]','AI 文档检索实训');await set('[name="keywords"]','AI,检索');
    await shot('course-optional-'+variant);await save();
    const course=(await courses()).find(c=>c.title===title);assert(course);assert.equal(course.source_url,'');
    await openCourses();await set('[name="course_edit_id"]',course.id);
    assert.equal(await run(()=>document.querySelector('[name="source_url"]').value),'');
    await set('[name="direction"]','编辑后的文档检索实训');await save();
    assert.equal((await courses()).find(c=>c.id===course.id).direction,'编辑后的文档检索实训');
    await click('[data-local="project-new"]');await ready('[name="course_id"]');
    assert(await run(id=>[...document.querySelector('[name="course_id"]').options].some(o=>o.value===id),course.id));
    const projectTitle='隔离课程关联项目 '+variant+' '+Date.now();
    await set('[name="title"]',projectTitle);await set('[name="idea"]','用自有文档展示检索步骤');await set('[name="course_id"]',course.id);
    await shot('project-course-'+variant);await save();
    await until(()=>run(t=>document.querySelector('.original-detail h2')?.textContent===t,projectTitle),'project saved');
    const project=await run(async title=>{
      const d=await api('ops/fusion'),p=d.projects.find(p=>p.title===title);
      return (await api('ops/fusion?project_id='+p.id)).project;
    },projectTitle);
    assert.equal(project.course_id,course.id);assert.equal(project.course.source_url,'');
    await shot('project-saved-'+variant);
    await openCourses();await set('[name="course_edit_id"]',course.id);await set('[name="active"]','false');await save();
    assert.equal((await courses()).find(c=>c.id===course.id).active,false);
    checks.push({width,theme,retiredRoutes:2,course:course.id,project:project.id,created:true,edited:true,associated:true,disabled:true});
    console.error('通过 '+variant+'：导航回退、课程新增/编辑/关联/停用与布局安全');
  }
  await safety();
  const report={checks,jsExceptions:errors,cspViolations:csp,inlineStyles:0,horizontalOverflow:false};
  await writeFile(path.join(output,'focused-browser.json'),JSON.stringify(report,null,2)+'\n');
  console.log(JSON.stringify(report,null,2));
}finally{
  if(browser.exitCode===null)browser.kill('SIGTERM');
  await Promise.race([exited,sleep(2000)]);
  if(browser.exitCode===null)browser.kill('SIGKILL');
  await exited;await rm(profile,{recursive:true,force:true,maxRetries:3});
}
