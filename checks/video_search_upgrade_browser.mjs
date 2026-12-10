// Real Chrome UI against checks/video_search_upgrade_server.py, /tmp fixtures only.
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {mkdir,mkdtemp,writeFile,rm} from 'node:fs/promises';
import {setTimeout as sleep} from 'node:timers/promises';
import os from 'node:os';
import path from 'node:path';

const [originArg,folder,video]=process.argv.slice(2),origin=new URL(originArg);
assert(['127.0.0.1','localhost'].includes(origin.hostname)&&origin.port!=='18746');
assert(folder.startsWith('/tmp/')&&video.startsWith('/tmp/'),'只允许 /tmp 验收文件');
await mkdir(folder,{recursive:true});
const profile=await mkdtemp(path.join(os.tmpdir(),'reference-upgrade-chrome-'));
const chrome=spawn(process.env.CHROME_BIN||'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',[
  '--headless=new','--remote-debugging-pipe','--no-first-run','--disable-background-networking','--disable-extensions',
  '--disable-sync','--disable-component-update','--user-data-dir='+profile,'about:blank'],
  {stdio:['ignore','ignore','ignore','pipe','pipe']});
const finished=new Promise(resolve=>chrome.once('close',resolve));
const pending=new Map(),errors=[],requests=[],report={fixture_mode:true,checks:[],screenshots:[]};
let next=0,session,buffer='';
chrome.stdio[4].setEncoding('utf8');
chrome.stdio[4].on('data',part=>{
  buffer+=part;let end;
  while((end=buffer.indexOf('\0'))>=0){
    const message=JSON.parse(buffer.slice(0,end));buffer=buffer.slice(end+1);
    const job=pending.get(message.id);
    if(job){pending.delete(message.id);clearTimeout(job.timer);message.error?job.reject(Error(message.error.message)):job.resolve(message.result);}
    if(message.method==='Runtime.exceptionThrown')errors.push(message.params.exceptionDetails.exception?.description||message.params.exceptionDetails.text);
    if(message.method==='Network.requestWillBeSent'&&message.params.request.url.includes('/api/references/'))requests.push(message.params.request.url);
  }
});
function send(method,params={},sid){
  return new Promise((resolve,reject)=>{
    const id=++next,timer=setTimeout(()=>{pending.delete(id);reject(Error('协议超时 '+method));},30000);
    pending.set(id,{resolve,reject,timer});chrome.stdio[3].write(JSON.stringify({id,method,params,sessionId:sid})+'\0');
  });
}
const tab=(method,params)=>send(method,params,session);
async function run(fn,...args){
  const r=await tab('Runtime.evaluate',{expression:'('+fn.toString()+')(...'+JSON.stringify(args)+')',awaitPromise:true,returnByValue:true,userGesture:true});
  if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text);
  return r.result.value;
}
async function until(label,fn,timeout=30000){
  const start=Date.now();while(Date.now()-start<timeout){if(await fn())return;await sleep(100);}
  throw Error(label+'超时 '+await run(()=>document.querySelector('#ref-feedback')?.textContent+' '+document.querySelector('.ref-analysis')?.textContent));
}
const ready=selector=>until(selector,()=>run(s=>!!document.querySelector(s),selector));
const click=selector=>run(s=>{const e=document.querySelector(s);if(!e||e.disabled)throw Error('控件不可操作 '+s);e.click();},selector);
const set=(selector,value)=>run((s,v)=>{const e=document.querySelector(s);e.value=v;e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}));},selector,value);
const idle=()=>until('搜索完成',()=>run(()=>!document.querySelector('#ref-results')?.hasAttribute('aria-busy')&&!document.querySelector('#ref-feedback')?.textContent));
async function shot(name){
  const result=await tab('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});
  const target=path.join(folder,name+'.png');await writeFile(target,Buffer.from(result.data,'base64'));report.screenshots.push(target);
}
try{
  const target=await send('Target.createTarget',{url:'about:blank'});
  session=(await send('Target.attachToTarget',{targetId:target.targetId,flatten:true})).sessionId;
  await Promise.all([tab('Runtime.enable'),tab('Page.enable'),tab('Network.enable'),tab('DOM.enable')]);
  await tab('Emulation.setDeviceMetricsOverride',{width:1440,height:1000,deviceScaleFactor:1,mobile:false});
  await tab('Page.navigate',{url:origin.href+'#videoSearch'});
  await ready('.ref-result');await idle();
  assert.deepEqual(requests.slice(0,3).map(u=>new URL(u).pathname).sort(),['/api/references/boxes','/api/references/search','/api/references/status']);
  assert.equal(requests.length,3,'首屏只允许三个参考请求');
  assert.equal(await run(()=>document.querySelector('.ref-settings-drawer').open),false);
  assert.equal(await run(()=>document.querySelectorAll('.ref-examples button').length),5);
  assert.equal(await run(()=>document.querySelector('[data-ref="api-search-collect"]').disabled),false);
  await set('#ref-query','');await click('#ref-form [type="submit"]');await idle();
  for(const sort of ['heat','likes','favorites','shares','comments','fav_rate','share_rate','match']){
    await set('#ref-sort',sort);await idle();
    const url=new URL(requests.filter(u=>u.includes('/references/search')).at(-1));
    assert.equal(url.searchParams.get('sort'),sort==='match'?null:sort);
  }
  await click('#ref-complete');await idle();
  assert.equal(new URL(requests.filter(u=>u.includes('/references/search')).at(-1)).searchParams.get('complete_metrics'),'1');
  await click('#ref-complete');await idle();
  report.checks.push('首屏仅三个请求、设置默认折叠、五示例、八种排序与完整指标过滤');
  for(const width of [1440,390]){
    await tab('Emulation.setDeviceMetricsOverride',{width,height:1000,deviceScaleFactor:1,mobile:width<700});
    for(const theme of ['light','dark']){
      await run(t=>{document.documentElement.dataset.theme=t;window.scrollTo(0,0);},theme);
      await sleep(100);
      assert(await run(()=>document.documentElement.scrollWidth<=innerWidth+1&&document.querySelector('#reference-search').scrollWidth<=document.querySelector('#reference-search').clientWidth+1),'横向溢出');
      await shot('video-search-'+width+'-'+theme);
    }
  }
  report.checks.push('1440 / 390 浅色与深色零横向溢出');
  await tab('Emulation.setDeviceMetricsOverride',{width:1440,height:1000,deviceScaleFactor:1,mobile:false});
  await run(()=>document.documentElement.dataset.theme='light');
  await set('#ref-query','验收 AI 教程');
  await click('[data-ref="api-search-collect"]');await ready('.ref-api-dialog[open]');
  assert.equal(await run(()=>document.querySelector('.ref-api-dialog [value="bilibili"]').checked),true);
  await click('.ref-api-dialog [value="douyin"]');
  assert.equal(await run(()=>document.querySelector('.ref-api-dialog [data-cap]').textContent),'$0.02');
  await click('.ref-api-dialog [value="douyin"]');await shot('api-search-modal');
  await click('.ref-api-dialog [type="submit"]');
  await until('免费搜片入库',()=>run(()=>document.querySelector('.ref-api-dialog .ref-message')?.textContent.includes('1 条')));
  await idle();await click('.ref-api-dialog [data-close]');
  assert.equal(await run(()=>document.querySelector('#ref-query').value),'验收 AI 教程');
  assert.equal(await run(()=>document.querySelectorAll('.ref-result').length),1);
  report.checks.push('无扩展仍可打开接口搜片、费用上限、B站 fixture 入库后自动刷新');
  await click('.ref-result [data-ref="analysis"]');await ready('.ref-file-consent input[type="file"]');
  await run(()=>document.querySelector('.ref-file-consent').scrollIntoView({block:'center'}));
  await shot('local-upload-panel');
  const doc=await tab('DOM.getDocument',{depth:-1});
  const file=await tab('DOM.querySelector',{nodeId:doc.root.nodeId,selector:'.ref-file-consent input[type="file"]'});
  await tab('DOM.setFileInputFiles',{nodeId:file.nodeId,files:[video]});
  await set('.ref-file-consent [name="calls"]','2');
  await click('.ref-file-consent [name="rights"]');await click('.ref-file-consent [name="paid"]');
  await click('[data-ref="watch-file"]');
  await until('本机全片拆解完成',()=>run(()=>document.querySelector('.ref-analysis')?.dataset.state==='success'),60000);
  assert.equal(await run(()=>document.querySelectorAll('.ref-analysis section').length),7);
  await run(()=>document.querySelector('.ref-analysis').scrollIntoView({block:'start'}));
  await shot('local-upload-seven-dimensions');
  report.checks.push('真实本机 MP4 上传、FFmpeg 抽帧、mock 模型七维报告');
  const count=await run(()=>Number(document.querySelector('.ref-manual-link b').textContent));
  const saved=await run(()=>!!document.querySelector('.ref-manual-badge'));
  const boxes=await run(()=>[...document.querySelectorAll('.ref-options input:checked')].map(x=>x.value).sort());
  await click('.ref-options [data-ref="save"]');await ready('.ref-save-dialog [name="manual"]');
  assert.equal(await run(()=>document.querySelector('.ref-save-dialog [name="manual"]').checked),true);
  assert.deepEqual(await run(()=>[...document.querySelectorAll('.ref-save-dialog [name="boxes"]:checked')].map(x=>x.value).sort()),boxes);
  await shot('manual-save-modal');await click('.ref-save-dialog [type="submit"]');
  await until('保存徽章更新',()=>run(()=>!!document.querySelector('.ref-manual-badge')));
  assert.equal(await run(()=>Number(document.querySelector('.ref-manual-link b').textContent)),count+(saved?0:1));
  await run(()=>window.scrollTo(0,0));
  await shot('manual-saved-badge');
  report.checks.push('保存弹窗预选参考框与手动库、保存后计数及已入手动库徽章即时更新');
  assert.deepEqual(errors,[]);
  report.passed=true;
}catch(error){
  report.passed=false;report.error=error.stack;await shot('failure').catch(()=>{});throw error;
}finally{
  await writeFile(path.join(folder,'video-search-browser.json'),JSON.stringify(report,null,2));
  for(const job of pending.values())clearTimeout(job.timer);
  chrome.kill();await finished;await rm(profile,{recursive:true,force:true});
  console.log(JSON.stringify(report,null,2));
}
