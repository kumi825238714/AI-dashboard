// Real headless Chrome against isolated HTTP persistence; model outputs are explicit fixtures.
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
const temp=await mkdtemp(path.join(os.tmpdir(),'yyl-controls-chrome-'));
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
let projectId='';
const project=()=>run(id=>fetch('/api/yyl-studio'+(id?'?project_id='+id:'')).then(r=>r.json()).then(r=>r.project),projectId);

const report={checks:[],screenshots:[],js_errors:[],csp_errors:[],overflows:0,inline_styles:0,fixture_mode:true};
const button=(action,id)=>`[data-agent-action="yyl-${action}"]${id?`[data-id="${id}"]`:''}`;
async function choose(key,value){
 await run((key,value)=>{const e=document.querySelector('[data-yyl-'+key+']');if(e.disabled)throw Error('Disabled model control');e.value=value;e.dispatchEvent(new Event('change',{bubbles:true}));},key,value);
 await until('model setting saved',()=>run(()=>[...document.querySelectorAll('[data-yyl-provider],[data-yyl-speed]')].every(e=>!e.disabled)));
 assert.equal((await project()).model_config[key],value);
}
async function step(n){await click(button('step',String(n)));await until('step '+n,()=>run(n=>document.querySelector('.yyl-step-heading span')?.textContent===`第 ${n} 步 / 5`,n));}
async function audit(name,selector='.intro'){
 for(const width of [1440,390])for(const theme of ['light','dark']){
  await tab('Emulation.setDeviceMetricsOverride',{width,height:1000,deviceScaleFactor:1,mobile:false});
  await run((theme,selector)=>{document.documentElement.dataset.theme=theme;document.querySelector(selector)?.scrollIntoView({block:'start'});},theme,selector);
  await sleep(80);
  const state=await run(()=>({overflow:document.documentElement.scrollWidth>innerWidth,styles:document.querySelectorAll('#workspace [style]').length,csp:window.__csp,
   controls:document.querySelectorAll('.intro .actions [data-yyl-provider],.intro .actions [data-yyl-speed]').length,
   removed:document.querySelector('#workspace').innerText.includes('同步到四维参考池')||document.querySelector('#workspace').innerText.includes('保存到热点转原创')}));
  assert.equal(state.controls,2);assert.equal(state.overflow,false);assert.equal(state.styles,0);assert.deepEqual(state.csp,[]);assert.equal(state.removed,false);
  const file=`${name}-${width}-${theme}.png`,shot=await tab('Page.captureScreenshot',{format:'png'});
  await writeFile(path.join(output,file),Buffer.from(shot.data,'base64'));report.screenshots.push(file);
 }
 report.checks.push(name);
}
try{
 const target=await send('Target.createTarget',{url:'about:blank'});session=(await send('Target.attachToTarget',{targetId:target.targetId,flatten:true})).sessionId;
 await tab('Page.enable');await tab('Runtime.enable');await tab('Network.enable');
 await tab('Page.addScriptToEvaluateOnNewDocument',{source:`window.__csp=[];document.addEventListener('securitypolicyviolation',e=>window.__csp.push(e.violatedDirective));`});
 await tab('Page.navigate',{url:origin.origin+'/#videoStructures'});
 await until('form',()=>run(()=>!!document.querySelector('#yyl-form')));
 assert.deepEqual(await run(()=>[document.querySelector('#yyl-model-provider').value,document.querySelector('#yyl-model-speed').value]),['gemini','deep']);
 assert.deepEqual(await run(()=>[...document.querySelector('#yyl-model-provider').options].map(e=>e.value)),['gemini','chatgpt','kimi','deepseek']);
 await click(button('create'));
 await until('project',()=>run(()=>!!document.querySelector('.yyl-project-list [aria-current=true]')));
 projectId=(await project()).id;
 await audit('header-workflow');
 for(const provider of ['gemini','chatgpt','kimi','deepseek'])for(const speed of ['fast','standard','deep']){
  await choose('provider',provider);await choose('speed',speed);
  assert.deepEqual(await run(()=>[localStorage.getItem('yyl_model_provider'),localStorage.getItem('yyl_model_speed')]),[provider,speed]);
 }
 for(const id of ['candidates','reports']){
  await click(`[data-agent-action="tab"][data-id="${id}"]`);
  await until('tab '+id,()=>run(id=>document.querySelector(`[data-agent-action="tab"][data-id="${id}"]`)?.getAttribute('aria-pressed')==='true',id));
  assert.deepEqual(await run(()=>[document.querySelector('#yyl-model-provider').value,document.querySelector('#yyl-model-speed').value]),['deepseek','deep']);
  await audit('header-'+id);
 }
 await choose('provider','chatgpt');await choose('speed','fast');
 await click('[data-agent-action="tab"][data-id="workflow"]');await until('workflow',()=>run(()=>!!document.querySelector('#yyl-form')));
 assert.deepEqual(await run(()=>[document.querySelector('#yyl-model-provider').value,document.querySelector('#yyl-model-speed').value]),['chatgpt','fast']);
 await tab('Page.reload');await until('reload',()=>run(()=>!!document.querySelector('#yyl-form')));
 assert.deepEqual(await run(()=>[document.querySelector('#yyl-model-provider').value,document.querySelector('#yyl-model-speed').value]),['chatgpt','fast']);
 report.checks.push('twelve-combinations-project-persistence-tabs-reload');
 await run(()=>document.querySelector('.yyl-archives').open=true);
 const relative=await run(()=>[...document.querySelector('[name=archive_relpath]').options].find(e=>e.value.includes('2026-12-10'))?.value);
 assert(relative);await field('archive_relpath',relative);await click(button('load-archive'));
 await until('loaded report',()=>run(()=>document.querySelector('#yyl-status')?.textContent==='原版报告已载入。'));
 let p=await project();assert(!p.step1.markdown_report.includes('鱼亦乐'));assert(p.step1.markdown_report.includes('套到我'));
 assert.equal(await run(()=>document.querySelector('[data-skill-render=step1]').textContent.includes('鱼亦乐')),false);
 const download=await run(url=>fetch(url).then(r=>r.text()),p.step1.markdown_url);assert.equal(download,p.step1.markdown_report);
 await audit('normalized-report','[data-skill-render=step1]');
 await field('pasted_text','先核验输入，再展示一次完整操作。');await field('url','');
 await click(button('run','1'));await until('step1 generated',()=>run(()=>document.querySelector('#yyl-status')?.textContent==='原版拆解报告已生成并存档。'));
 p=await project();assert.equal(p.step1.generation.provider,'chatgpt');assert.equal(p.step1.generation.speed,'fast');assert(!p.step1.markdown_report.includes('鱼亦乐'));
 await step(2);await choose('provider','gemini');await choose('speed','standard');
 await field('script','小猫抬起前爪，轻敲木门。');await click(button('run','2'));
 await until('step2 generated',()=>run(()=>document.querySelector('#yyl-status')?.textContent==='本步内容已保存。'));
 p=await project();assert.equal(p.step2.generation.provider,'gemini');assert.equal(p.step2.generation.speed,'standard');
 await step(4);assert.equal(await run(()=>document.querySelector('[name=brand_name]').value),'@我');
 await choose('speed','deep');await field('title','用宠物拍出原创小故事');await click(button('draft-brief'));
 await until('brief',()=>run(()=>document.querySelector('#yyl-status')?.textContent.includes('brief 已生成')));
 p=await project();assert.equal(p.step4_brief.generation.provider,'gemini');assert.equal(p.step4_brief.generation.speed,'deep');assert.equal(p.step4_brief.brief.brand_name,'@我');
 assert(!JSON.stringify(p.step4_brief).includes('鱼亦乐'));
 await audit('step4-default-brand');
 await field('brand_name','@鱼亦乐');await click(button('save'));
 await until('legacy brand saved',()=>run(()=>document.querySelector('#yyl-status')?.textContent==='内容已保存。'));
 await tab('Page.reload');await until('legacy brand reloaded',()=>run(()=>!!document.querySelector('[name=brand_name]')));
 assert.equal(await run(()=>document.querySelector('[name=brand_name]').value),'@我');
 report.checks.push('existing-project-brand-normalized-on-read');
 for(const [action,provider,speed] of [['run_step1_breakdown','chatgpt','fast'],['run_step2_prompts','gemini','standard'],['draft_step4_brief','gemini','deep']]){
  const request=requests.find(r=>r.action===action);assert(request,action);assert.equal(request.provider,provider);assert.equal(request.speed,speed);
 }
 report.checks.push('step1-step2-step4-request-passthrough','normalized-download','no-sync-buttons','default-brand','zero-csp-js-styles-overflow');
 assert.deepEqual(errors,[]);report.passed=true;report.project_id=projectId;
 report.requests=requests.filter(r=>['run_step1_breakdown','run_step2_prompts','draft_step4_brief'].includes(r.action)).map(({action,provider,speed})=>({action,provider,speed}));
 await writeFile(path.join(output,'browser-report.json'),JSON.stringify(report,null,2));console.log(JSON.stringify(report,null,2));
}finally{
 browser.kill();await exited;for(const job of pending.values())clearTimeout(job.timer);await rm(temp,{recursive:true,force:true});
}
