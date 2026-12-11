"""Request estimates and preflight consent in real Chrome on an isolated LocalServer."""
import json
from pathlib import Path
from intelligence.runtime_paths import node_binary
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

from intelligence import catalog, jobs, materials, reference_local, reference_schedule, reference_watch, service, store
from tests.test_guest_lists import CHROME


class ReferenceCallsUXTest(unittest.TestCase):
    def test_new_workspace_call_default_keeps_dollar_caps(self):
        self.assertEqual(catalog.DEFAULT_SETTINGS['daily_model_calls'], 120)
        self.assertEqual(catalog.DEFAULT_SETTINGS['daily_model_usd'], 1.0)
        self.assertEqual(catalog.DEFAULT_SETTINGS['datax_daily_usd'], 0.30)
        self.assertEqual(catalog.DEFAULT_SETTINGS['datax_max_call_usd'], 0.02)
        with tempfile.TemporaryDirectory(prefix='reference-calls-') as tmp:
            db = store.Store(Path(tmp) / 'isolated.sqlite')
            with db.connect() as c:
                c.executescript(reference_watch.SCHEMA)
                limits = reference_watch.limits(c)
                self.assertEqual(limits['codex_remaining'], 120)
                self.assertEqual(limits['remaining'], 8)
                self.assertEqual(limits['reserve_usd_per_call'], 0.12)

    @unittest.skipUnless(Path(CHROME).is_file() and node_binary(), '需要 Chrome 和 Node')
    def test_real_browser_prefill_preflight_provider_and_local_metadata(self):
        with tempfile.TemporaryDirectory(prefix='reference-calls-', dir='/tmp') as tmp:
            folder = Path(tmp)
            db = store.Store(folder / 'isolated.sqlite')
            rows = [dict(bvid=f'BV{i:010d}', title=title, duration=duration,
                         pubdate=int(store.stamp() - 60),
                         stat=dict(like=1000, reply=80, favorite=800, share=300))
                    for i, (title, duration) in enumerate([
                        ('AI 教程：已知片长', 102), ('AI 教程：未知片长', None),
                        ('AI 教程：十分钟', 600), ('AI 教程：短片', 2)])]
            result = jobs.run_free(db, 'collect', dict(platform='bilibili', scope='keyword', query='AI'),
                                   fetch=lambda _: dict(code=0, data=dict(result=rows)))
            self.assertEqual(result['count'], 4)
            with db.tx() as c:
                c.executescript(reference_schedule.SCHEMA)
                c.execute("UPDATE reference_schedule SET query='AI',enabled=0,next_at=NULL")
                # A low API budget exercises provider switching; subscription calls stay available.
                cfg = store.config(c)
                cfg['daily_model_usd'] = 0.25
                c.execute('UPDATE settings SET body=?', (store.pack(cfg),))
            video = folder / 'synthetic.mp4'
            subprocess.run([materials.ffmpeg(), '-hide_banner', '-loglevel', 'error', '-f', 'lavfi',
                            '-i', 'color=c=blue:s=64x64:r=1', '-t', '101.7', '-an', '-c:v', 'libx264',
                            '-pix_fmt', 'yuv420p', '-movflags', '+faststart', str(video)],
                           capture_output=True, check=True, timeout=30)
            script = folder / 'browser.mjs'
            script.write_text(BROWSER, encoding='utf-8')
            providers = [dict(id='codex', model='gpt-6.2-astra', configured=True),
                         dict(id='kimi', model='kimi-k3.1-pro-highspeed', configured=True)]
            with patch.object(reference_local, 'status', return_value=dict(available=True, platforms=[])), \
                    patch.object(reference_watch, 'providers', return_value=providers), \
                    patch.object(reference_watch, 'start') as start:
                server = service.LocalServer(('127.0.0.1', 0), db,
                                             {role: 'isolated-' + role for role in service.ROLES},
                                             local_role='admin')
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    proc = subprocess.run([node_binary(), str(script),
                                           f'http://127.0.0.1:{server.server_port}',
                                           CHROME, str(folder / 'profile'), str(video)],
                                          capture_output=True, text=True, timeout=60)
                    self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
                    report = json.loads(proc.stdout)
                    self.assertEqual(report['known'], {'estimated': 5, 'recommended': 7, 'calls': 7})
                    self.assertEqual(report['unknown'], 10)
                    self.assertEqual(report['local'], {'estimated': 5, 'recommended': 7, 'calls': 7})
                    self.assertEqual(report['exceptions'], [])
                    self.assertEqual(report['csp'], [])
                    start.assert_not_called()
                    with db.connect() as c:
                        self.assertEqual(c.execute('SELECT count(*) FROM reference_watch').fetchone()[0], 0)
                        self.assertEqual(c.execute('SELECT count(*) FROM cost_ledger').fetchone()[0], 0)
                finally:
                    server.shutdown()
                    server.server_close()
                    thread.join(5)


