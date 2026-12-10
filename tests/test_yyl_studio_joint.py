"""Merged A/B contracts and actual five-step Chrome workflow, always in /tmp."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch
import zipfile

from intelligence import materials, operations, service, yyl_prompt, yyl_studio, yyl_teardown, yyl_thumbnail
from intelligence.store import Store


class JointContracts(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='yyl-joint-', dir='/tmp')
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name).resolve()
        self.store = Store(self.folder / 'joint.sqlite')
        with self.store.connect() as con:
            operations.initialize(con)
        self.project = yyl_studio.write(self.store, {'action': 'create_project', 'title': '联合验收'})['project']

    def run_step(self, step, **params):
        commands = {1: 'breakdown', 2: 'prompts', 5: 'bundle'}
        return yyl_studio.write(self.store, dict(action=f'run_step{step}_{commands[step]}',
                                               project_id=self.project['id'], provider='local_rules', **params), 'admin')

    def test_source_priority_role_and_isolated_archive(self):
        cases = [({'video_base64': 'YWJj', 'content_id': 'c', 'url': 'https://example.com', 'pasted_text': '稿'}, 'upload'),
                 ({'content_id': 'c', 'url': 'https://example.com', 'pasted_text': '稿'}, 'content'),
                 ({'content_id': ' ', 'url': 'https://example.com', 'pasted_text': '稿'}, 'url'),
                 ({'pasted_text': '稿'}, 'paste'),
                 ({'source_mode': 'paste', 'video_base64': 'YWJj', 'pasted_text': '稿'}, 'paste')]
        for params, mode in cases:
            with self.subTest(mode=mode), patch.object(yyl_teardown, 'run_breakdown', return_value={'status': 'needs_paste'}) as generate:
                self.project = yyl_studio.write(self.store, {'action': 'create_project'})['project']
                self.run_step(1, **params)
                args, kwargs = generate.call_args
                self.assertEqual(args[3], 'admin')
                self.assertEqual(args[2]['source_mode'], mode)
                self.assertEqual(kwargs['benchmarks_dir'], self.folder / 'benchmarks')
                if params.get('video_base64'):
                    self.assertEqual(args[2]['file'], params['video_base64'])
                    self.assertEqual(args[2]['extension'], 'mp4')
        production = type('Location', (), {'path': Path(__file__).resolve().parents[1] / 'data/module-14/workspace/intelligence.sqlite'})()
        self.assertIsNone(yyl_studio._benchmarks_dir(production))

    def test_completed_cache_and_adaptation_replace_stale_step2_script(self):
        yyl_studio.write(self.store, dict(action='update_project', project_id=self.project['id'],
                                        inputs={'2': {'script': '旧稿', 'script_text': '更旧的稿'}}))
        with patch.object(yyl_teardown, 'run_breakdown', wraps=yyl_teardown.run_breakdown) as generate:
            first = self.run_step(1, pasted_text='先观察。再比较结果。')['project']
            second = self.run_step(1, pasted_text='先观察。再比较结果。')
            self.assertTrue(second['cached'])
            self.assertEqual(generate.call_count, 1)
        spoken = first['step1']['formula']['adaptation_example']['spoken_script']
        self.assertEqual(first['script'], spoken)
        self.assertEqual(first['step1']['adapted_script'], spoken)
        self.assertEqual(first['inputs']['2']['script'], spoken)
        self.assertNotIn('script_text', first['inputs']['2'])
        self.assertTrue(Path(first['step1']['archive_path']).is_relative_to(self.folder))

    def test_prompt_aliases_and_complete_engine_validation(self):
        for writing, style in [('A', 'one_take'), ('B', 'multi_shot')]:
            with self.subTest(writing=writing):
                project = self.run_step(2, script='先写下输入。再核对结果。', tier='short', writing=writing,
                                        tool='seedance-2.5', tone='phone', references=[{'lock': '人物身份', 'exclude': '背景'}, {'lock': ' ', 'exclude': ''}])['project']
                result = project['step2']
                self.assertEqual((result['gear'], result['short_style'], result['tool'], result['tone']),
                                 ('short_video', style, 'seedance_2_5', 'phone'))
                self.assertEqual([r['slot'] for r in result['references']], ['图片1'])
                self.assertTrue(result['validation']['valid'], result['validation'])
                self.assertIn('@图片1', result['full_markdown'])
                self.assertTrue(self.run_step(2, script='先写下输入。再核对结果。', tier='short', writing=writing,
                                             tool='seedance-2.5', tone='phone', references=[{'lock': '人物身份', 'exclude': '背景'}, {'lock': ' ', 'exclude': ''}])['cached'])
        for tool, expected in [('seedance-2.0', 'seedance_2_0'), ('libtv', 'libtv'), ('dreamina', 'dreamina')]:
            mapped = yyl_studio._prompt_params(dict(script_text='优先稿', script='备用稿', tier='cinema', tone='cinematic', tool=tool), self.project)
            self.assertEqual((mapped['gear'], mapped['tone'], mapped['tool'], mapped['script_text']), ('cinematic', 'cinema', expected, '优先稿'))

    def test_prompt_role_validation_fallback_and_failed_result_not_saved(self):
        response = {'status': 'completed', 'full_markdown': '待复检内容', 'segments': []}
        with patch.object(yyl_prompt, 'generate_prompts', return_value=response) as generate, \
                patch.object(yyl_prompt, 'validate_prompts', return_value={'valid': False, 'issues': ['失败']}) as validate:
            with self.assertRaisesRegex(ValueError, '自检'):
                self.run_step(2, script_text='优先稿', script='备用稿', tone='cinematic')
            self.assertEqual(generate.call_args.args[3], 'admin')
            self.assertEqual(generate.call_args.args[2]['script_text'], '优先稿')
            validate.assert_called_once_with(markdown_text='待复检内容', tone='cinema')
        self.assertNotIn('step2', yyl_studio.get_project(self.store, self.project['id']))

    def test_canonical_script_cache_and_whitespace_source_fields(self):
        p = self.run_step(1, content_id=' ', url=' ', pasted_text='先核验。再比较。')['project']
        self.assertEqual(p['step1']['status'], 'completed')
        with patch.object(yyl_prompt, 'generate_prompts', wraps=yyl_prompt.generate_prompts) as generate:
            first = self.run_step(2, script_text='先写输入。再核对结果。')['project']
            self.assertTrue(self.run_step(2, script_text='先写输入。再核对结果。')['cached'])
            self.assertEqual(generate.call_count, 1)
        self.assertEqual(first['script'], '先写输入。再核对结果。')

    def test_needs_paste_message_and_sync_transaction_idempotence(self):
        with patch.object(yyl_teardown, '_url_source', side_effect=OSError('login needed')):
            result = self.run_step(1, url='https://www.douyin.com/video/1234567890123456789')['project']['step1']
        self.assertEqual(result['status'], 'needs_paste')
        self.assertEqual(result['note'], result['message'])
        self.run_step(1, source_mode='paste', url='', pasted_text='先核验输入。再比较结果。')
        data = dict(action='sync_step1_to_pool', project_id=self.project['id'])
        one = yyl_studio.write(self.store, data, 'editor')['project']['step1']['pool_sync']
        two = yyl_studio.write(self.store, data, 'editor')['project']['step1']['pool_sync']
        self.assertEqual(one['target'], 'yyl_external_reference')
        self.assertEqual(one['id'], two['id'])
        with self.store.connect() as con:
            self.assertEqual(con.execute('SELECT count(*) FROM yyl_external_reference').fetchone()[0], 1)
            self.assertEqual(con.execute("SELECT role FROM audit WHERE action='yyl:sync' LIMIT 1").fetchone()[0], 'editor')

    def test_external_contact_sheet_guards(self):
        folder = yyl_studio.root(self.store, self.project['id'])
        folder.mkdir(parents=True)
        fake = self.folder / 'text.jpg'
        fake.write_text('not a JPEG')
        self.assertNotIn('contact_sheet_url', yyl_studio._external_media(self.store, self.project, {'contact_sheet_path': str(fake)}))
        link = self.folder / 'link.jpg'
        link.symlink_to(fake)
        self.assertNotIn('contact_sheet_url', yyl_studio._external_media(self.store, self.project, {'contact_sheet_path': str(link)}))

    def test_bundle_uses_original_markdown_outputs(self):
        self.run_step(1, pasted_text='先看输入，再看结果。')
        p = self.run_step(2, script='先写输入，再核对结果。')['project']
        bundled = self.run_step(5, with_voice=False)['project']
        with zipfile.ZipFile(yyl_studio.root(self.store, self.project['id']) / bundled['step5']['file']) as archive:
            self.assertEqual(archive.read('01_爆款拆解与口播字幕/benchmark_report.md').decode(), p['step1']['markdown_report'])
            self.assertEqual(archive.read('02_导演分段视频提示词/video_prompts.md').decode(), p['step2']['full_markdown'])


@unittest.skipUnless(yyl_thumbnail.chrome_binary() and yyl_thumbnail.node_binary(), '需要本机 Chrome 与 Node')
class JointBrowser(unittest.TestCase):
    def test_real_upload_through_all_five_steps_at_both_widths(self):
        ffmpeg = materials.ffmpeg()
        repository = Path(__file__).resolve().parents[1]
        before = {str(p.relative_to(repository)): hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in (repository / 'benchmarks').rglob('*') if p.is_file()}
        with tempfile.TemporaryDirectory(prefix='yyl-joint-browser-', dir='/tmp') as tmp:
            folder = Path(tmp)
            video = folder / 'input.mp4'
            subprocess.run([ffmpeg, '-nostdin', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=640x360:rate=24',
                            '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=16000', '-t', '2', '-c:v', 'libx264',
                            '-pix_fmt', 'yuv420p', '-c:a', 'aac', str(video)], check=True, capture_output=True, timeout=30)
            store = Store(folder / 'joint.sqlite')
            server = service.LocalServer(('127.0.0.1', 0), store, {r: r+'-joint-test' for r in service.ROLES}, local_role='admin')
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            original_breakdown, original_prompt = yyl_teardown.run_breakdown, yyl_prompt.generate_prompts
            transcript = '先核对输入。只改一个条件，再比较结果。最后换自己的例子验证。'
            transcriptions = []
            def transcribe(path):
                self.assertTrue(Path(path).is_file())
                transcriptions.append(path)
                return {'text': transcript}
            def breakdown(db, project, data, role, **kwargs):
                return original_breakdown(db, project, dict(data, provider='local_rules'), role, transcriber=transcribe, **kwargs)
            def prompts(db, project, data, role, **kwargs):
                return original_prompt(db, project, dict(data, provider='local_rules'), role, **kwargs)
            try:
                with patch.object(yyl_teardown, 'run_breakdown', side_effect=breakdown), \
                        patch.object(yyl_prompt, 'generate_prompts', side_effect=prompts), \
                        patch.object(yyl_teardown, '_url_source', side_effect=OSError('controlled anti-bot refusal')), \
                        patch.object(yyl_teardown, 'check_deps', return_value={'ffmpeg': True, 'summary': '隔离验收使用规则引擎'}):
                    run = subprocess.run([yyl_thumbnail.node_binary(), '-e', BROWSER, yyl_thumbnail.chrome_binary(), str(folder),
                                          f'http://127.0.0.1:{server.server_port}', str(video)], capture_output=True, text=True, timeout=240)
                self.assertEqual(run.returncode, 0, run.stderr + '\n' + run.stdout)
                report = json.loads(run.stdout.strip().splitlines()[-1])
                self.assertTrue(report['passed'])
                self.assertEqual(len(transcriptions), 1)
                project = yyl_studio.get_project(store, report['project_id'])
                self.assertEqual(project['step1']['full_transcript'], transcript)
                self.assertTrue(project['step5']['voice_ready'], project['step5']['notes'])
                archive_path = yyl_studio.root(store, project['id']) / project['step5']['file']
                downloaded = folder / 'downloads' / project['step5']['file']
                self.assertEqual(downloaded.read_bytes(), archive_path.read_bytes())
                with zipfile.ZipFile(downloaded) as archive:
                    self.assertIsNone(archive.testzip())
                    names = [i.filename for i in archive.infolist() if not i.is_dir() and i.file_size > 0]
                    directories = sorted({name.split('/')[0] for name in names})
                    self.assertEqual(directories, ['01_爆款拆解与口播字幕', '02_导演分段视频提示词', '03_Remotion_16x9动态讲解', '04_高点击三比例封面', '05_剪映草稿与后期混音核对单'])
                    for suffix in ('benchmark_report.md', 'subtitles.srt', 'reference_voice.m4a', 'video_prompts.md', 'explainer-16x9.mp4',
                                   'cover-16x9.png', 'cover-4x3.png', 'cover-3x4.png', 'draft_content.json', 'draft_info.json', 'install_draft.py', 'contact-sheet.jpg'):
                        self.assertTrue(any(n.endswith('/'+suffix) for n in names), suffix)
                    self.assertEqual(archive.read(directories[0]+'/benchmark_report.md').decode(), project['step1']['markdown_report'])
                    self.assertEqual(archive.read(directories[1]+'/video_prompts.md').decode(), project['step2']['full_markdown'])
                    draft = json.loads(archive.read(directories[4]+'/draft_content.json'))
                    self.assertEqual({t['type'] for t in draft['tracks']}, {'video', 'audio', 'text'})
                    report['zip_files'] = names
                rendered = yyl_studio.root(store, project['id']) / project['step3']['artifact_dir'] / 'explainer-16x9.mp4'
                probe = subprocess.run([ffmpeg, '-hide_banner', '-i', str(rendered)], capture_output=True, text=True)
                self.assertIn('1920x1080', probe.stderr)
                self.assertNotIn('Audio:', probe.stderr)
                report['video_silent'] = True
                report['voice_ready'] = True
                if os.environ.get('YYL_ACCEPTANCE_DIR'):
                    evidence = Path(os.environ['YYL_ACCEPTANCE_DIR'])
                    evidence.mkdir(parents=True, exist_ok=True)
                    (evidence / 'joint-browser.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
                    for screenshot in folder.glob('step-*.png'):
                        shutil.copyfile(screenshot, evidence / screenshot.name)
                    shutil.copyfile(archive_path, evidence / archive_path.name)
            finally:
                server.shutdown()
                server.server_close()
                thread.join()
        after = {str(p.relative_to(repository)): hashlib.sha256(p.read_bytes()).hexdigest()
                 for p in (repository / 'benchmarks').rglob('*') if p.is_file()}
        self.assertEqual(before, after, '测试不得向正式 benchmarks 写文件')


BROWSER = r'''
const cp=require('child_process'),fs=require('fs'),assert=require('assert/strict'),path=require('path');
(async()=>{
 const root=process.argv[2],origin=process.argv[3],downloads=path.join(root,'downloads');fs.mkdirSync(downloads);
 const proc=cp.spawn(process.argv[1],['--headless=new','--disable-gpu','--no-first-run','--disable-background-networking',
  '--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1',
  '--remote-debugging-port=0','--user-data-dir='+path.join(root,'profile'),'about:blank'],{stdio:['ignore','ignore','pipe']});let ws;
 try {
  const endpoint=await new Promise((r,j)=>{let b='';proc.stderr.on('data',d=>{b+=d;const m=b.match(/DevTools listening on (ws:\/\/[^\s]+)/);if(m)r(m[1]);});proc.on('error',j);});
  ws=new WebSocket(endpoint);await new Promise((r,j)=>{ws.onopen=r;ws.onerror=j});let seq=0;const pending=new Map(),errors=[],layouts=[];
  ws.onmessage=e=>{const m=JSON.parse(e.data);if(pending.has(m.id)){const [r,j]=pending.get(m.id);pending.delete(m.id);m.error?j(Error(m.error.message)):r(m.result);}
   else if(m.method==='Runtime.exceptionThrown')errors.push(m.params.exceptionDetails.exception?.description||m.params.exceptionDetails.text);
   else if(m.method==='Log.entryAdded'&&/content security|inline style|violat/i.test(m.params.entry.text))errors.push(m.params.entry.text);};
  const call=(method,params={},sessionId)=>new Promise((r,j)=>{const id=++seq;pending.set(id,[r,j]);ws.send(JSON.stringify({id,method,params,sessionId}));});
  const {targetId}=await call('Target.createTarget',{url:'about:blank'}),{sessionId:s}=await call('Target.attachToTarget',{targetId,flatten:true});
  await call('Runtime.enable',{},s);await call('Log.enable',{},s);await call('Page.enable',{},s);await call('DOM.enable',{},s);
  await call('Browser.setDownloadBehavior',{behavior:'allow',downloadPath:downloads});
  await call('Browser.grantPermissions',{origin,permissions:['clipboardReadWrite','clipboardSanitizedWrite']});
  const evaluate=async expression=>{const r=await call('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true,userGesture:true},s);if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text);return r.result.value;};
  const wait=async(expression,timeout=60000)=>{const start=Date.now();while(Date.now()-start<timeout){if(await evaluate(expression))return;await new Promise(r=>setTimeout(r,80));}throw Error('Timed out: '+expression+' '+await evaluate('document.body.innerText.slice(-2500)'));};
  const click=async selector=>{await wait('!!document.querySelector('+JSON.stringify(selector)+')');await evaluate(`(()=>{const e=document.querySelector(${JSON.stringify(selector)});if(e.disabled)throw Error('Disabled control');e.scrollIntoView({block:'center'});e.click()})()`);};
  const field=async(name,value)=>evaluate(`(()=>{const e=document.querySelector('[name=${name}]');e.value=${JSON.stringify(value)};e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}))})()`);
  const btn=(action,id)=>'[data-agent-action="yyl-'+action+'"]'+(id?'[data-id="'+id+'"]':'');
  const project=()=>evaluate("fetch('/api/yyl-studio').then(r=>r.json()).then(r=>r.project)");
  const settled=()=>wait("document.querySelector('#yyl-status')?.textContent==='本步内容已保存。'");
  const audit=async step=>{
   for(const width of [1440,390]){
    await call('Emulation.setDeviceMetricsOverride',{width,height:1000,deviceScaleFactor:1,mobile:false},s);
    const state=await evaluate("({overflow:document.documentElement.scrollWidth>innerWidth,inline:document.querySelectorAll('[style]').length,object:document.body.textContent.includes('[object Object]'),toastClipped:(()=>{const t=document.querySelector('#toast');if(t.hidden)return false;const r=t.getBoundingClientRect();return r.left<0||r.right>innerWidth})()})");
    assert.equal(state.overflow,false,`Horizontal overflow ${step}/${width}`);assert.equal(state.inline,0);assert.equal(state.object,false);assert.deepEqual(errors,[]);
    assert.equal(state.toastClipped,false);layouts.push({step,width,...state});
    const shot=await call('Page.captureScreenshot',{format:'png',captureBeyondViewport:false},s);fs.writeFileSync(path.join(root,`step-${step}-${width}.png`),Buffer.from(shot.data,'base64'));
   }
   await call('Emulation.setDeviceMetricsOverride',{width:1440,height:1000,deviceScaleFactor:1,mobile:false},s);
  };
  const step=async n=>{await click(btn('step',String(n)));await wait(`document.querySelector('${btn('step',String(n))}')?.getAttribute('aria-current')==='true'`);};
  await call('Emulation.setDeviceMetricsOverride',{width:1440,height:1000,deviceScaleFactor:1,mobile:false},s);
  await call('Page.navigate',{url:origin+'/#videoStructures'},s);await call('Page.bringToFront',{},s);
  await wait('!!document.querySelector("#yyl-form")');
  assert(await evaluate('document.querySelector(\'[data-agent-action="tab"][data-id="workflow"]\')?.getAttribute("aria-pressed")==="true"'));
  await field('project_title','联调');
  // Controlled network refusal must lead to a usable paste panel before the upload.
  await field('url','https://www.douyin.com/video/1234567890123456789');await click(btn('run','1'));await wait("document.querySelector('#yyl-status')?.textContent.includes('暂未直接抓到原片')");
  await wait("document.querySelector('[name=pasted_text]').closest('details').open");
  assert.match(await evaluate("document.querySelector('.yyl-notice').textContent"),/粘贴/);await audit('1-needs-paste');
  await field('url','');
  const doc=await call('DOM.getDocument',{},s),node=await call('DOM.querySelector',{nodeId:doc.root.nodeId,selector:'[name=video_upload]'},s);
  await call('DOM.setFileInputFiles',{nodeId:node.nodeId,files:[process.argv[4]]},s);
  await click(btn('run','1'));await wait('!!document.querySelector(".yyl-contact")');await wait("document.querySelector('#yyl-status')?.textContent==='原版拆解报告已生成并存档。'");
  await wait('document.querySelector(".yyl-contact").naturalWidth>1000');
  let p=await project();const pid=p.id,adapted=p.step1.adapted_script;
  assert.equal(p.step1.status,'completed');assert.equal(p.script,adapted);
  assert.equal(await evaluate("fetch(document.querySelector('.yyl-contact').src).then(r=>r.status)"),200);
  assert.deepEqual(await evaluate("Array.from(document.querySelectorAll('.yyl-card th'),e=>e.textContent)"),['段落','时间','画面','口播','协同方式','为什么有效']);
  assert.equal(await evaluate("document.querySelectorAll('.yyl-takeaways li').length"),3);
  const text=await evaluate("document.querySelector('#yyl-form').textContent");
  for(const value of Object.values(p.step1.formula).filter(x=>typeof x==='string'))assert(text.includes(value),value);
  for(const value of Object.values(p.step1.formula.adaptation_example).filter(x=>typeof x==='string'))assert(text.includes(value),value);
  for(const row of p.step1.timeline_alignment)for(const value of Object.values(row))assert(text.includes(value),value);
  for(const value of Object.values(p.step1.persona).flat())assert(text.includes(value),value);
  assert(text.includes(p.step1.next_action));assert(text.includes(p.step1.full_transcript));
  assert.equal(await evaluate("document.querySelectorAll('[data-agent-action=yyl-sync]').length"),0);
  assert(!text.includes('同步到四维参考池'));
  await audit('1');await step(2);
  assert.equal(await evaluate("document.querySelector('[name=script]').value"),adapted);
  await evaluate("document.querySelector('[name=lock_0]').closest('details').open=true");
  await field('lock_0','人物身份');await field('exclude_0','背景');
  for(const writing of ['A','B']){
   await click('[name=writing][value='+writing+']');await click(btn('run','2'));await settled();
   p=await project();assert.equal(p.step2.short_style,writing==='A'?'one_take':'multi_shot');assert.equal(p.step2.references[0].slot,'图片1');
   assert(await evaluate("document.querySelector('.yyl-pass').textContent.includes('✓ 已过自检')"));
   assert.equal(await evaluate("document.querySelectorAll('[id^=yyl-prompt-]').length"),p.step2.segments.length);
   for(let i=0;i<p.step2.segments.length;i++)assert.equal(await evaluate(`document.querySelector('#yyl-prompt-${i}').textContent`),p.step2.segments[i].prompt_text);
   await click(btn('copy','0'));assert.equal(await evaluate('navigator.clipboard.readText()'),p.step2.segments[0].full_block_markdown);
   await click(btn('copy-all'));assert.equal(await evaluate('navigator.clipboard.readText()'),p.step2.full_markdown);
   await audit('2-'+writing);
  }
  await step(3);assert.equal(await evaluate("document.querySelector('[name=script]').value"),adapted);
  await click('[name=theme][value=research-desk]');await click(btn('stills'));await settled();
  await evaluate("document.querySelector('.yyl-stills img').scrollIntoView()");await wait("document.querySelector('.yyl-stills img')?.naturalWidth===1920");
  assert.equal(await evaluate("document.querySelector('.yyl-stills img').naturalHeight"),1080);await audit('3-stills');
  await click(btn('render'));await settled();await wait("document.querySelector('video')?.readyState>=1");
  assert.equal(await evaluate("document.querySelector('video').videoWidth"),1920);assert.equal(await evaluate("document.querySelector('video').videoHeight"),1080);await audit('3-video');
  await step(4);await field('title','让 [AI] 成为作品');await field('brand_name','@联合验收');await click(btn('run','4'));await settled();
  await wait("document.querySelectorAll('.yyl-covers img').length===3&&Array.from(document.querySelectorAll('.yyl-covers img')).every(i=>i.naturalWidth>1000)");
  assert.deepEqual(await evaluate("Array.from(document.querySelectorAll('.yyl-covers img'),i=>[i.naturalWidth,i.naturalHeight])"),[[2560,1440],[2880,2160],[2160,2880]]);
  p=await project();assert.equal(p.inputs['4'].brand_name,'@联合验收');await audit('4');
  await step(5);await click('[name=with_voice]');await click(btn('run','5'));await settled();
  p=await project();assert.equal(p.step5.voice_ready,true);assert.equal(p.step5.video_ready,true);
  const end=Date.now()+10000;while(!fs.existsSync(path.join(downloads,p.step5.file))&&Date.now()<end)await new Promise(r=>setTimeout(r,80));
  assert(fs.existsSync(path.join(downloads,p.step5.file)),'ZIP was not downloaded');await audit('5');
  assert.deepEqual(errors,[]);console.log(JSON.stringify({passed:true,project_id:pid,layouts,js_errors:0,csp_errors:0,clipboard_verified:true,download_verified:true}));
 } finally {if(ws)ws.close();proc.kill();await new Promise(r=>proc.once('close',r));}
})().catch(e=>{console.error(e.stack);process.exitCode=1});
'''
