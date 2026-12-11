// Real Chrome, real application handlers, explicit fixture server; no paid calls.
import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
import {createRequire} from 'node:module';
import os from 'node:os';
import path from 'node:path';
const require=createRequire(import.meta.url);
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||path.join(os.homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'));
const [base,output,video]=process.argv.slice(2),origin=new URL(base);
assert(origin.hostname==='127.0.0.1'&&origin.port!=='18746'&&output.startsWith('/tmp/')&&video.startsWith('/tmp/'));
await mkdir(output,{recursive:true});
const browser=await chromium.launch({executablePath:process.env.CHROME_BIN||'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true,args:['--disable-background-networking','--no-first-run','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1']});
const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[],headers=[];
const report={fixture_mode:true,network:'injected public-source fixtures',sound:'injected Apple result',media:'real Chrome / FFmpeg / local TTS',checks:[],screenshots:[]};
page.on('pageerror',e=>errors.push(e.stack||e.message));
page.on('request',r=>{if(r.method()==='POST'&&r.url().includes('/api/'))headers.push({url:r.url(),id:r.headers()['x-progress-id'],span:r.headers()['x-progress-span']});});
await page.addInitScript(()=>{
 window.progressEvidence=[];window.cspEvidence=[];
 document.addEventListener('securitypolicyviolation',e=>window.cspEvidence.push(e.violatedDirective));
 setInterval(()=>{
  for(const card of document.querySelectorAll('.ops-progress-card[data-op-id]')){
   const row={id:card.dataset.opId,value:card.querySelector('progress').value,stage:card.dataset.stage,text:card.innerText,elapsed:card.querySelector('[data-ops-elapsed]')?.textContent};
   const last=window.progressEvidence.at(-1);
   if(!last||last.id!==row.id||last.value!==row.value||last.stage!==row.stage)window.progressEvidence.push(row);
  }
 },80);
});
const go=async hash=>{await page.goto(base+'/#'+hash);await page.waitForFunction(()=>document.querySelector('#workspace')?.children.length&&!document.querySelector('#workspace [data-progress-loading]'));};
async function capture(name){
 for(const width of [1440,390])for(const theme of ['light','dark']){
  await page.setViewportSize({width,height:1000});
  await page.evaluate(theme=>{if(document.documentElement.dataset.theme!==theme)document.querySelector('#ops-theme').click();document.querySelector('.ops-progress-card[data-op-id]:not(.ops-progress-compact)')?.scrollIntoView({block:'center'});},theme);
  const metrics=await page.evaluate(()=>({overflow:document.documentElement.scrollWidth>innerWidth,inline:document.querySelectorAll('.ops-progress-card [style], .ops-progress-card[style]').length,banned:/正在处理|请稍等|请稍候/.test(document.body.innerText),csp:window.cspEvidence}));
  assert.equal(metrics.overflow,false,name+' '+width);assert.equal(metrics.inline,0);assert.equal(metrics.banned,false);assert.deepEqual(metrics.csp,[]);
  const file=path.join(output,`${name}-${width}-${theme}.png`);await page.screenshot({path:file});report.screenshots.push(file);
 }
 await page.setViewportSize({width:1440,height:1000});
}
async function operation(name,trigger,done){
 console.log('Checking '+name);
 const start=await page.evaluate(()=>window.progressEvidence.length);
 await trigger();
 await page.waitForFunction(()=>[...document.querySelectorAll('.ops-progress-card[data-op-id][data-state=running] progress')].some(p=>p.value>=15));
 await capture(name);
 await done();
 const rows=await page.evaluate(start=>window.progressEvidence.slice(start),start);
 const groups=Object.groupBy(rows,r=>r.id);
 const best=Object.values(groups).sort((a,b)=>new Set(b.map(r=>r.value)).size-new Set(a.map(r=>r.value)).size)[0]||[];
 assert(new Set(best.map(r=>r.value)).size>=2,name+' 百分比没有跟随执行节点更新');
 const values=best.map(r=>r.value);assert.deepEqual(values,[...values].sort((a,b)=>a-b),name+' 进度倒退');
 assert(new Set(best.map(r=>r.stage)).size>=2,name+' 阶段没有切换');
 report.checks.push({name,opId:best[0].id,values:[...new Set(values)],stages:[...new Set(best.map(r=>r.stage))],counts:[...new Set(best.map(r=>(r.text.match(/进度[^\n]+/)||[])[0]).filter(Boolean))]});
}
const idle=()=>page.waitForFunction(()=>!document.querySelector('#ops-progress-layer'),{},{timeout:120000});
try{
 await go('videoStructures');await page.waitForSelector('#yyl-form');
 await page.locator('[data-agent-action="yyl-create"]').click();await page.waitForFunction(()=>!document.querySelector('[data-agent-action="yyl-create"]')?.disabled&&document.querySelector('[name=project_title]')?.value==='未命名作品');
 await page.locator('[name=project_title]').fill('统一进度隔离验收');
 await page.locator('[name=video_upload]').setInputFiles(video);
 await operation('studio-1',()=>page.locator('[data-agent-action="yyl-run"][data-id="1"]').click(),()=>page.waitForFunction(()=>document.querySelector('#yyl-status')?.textContent==='本步内容已保存。',{},{timeout:120000}));
 const step=async n=>{await page.locator(`[data-agent-action="yyl-step"][data-id="${n}"]`).first().click();await page.waitForSelector(`[data-agent-action="yyl-step"][data-id="${n}"][aria-current=true]`);};
 await step(2);await page.locator('[name=script]').fill('先写清输入。再核对结果。');
 await operation('studio-2',()=>page.locator('[data-agent-action="yyl-run"][data-id="2"]').click(),()=>page.waitForFunction(()=>document.querySelector('#yyl-status')?.textContent==='本步内容已保存。',{},{timeout:120000}));
 await step(3);
 await operation('studio-3',()=>page.locator('[data-agent-action="yyl-render"]').click(),()=>page.waitForFunction(()=>document.querySelector('#yyl-status')?.textContent==='本步内容已保存。',{},{timeout:120000}));
 await step(4);await page.locator('[name=title]').fill('核对 AI 结果');
 await operation('studio-4',()=>page.locator('[data-agent-action="yyl-run"][data-id="4"]').click(),()=>page.waitForFunction(()=>document.querySelector('#yyl-status')?.textContent==='本步内容已保存。',{},{timeout:120000}));
 await step(5);if(await page.locator('[name=with_voice]').isChecked())await page.locator('[name=with_voice]').uncheck();
 await operation('studio-5',()=>page.locator('[data-agent-action="yyl-run"][data-id="5"]').click(),()=>page.waitForFunction(()=>document.querySelector('#yyl-status')?.textContent==='本步内容已保存。',{},{timeout:120000}));
 await go('fusion');
 const project=await page.evaluate(async()=>api('ops/fusion','POST',{action:'create_project',title:'统一进度原创验收',idea:'用自制卡片核对 AI 检索证据',duration_seconds:15}));
 await page.evaluate(id=>{sessionStorage.setItem('open_original_project_id',id);location.hash='#overview';},project.id);
 await go('fusion');await page.waitForSelector('[data-local="project-step1-next"]');
 await page.evaluate(()=>{localStorage.setItem('fusion_engine','local_rules');localStorage.setItem('fusion_provider','local_rules');});
 await operation('fusion-script',()=>page.locator('[data-local="project-step1-next"]').click(),idle);
 await page.waitForSelector('[data-local="project-tts"]');
 await operation('fusion-tts',()=>page.locator('[data-local="project-tts"]').click(),idle);
 await operation('fusion-board',()=>page.locator('[data-local="project-step2-next"]').click(),idle);
 await go('videoSearch');await page.locator('#ref-query').fill('验收 AI 教程');await page.locator('#ref-form [type=submit]').click();
 await page.waitForFunction(()=>!document.querySelector('#ref-results')?.hasAttribute('aria-busy')&&!document.querySelector('#ref-feedback')?.textContent);
 await page.locator('[data-ref=analysis]').first().click();await page.waitForSelector('.ref-sound form',{state:'attached'});
 await page.locator('.ref-sound').evaluate(n=>n.open=true);await page.locator('.ref-sound input[type=file]').setInputFiles(video);await page.locator('.ref-sound [name=same_edition]').check();
 await operation('reference-sound',()=>page.locator('[data-ref=sound]').click(),idle);
 await page.locator('[data-ref="api-search-collect"]').click();await page.waitForSelector('.ref-api-dialog');
 await page.locator('.ref-api-dialog [name=keyword]').fill('验收 AI 教程');
 await operation('reference-api',()=>page.locator('.ref-api-dialog [type=submit]').click(),idle);
 await page.locator('.ref-api-dialog [data-close]').click();
 await go('news');await page.waitForSelector('.news-workspace');
 await operation('news-sources',()=>page.locator('[data-news-action=collect-group]').click(),()=>page.waitForSelector('.news-workspace[aria-busy=false]'));
 await go('motion');await page.waitForSelector('[data-local=measure]');await page.locator('[data-local=measure]').click();
 await page.locator('#modal [name=file]').setInputFiles(video);await page.locator('#modal [name=source]').fill('隔离合成测试视频，自有画面');await page.locator('#modal [name=confirm]').check();
 await operation('motion-frames',()=>page.locator('#modal [type=submit]').click(),()=>page.waitForSelector('#modal:not([open])',{state:'attached'}));
 await page.evaluate(()=>{
  const slot=document.createElement('div');slot.id='ops-default-progress-slot';document.querySelector('#workspace').prepend(slot);
  window.remountResult=ProgressUI.run({title:'容器重绘恢复验收',target:slot,task:async ctx=>{
   ctx.clientAdvance({stageIndex:0,pct:20,detail:'校验重绘前容器'});
   await new Promise(resolve=>setTimeout(resolve,1600));
   ctx.clientAdvance({stageIndex:1,pct:70,detail:'校验恢复后容器'});
   await new Promise(resolve=>setTimeout(resolve,800));
  }});
  slot.remove();const replacement=document.createElement('div');replacement.className='fusion-progress-slot';document.querySelector('#workspace').prepend(replacement);
 });
 await page.waitForSelector('.fusion-progress-slot .ops-progress-card[data-state=running]');
 await page.waitForFunction(()=>document.querySelector('.fusion-progress-slot [data-ops-elapsed]')?.textContent==='00:01');
 await page.evaluate(()=>window.remountResult);
 assert.equal(await page.locator('#ops-progress-layer').count(),0);
 await page.evaluate(()=>ProgressUI.run({title:'失败回执验收',task:async()=>{throw Error('隔离验收预期错误');}}).catch(()=>{}));
 assert.match(await page.locator('.ops-progress-failed').first().innerText(),/隔离验收预期错误/);
 report.remount_and_failure=true;
 assert.deepEqual(errors,[]);assert.deepEqual(await page.evaluate(()=>window.cspEvidence),[]);
 const spans=headers.filter(r=>r.span&&r.url.endsWith('/api/ops/fusion'));
 assert(spans.some(r=>r.span.startsWith('0,48'))&&spans.some(r=>r.span.startsWith('48,100')),'缺少连续区间请求头');
 report.headers=headers;report.errors=errors;report.passed=true;
}catch(error){report.passed=false;report.error=error.stack;report.errors=errors;await page.screenshot({path:path.join(output,'failure.png')}).catch(()=>{});process.exitCode=1;}
finally{await writeFile(path.join(output,'unified-browser.json'),JSON.stringify(report,null,2));console.log(JSON.stringify(report,null,2));await browser.close();}