BROWSER = r'''
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {setTimeout as sleep} from 'node:timers/promises';

const [origin,chromePath,profile,videoPath]=process.argv.slice(2);
assert.equal(new URL(origin).hostname,'127.0.0.1');
assert.notEqual(new URL(origin).port,'18746');
const chrome=spawn(chromePath,['--headless=new','--remote-debugging-pipe','--no-first-run',
  '--disable-background-networking','--disable-extensions','--disable-sync','--disable-component-update',
  '--user-data-dir='+profile,'about:blank'],{stdio:['ignore','ignore','ignore','pipe','pipe']});
const closed=new Promise(resolve=>chrome.once('close',resolve));
const pending=new Map(),exceptions=[],requests=[],report={};
let next=0,session,buffer='';
chrome.stdio[4].setEncoding('utf8');
chrome.stdio[4].on('data',part=>{
  buffer+=part;let end;
  while((end=buffer.indexOf('\0'))>=0){
    const message=JSON.parse(buffer.slice(0,end));buffer=buffer.slice(end+1);
    const job=pending.get(message.id);
    if(job){pending.delete(message.id);clearTimeout(job.timer);message.error?job.reject(Error(message.error.message)):job.resolve(message.result);}
    if(message.method==='Runtime.exceptionThrown')exceptions.push(message.params.exceptionDetails.exception?.description||message.params.exceptionDetails.text);
    if(message.method==='Network.requestWillBeSent')requests.push(message.params.request.url);
  }
});
function send(method,params={},sessionId){
  return new Promise((resolve,reject)=>{
    const id=++next,timer=setTimeout(()=>{pending.delete(id);reject(Error('CDP timeout: '+method));},15000);
    pending.set(id,{resolve,reject,timer});chrome.stdio[3].write(JSON.stringify({id,method,params,sessionId})+'\0');
  });
}
const tab=(method,params)=>send(method,params,session);
async function run(fn,...args){
  const result=await tab('Runtime.evaluate',{expression:'('+fn.toString()+')(...'+JSON.stringify(args)+')',
    awaitPromise:true,returnByValue:true,userGesture:true});
  if(result.exceptionDetails)throw Error(result.exceptionDetails.exception?.description||result.exceptionDetails.text);
  return result.result.value;
}
async function until(label,fn){
  const start=Date.now();while(Date.now()-start<15000){if(await fn())return;await sleep(30);}
  throw Error(label+' timeout: '+await run(()=>document.body.innerText));
}
const click=selector=>run(s=>{const el=document.querySelector(s);assertElement(el,s);el.click();
  function assertElement(el,s){if(!el||el.disabled)throw Error('Unavailable: '+s);}},selector);
const set=(selector,value)=>run((s,v)=>{const el=document.querySelector(s);el.value=v;
  el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}));},selector,value);
const info=selector=>run(s=>{const calls=document.querySelector(s).elements.calls;
  return {estimated:Number(calls.dataset.estimated),recommended:Number(calls.dataset.recommended),calls:calls.valueAsNumber};},selector);
const disabled=selector=>run(s=>document.querySelector(s+' [type="submit"]').disabled,selector);
const approve=async selector=>{await click(selector+' [name="rights"]');await click(selector+' [name="paid"]');};
const form='[data-calls-case="known"] .ref-consent:not(.ref-file-consent)';
const unknown='[data-calls-case="unknown"] .ref-consent:not(.ref-file-consent)';
const local='[data-calls-case="short"] .ref-file-consent';
try{
  const target=await send('Target.createTarget',{url:'about:blank'});
  session=(await send('Target.attachToTarget',{targetId:target.targetId,flatten:true})).sessionId;
  await Promise.all([tab('Runtime.enable'),tab('Page.enable'),tab('Network.enable'),tab('DOM.enable')]);
  await tab('Page.addScriptToEvaluateOnNewDocument',{source:`
    window.cspViolations=[];window.activeObjectURLs=new Set();
    addEventListener('securitypolicyviolation',e=>cspViolations.push(e.violatedDirective));
    const create=URL.createObjectURL.bind(URL),revoke=URL.revokeObjectURL.bind(URL);
    URL.createObjectURL=value=>{const url=create(value);activeObjectURLs.add(url);return url;};
    URL.revokeObjectURL=url=>{activeObjectURLs.delete(url);revoke(url);};
  `});
  await tab('Page.navigate',{url:origin+'/#videoSearch'});
  await until('four seeded videos',()=>run(()=>document.querySelectorAll('.ref-result').length===4));
  await run(()=>{
    for(const row of document.querySelectorAll('.ref-result')){
      row.dataset.callsCase=row.textContent.includes('已知片长')?'known':row.textContent.includes('未知片长')?'unknown':
        row.textContent.includes('十分钟')?'long':'short';
    }
  });
  for(const name of ['known','unknown','long','short']){
    await click('[data-calls-case="'+name+'"] [data-ref="analysis"]');
    await until(name+' consent',()=>run(n=>!!document.querySelector('[data-calls-case="'+n+'"] .ref-consent'),name));
  }
  report.known=await info(form);
  assert.deepEqual(report.known,{estimated:5,recommended:7,calls:7});
  assert.equal(await run(s=>document.querySelector(s+' [name="calls"]').getAttribute('value'),form),'7');
  assert((await run(s=>document.querySelector(s+' [data-ref-estimate]').textContent,form)).includes('1:42'));
  await approve(form);assert.equal(await disabled(form),false,'prefill is ready without typing');

  await set(form+' [name="calls"]','2');
  assert.equal(await disabled(form),true);
  assert((await run(s=>document.querySelector(s+' .ref-message').textContent,form)).includes('请将本片请求上限设为 5 次以上'));
  await approve(form);assert.equal(await disabled(form),true,'confirmations cannot bypass estimate');
  await run(s=>document.querySelector(s).requestSubmit(),form);
  await sleep(100);
  assert(!requests.some(url=>url.includes('/api/references/watch')),'no watching before preflight passes');

  await set(form+' [name="calls"]','7');await approve(form);assert.equal(await disabled(form),false);
  assert.equal(await run(s=>document.querySelector(s+' .ref-message').textContent,form),'');
  await set(form+' [name="provider"]','kimi');
  assert.equal((await info(form)).calls,2);
  assert.equal(await run(s=>document.querySelector(s+' [name="calls"]').max,form),'2');
  assert.equal(await run(s=>document.querySelector(s+' [data-ref-quota]').hidden,form),false);
  assert((await run(s=>document.querySelector(s+' [data-ref-quota]').textContent,form)).includes('（2 次）'));
  await approve(form);assert.equal(await disabled(form),true);
  await set(form+' [name="provider"]','codex');
  assert.equal((await info(form)).calls,7);
  assert.equal(await run(s=>document.querySelector(s+' [data-ref-quota]').hidden,form),true);
  await approve(form);assert.equal(await disabled(form),false);

  report.unknown=(await info(unknown)).calls;assert.equal(report.unknown,10);
  assert((await run(s=>document.querySelector(s+' [data-ref-estimate]').textContent,unknown)).includes('未取得预设片长'));
  await approve(unknown);assert.equal(await disabled(unknown),false);
  const long=await info('[data-calls-case="long"] .ref-consent');
  assert.deepEqual(long,{estimated:12,recommended:14,calls:14},'adaptive two-second sampling');

  assert.deepEqual(await info(local),{estimated:1,recommended:2,calls:2});
  const doc=await tab('DOM.getDocument',{depth:-1});
  const input=await tab('DOM.querySelector',{nodeId:doc.root.nodeId,selector:local+' [name="file"]'});
  await tab('DOM.setFileInputFiles',{nodeId:input.nodeId,files:[videoPath]});
  await until('real local metadata',async()=> (await info(local)).estimated===5);
  report.local=await info(local);assert.deepEqual(report.local,{estimated:5,recommended:7,calls:7});
  assert.equal(await run(()=>activeObjectURLs.size),0,'object URL is revoked after metadata');
  await approve(local);assert.equal(await disabled(local),false);
  await set(local+' [name="calls"]','2');assert.equal(await disabled(local),true);
  // Invalid media keeps the recommendation and releases the temporary URL.
  await run(s=>{const transfer=new DataTransfer();transfer.items.add(new File(['invalid'],'invalid.mp4'));
    const input=document.querySelector(s+' [name="file"]');input.files=transfer.files;
    input.dispatchEvent(new Event('change',{bubbles:true}));},local);
  await until('failed metadata cleanup',()=>run(()=>activeObjectURLs.size===0));
  assert.equal((await info(local)).recommended,7);
  assert.equal(await disabled(local),true);
  const unknownLocal='[data-calls-case="unknown"] .ref-file-consent';
  assert.equal((await info(unknownLocal)).calls,10);
  const other=await tab('DOM.querySelector',{nodeId:doc.root.nodeId,selector:unknownLocal+' [name="file"]'});
  await tab('DOM.setFileInputFiles',{nodeId:other.nodeId,files:[videoPath]});
  await until('unknown local metadata',async()=> (await info(unknownLocal)).estimated===5);
  assert.equal((await info(unknownLocal)).calls,7,'metadata replaces the unknown-duration recommendation');
  assert.equal((await info(unknown)).calls,10,'local metadata does not change the platform form');
  assert.equal(await run(()=>activeObjectURLs.size),0);
  assert(!requests.some(url=>url.includes('/api/references/watch')));
  report.exceptions=exceptions;report.csp=await run(()=>cspViolations);
  assert.deepEqual(report.exceptions,[]);assert.deepEqual(report.csp,[]);
  console.log(JSON.stringify(report));
}finally{
  for(const job of pending.values())clearTimeout(job.timer);
  chrome.kill();await closed;
}
'''
