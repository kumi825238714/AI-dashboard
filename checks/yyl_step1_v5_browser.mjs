// Real headless Chrome against yyl_step1_v5_server.py; simulated external services.
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {writeFile,mkdir,mkdtemp,rm} from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';
import {setTimeout as sleep} from 'node:timers/promises';
const origin=new URL(process.argv[2]);
assert(['127.0.0.1','localhost'].includes(origin.hostname)&&origin.port!=='18746');
const output=process.argv[3];
assert(output?.startsWith('/tmp/'));
await mkdir(output,{recursive:true});
const temp=await mkdtemp(path.join(os.tmpdir(),'yyl-step1-chrome-'));
const browser=spawn(process.env.CHROME_BIN||'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
 ['--headless=new','--remote-debugging-pipe','--no-first-run','--disable-gpu','--disable-background-networking','--disable-default-apps','--disable-extensions','--no-default-browser-check','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1','--user-data-dir='+temp,'about:blank'],
 {stdio:['ignore','ignore','ignore','pipe','pipe']});
const exited=new Promise(resolve=>browser.once('close',resolve)),pending=new Map(),errors=[],requests=[];
let sequence=0,buffer='',session;
browser.stdio[4].setEncoding('utf8');
browser.stdio[4].on('data',chunk=>{buffer+=chunk;let p;while((p=buffer.indexOf('\0'))>=0){
 const m=JSON.parse(buffer.slice(0,p));buffer=buffer.slice(p+1);const job=pending.get(m.id);
 if(job){pending.delete(m.id);clearTimeout(job.timer);m.error?job.reject(Error(m.error.message)):job.resolve(m.result);}
 if(m.method==='Runtime.exceptionThrown')errors.push(m.params.exceptionDetails.text);
 if(m.method==='Network.requestWillBeSent'&&m.params.request.url.endsWith('/api/yyl-studio')&&m.params.request.method==='POST')requests.push(JSON.parse(m.params.request.postData));
}});
function send(method,params={},sessionId){return new Promise((resolve,reject)=>{const id=++sequence,timer=setTimeout(()=>reject(Error('CDP timeout '+method)),30000);pending.set(id,{resolve,reject,timer});browser.stdio[3].write(JSON.stringify({id,method,params,sessionId})+'\0');});}
const tab=(method,params={})=>send(method,params,session);
async function run(fn,...args){const r=await tab('Runtime.evaluate',{expression:'('+fn.toString()+')(...'+JSON.stringify(args)+')',returnByValue:true,awaitPromise:true,userGesture:true});if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text);return r.result.value;}
async function until(label,fn,timeout=60000){const start=Date.now();while(Date.now()-start<timeout){const v=await fn();if(v)return v;await sleep(100);}throw Error('Timeout '+label+' '+await run(()=>document.querySelector('#yyl-status')?.textContent));}
const click=selector=>run(s=>{const e=document.querySelector(s);assertElement(e,s);e.click();function assertElement(e,s){if(!e||e.disabled)throw Error('Missing/disabled '+s);}},selector);
const field=(name,value)=>run((name,value)=>{const e=document.querySelector(`[name="${name}"]`);e.value=value;e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}));},name,value);
const project=()=>run(()=>fetch('/api/yyl-studio?project_id='+document.querySelector('.yyl-project-list [aria-current=true]').dataset.id).then(r=>r.json()).then(r=>r.project));
const report={fixture_mode:true,checks:[],screenshots:[]};
try{
 const target=await send('Target.createTarget',{url:'about:blank'});session=(await send('Target.attachToTarget',{targetId:target.targetId,flatten:true})).sessionId;
 await tab('Page.enable');await tab('Runtime.enable');await tab('Network.enable');
 await tab('Page.addScriptToEvaluateOnNewDocument',{source:`window.__rows=[];window.__csp=[];document.addEventListener('securitypolicyviolation',e=>window.__csp.push(e.violatedDirective));new MutationObserver(()=>{for(const card of document.querySelectorAll('#yyl-progress-slot .ops-progress-card[data-op-id]')){const row={id:card.dataset.opId,value:card.querySelector('progress').value,stage:card.dataset.stage,text:card.innerText};if(JSON.stringify(row)!==JSON.stringify(window.__rows.at(-1)))window.__rows.push(row);}}).observe(document,{subtree:true,childList:true,attributes:true});`});
 await tab('Page.navigate',{url:origin.origin+'/#videoStructures'});
 await until('form',()=>run(()=>!!document.querySelector('#yyl-form')));
 await click('[data-agent-action="yyl-create"]');
 await until('project',()=>run(()=>!!document.querySelector('.yyl-project-list [aria-current=true]')));
 await run(()=>{const control=document.querySelector('[data-yyl-provider]');control.value='chatgpt';control.dispatchEvent(new Event('change',{bubbles:true}));});
 await until('Codex selected',()=>run(()=>!document.querySelector('[data-yyl-provider]').disabled));
 const share='8.25 复制打开抖音，看看【作品】https://www.douyin.com/video/7702421397875789082 快来';
 await field('url',share);
 assert.equal(await run(()=>document.querySelector('[name=url]').type),'text');
 assert.equal(await run(()=>document.querySelector('#yyl-form').checkValidity()),true);
 await click('[data-agent-action="yyl-run"][data-id="1"]');
 await until('Whisper heartbeat',()=>run(()=>document.querySelector('#yyl-progress-slot')?.textContent.includes('Whisper 中文语音转写运行中')));
 const progressShot=await tab('Page.captureScreenshot',{format:'png'});await writeFile(path.join(output,'whisper-progress.png'),Buffer.from(progressShot.data,'base64'));report.screenshots.push('whisper-progress.png');
 await until('completed',()=>run(()=>document.querySelector('#yyl-status')?.textContent==='原版拆解报告已生成并存档。'));
 const completed=await project();
 assert.equal(completed.step1.status,'completed');assert.equal(completed.step1.url,'https://www.douyin.com/video/7702421397875789082');
 assert.equal(completed.step1.metadata_summary.author.stats.follower_count,1000);
 assert.equal(completed.step1.metrics_summary.likes,100);
 assert.equal(completed.step1.full_transcript,'完整测试口播。');
 assert(completed.step1.contact_sheet_urls.length>0);
 assert(await run(()=>!!document.querySelector('[data-skill-render=step1] h1')));
 assert(await run(()=>document.querySelector('[data-skill-render=step1]').textContent.includes('完整测试口播。')));
 const stages=await run(()=>window.__rows);
 const id=stages.find(row=>row.text.includes('Whisper 中文语音转写运行中')).id;
 const rows=stages.filter(row=>row.id===id),values=rows.map(row=>row.value);
 assert.deepEqual(values,[...values].sort((a,b)=>a-b));
 for(const label of ['Whisper 中文语音转写运行中','Codex 正在结合接触表撰写原版 Markdown 拆解报告']){
  assert(new Set(rows.filter(row=>row.text.includes(label)).map(row=>row.value)).size>=2,label+' heartbeat did not advance');
 }
 assert(new Set(rows.map(row=>row.stage)).size>=4);
 assert.equal((await run(id=>fetch('/api/progress/'+id).then(r=>r.json()),id)).progress_pct,100);
 report.progress=rows;report.checks.push('share-command','async-v5-fixture','four-stages','whisper-and-codex-heartbeats','native-markdown-and-metadata');
 for(const width of [1440,390])for(const theme of ['light','dark']){
  await tab('Emulation.setDeviceMetricsOverride',{width,height:1000,deviceScaleFactor:1,mobile:false});
  await run(theme=>{document.documentElement.dataset.theme=theme;document.querySelector('[data-skill-render=step1]').scrollIntoView({block:'start'});},theme);
  await sleep(100);
  const state=await run(()=>({overflow:document.documentElement.scrollWidth>innerWidth+1,styles:document.querySelectorAll('#workspace [style]').length,csp:window.__csp}));
  assert.equal(state.overflow,false);assert.equal(state.styles,0);assert.deepEqual(state.csp,[]);
  const file=`report-${width}-${theme}.png`,shot=await tab('Page.captureScreenshot',{format:'png'});await writeFile(path.join(output,file),Buffer.from(shot.data,'base64'));report.screenshots.push(file);
 }
 await field('url','分享 https://www.douyin.com/video/blocked');
 await click('[data-agent-action="yyl-run"][data-id="1"]');
 await until('needs paste',()=>run(()=>document.querySelector('#yyl-status')?.textContent.includes('暂未直接抓到原片')));
 const fallback=await run(()=>{const e=document.querySelector('[name=pasted_text]'),d=e.closest('details'),rect=d.getBoundingClientRect();return {message:document.querySelector('#yyl-status').textContent,open:d.open,visible:rect.bottom>0&&rect.top<innerHeight};});
 assert.equal((await project()).step1.status,'needs_paste');assert(fallback.open&&fallback.visible);assert(!fallback.message.includes('本步内容已保存'));
 const shot=await tab('Page.captureScreenshot',{format:'png'});await writeFile(path.join(output,'needs-paste.png'),Buffer.from(shot.data,'base64'));report.screenshots.push('needs-paste.png');
 assert.equal(requests.filter(r=>r.action==='run_step1_breakdown').length,2);
 assert(requests.some(r=>r.url===share));assert.deepEqual(errors,[]);
 report.checks.push('needs-paste-message-and-scroll','no-inline-style','no-csp-errors','responsive-light-dark');report.passed=true;report.fallback=fallback;
 await writeFile(path.join(output,'browser-report.json'),JSON.stringify(report,null,2));console.log(JSON.stringify({passed:report.passed,checks:report.checks,progress_values:[...new Set(values)],screenshots:report.screenshots},null,2));
}finally{
 browser.kill();await exited;for(const job of pending.values())clearTimeout(job.timer);await rm(temp,{recursive:true,force:true});
}
