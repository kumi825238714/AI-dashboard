// Real Chrome + disposable HTTP service. No response interception or DOM fixtures.
// node checks/yyl_verbatim_skill_browser.mjs http://127.0.0.1:PORT /tmp/yyl-verbatim-skill-20261211
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {readFile,writeFile,mkdir,mkdtemp,rm} from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';
import {setTimeout as sleep} from 'node:timers/promises';
const origin=new URL(process.argv[2]);
assert(['127.0.0.1','localhost'].includes(origin.hostname)&&origin.port!=='18746','Use an isolated local service, never 18746');
const output=process.argv[3]||'/tmp/yyl-verbatim-skill-20261211';
await mkdir(output,{recursive:true});
const sample=(await readFile(process.env.YYL_BENCHMARK_SAMPLE||new URL('../benchmarks/douyin-谷导鼓捣AI/2026-12-10-手把手带你做宠物AI搞笑视频-看完交作业.md',import.meta.url),'utf8')).replace(/套到我[（(]鱼亦乐[）)]|套到鱼亦乐/g,'套到我').replace(/鱼亦乐/g,'我');
const temp=await mkdtemp(path.join(os.tmpdir(),'yyl-verbatim-chrome-'));
const browser=spawn(process.env.CHROME_BIN||'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', ['--headless=new','--remote-debugging-pipe','--no-first-run','--disable-gpu','--disable-background-networking','--disable-default-apps','--disable-extensions','--no-default-browser-check','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1','--user-data-dir='+temp,'about:blank'],{stdio:['ignore','ignore','ignore','pipe','pipe']});
const exited=new Promise(resolve=>browser.once('close',resolve));
const pending=new Map(),errors=[],requests=[],report={checks:[],screenshots:[],js_errors:[],csp_errors:[],inline_styles:0,overflows:0};
let sequence=0,buffer='',session;
browser.stdio[4].setEncoding('utf8');
browser.stdio[4].on('data',chunk=>{buffer+=chunk;let p;while((p=buffer.indexOf('\0'))>=0){const m=JSON.parse(buffer.slice(0,p));buffer=buffer.slice(p+1);const job=pending.get(m.id);if(job){pending.delete(m.id);clearTimeout(job.timer);m.error?job.reject(Error(m.error.message)):job.resolve(m.result);}if(m.method==='Network.requestWillBeSent'&&m.params.request.url.endsWith('/api/yyl-studio')&&m.params.request.method==='POST'){const request=m.params.request;requests.push({action:JSON.parse(request.postData||'{}').action,headers:request.headers});}if(m.method==='Runtime.exceptionThrown')errors.push(m.params.exceptionDetails.exception?.description||m.params.exceptionDetails.text);}});
function send(method,params={},sessionId){return new Promise((resolve,reject)=>{const id=++sequence,timer=setTimeout(()=>reject(Error('CDP timeout '+method)),30000);pending.set(id,{resolve,reject,timer});browser.stdio[3].write(JSON.stringify({id,method,params,sessionId})+'\0');});}
const tab=(method,params={})=>send(method,params,session);
async function run(fn,...args){const result=await tab('Runtime.evaluate',{expression:'('+fn.toString()+')(...'+JSON.stringify(args)+')',returnByValue:true,awaitPromise:true,userGesture:true});if(result.exceptionDetails)throw Error(result.exceptionDetails.exception?.description||result.exceptionDetails.text);return result.result.value;}
async function until(label,fn,timeout=120000){const start=Date.now();while(Date.now()-start<timeout){const value=await fn();if(value)return value;await sleep(100);}throw Error('Timeout '+label+' '+await run(()=>document.querySelector('#yyl-status')?.textContent));}
const click=selector=>run(s=>{const e=document.querySelector(s);if(!e||e.disabled)throw Error('Missing/disabled '+s);e.click();},selector);
const field=(name,value)=>run((name,value)=>{const e=document.querySelector(`[name="${name}"]`);e.value=value;e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}));},name,value);
const button=(action,id)=>`[data-agent-action="yyl-${action}"]${id?`[data-id="${id}"]`:''}`;
const project=()=>run(()=>{const id=document.querySelector('.yyl-project-list [aria-current=true]')?.dataset.id;return fetch('/api/yyl-studio'+(id?'?project_id='+id:'')).then(r=>r.json()).then(r=>r.project);});
const ready=()=>until('form ready',()=>run(()=>!!document.querySelector('#yyl-form')));
const settled=()=>until('saved',()=>run(()=>document.querySelector('#yyl-status')?.textContent==='本步内容已保存。'));
async function step(n){await click(button('step',String(n)));await until('step '+n,()=>run(n=>document.querySelector('.yyl-step-heading span')?.textContent===`第 ${n} 步 / 5`,n));}
async function audit(name){for(const width of [1440,390])for(const theme of ['light','dark']){
 await tab('Emulation.setDeviceMetricsOverride',{width,height:1000,deviceScaleFactor:1,mobile:false});
 await run((theme,name)=>{document.documentElement.dataset.theme=theme;const selector={'step1-native-report':'[data-skill-render=step1]','step2-native-prompts':'[data-director-notes]','step2-real-codex':'[data-director-notes]','step3-native-files':'.yyl-execution','step4-native-brief':'.yyl-covers','step5-bundle':'.yyl-checklist'}[name];document.querySelector(selector)?.scrollIntoView({block:'start'});window.scrollBy(0,-70);},theme,name);
 await sleep(70);
 const state=await run(()=>({overflow:document.documentElement.scrollWidth>innerWidth+1,styles:document.querySelectorAll('#workspace [style]').length,csp:window.__yylCsp,progress:window.__yylProgress}));
 assert.equal(state.overflow,false,`${name} ${width} ${theme} overflow`);assert.equal(state.styles,0);assert.deepEqual(state.csp,[]);assert(state.progress>0,'No visible in-flight progress bar');
 const file=`${name}-${width}-${theme}.png`;const png=await tab('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});await writeFile(path.join(output,file),Buffer.from(png.data,'base64'));report.screenshots.push(file);
 if(name==='step1-native-report'||name==='step3-native-files'){
  await run(selector=>document.querySelector(selector)?.scrollIntoView({block:'center'}),name==='step1-native-report'?'.yyl-md-table':'.yyl-file-viewer');
  const detail=`${name}-detail-${width}-${theme}.png`,shot=await tab('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});await writeFile(path.join(output,detail),Buffer.from(shot.data,'base64'));report.screenshots.push(detail);
 }
 }report.checks.push(name);}
try{
 const target=await send('Target.createTarget',{url:'about:blank'});session=(await send('Target.attachToTarget',{targetId:target.targetId,flatten:true})).sessionId;
 await tab('Page.enable');await tab('Runtime.enable');await tab('Network.enable');await send('Browser.grantPermissions',{origin:origin.origin,permissions:['clipboardReadWrite','clipboardSanitizedWrite']});
 await send('Browser.setDownloadBehavior',{behavior:'allow',downloadPath:output});
 await tab('Page.addScriptToEvaluateOnNewDocument',{source:`window.__yylCsp=[];window.__yylProgress=0;window.__yylStages=[];document.addEventListener('securitypolicyviolation',e=>window.__yylCsp.push(e.violatedDirective));new MutationObserver(()=>{
 for(const card of document.querySelectorAll('#yyl-progress-slot .ops-progress-card[data-op-id]')){
  const row={id:card.dataset.opId,value:card.querySelector('progress').value,stage:card.dataset.stage,text:card.innerText};
  const previous=window.__yylStages.at(-1);if(!previous||previous.id!==row.id||previous.value!==row.value||previous.stage!==row.stage||previous.text!==row.text)window.__yylStages.push(row);
 }
 if([...document.querySelectorAll('progress')].some(p=>{const r=p.getBoundingClientRect();return p.value>0&&p.value<100&&r.height&&r.top<innerHeight&&r.bottom>0;}))window.__yylProgress++;}).observe(document,{subtree:true,childList:true,attributes:true});`});
 await tab('Page.navigate',{url:origin.origin+'/#videoStructures'});await ready();
 const previous=await run(()=>document.querySelector('.yyl-project-list [aria-current=true]')?.dataset.id);
 await click(button('create'));await until('new project',()=>run(previous=>{const id=document.querySelector('.yyl-project-list [aria-current=true]')?.dataset.id;return id&&id!==previous;},previous));
 await run(()=>document.querySelector('.yyl-archives').open=true);
 const relative=await run(()=>[...document.querySelector('[name=archive_relpath]').options].find(o=>o.value.includes('2026-12-10-手把手带你做宠物AI搞笑视频-看完交作业'))?.value);
 assert(relative,'Real benchmark archive missing');await field('archive_relpath',relative);await click(button('load-archive'));
 await until('native report',()=>run(()=>document.querySelector('#yyl-status')?.textContent==='原版报告已载入。'&&!!document.querySelector('[data-skill-render=step1] h1')));
 assert.equal((await project()).step1.markdown_report,sample);
 const structure=await run(()=>{const r=document.querySelector('[data-skill-render=step1]');return {h1:r.querySelectorAll('h1').length,h2:r.querySelectorAll('h2').length,quotes:r.querySelectorAll('blockquote').length,nested:r.querySelectorAll('ul ul,ul ol').length,rows:r.querySelectorAll('tbody tr').length,columns:[...r.querySelectorAll('tbody tr')].map(tr=>tr.cells.length),transcript:r.textContent.includes('学会没有,学会赶紧交作业,别光收藏。')};});
 assert.equal(structure.h1,1);assert.equal(structure.h2,5);assert(structure.quotes>=3);assert(structure.nested>=1);assert.equal(structure.rows,8);assert(structure.columns.every(n=>n===6));assert(structure.transcript);
 await click(button('copy-report'));assert.equal(await run(()=>navigator.clipboard.readText()),sample);
 await click(button('view','step1'));assert.equal(await run(()=>document.querySelector('[data-skill-source=step1]').textContent),sample);await click(button('view','step1'));
 assert.equal(await run(()=>fetch(document.querySelector('a[download][href$=".md"]').getAttribute('href')).then(r=>r.text())),sample);
 // Untrusted Markdown can display HTML syntax, but cannot execute it.
 const safe=await run(()=>{const e=document.createElement('div');e.innerHTML=Agents1516.renderSkillMarkdown('# Safe\n\n<script>alert(1)</script>\n\n[bad](javascript:alert(1))\n\n> **bold**\n\n```text\n<img onerror=alert(1)>\n```');return !e.querySelector('script,img,[onclick],[onerror],[style],a[href^="javascript:"]')&&e.textContent.includes('<script>');});assert(safe);
 await audit('step1-native-report');
 await step(2);await field('script','小猫抬起前爪，轻敲木门。门里传来两声轻响。');await run(()=>{const e=document.querySelector('[data-yyl-provider]');e.value='deepseek';e.dispatchEvent(new Event('change',{bubbles:true}));});await until('model choice saved',()=>run(()=>!document.querySelector('[data-yyl-provider]').disabled));await click(button('run','2'));await settled();
 let p=await project();assert(p.step2.director_notes);assert(JSON.parse(p.step2.skill_validator_output).pass);assert(!/背靠椅背|桌面纸卡/.test(p.step2.full_markdown));
 assert.equal(await run(()=>document.querySelector('.yyl-validator pre').textContent),p.step2.skill_validator_output);
 assert.equal(await run(()=>document.querySelector('#yyl-prompt-0').textContent),p.step2.segments[0].prompt_text);
 await click(button('copy','0'));assert.equal(await run(()=>navigator.clipboard.readText()),p.step2.segments[0].full_block_markdown);
 await click(button('copy-text','0'));assert.equal(await run(()=>navigator.clipboard.readText()),p.step2.segments[0].prompt_text);
 await click(button('view','step2'));assert.equal(await run(()=>document.querySelector('[data-skill-source=step2]').textContent),p.step2.full_markdown);await click(button('view','step2'));
 await audit('step2-native-prompts');
 await step(3);assert(await run(()=>!!document.querySelector('[name=layout] option[value=charity-doodle-poster]')));await click(button('render'));
 await until('visible in-flight progress',()=>run(()=>[...document.querySelectorAll('progress')].some(p=>{const r=p.getBoundingClientRect();return p.value>0&&p.value<100&&r.top>=0&&r.bottom<=innerHeight;})));
 const progressShot=await tab('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});await writeFile(path.join(output,'progress-inflight.png'),Buffer.from(progressShot.data,'base64'));report.screenshots.push('progress-inflight.png');await settled();
 await until('stills',()=>run(()=>document.querySelector('.yyl-stills img')?.naturalWidth===1920));
 await until('video',()=>run(()=>document.querySelector('video')?.videoWidth===1920));p=await project();
 assert(await run(()=>document.querySelector('.yyl-execution').textContent.includes('I will use')));
 for(const name of ['outline.md','notes.md','remotion/src/chapters/01-main/Chapter.tsx']){await click(button('file',name));assert.equal(await run(()=>document.querySelector('[data-native-file]').textContent),p.step3.native_files[name]);await click(button('copy-file'));assert.equal(await run(()=>navigator.clipboard.readText()),p.step3.native_files[name]);}
 await audit('step3-native-files');
 await step(4);await run(()=>{const e=document.querySelector('[data-yyl-provider]');e.value='deepseek';e.dispatchEvent(new Event('change',{bubbles:true}));});await until('model choice saved',()=>run(()=>!document.querySelector('[data-yyl-provider]').disabled));await field('title','用 AI 给宠物写段搞笑故事');await click(button('draft-brief'));await until('brief drafted',()=>run(()=>document.querySelector('#yyl-status')?.textContent.includes('brief 已生成')));
 await click(button('run','4'));await settled();await until('three covers',()=>run(()=>document.querySelectorAll('.yyl-covers img').length===3&&[...document.querySelectorAll('.yyl-covers img')].every(i=>i.naturalWidth>1000)));
 assert.deepEqual(await run(()=>[...document.querySelectorAll('.yyl-covers img')].map(i=>[i.naturalWidth,i.naturalHeight])),[[2560,1440],[2880,2160],[2160,2880]]);
 p=await project();assert.equal(await run(()=>document.querySelector('[name=brief_json]').value),p.step4.brief_json);assert.equal(await run(()=>document.querySelectorAll('.yyl-brand-checks li').length),6);
 await run(()=>document.querySelector('.yyl-brief-editor').open=true);const edited=JSON.parse(p.step4.brief_json);edited.title='给[宠物]\n写段新故事';edited.focus={'16x9':'50% 30%','4x3':'50% 30%','3x4':'50% 50%'};edited.component={type:'github',repo:'sample/owned-project',desc:'示例钩子',stars:'—'};await field('brief_json',JSON.stringify(edited,null,2));await click(button('apply-brief','4'));await settled();assert.equal((await project()).step4.brief.title,edited.title);
 await audit('step4-native-brief');
 await step(5);await click(button('run','5'));await settled();p=await project();assert.equal(p.step5.status,'ready');
 const bundle=await run(()=>fetch(document.querySelector('a[download]').href).then(async r=>({status:r.status,bytes:(await r.arrayBuffer()).byteLength})));assert.equal(bundle.status,200);assert(bundle.bytes>1000);
 await audit('step5-bundle');assert.deepEqual(errors,[]);report.passed=true;report.project_id=p.id;report.sample_bytes=Buffer.byteLength(sample);report.progress_observations=await run(()=>window.__yylProgress);report.bundle=p.step5.file;
 if(process.argv[4]){
  const nativeId=process.argv[4],native=JSON.parse(await readFile(path.join(output,'native-model-result.json'),'utf8'));
  await click(button('project',nativeId));await until('native Codex project',()=>run(id=>document.querySelector('.yyl-project-list [aria-current=true]')?.dataset.id===id,nativeId));
  assert.equal((await project()).step2.generation.provider,'codex');assert(JSON.parse(native.skill_validator_output).pass);
  assert.equal(await run(()=>document.querySelector('.yyl-validator pre').textContent),native.skill_validator_output);
  await click(button('view','step2'));assert.equal(await run(()=>document.querySelector('[data-skill-source=step2]').textContent),native.full_markdown);await click(button('view','step2'));
  await audit('step2-real-codex');report.real_codex_document=true;assert.deepEqual(errors,[]);
 }
 const stages=await run(()=>window.__yylStages);
 report.progress_actions=[];
 for(const action of ['load_benchmark_archive','draft_step4_brief','run_step2_prompts','run_step3_remotion','run_step4_thumbnail','run_step5_bundle']){
  const calls=requests.filter(request=>request.action===action);assert(calls.length,action+' request missing');
  for(const request of calls){
   const headers=Object.fromEntries(Object.entries(request.headers).map(([key,value])=>[key.toLowerCase(),value]));
   assert.match(headers['x-progress-id'],/^op_/);assert.equal(headers['x-progress-span'],'15,100,0,4');
   const rows=stages.filter(row=>row.id===headers['x-progress-id']);assert(rows.length>1,action+' progress missing');
   const values=rows.map(row=>row.value);assert.deepEqual(values,[...values].sort((a,b)=>a-b),action+' progress regressed');
   assert(new Set(rows.map(row=>row.stage)).size>=2,action+' stage missing');
   const result=await run(id=>fetch('/api/progress/'+id).then(r=>r.json()),headers['x-progress-id']);
   assert.equal(result.state,'success');assert.equal(result.stages.length,4);assert.notEqual(result.kind,'operation');
   report.progress_actions.push({action,id:headers['x-progress-id'],kind:result.kind,values:[...new Set(values)],stages:result.stages,counts:[...new Set(rows.map(row=>(row.text.match(/进度[^\n]+/)||[])[0]).filter(Boolean))]});
  }
 }
 await writeFile(path.join(output,'browser-report.json'),JSON.stringify(report,null,2));console.log(JSON.stringify(report,null,2));
}finally{browser.kill();await exited;for(const job of pending.values())clearTimeout(job.timer);await rm(temp,{recursive:true,force:true});}
