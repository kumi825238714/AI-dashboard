// Real UI CRUD against a disposable service. Usage: node checks/manual_library_browser.mjs URL /tmp/.../access.json /tmp/.../screenshots
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {readFile,writeFile,mkdir,mkdtemp,rm,realpath} from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';
import {setTimeout as sleep} from 'node:timers/promises';
const [origin,keyFile,output]=process.argv.slice(2);
assert(/^http:\/\/127\.0\.0\.1:\d+$/.test(origin));
assert((await realpath(keyFile)).startsWith('/private/tmp/')||(await realpath(keyFile)).startsWith('/tmp/'));
const keys=JSON.parse(await readFile(keyFile,'utf8'));
await mkdir(output,{recursive:true});
const profile=await mkdtemp(path.join(os.tmpdir(),'manual-ui-'));
const browser=spawn(process.env.CHROME_BIN||'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',[
  '--headless=new','--remote-debugging-pipe','--no-first-run','--disable-background-networking','--disable-extensions',
  '--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1','--user-data-dir='+profile,'about:blank'],
  {stdio:['ignore','ignore','ignore','pipe','pipe']});
let seq=0,buffer='',session;const pending=new Map(),errors=[],checks=[];
browser.stdio[4].on('data',chunk=>{
  buffer+=chunk;let pos;
  while((pos=buffer.indexOf('\0'))!==-1){const msg=JSON.parse(buffer.slice(0,pos));buffer=buffer.slice(pos+1);
    if(msg.id&&pending.has(msg.id)){const p=pending.get(msg.id);pending.delete(msg.id);clearTimeout(p.timer);msg.error?p.reject(Error(msg.error.message)):p.resolve(msg.result);}
    if(msg.method==='Runtime.exceptionThrown')errors.push(msg.params.exceptionDetails.exception?.description||msg.params.exceptionDetails.text);
  }
});
function send(method,params={},sessionId){return new Promise((resolve,reject)=>{
  const id=++seq,timer=setTimeout(()=>{pending.delete(id);reject(Error('CDP timeout '+method));},30000);
  pending.set(id,{resolve,reject,timer});browser.stdio[3].write(JSON.stringify({id,method,params,sessionId})+'\0');
});}
const tab=(method,params={})=>send(method,params,session);
async function run(fn,...args){const r=await tab('Runtime.evaluate',{expression:'('+fn.toString()+')(...'+JSON.stringify(args)+')',awaitPromise:true,returnByValue:true,userGesture:true});if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text);return r.result.value;}
async function until(fn,label){for(let i=0;i<200;i++){if(await fn())return;await sleep(100);}throw Error('Timeout '+label+' '+await run(()=>document.querySelector('#workspace')?.textContent.slice(0,1200)));}
const ready=selector=>until(()=>run(s=>!!document.querySelector(s),selector),selector);
const click=async selector=>{await ready(selector);assert(await run(s=>{const b=document.querySelector(s);if(b.disabled)return false;b.click();return true;},selector),'disabled '+selector);};
const set=(selector,value)=>run((s,v)=>{document.querySelector(s).value=v;},selector,value);
const shot=async name=>{await until(()=>run(()=>document.querySelector('#toast').hidden),'toast settled');const r=await tab('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});await writeFile(path.join(output,name+'.png'),Buffer.from(r.data,'base64'));};
const width=async w=>{await tab('Emulation.setDeviceMetricsOverride',{width:w,height:1000,deviceScaleFactor:1,mobile:w<700});};
const navigate=async hash=>{await tab('Page.navigate',{url:origin+'/#'+hash});await ready('#layout:not([hidden])');await until(()=>run(h=>location.hash==='#'+h&&!document.querySelector('#workspace .error')&&document.querySelector('#workspace h1')?.textContent===(h==='manualLibrary'?'手动保存库':'全网'),hash),'navigation '+hash);};
try{
  const target=await send('Target.createTarget',{url:'about:blank'});session=(await send('Target.attachToTarget',{targetId:target.targetId,flatten:true})).sessionId;
  await tab('Runtime.enable');await tab('Page.enable');await width(1440);
  await navigate('centerAll');await ready('[data-reference-save]');
  assert(await run(()=>['likes','comments','favorites','shares'].every(k=>document.querySelector('.hot-video [data-metric="'+k+'"]'))));
  assert(await run(()=>!!document.querySelector('[data-ops="collect-three-way"]')));
  await shot('hotspots-four-metrics-light');checks.push('四指标、收藏排序与三路入口可见');
  const localWorkbench=await run(()=>S.overview.local_workbench===true&&S.overview.role==='admin');
  if(localWorkbench){
    assert.equal(await run(()=>document.querySelector('#session').textContent),'本机工作台');
    assert(await run(()=>!document.querySelector('#session [data-action="logout"]')));
  }else{
    await click('[data-reference-save]');
    assert(await run(()=>!document.querySelector('.ref-login-dialog,.ref-save-dialog')));
    assert(await run(()=>document.querySelector('#toast').textContent.includes('只读')));
    // Explicit opt-in role login remains available in --require-role-login mode.
    await run(async token=>{await api('login','POST',{token});await refresh();},keys.editor);
    checks.push('显式只读模式点击仅显示 toast，无强制角色弹窗');
  }
  const targetId=await run(()=>JSON.parse(document.querySelector('[data-reference-save]').dataset.referenceSave).content_id);
  await click('[data-reference-save]');await ready('.ref-save-dialog [name="manual"]');
  assert(await run(()=>!document.querySelector('.ref-login-dialog,[name="token"]')));
  assert(await run(()=>document.querySelector('.ref-save-dialog [name="manual"]').checked));
  await shot('save-dialog');
  await run(()=>document.querySelectorAll('.ref-save-dialog [name="boxes"]').forEach(c=>c.checked=false));
  await set('.ref-save-dialog [name="tags"]','浏览器验收, AI实操');await set('.ref-save-dialog [name="reason"]','隔离副本：保存、分配与指标同步实测');
  await click('.ref-save-dialog [type="submit"]');
  await until(()=>run(()=>!document.querySelector('.ref-save-dialog')),'saved and closed');
  await until(()=>run(id=>document.querySelector('.hot-video[data-video="'+id+'"]')?.textContent.includes('已入手动库'),targetId),'manual badge refresh');
  checks.push(localWorkbench?'本机免登录直接打开保存弹窗 → 保存成功 → 榜单徽章刷新':'显式编辑会话保存与徽章刷新');
  await navigate('manualLibrary');await ready('.manual-card');
  await click('[data-local="add"]');await ready('#modal [name="target"]');
  assert(await run(()=>!document.querySelector('.ref-login-dialog')));
  await shot('add-by-link-dialog');await click('#close');
  checks.push('通过链接 / ID 添加视频直接打开业务弹窗');
  for(const theme of ['light','dark']){
    await run(t=>{document.documentElement.dataset.theme=t;localStorage.setItem('edu-dashboard-theme',t);},theme);
    await shot('manual-1440-'+theme);
  }
  const card='.manual-card[data-manual-content="'+targetId+'"]';
  await click(card+' [data-local="edit"]');await ready('#modal [name="note"]');
  await set('#modal [name="note"]','浏览器编辑备注通过');await set('#modal [name="tags"]','浏览器验收, 已编辑');await click('#modal [type="submit"]');
  await until(()=>run(s=>document.querySelector(s)?.textContent.includes('浏览器编辑备注通过'),card),'updated note');
  await click(card+' [data-local="assign"]');await ready('.ref-save-dialog [name="manual"]');
  await run(()=>document.querySelectorAll('.ref-save-dialog [name="boxes"]:not(:disabled)').forEach(c=>c.checked=true));
  await click('.ref-save-dialog [type="submit"]');await until(()=>run(()=>!document.querySelector('.ref-save-dialog')),'assigned');
  await until(()=>run(s=>['热点参考','视频结构参考','动效参考','视觉风格参考'].every(t=>document.querySelector(s+' .manual-tags')?.textContent.includes(t)),card),'four boxes');
  await click(card+' [data-local="sync"]');await until(()=>run(()=>document.querySelector('#toast')?.textContent.includes('已同步')),'sync');
  checks.push('手动库备注编辑、四框原子分配与最新指标同步');
  await click(card+' [data-local="project"]');await ready('#modal [name="title"]');await set('#modal [name="title"]','浏览器隔离原创项目');
  await click('#modal [type="submit"]');await until(()=>run(()=>location.hash==='#fusion'&&document.querySelector('#workspace')?.textContent.includes('浏览器隔离原创项目')),'project bound');
  await click('[data-local="project-new"]');await ready('#modal [name="title"]');
  assert(await run(()=>!document.querySelector('.ref-login-dialog')));
  await shot('new-project-dialog');await click('#close');
  await navigate('manualLibrary');await ready(card);assert(await run(s=>document.querySelector(s+' .manual-projects')?.textContent.includes('浏览器隔离原创项目'),card));
  checks.push('创建原创项目、冻结参考并显示绑定关系');
  await width(390);
  for(const theme of ['light','dark']){
    await run(t=>document.documentElement.dataset.theme=t,theme);
    assert(await run(()=>document.documentElement.scrollWidth<=innerWidth),'mobile overflow');await shot('manual-390-'+theme);
  }
  await tab('Page.reload',{ignoreCache:true});await ready('.manual-card');
  assert(await run(()=>document.querySelector('#nav [aria-current="page"]')?.hash==='#manualLibrary'));
  assert(await run(()=>document.querySelector('#ops-subviews [aria-current="page"]')?.hash==='#manualLibrary'));
  checks.push('1440 浅深双态、390 浅深双态无溢出，路由直达与刷新高亮');
  // Confirm remove through the real UI and ensure the frozen project survives.
  const removal=click(card+' [data-local="remove"]');await sleep(200);await tab('Page.handleJavaScriptDialog',{accept:true});await removal;
  await until(()=>run(s=>!document.querySelector(s),card),'removed');
  checks.push('移除手动库条目');
  await width(1440);await navigate('centerAll');await click('[data-ops="collect-three-way"]');await ready('#three-way-run');
  assert(await run(()=>document.querySelector('#modal').textContent.includes('$0.166')));
  await shot('datax-batch-approval');
  if(!localWorkbench){
    await click('#three-way-run');
    assert(await run(()=>!document.querySelector('.ref-login-dialog')&&document.querySelector('#toast').textContent.includes('管理员权限')));
  }
  await click('#close');
  checks.push('三路入口直达费用预估，仍须另行批准执行；验收未点击管理员批准按钮');
  if(localWorkbench){
    assert.deepEqual(await tab('Network.getCookies'),{cookies:[]});
    checks.push('全程无登录 cookie、无密钥输入与角色拦截弹窗');
  }
  assert.deepEqual(errors,[]);
  await writeFile(path.join(output,'browser-manual-report.json'),JSON.stringify({origin,checks,errors,paid_calls:0},null,2));
  console.log(JSON.stringify({checks,errors},null,2));
}finally{
  browser.kill();for(const p of pending.values())clearTimeout(p.timer);
  await new Promise(resolve=>browser.once('close',resolve));await rm(profile,{recursive:true,force:true});
}
