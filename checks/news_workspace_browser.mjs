// Real Chrome acceptance. Run only against a disposable /tmp SQLite service.
// node checks/news_workspace_browser.mjs http://127.0.0.1:18761 /tmp/news-gov-upgrade-20261210
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {mkdtemp,mkdir,rm,writeFile} from 'node:fs/promises';
import {setTimeout as sleep} from 'node:timers/promises';
import os from 'node:os';
import path from 'node:path';

const [base,output]=process.argv.slice(2),origin=new URL(base);
assert(origin.hostname==='127.0.0.1'&&origin.protocol==='http:'&&origin.port!=='18746','禁止在正式服务写入验收');
assert(output?.startsWith('/tmp/')||output?.startsWith('/private/tmp/'),'截图目录必须隔离到 /tmp');
await mkdir(output,{recursive:true});
const temp=await mkdtemp(path.join(os.tmpdir(),'news-chrome-'));
const chrome=process.env.CHROME_BIN||'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const browser=spawn(chrome,['--headless=new','--remote-debugging-pipe','--no-first-run','--disable-sync','--disable-extensions','--disable-background-networking','--no-default-browser-check','--no-proxy-server','--user-data-dir='+temp,'about:blank'],{stdio:['ignore','ignore','ignore','pipe','pipe']});
let id=0,buffer='',session;const pending=new Map(),errors=[],report={checks:[],screenshots:[]};
const exited=new Promise(resolve=>browser.once('close',resolve));
browser.stdio[4].setEncoding('utf8');browser.stdio[4].on('data',chunk=>{buffer+=chunk;let pos;while((pos=buffer.indexOf('\0'))>=0){const msg=JSON.parse(buffer.slice(0,pos));buffer=buffer.slice(pos+1);const p=pending.get(msg.id);if(p){pending.delete(msg.id);clearTimeout(p.timer);msg.error?p.reject(new Error(msg.error.message)):p.resolve(msg.result);}if(msg.method==='Runtime.exceptionThrown')errors.push(msg.params.exceptionDetails.exception?.description||msg.params.exceptionDetails.text);}});
function send(method,params={},sessionId){return new Promise((resolve,reject)=>{const key=++id;const timer=setTimeout(()=>{pending.delete(key);reject(Error('CDP timeout '+method));},45000);pending.set(key,{resolve,reject,timer});browser.stdio[3].write(JSON.stringify({id:key,method,params,sessionId})+'\0');});}
const tab=(method,params={})=>send(method,params,session);
async function run(fn,...args){const r=await tab('Runtime.evaluate',{expression:'('+fn.toString()+')(...'+JSON.stringify(args)+')',returnByValue:true,awaitPromise:true,userGesture:true});if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text);return r.result.value;}
async function until(label,fn,ms=30000){const start=Date.now();while(Date.now()-start<ms){if(await fn())return;await sleep(100);}throw Error(label+' timeout '+await run(()=>document.querySelector('#workspace')?.textContent.slice(-600)));}
const ready=s=>until(s,()=>run(s=>!!document.querySelector(s),s));
async function click(s){await ready(s);assert(await run(s=>{const e=document.querySelector(s);if(e.disabled)return false;e.click();return true;},s),'disabled '+s);}
async function capture(name,width,theme){
  await tab('Emulation.setDeviceMetricsOverride',{width,height:1050,deviceScaleFactor:1,mobile:width<700});
  await run((theme,reader)=>{if(document.documentElement.dataset.theme!==theme)document.querySelector('#ops-theme').click();document.querySelector('#toast').hidden=true;if(reader)document.querySelector('.news-detail')?.scrollIntoView({block:'start'});else window.scrollTo(0,0);},theme,name.includes('reader'));await sleep(150);
  const size=await run(()=>({width:innerWidth,scroll:document.documentElement.scrollWidth}));assert(size.scroll<=size.width,JSON.stringify(size));
  const shot=await tab('Page.captureScreenshot',{format:'png'});const file=path.join(output,name+'.png');await writeFile(file,Buffer.from(shot.data,'base64'));report.screenshots.push({file,...size,theme});
}
try{
 const target=await send('Target.createTarget',{url:'about:blank'});session=(await send('Target.attachToTarget',{targetId:target.targetId,flatten:true})).sessionId;
 await tab('Runtime.enable');await tab('Page.enable');await tab('Emulation.setDeviceMetricsOverride',{width:1440,height:1050,deviceScaleFactor:1,mobile:false});
 await tab('Page.navigate',{url:origin.href+'#news'});await ready('.news-workspace');
 if(process.argv.includes('--screens-only')){
   await click('.news-title');await ready('.news-reader-body');
   for(const width of [1440,390])for(const theme of ['light','dark']){await capture(`news-${width}-${theme}`,width,theme);await capture(`news-reader-${width}-${theme}`,width,theme);}
   await click('#ops-subviews a[href="#industries"]');await ready('.news-scene-cards');await click('.news-title');
   for(const width of [1440,390])for(const theme of ['light','dark']){await capture(`industries-${width}-${theme}`,width,theme);await capture(`industries-reader-${width}-${theme}`,width,theme);}
   await writeFile(path.join(output,'reader-screenshots.json'),JSON.stringify(report,null,2));
 }else{
 assert.equal(await run(()=>document.querySelector('#workspace h1').textContent),'官方与行业资讯');
 const groups=await run(()=>[...document.querySelectorAll('.news-groups button')].map(b=>b.dataset.id));assert.equal(groups.length,5);
 for(const group of groups){await click('[data-news-action="group"][data-id="'+group+'"]');assert.equal(await run(()=>document.querySelector('.news-groups [aria-pressed=true]').dataset.id),group);}
 report.checks.push({name:'五大分类切换',groups});
 await click('[data-news-action="group"][data-id="yunnan_policy"]');
 await click('.news-title');await ready('.news-reader-body');
 const article=await run(()=>JSON.parse(document.querySelector('.news-save-zone [data-reference-save]').dataset.referenceSave));
 assert.equal(await run(()=>location.hash),'#news');assert.equal(article.carrier_type,'article');
 await click('.news-save-zone [data-reference-save]');await until('手动保存徽章',()=>run(()=>!!document.querySelector('.news-reader-body .news-saved')));
 const saved=await run(async id=>{const [m,b]=await Promise.all([api('references/manual'),api('references/boxes')]);return {manual:m.items.some(v=>v.content_id===id),hotspot:b.hotspot.some(v=>v.content_id===id)};},article.content_id);
 assert.deepEqual(saved,{manual:true,hotspot:true});report.checks.push({name:'页内预览与一键归集',content_id:article.content_id,...saved});
 await click('[data-news-action="collect"][data-id="yunnan_gov_news"]');
 await until('同步采集加载',()=>run(()=>document.querySelector('.news-workspace')?.getAttribute('aria-busy')==='true'));
 assert.equal(await run(()=>location.hash),'#news');
 await until('同步采集完成',()=>run(()=>document.querySelector('.news-workspace')?.getAttribute('aria-busy')==='false'),60000);
 assert.equal(await run(()=>location.hash),'#news');
 report.checks.push({name:'原地同步采集无任务跳转',message:await run(()=>document.querySelector('.news-feedback').textContent)});
 // Select the actual historical education bureau article to verify dynamic enrichment.
 await run(async()=>{const d=await api('web-intelligence');const a=d.items.find(a=>a.source_id==='kunming_gov');if(a){const b=[...document.querySelectorAll('.news-title')].find(b=>b.dataset.id===a.content_id);b?.click();}});
 await ready('.news-reader-body');
 await click('[data-news-action="excerpt"]');await until('按需摘要完成',()=>run(()=>document.querySelector('.news-workspace')?.getAttribute('aria-busy')==='false'),45000);
 report.checks.push({name:'按需摘要与官网独立外链',status:await run(()=>document.querySelector('.news-read-status')?.textContent),external:await run(()=>document.querySelector('.news-reader-actions a')?.href)});
 await capture('news-1440-light',1440,'light');await capture('news-1440-dark',1440,'dark');await capture('news-390-light',390,'light');await capture('news-390-dark',390,'dark');
 await click('#ops-subviews a[href="#industries"]');await ready('.news-scene-cards');
 await click('[data-news-action="group"][data-id=""]');assert.equal(await run(()=>document.querySelectorAll('.news-scene-cards button').length),6);
 await click('.news-scene-cards button');await ready('.news-title');await click('.news-title');await ready('.news-reader-body');
 await click('.news-save-zone [data-reference-save]');await until('分类看板归集',()=>run(()=>!!document.querySelector('.news-reader-body .news-saved')));
 report.checks.push({name:'五来源六场景统计、分类清单与归集'});
 await capture('industries-1440-light',1440,'light');await capture('industries-1440-dark',1440,'dark');await capture('industries-390-light',390,'light');await capture('industries-390-dark',390,'dark');
 await click('#ops-subviews a[href="#news"]');await ready('#news-query');
 await run(()=>{const e=document.querySelector('#news-query');e.value='云南 人工智能';e.dispatchEvent(new Event('input',{bubbles:true}));});
 assert((await run(()=>document.querySelector('#news-baidu').href)).includes('word='+encodeURIComponent('云南 人工智能')));
 // Search is a real free request. Blocked sources are a legitimate truthful result.
 await run(()=>document.querySelector('#news-search-form').requestSubmit());
 await until('实时新闻搜索',()=>run(()=>document.querySelector('.news-workspace')?.getAttribute('aria-busy')==='false'),60000);
 report.checks.push({name:'Google/Bing 实时检索与百度直达',message:await run(()=>document.querySelector('.news-feedback').textContent)});
 assert.deepEqual(errors,[]);report.passed=true;
 await writeFile(path.join(output,'news-browser-report.json'),JSON.stringify(report,null,2));console.log(JSON.stringify(report,null,2));
 }
}catch(e){report.passed=false;report.error=e.stack;report.errors=errors;await writeFile(path.join(output,'news-browser-report.json'),JSON.stringify(report,null,2));console.error(e);process.exitCode=1;}
finally{browser.kill('SIGTERM');await Promise.race([exited,sleep(1500)]);if(browser.exitCode===null)browser.kill('SIGKILL');await exited;for(const p of pending.values())clearTimeout(p.timer);await rm(temp,{recursive:true,force:true,maxRetries:3});}
