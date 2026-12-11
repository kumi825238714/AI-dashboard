"""A → B acceptance: isolated fixtures, injected model transport, real Chrome/TTS/FFmpeg."""
import json
from pathlib import Path
import subprocess
import unittest
import zipfile
from unittest.mock import patch

from intelligence.runtime_paths import node_binary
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

        node=node_binary()
        chrome=Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
        module=Path.home() / '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'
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
            self.assertEqual(c.execute('SELECT count(*) FROM ops_original_project').fetchone()[0],3)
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
 await page.context().grantPermissions(['clipboard-read','clipboard-write']);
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
    csp:window.cspErrors,inline:document.querySelectorAll('[style]').length,
    raw:document.querySelectorAll('.original-detail pre').length}));
   assert.deepEqual(m,{overflow:false,dialogOverflow:false,csp:[],inline:0,raw:0},label+' '+width);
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
  assert.deepEqual(await page.getByRole('tab').allTextContents(),[
   '① 四维参考选素材 · 一键配齐','② 原创脚本选开头 · 改台词 · 听语速','③ 分镜画面看镜头 · 直接导出开拍/开剪']);
  assert.equal(await page.locator('.fusion-mode-bar,.original-view-switch').count(),0);
  for(const [key,ref] of Object.entries(p.references)){
   const card=page.locator('.original-slot-'+key);
   assert.equal(await card.locator('.original-slot-source a').getAttribute('href'),ref.original_url);
   assert.equal(await card.locator('[data-local=project-bind-slot][data-key='+key+']').count(),1);
   assert.equal(await card.locator('[data-fusion-quant='+key+']').count(),1);
  }
  assert(!/snapshot_id|source_hash|sha256|provenance|冻结快照|JSON/.test(await page.locator('.original-detail').innerText()));
  const colors=await page.locator('.original-slot-style svg rect').evaluateAll(xs=>xs.map(x=>x.getAttribute('fill')));
  assert.deepEqual(colors,p.references.style.extracted.quant_style.palette_hex.map(c=>c.hex));
  assert.equal(colors.length,5);assert(colors.every(c=>/^#[a-f\d]{6}$/i.test(c)));
  assert((await page.locator('[data-fusion-quant=motion]').innerText()).includes(p.references.motion.extracted.quant_motion.cadence_label));
  assert((await page.locator('[data-fusion-quant=hotspot]').innerText()).includes(p.references.hotspot.extracted.buyer_modeling.buyer_pain));
  await check('four-reference-cards');
 }
 async function clickMutation(button,apiAction){
  const response=page.waitForResponse(r=>r.url()===base+'/api/ops/fusion'&&r.request().method()==='POST'&&r.request().postDataJSON()?.action===apiAction,{timeout:120000});
  await action(button).click();
  const r=await response;assert.equal(r.status(),200,await r.text());
  const body=await r.json();assert(!body.fallback,JSON.stringify(body));
  await page.waitForFunction(()=>!document.querySelector('[data-local][disabled]'));
  return body;
 }
 const mutations=()=>requests.filter(r=>r.url===base+'/api/ops/fusion').map(r=>r.body);
 try{
  await page.goto(base+'/#manualLibrary');
  await page.locator('.local-page').waitFor();
  const first=await create('联合验收 · 自动配方',true);
  await cards(await project(first));
  let before=requests.filter(r=>r.url.endsWith('/references/auto-fill')).length;
  await action('project-auto-fill').click();
  await page.waitForFunction(()=>document.querySelector('#toast')?.textContent==='四个参考框均已绑定，无需补齐');
  assert.equal(requests.filter(r=>r.url.endsWith('/references/auto-fill')).length,before);
  const id=await create('联合验收 · 热点起步',false);
  const initial=await project(id);assert.deepEqual(Object.keys(initial.references),['hotspot']);
  await clickMutation('project-auto-fill','bind_references');
  await page.locator('.original-slot-style svg rect').first().waitFor();
  const p=await project(id);await cards(p);
  assert.deepEqual(p.references.hotspot,initial.references.hotspot);
  const filled=requests.filter(r=>r.url.endsWith('/references/auto-fill')).at(-1).body;
  assert.deepEqual(filled,{project_id:id,slots:['motion','structure','style'],duration_seconds:15,
    content_id:initial.references.hotspot.content_id,snapshot_id:initial.references.hotspot.snapshot_id});
  // A single free-model click composes and writes, without any confirmation dialog.
  before=mutations().length;
  await clickMutation('project-step1-next','ai_generate_script');
  await page.locator('[role=tab][data-key=script][aria-selected=true]').waitFor();
  assert.equal(await page.locator('#modal[open]').count(),0);
  const generated=mutations().slice(before);
  assert.deepEqual(generated.map(r=>r.action),['ai_compose_project','ai_generate_script']);
  assert(generated[1].revision>generated[0].revision);
  assert.notEqual(generated[0].request_id,generated[1].request_id);
  await check('one-click-script');
  await action('project-copy-script').click();
  assert((await page.evaluate(()=>navigator.clipboard.readText())).includes('花字：核对'));
  await clickMutation('project-tts','measure_project_tts');
  await page.locator('audio').waitFor();
  await page.locator('audio').evaluate(el=>el.play());await page.locator('audio').evaluate(el=>el.pause());
  assert((await page.locator('.fusion-script-list').innerText()).includes('✅ 实测'));
  await check('tts-audio');
  for(const width of [1440,390]){
   await page.setViewportSize({width,height:950});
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
  before=mutations().length;
  await clickMutation('project-step2-next','build_project_delivery');
  await page.locator('[role=tab][data-key=board][aria-selected=true]').waitFor();
  assert.equal(await page.locator('#modal[open]').count(),0);
  let chain=mutations().slice(before);
  assert.deepEqual(chain.map(r=>[r.action,r.decision||null]),[
   ['review_project_storyboard','build'],['review_project_storyboard','approve'],['build_project_delivery',null]]);
  assert.equal(chain[1].note,'创作台确认分镜');
  assert(chain.every((r,i)=>!i||r.revision>chain[i-1].revision));
  assert.equal(new Set(chain.map(r=>r.request_id)).size,3);
  await check('one-click-storyboard');
  // Saving a picture change also approves and refreshes exports automatically.
  before=mutations().length;
  await action('project-board-edit').click();
  await page.locator('#modal [name=shot_0_visual]').fill('自制检索卡正面特写，手指指向证据来源');
  await check('edit-picture-dialog');
  await page.locator('#modal button[type=submit]').click();await page.locator('#modal').waitFor({state:'hidden'});
  chain=mutations().slice(before);
  assert.deepEqual(chain.map(r=>[r.action,r.decision||null]),[
   ['review_project_storyboard','save'],['review_project_storyboard','approve'],['build_project_delivery',null]]);
  const edited=await project(id);assert(edited.delivery.current);assert.equal(edited.storyboard.status,'approved');
  await action('project-seedance-copy').click();
  await page.waitForFunction(()=>document.querySelector('#toast')?.textContent==='已复制 AI 视频提示词，可直接粘贴到即梦 Seedance');
  assert((await page.evaluate(()=>navigator.clipboard.readText())).includes('自制检索卡正面特写'));
  const checklistEvent=page.waitForEvent('download');await action('project-export-checklist').click();
  const checklist=await checklistEvent;await checklist.saveAs(folder+'/filming.txt');
  const checklistText=require('node:fs').readFileSync(folder+'/filming.txt','utf8');
  assert(checklistText.includes('镜头 1（00:00 – 00:03）'));
  assert(!/start_ms| ms |wardrobe|provenance/.test(checklistText));
  await clickMutation('project-animatic','render_project_animatic');
  await page.locator('video').waitFor();
  const automatic=page.waitForEvent('download');
  await clickMutation('project-jianying','export_jianying_bundle');
  const autoFile=await automatic;await autoFile.saveAs(folder+'/jianying-auto.zip');downloads.push('jianying-auto.zip');
  await page.locator('a.fusion-download').waitFor();
  for(const width of [1440,390]){
   await page.setViewportSize({width,height:950});
   await page.locator('video').evaluate(el=>el.play());
   await page.waitForFunction(()=>document.querySelector('video').readyState>=2);
   await page.locator('video').evaluate(el=>el.pause());
   const cdp=await page.context().newCDPSession(page),layout=await cdp.send('Page.getLayoutMetrics');
   const screenshot=await cdp.send('Page.captureScreenshot',{format:'png',captureBeyondViewport:true,
    clip:{x:0,y:0,width,height:layout.cssContentSize.height,scale:1}});
   require('node:fs').writeFileSync('/tmp/fusion-three-step-'+width+'.png',Buffer.from(screenshot.data,'base64'));
   await cdp.detach();
   const download=page.waitForEvent('download');await page.locator('a.fusion-download').click();
   const file=await download,name='jianying-'+width+'.zip';await file.saveAs(folder+'/'+name);assert.equal(await file.failure(),null);downloads.push(name);
  }
  await check('media-delivery');
  // Cached exports download immediately without adding jobs.
  before=mutations().length;
  const cached=page.waitForEvent('download');await action('project-jianying').click();await cached;
  assert.equal(mutations().length,before);
  await page.goto(base+'/#fusion?project_id='+id+'&stage=delivery');
  await page.locator('[role=tab][data-key=board][aria-selected=true]').waitFor();
  await check('legacy-delivery-route');
  await page.goto(base+'/#fusion?project_id='+id+'&stage=publish');
  await page.locator('#modal [name=provenance]').fill('隔离测试的发布数据');
  await page.locator('#modal [name=url]').fill('https://www.douyin.com/video/9876543210123456789');
  await page.locator('#modal [name=views]').fill('1200');
  await page.locator('#modal [name=likes]').fill('80');
  await page.locator('#modal [name=completion_rate]').fill('65');
  await page.locator('#modal button[type=submit]').click();await page.locator('#modal').waitFor({state:'hidden'});
  await page.goto(base+'/#fusion?project_id='+id+'&stage=publish');
  await page.locator('.fusion-publish-card').waitFor();
  assert((await page.locator('.fusion-publish-card').innerText()).includes('65%'));
  assert.equal(await page.locator('#modal pre').count(),0);
  await check('publish-dialog');await page.locator('#modal').evaluate(el=>el.close());
  await page.goto(base+'/#fusion?view=quick');
  await page.getByRole('heading',{name:'融合方案',exact:true}).waitFor();
  await page.goto(base+'/#fusion?project_id='+id);
  await page.locator('[role=tab][data-key=recipe][aria-selected=true]').waitFor();
  await action('project-new').click();
  assert.equal(await page.locator('#modal [name=duration_seconds]').inputValue(),'30');
  assert.equal(await page.locator('#modal .fusion-optional[open]').count(),0);
  await check('simple-project-dialog');
  await page.locator('#modal [name=title]').fill('三步新建默认项目');
  await page.locator('#modal [name=idea]').fill('用自制卡片演示一个课堂问题');
  await page.locator('#modal button[type=submit]').click();await page.locator('#modal').waitFor({state:'hidden'});
  await page.reload();await page.waitForFunction(()=>document.querySelector('.original-detail h2')?.textContent==='三步新建默认项目');
  await action('project-settings').click();await page.locator('#modal [name=provider]').selectOption('kimi');
  await page.locator('#modal button[type=submit]').click();await page.locator('#modal').waitFor({state:'hidden'});
  before=mutations().length;await action('project-step1-next').click();
  await page.locator('#modal[open]').waitFor();
  assert((await page.locator('#modal').innerText()).includes('最多调用 2 次'));
  assert.equal(mutations().length,before,'No paid request before confirmation');
  await check('paid-confirmation');await page.locator('#modal').evaluate(el=>el.close());
  await action('project-settings').click();await page.locator('#modal [name=provider]').selectOption('local_rules');
  await page.locator('#modal button[type=submit]').click();await page.locator('#modal').waitFor({state:'hidden'});
  await clickMutation('project-step1-next','ai_generate_script');
  await page.locator('[role=tab][data-key=script][aria-selected=true]').waitFor();
  assert.equal(await page.locator('#modal[open]').count(),0);
  await check('free-local-rules');
  assert.deepEqual(errors,[]);
  console.log(JSON.stringify({passed:true,project_id:id,projects:3,model:'injected transport',tts:'real local Chinese voice',downloads,metrics,errors}));
 }catch(e){console.error((await page.locator('body').innerText()).slice(-12000));console.error(JSON.stringify({errors,requests}));await page.screenshot({path:folder+'/joint-failure.png'});throw e;}
 finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
'''
