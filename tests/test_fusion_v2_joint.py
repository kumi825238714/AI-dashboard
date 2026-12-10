"""A → B acceptance: isolated fixtures, injected model transport, real Chrome/TTS/FFmpeg."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest
import zipfile
from unittest.mock import patch

from intelligence import fusion_media, jobs, ops_fusion, reference_codex, reference_quant, reference_watch, store
from tests import test_reference_quant_pool as pool, test_fusion_v2_director as director
from tests.test_reference_vision import transport


class FusionJointTest(unittest.TestCase):
    def test_collection_to_director_media_and_downloads_in_real_chrome(self):
        fixture=pool.QuantPoolTest()
        fixture.setUpClass()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.server.local_role='admin'
        db=fixture.db
        with db.tx() as c:
            c.execute("UPDATE raw_content SET body=json_set(body,'$.duration_seconds',10)")
            task=jobs.create(c,'import',dict(platform='webintel',source_url='https://example.test/fusion-joint-news',
                observed_at=store.stamp()-10,provenance='隔离联合验收资讯夹具，非真实新闻',records=[dict(
                    url='https://example.test/fusion-joint-news',title='AI 检索课堂资讯（隔离测试）',
                    description='面向 AI 初学者，使用自有文档核对 RAG 检索来源。')]))
        self.assertEqual(jobs.run_one(db),task)
        with db.connect() as c:
            article=c.execute("SELECT id FROM raw_content WHERE platform='webintel'").fetchone()[0]
        frames=fixture.frames([color for color in ('blue','orange','white','black','green') for _ in range(4)])
        with patch.object(reference_codex,'ready',return_value=True):
            reference_watch.start(db,dict(content_id=fixture.cid,snapshot_id=fixture.sid,provider='codex',
                authorized=True,approve_calls=1),send=lambda *args,**kwargs:dict(state='success',duration=10,frames=frames),
                transport=transport,background=False)
        with db.connect() as c:
            quant=reference_quant.profile(c,fixture.cid,fixture.sid)
        self.assertEqual(len(quant['palette_hex']),5)
        self.assertGreater(quant['cut_count'],0)
        fixture.call('references/manual',dict(action='save',content_id=article,manual=True,boxes=['hotspot']))
        calls=[]

        def model_reply(body):
            payload=json.loads(body['messages'][1]['content'])
            calls.append(payload)
            if payload['action']=='ai_compose_project':
                return director.response(director.BRIEF)
            self.assertEqual(payload['action'],'ai_generate_script')
            return director.response(dict(shots=[director.shot(1,0,3000),director.shot(2,3000,10000),
                director.shot(3,10000,15000)],quality_check=director.QUALITY))

        node=shutil.which('node')
        chrome=Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
        module=Path('/Users/kumi/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright')
        self.assertTrue(node and chrome.is_file() and module.is_dir(),'联合验收需要真实 Chrome 和 Playwright')
        self.assertTrue(fusion_media.voices(),'联合验收需要本机中文 TTS')
        script=fixture.directory/'joint.cjs'
        script.write_text(BROWSER,encoding='utf-8')
        with patch.object(reference_codex,'ready',return_value=True), patch.object(reference_codex,'run',side_effect=model_reply):
            result=subprocess.run([node,str(script),str(module),str(chrome),fixture.origin,article,
                str(fixture.directory)],capture_output=True,text=True,timeout=240)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        report=json.loads(result.stdout)
        self.assertEqual(report['errors'],[])
        self.assertEqual(len(calls),2)
        for payload in calls:
            refs=payload['input']['references']
            self.assertEqual(set(refs),{'hotspot','motion','structure','style'})
            self.assertEqual(refs['style']['extracted']['quant_style']['palette_hex'],quant['palette_hex'])
            self.assertEqual(refs['motion']['extracted']['quant_motion']['cut_timestamps'],quant['cut_timestamps'])
            self.assertEqual(refs['hotspot']['content_id'],article)
        with db.connect() as c:
            project=ops_fusion._detail(c,report['project_id'])
            self.assertEqual(c.execute('SELECT count(*) FROM ops_original_project').fetchone()[0],2)
        self.assertEqual(project['brief']['generator'],'llm')
        self.assertEqual(project['script']['generator'],'llm')
        self.assertTrue(all(s['timing']['method']=='local_tts' and s['timing']['measured_ms']>0
                            for s in project['script']['shots']))
        self.assertEqual(project['storyboard']['status'],'approved')
        self.assertEqual(project['references']['hotspot']['carrier_type'],'article')
        self.assertTrue(project['artifacts']['animatic']['has_tts'])
        for filename in report['downloads']:
            with zipfile.ZipFile(fixture.directory/filename) as archive:
                self.assertIsNone(archive.testzip())
                draft=json.loads(archive.read('draft_content.json'))
                self.assertEqual(draft,json.loads(archive.read('draft_info.json')))
                self.assertIn('install_draft.py',archive.namelist())
                self.assertEqual(draft['duration'],15000000)
                self.assertEqual([t['type'] for t in draft['tracks']],['video','text','text','audio'])
        print('FUSION_JOINT_BROWSER '+json.dumps(report,ensure_ascii=False))


BROWSER=r'''
const assert=require('node:assert/strict');
const {chromium}=require(process.argv[2]);
(async()=>{
 const browser=await chromium.launch({executablePath:process.argv[3],headless:true,args:[
  '--disable-background-networking','--no-first-run','--no-proxy-server',
  '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1']});
 const [base,cid,folder]=process.argv.slice(4),errors=[],requests=[],metrics=[],downloads=[];
 const page=await browser.newPage({viewport:{width:1440,height:950},acceptDownloads:true});
 page.setDefaultTimeout(30000);
 page.on('pageerror',e=>errors.push(e.message));
 page.on('console',m=>{if(m.type()==='error')errors.push(m.text());});
 page.on('request',r=>{if(r.method()==='POST')requests.push({url:r.url(),body:r.postDataJSON()});});
 await page.addInitScript(()=>{window.cspErrors=[];document.addEventListener('securitypolicyviolation',e=>window.cspErrors.push(e.violatedDirective));});
 const action=a=>page.locator('[data-local="'+a+'"]');
 async function check(label){
  for(const width of [1440,390]){
   await page.setViewportSize({width,height:950});
   const m=await page.evaluate(()=>({overflow:document.documentElement.scrollWidth>innerWidth,
    dialogOverflow:[...document.querySelectorAll('dialog[open]')].some(d=>d.scrollWidth>d.clientWidth+1),
    csp:window.cspErrors,inline:document.querySelectorAll('[style]').length}));
   assert.deepEqual(m,{overflow:false,dialogOverflow:false,csp:[],inline:0},label+' '+width);
   metrics.push({label,width,...m});
  }
 }
 async function create(title,auto){
  await page.evaluate(async({cid})=>ReferenceShelves.openSaveModal({content_id:cid,boxes:['hotspot'],destination:'new_project'}),{cid});
  await page.locator('.ref-save-form [name=new_title]').fill(title);
  await page.locator('.ref-save-form [name=duration_seconds]').selectOption('15');
  await page.locator('.ref-save-form [name=auto_fill]').setChecked(auto);
  await check('new-project-dialog-'+auto);
  await page.locator('.ref-save-form [type=submit]').click();
  await page.waitForFunction(t=>document.querySelector('.original-detail h2')?.textContent===t,title);
  assert.equal(await page.evaluate(()=>sessionStorage.getItem('open_original_project_id')),null);
  return page.locator('.original-card.is-selected [data-local=project-open]').getAttribute('data-key');
 }
 async function project(id){return page.evaluate(async id=>(await api('ops/fusion?project_id='+id)).project,id);}
 async function cards(p){
  assert.equal(await page.locator('.original-slot').count(),4);
  for(const [key,ref] of Object.entries(p.references)){
   const card=page.locator('.original-slot-'+key);
   assert.equal(await card.locator('.original-slot-source a').getAttribute('href'),ref.original_url);
   assert.equal(JSON.parse(await card.locator('details pre').textContent()).source_hash,ref.source_hash);
   assert.equal(await card.locator('[data-fusion-quant='+key+']').count(),1);
  }
  const colors=await page.locator('.original-slot-style svg rect').evaluateAll(xs=>xs.map(x=>x.getAttribute('fill')));
  assert.deepEqual(colors,p.references.style.extracted.quant_style.palette_hex.map(c=>c.hex));
  assert.equal(colors.length,5);assert(colors.every(c=>/^#[a-f\d]{6}$/i.test(c)));
  assert((await page.locator('[data-fusion-quant=motion]').innerText()).includes(p.references.motion.extracted.quant_motion.cadence_label));
  assert((await page.locator('[data-fusion-quant=hotspot]').innerText()).includes(p.references.hotspot.extracted.buyer_modeling.buyer_pain));
  await check('four-reference-cards');
 }
 async function clickMutation(button,apiAction,dialog=false,note){
  const response=page.waitForResponse(r=>r.url()===base+'/api/ops/fusion'&&r.request().method()==='POST'&&r.request().postDataJSON()?.action===apiAction,{timeout:120000});
  await action(button).click();
  if(dialog){if(note)await page.locator('#modal [name=note]').fill(note);await page.locator('#modal button[type=submit]').click();}
  const r=await response;assert.equal(r.status(),200,await r.text());
  const body=await r.json();assert(!body.fallback,JSON.stringify(body));
  if(dialog)await page.locator('#modal').waitFor({state:'hidden'});
  await page.waitForFunction(()=>!document.querySelector('[data-local][disabled]'));
  return body;
 }
 try{
  await page.goto(base+'/#hotspotReference');
  await page.locator('[data-reference-shelf=hotspot]').waitFor();
  const first=await create('联合验收 · 自动配方',true);
  await cards(await project(first));
  // Full projects make no auto-fill request.
  let before=requests.filter(r=>r.url.endsWith('/references/auto-fill')).length;
  await action('project-auto-fill').click();
  await page.waitForFunction(()=>document.querySelector('#toast')?.textContent==='四个参考框均已绑定，无需补齐');
  assert.equal(requests.filter(r=>r.url.endsWith('/references/auto-fill')).length,before);
  // Already on #fusion: this second modal must switch detail immediately via the event.
  const id=await create('联合验收 · 热点起步',false);
  const initial=await project(id);assert.deepEqual(Object.keys(initial.references),['hotspot']);
  await clickMutation('project-auto-fill','bind_references');
  await page.locator('.original-slot-style svg rect').first().waitFor();
  const p=await project(id);await cards(p);
  assert.deepEqual(p.references.hotspot,initial.references.hotspot);
  const filled=requests.filter(r=>r.url.endsWith('/references/auto-fill')).at(-1).body;
  assert.deepEqual(filled,{project_id:id,slots:['motion','structure','style'],duration_seconds:15,
    content_id:initial.references.hotspot.content_id,snapshot_id:initial.references.hotspot.snapshot_id});
  await clickMutation('project-compose','ai_compose_project',true);
  await page.locator('.fusion-hooks').waitFor();await check('v2-brief');
  await page.getByRole('tab',{name:'逐镜脚本与历史版本',exact:true}).click();
  await clickMutation('project-script-generate','ai_generate_script',true);
  await action('project-tts').waitFor();await check('v2-script');
  await clickMutation('project-tts','measure_project_tts');
  await page.locator('audio').waitFor();
  await page.locator('audio').evaluate(el=>el.play());await page.locator('audio').evaluate(el=>el.pause());
  await check('tts-audio');
  await page.getByRole('tab',{name:'分镜审核',exact:true}).click();
  await clickMutation('project-board-build','review_project_storyboard',true);
  await action('project-approve').waitFor();
  await clickMutation('project-approve','review_project_storyboard',true,'隔离联合验收：核对原创画面与口播');
  await check('approved-storyboard');
  await page.getByRole('tab',{name:'下游交付导出',exact:true}).click();
  await clickMutation('project-animatic','render_project_animatic');
  await page.locator('video').waitFor();
  await clickMutation('project-jianying','export_jianying_bundle');
  await page.locator('a.fusion-download').waitFor();
  for(const width of [1440,390]){
   await page.setViewportSize({width,height:950});
   for(const kind of ['audio','video']){
    await page.locator(kind).evaluate(el=>el.play());
    await page.waitForFunction(k=>document.querySelector(k).readyState>=2,kind);
    await page.locator(kind).evaluate(el=>el.pause());
   }
   const download=page.waitForEvent('download');await page.locator('a.fusion-download').click();
   const file=await download,name='jianying-'+width+'.zip';await file.saveAs(folder+'/'+name);assert.equal(await file.failure(),null);downloads.push(name);
   await action('project-teleprompter').click();
   await page.locator('.fusion-teleprompter').waitFor();
   await page.waitForFunction(()=>document.fullscreenElement===document.documentElement);
   await page.locator('[data-tele=size]').selectOption('xl');await page.locator('[data-tele=mirror]').click();
   await page.locator('[data-tele=start]').click();
   await page.waitForFunction(()=>document.querySelector('.teleprompter-countdown')?.textContent==='录制中');
   const m=await page.evaluate(()=>({width:innerWidth,overflow:document.documentElement.scrollWidth>innerWidth,
      dialogOverflow:document.querySelector('.fusion-teleprompter').scrollWidth>document.querySelector('.fusion-teleprompter').clientWidth+1,csp:window.cspErrors}));
   assert(!m.overflow&&!m.dialogOverflow&&!m.csp.length,JSON.stringify(m));metrics.push({label:'fullscreen-teleprompter',...m});
   await page.locator('[data-tele=close]').click();await page.waitForFunction(()=>!document.fullscreenElement);
  }
  await check('media-delivery');assert.deepEqual(errors,[]);
  console.log(JSON.stringify({passed:true,project_id:id,projects:2,model:'injected transport',tts:'real local Chinese voice',downloads,metrics,errors}));
 }catch(e){console.error((await page.locator('body').innerText()).slice(-12000));console.error(JSON.stringify({errors,requests}));await page.screenshot({path:folder+'/joint-failure.png'});throw e;}
 finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
'''
