"""Real FFmpeg, disposable SQLite/HTTP and headless Chrome pool acceptance."""
import base64
import json
from pathlib import Path
import secrets
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from intelligence import (jobs, materials, ops_fusion, ops_optics, reference_boxes, reference_codex,
                          reference_quant as quant, reference_schedule, reference_watch, service, store)
from tests import test_dashboard_production as fixture
from tests.test_guest_lists import CHROME
from tests.test_reference_vision import transport


class QuantPoolTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.colors = {}
        for color in ('blue','orange','white','black','green'):
            image = subprocess.run([materials.ffmpeg(),'-v','error','-f','lavfi','-i',f'color=c={color}:s=96x96',
                '-frames:v','1','-c:v','mjpeg','-q:v','2','-pix_fmt','yuvj420p','-flags:v','+bitexact',
                '-f','image2pipe','pipe:1'],capture_output=True,check=True,timeout=20).stdout
            cls.colors[color] = base64.b64encode(image).decode()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='quant-pool-',dir='/tmp')
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name)
        temp_patch = patch.object(tempfile,'tempdir',self.tmp.name)
        temp_patch.start();self.addCleanup(temp_patch.stop)
        self.fixture = fixture.ProductionTest();self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        self.db = self.fixture.store
        self.keys = {role:secrets.token_hex(24) for role in service.ROLES}
        self.server = service.LocalServer(('127.0.0.1',0),self.db,self.keys)
        threading.Thread(target=self.server.serve_forever,daemon=True).start()
        self.addCleanup(self.server.server_close);self.addCleanup(self.server.shutdown)
        self.origin = f'http://127.0.0.1:{self.server.server_port}'
        with self.db.tx() as c:
            self.cid,self.sid = c.execute('SELECT content,id FROM metric_snapshot').fetchone()
            c.execute("UPDATE raw_content SET body=json_set(body,'$.duration_seconds',4)")

    def frames(self, colors=None):
        return [dict(at=i/2,jpeg=self.colors[color]) for i,color in enumerate(colors or ['blue']*4+['orange']*4)]

    def record(self, colors=None):
        frames = self.frames(colors)
        with self.db.tx() as c:
            return quant.record_from_frames(c,self.cid,self.sid,len(frames)/2,frames)

    def call(self,path,data=None,role='editor'):
        request = Request(self.origin+'/api/'+path,data=store.pack(data).encode() if data is not None else None,
                          headers={'Content-Type':'application/json','Authorization':'Bearer '+self.keys[role]})
        with urlopen(request,timeout=30) as response:
            return json.load(response)

    def watch(self):
        with patch.object(reference_codex,'ready',return_value=True):
            return reference_watch.start(self.db,dict(content_id=self.cid,snapshot_id=self.sid,provider='codex',
                authorized=True,approve_calls=1),send=lambda *args,**kwargs:dict(state='success',duration=4,frames=self.frames()),
                transport=transport,background=False)

    def test_real_hard_cut_palette_and_repeatability(self):
        measured = self.record()
        self.assertEqual(measured['cut_timestamps'],[2.0])
        self.assertEqual((measured['cut_count'],measured['avg_shot_sec']),(1,2))
        self.assertEqual(measured['cadence_label'],'快节奏高频卡点')
        self.assertEqual(measured['motion_peaks'][0]['at_sec'],2)
        rgb = [tuple(int(p['hex'][i:i+2],16) for i in (1,3,5)) for p in measured['palette_hex']]
        self.assertTrue(any(b>245 and r<5 for r,g,b in rgb),rgb)
        self.assertTrue(any(r>245 and 155<g<175 and b<5 for r,g,b in rgb),rgb)
        self.assertAlmostEqual(sum(p['ratio'] for p in measured['palette_hex']),1,places=3)
        again = self.record()
        self.assertEqual({k:v for k,v in measured.items() if k!='created_at'}, {k:v for k,v in again.items() if k!='created_at'})
        with self.db.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM reference_quant_profile').fetchone()[0],1)
            self.assertNotIn(self.colors['blue'],store.pack(dict(c.execute('SELECT * FROM reference_quant_profile').fetchone())))

    def test_lighting_temperature_five_colors_and_cadence(self):
        for colors,light,temp in ((['white']*12,'高调明亮','中性写实'),(['black']*12,'暗调高反差','中性写实'),
                                  (['blue']*6,'暗调高反差','冷调科技'),(['orange']*6,'高调明亮','暖调亲和')):
            p = self.record(colors)
            self.assertIn(light,p['lighting_key']);self.assertEqual(p['color_temp'],temp)
            self.assertEqual(p['cut_count'],0)
            self.assertAlmostEqual(p['contrast_std'],0,places=2)
            self.assertIn('底部',p['safe_caption_zone'])
        self.assertEqual(self.record(['white']*12)['cadence_label'],'长镜头沉浸演示')
        self.assertEqual(self.record(['white']*6)['cadence_label'],'标准教学口播节奏')
        p = self.record(['blue','orange','black','white','green']*2)
        self.assertEqual(len(p['palette_hex']),5)
        self.assertAlmostEqual(sum(c['ratio'] for c in p['palette_hex']),1,places=3)

    def test_corrupt_frame_skips_without_timestamp_shift(self):
        frames = self.frames();frames.insert(3,dict(at=1.25,jpeg=base64.b64encode(b'\xff\xd8bad\xff\xd9').decode()))
        with self.db.tx() as c:
            p = quant.record_from_frames(c,self.cid,self.sid,4,frames)
            self.assertEqual(p['cut_timestamps'],[2.0])
            self.assertIsNone(quant.record_from_frames(c,self.cid,self.sid,4,[dict(at=0,jpeg='broken')]))
            self.assertEqual(quant.profile(c,self.cid,self.sid)['cut_timestamps'],[2.0])
            one = quant.record_from_frames(c,self.cid,self.sid,4,self.frames()[:1])
            self.assertIsNone(one['cut_count']);self.assertTrue(one['palette_hex'])
            with self.assertRaises(ValueError):quant.record_from_frames(c,self.cid,self.sid+1,4,self.frames())

    def test_watch_records_rgb_even_without_model_measurement(self):
        result = self.watch()
        self.assertEqual(result['vision']['state'],'success',result)
        with self.db.connect() as c:
            self.assertEqual(quant.profile(c,self.cid,self.sid)['cut_timestamps'],[2.0])
        with self.db.tx() as c:
            c.execute('DELETE FROM reference_vision_call');c.execute('DELETE FROM reference_watch');c.execute('DELETE FROM reference_quant_profile')
        with patch.object(quant,'_decode',side_effect=ValueError('decoder unavailable')):
            self.assertEqual(self.watch()['vision']['state'],'success')

    def test_extract_additions_preserve_existing_fields_and_snapshot_scope(self):
        self.record();self.watch()
        result = self.call('references/boxes',dict(action='save',boxes=list(reference_boxes.BOXES),content_id=self.cid))['items']
        for box,field in (('motion','quant_motion'),('style','quant_style'),('structure','beat_sheet'),('hotspot','buyer_modeling')):
            self.assertIn(field,result[box]['extracted'])
            self.assertEqual(result[box]['extracted'][field]['status'],'observed')
        self.assertIn('camera_composition',result['motion']['extracted'])
        self.assertIn('lighting',result['style']['extracted'])
        self.assertIn('core_facts',result['hotspot']['extracted'])
        self.assertTrue(result['structure']['extracted']['beat_sheet']['anti_slop_risks'])
        with self.db.tx() as c:
            new = c.execute('''INSERT INTO metric_snapshot(content,evidence,at,metrics,derived,raw,analysis)
                SELECT content,evidence,at+1,metrics,derived,raw,analysis FROM metric_snapshot WHERE id=?''',(self.sid,)).lastrowid
            c.execute('UPDATE raw_content SET last_seen=last_seen+1')
            item = reference_boxes.write(c,dict(action='save',box='style',content_id=self.cid,snapshot_id=new),'editor')['item']
            self.assertEqual(item['extracted']['quant_style']['status'],'pending')

    def test_optics_and_cover_backfill_do_not_invent_rgb_or_cuts(self):
        with self.db.tx() as c:
            ops_optics.write(c,'motion',dict(action='measure',content_id=self.cid,source='测试自制样本',frames=[
                dict(ms=0,gray=base64.b64encode(bytes([180])*576).decode()),
                dict(ms=1000,gray=base64.b64encode(bytes([210])*576).decode())]),'editor')
            before = quant.extraction(c,'motion',reference_boxes._video(c,self.cid,self.sid))
            self.assertEqual(before['status'],'pending');self.assertEqual(before['motion_peaks'][0]['at_sec'],1)
        result = self.call('references/quantify',dict(content_id=self.cid,snapshot_id=self.sid))
        p = result['profile'];self.assertEqual(p['mean_luma'],195);self.assertIsNone(p['cut_count'])
        self.assertEqual(p['palette_hex'],[]);self.assertIsNone(p['color_temp'])
        with self.db.tx() as c:
            c.execute('DELETE FROM reference_quant_profile');c.execute('DELETE FROM ops_optics')
            c.execute("UPDATE raw_content SET body=json_set(body,'$.content_type','article')")
            at = c.execute('SELECT at FROM metric_snapshot WHERE id=?',(self.sid,)).fetchone()[0]
            c.execute('''INSERT INTO material_analysis(content,observed_at,kind,version,sha256,source_url,provenance,created,result)
                VALUES(?,?,?,?,?,?,?,?,?)''',(self.cid,at,'cover_design','cover-gray-v1','a'*64,self.fixture.url,'授权测试',store.stamp(),
                store.pack(dict(quadrant_mean_luma_0_255=[20,40,60,80]))))
        p = self.call('references/quantify',dict(content_id=self.cid))['profile']
        self.assertEqual(p['mean_luma'],50);self.assertEqual(p['source_kind'],'cover_design')
        rec = self.call('references/recommend')['recommendations']
        self.assertTrue(rec['style']);self.assertFalse(rec['motion']);self.assertFalse(rec['structure'])

    def test_quantify_upload_is_real_ephemeral_authorized_and_idempotent(self):
        target = self.directory/'hardcut.mp4'
        subprocess.run([materials.ffmpeg(),'-v','error','-f','lavfi','-i','color=blue:s=96x96:r=10:d=2',
            '-f','lavfi','-i','color=orange:s=96x96:r=10:d=2','-filter_complex','[0:v][1:v]concat=n=2:v=1:a=0[v]',
            '-map','[v]','-c:v','mpeg4','-y',str(target)],capture_output=True,check=True,timeout=20)
        data = dict(content_id=self.cid,snapshot_id=self.sid,authorized=True,same_edition=True,extension='mp4',
                    file=base64.b64encode(target.read_bytes()).decode())
        result = self.call('references/quantify',data)
        self.assertEqual(result['profile']['cut_timestamps'],[2])
        self.assertEqual(result['profile']['source_kind'],'authorized_file')
        self.assertEqual(self.call('references/quantify',dict(content_id=self.cid))['profile'],result['profile'])
        for changes in ({'authorized':False},{'same_edition':False},{'snapshot_id':True},{'extension':'../../mp4'},{'path':'/etc/passwd'}):
            with self.assertRaises(HTTPError) as e:self.call('references/quantify',dict(data,**changes))
            self.assertEqual(e.exception.code,400)
        self.assertFalse(list(Path('/tmp').glob('reference-quant-*')))

    def test_recommend_roles_top_five_and_atomic_create_project_chain(self):
        self.watch()
        rec = self.call(f'references/recommend?content_id={self.cid}&duration_seconds=30')['recommendations']
        self.assertEqual(rec['motion'][0]['source_kind'],'watched')
        filled = self.call('references/auto-fill',dict(slots=list(reference_boxes.BOXES),content_id=self.cid,
                                                     snapshot_id=self.sid,duration_seconds=30))
        self.assertEqual(set(filled['box_ids']),set(reference_boxes.BOXES))
        self.assertTrue(all(v for v in filled['items'].values()))
        again = self.call('references/auto-fill',dict(slots=list(reference_boxes.BOXES),content_id=self.cid))
        self.assertEqual(again['box_ids'],filled['box_ids'])
        rec = self.call('references/recommend')['recommendations']
        self.assertEqual(rec['motion'][0]['source_kind'],'box')
        project = self.call('ops/fusion',dict(action='create_project',title='四维量化原创项目',target_platform='douyin',
            duration_seconds=30,target_audience='AI 初学者',content_genre='教学口播',business_goal='知识分享',delivery_mode='all',
            idea='用自有文档与录屏演示检索效果',references=filled['box_ids']))
        self.assertEqual(set(project['references']),set(reference_boxes.BOXES))
        self.assertEqual(project['references']['style']['extracted']['quant_style']['status'],'observed')
        for path in ('auto-fill','quantify'):
            with self.assertRaises(HTTPError) as e:self.call('references/'+path,dict(content_id=self.cid,slots=['style']),'viewer')
            self.assertEqual(e.exception.code,403)
        for query in ('?duration_seconds=nan','?duration_seconds=30&duration_seconds=15','?unknown=1'):
            with self.assertRaises(HTTPError) as e:self.call('references/recommend'+query)
            self.assertEqual(e.exception.code,400)

    def test_auto_fill_empty_article_and_trigger_rollback(self):
        with self.db.tx() as c:
            c.execute("UPDATE raw_content SET body=json_set(body,'$.content_type','article')")
        filled = self.call('references/auto-fill',dict(slots=['hotspot','motion','structure','style'],content_id=self.cid))
        self.assertEqual(filled['items']['motion'],None);self.assertEqual(set(filled['box_ids']),{'hotspot'})
        with self.db.tx() as c:
            c.execute("UPDATE raw_content SET body=json_set(body,'$.content_type','video')")
            c.execute('DELETE FROM reference_box_item')
            c.execute("CREATE TEMP TRIGGER fail_style BEFORE INSERT ON reference_box_item WHEN NEW.box='style' BEGIN SELECT RAISE(ABORT,'test failure'); END")
            with self.assertRaises(sqlite3.IntegrityError):
                quant.auto_fill(c,dict(slots=['hotspot','motion','style'],content_id=self.cid),'editor')
            self.assertEqual(c.execute('SELECT count(*) FROM reference_box_item').fetchone()[0],0)
            for slots in ([],['motion','motion'],['unknown'],[{}]):
                with self.assertRaises(ValueError):quant.auto_fill(c,dict(slots=slots),'editor')

    def project(self, references=None):
        return self.call('ops/fusion',dict(action='create_project',title='项目配框契约',idea='自有资料演示',
                                         duration_seconds=15,references=references or {}))

    def test_project_auto_fill_infers_missing_slots_and_frozen_defaults(self):
        hotspot=self.call('references/boxes',dict(action='save',box='hotspot',content_id=self.cid))['item']
        p=self.project({'hotspot':hotspot['id']})
        with patch.object(quant,'recommend',wraps=quant.recommend) as recommend:
            result=self.call('references/auto-fill',dict(project_id=p['id']))
        recommend.assert_called_once()
        self.assertEqual(recommend.call_args.kwargs,dict(content_id=self.cid,duration_seconds=15))
        self.assertEqual(set(result['box_ids']),{'motion','structure','style'})
        current=self.call('ops/fusion?project_id='+p['id'])['project']
        self.assertEqual(current['references'],p['references'])  # Binding is a separate revisioned action.

    def test_project_auto_fill_validates_project_even_with_explicit_slots(self):
        for fields in ({},{'slots':['style']}):
            with self.assertRaises(HTTPError) as error:
                self.call('references/auto-fill',dict(project_id='missing',**fields))
            self.assertEqual(error.exception.code,404)
        with self.assertRaises(HTTPError) as error:
            self.call('references/auto-fill',dict(project_id=None,slots=['style']))
        self.assertEqual(error.exception.code,400)

    def test_project_auto_fill_full_project_is_noop_without_slots(self):
        filled=self.call('references/auto-fill',dict(slots=list(reference_boxes.BOXES),content_id=self.cid))
        p=self.project(filled['box_ids'])
        with patch.object(quant,'recommend',side_effect=AssertionError('full project must not recommend')):
            self.assertEqual(self.call('references/auto-fill',dict(project_id=p['id'])),
                             dict(filled=False,items={},box_ids={}))
        # Explicit invalid slots retain validation, even on a full project.
        with self.assertRaises(HTTPError) as error:
            self.call('references/auto-fill',dict(project_id=p['id'],slots=[]))
        self.assertEqual(error.exception.code,400)

    def test_project_auto_fill_explicit_options_override_project_defaults(self):
        p=self.project()
        with patch.object(quant,'recommend',wraps=quant.recommend) as recommend:
            result=self.call('references/auto-fill',dict(project_id=p['id'],slots=['style'],
                content_id=self.cid,snapshot_id=self.sid,duration_seconds=30))
        self.assertEqual(set(result['box_ids']),{'style'})
        self.assertEqual(recommend.call_args.kwargs,dict(content_id=self.cid,duration_seconds=30))

    def test_project_auto_fill_rejects_mismatched_frozen_snapshot(self):
        hotspot=self.call('references/boxes',dict(action='save',box='hotspot',content_id=self.cid))['item']
        p=self.project({'hotspot':hotspot['id']})
        with self.assertRaises(HTTPError) as error:
            self.call('references/auto-fill',dict(project_id=p['id'],slots=['style'],snapshot_id=self.sid+9999))
        self.assertEqual(error.exception.code,400)

    def test_report_and_script_beats_keep_evidence_and_nulls(self):
        with self.db.tx() as c:
            report = dict(snapshot_id=self.sid,title='结构报告',url=self.fixture.url,duration_seconds=4,
                evidence=[dict(id='opening',start=0,end=1),dict(id='middle',start=1,end=3),dict(id='end',start=3,end=4)],
                dimensions=[dict(key=k,value=v,evidence_ids=[e]) for k,v,e in (
                    ('opening','开场提问','opening'),('narrative','核心演示','middle'),('ending','结尾互动','end'))])
            c.execute('INSERT INTO video_structure_report VALUES(?,?,?,?,?,?,?)',('pool-report',self.cid,1,self.fixture.import_id,'pool-report',store.stamp(),store.pack(report)))
        rec = self.call('references/recommend')['recommendations']['structure'][0]
        self.assertEqual((rec['source_kind'],rec['report_id']),('report','pool-report'))
        self.assertEqual([b['ratio'] for b in rec['quant_preview']['beats']],[.25,.5,.25])
        filled = self.call('references/auto-fill',dict(slots=['structure']))
        self.assertEqual(filled['items']['structure']['carrier_type'],'report')
        script = self.fixture.script()['scripts'][0]
        item = self.call('references/boxes',dict(action='save',box='structure',script_id=script['id'],script_version=script['version']))['item']
        self.assertEqual(item['extracted']['beat_sheet']['source_kind'],'script_plan')
        self.assertIn('未经成片',item['extracted']['beat_sheet']['scope'])
        pending = reference_boxes._beat_sheet(dict(carrier_type='video'),{},None)
        self.assertEqual(pending['status'],'pending');self.assertEqual(pending['beats'],[])
        with self.db.tx() as c:c.execute("UPDATE raw_content SET body=json_set(body,'$.content_type','article')")
        self.assertEqual(self.call('references/recommend')['recommendations']['structure'],[])

    def test_recommend_filters_stale_evidence_and_caps_distinct_candidates(self):
        for i in range(7):
            with self.db.tx() as c:
                task = jobs.create(c,'import',dict(platform='bilibili',observed_at=store.stamp()-5,
                    source_url=f'https://www.bilibili.com/video/BV{i:010d}/',provenance='测试记录',
                    records=[dict(bvid=f'BV{i:010d}',title=f'AI 实操 {i}',duration=30,stat=dict(like=100+i))]))
            jobs.run_one(self.db)
        rec = self.call('references/recommend')['recommendations']
        for items in rec.values():
            self.assertEqual(len(items),5);self.assertEqual(len({r['content_id'] for r in items}),5)
            self.assertEqual([r['score'] for r in items],sorted([r['score'] for r in items],reverse=True))
        with self.db.tx() as c:c.execute("UPDATE collection_status SET status='failed'")
        self.assertTrue(all(not rows for rows in self.call('references/recommend')['recommendations'].values()))

    @unittest.skipUnless(Path(CHROME).is_file(),'需要真实无头 Chrome')
    def test_chrome_one_click_project_svg_csp_and_responsive(self):
        self.server.local_role = 'admin'
        self.watch()
        self.call('references/auto-fill',dict(slots=list(reference_boxes.BOXES),content_id=self.cid))
        self.call('references/manual',dict(action='save',content_id=self.cid,manual=True,boxes=['hotspot']))
        script = self.directory/'browser.mjs'
        script.write_text(BROWSER,encoding='utf-8')
        node = shutil.which('node') or '/Users/kumi/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node'
        result = subprocess.run([node,str(script),self.origin,self.cid,CHROME],capture_output=True,text=True,timeout=100)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report['errors'],[]);self.assertEqual(report['csp'],[])
        self.assertEqual(report['widths'],[1440,390]);self.assertEqual(report['projects'],2)
        print('QUANT_POOL_BROWSER '+result.stdout.strip())


BROWSER = r'''
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {mkdtemp,rm} from 'node:fs/promises';
import {setTimeout as sleep} from 'node:timers/promises';
const [origin,cid,chrome]=process.argv.slice(2),profile=await mkdtemp('/tmp/quant-chrome-');
const browser=spawn(chrome,['--headless=new','--remote-debugging-pipe','--no-first-run','--disable-background-networking','--disable-extensions','--no-proxy-server',
  '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1','--user-data-dir='+profile,'about:blank'],{stdio:['ignore','ignore','ignore','pipe','pipe']});
let seq=0,buffer='',session;const pending=new Map(),errors=[],csp=[],widths=[];
browser.stdio[4].on('data',chunk=>{buffer+=chunk;let at;while((at=buffer.indexOf('\0'))!==-1){
  const message=JSON.parse(buffer.slice(0,at));buffer=buffer.slice(at+1);
  if(message.id&&pending.has(message.id)){const p=pending.get(message.id);pending.delete(message.id);clearTimeout(p.timer);message.error?p.reject(Error(message.error.message)):p.resolve(message.result);}
  if(message.method==='Runtime.exceptionThrown')errors.push(message.params.exceptionDetails.exception?.description||message.params.exceptionDetails.text);
  if(message.method==='Log.entryAdded'&&message.params.entry.source==='security')csp.push(message.params.entry.text);
}});
function send(method,params={},sessionId){return new Promise((resolve,reject)=>{const id=++seq,timer=setTimeout(()=>reject(Error('CDP timeout '+method)),20000);pending.set(id,{resolve,reject,timer});browser.stdio[3].write(JSON.stringify({id,method,params,sessionId})+'\0');});}
const tab=(method,params={})=>send(method,params,session);
async function run(fn,...args){const r=await tab('Runtime.evaluate',{expression:'('+fn.toString()+')(...'+JSON.stringify(args)+')',awaitPromise:true,returnByValue:true,userGesture:true});if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text);return r.result.value;}
async function until(fn,label){for(let i=0;i<160;i++){if(await fn())return;await sleep(100);}throw Error('Timeout '+label+' '+await run(()=>document.querySelector('.ref-error')?.textContent||document.querySelector('#workspace')?.textContent.slice(0,1200)));}
const ready=s=>until(()=>run(s=>!!document.querySelector(s),s),s);
async function click(s){await ready(s);await run(s=>document.querySelector(s).click(),s);}
async function navigate(hash){await tab('Page.navigate',{url:origin+'/#'+hash});await ready('#layout:not([hidden])');}
async function noOverflow(label){assert(await run(()=>document.documentElement.scrollWidth<=innerWidth),label+' page overflow');assert(await run(()=>{const d=document.querySelector('.ref-save-dialog');return !d||d.scrollWidth<=d.clientWidth;}),label+' dialog overflow');}
try{
  const target=await send('Target.createTarget',{url:'about:blank'});session=(await send('Target.attachToTarget',{targetId:target.targetId,flatten:true})).sessionId;
  await tab('Runtime.enable');await tab('Page.enable');await tab('Log.enable');
  await tab('Page.addScriptToEvaluateOnNewDocument',{source:'window.cspViolations=[];document.addEventListener("securitypolicyviolation",e=>window.cspViolations.push(e.violatedDirective));'});
  for(const width of [1440,390]){
    await tab('Emulation.setDeviceMetricsOverride',{width,height:1000,deviceScaleFactor:1,mobile:width<700});widths.push(width);
    await navigate('styleReference');await ready('.ref-swatch rect');
    assert(await run(()=>[...document.querySelectorAll('.ref-swatch rect')].every(r=>/^#[0-9A-F]{6}$/i.test(r.getAttribute('fill')))));
    assert(await run(()=>!document.querySelector('.ref-quant-preview [style]')));await noOverflow('style '+width);
    assert.deepEqual(await run(()=>window.cspViolations),[]);
    for(const hash of ['motionRef','structureReference','hotspotReference','manualLibrary']){
      await navigate(hash);await ready(hash==='manualLibrary'?'.manual-card':'[data-reference-shelf] tbody tr');
      await noOverflow(hash+' '+width);
      if(hash==='motionRef')assert(await run(()=>document.querySelector('.ref-quant-preview')?.textContent.includes('ASD')));
      if(hash==='structureReference')assert(await run(()=>!!document.querySelector('.ref-quant-tags .ops-tag')));
    }
    await navigate(width===1440?'hotspotReference':'manualLibrary');await ready(width===1440?'[data-reference-shelf="hotspot"]':'[data-local="start-project"]');
    if(width===1440)await run(()=>[...document.querySelectorAll('[data-reference-save]')].find(b=>JSON.parse(b.dataset.referenceSave).destination==='new_project').click());
    else await click('[data-local="start-project"]');
    await ready('.ref-save-dialog [name="new_title"]');
    assert.equal(await run(()=>document.querySelector('.ref-save-form').elements.destination.value),'new_project');
    assert(await run(()=>document.querySelector('[name="auto_fill"]').checked));await noOverflow('new_project '+width);
    await run(w=>document.querySelector('[name="new_title"]').value='量化原创 Chrome '+w,width);
    if(width===390)await run(()=>{const original=window.fetch;let drop=true;window.fetch=async(...args)=>{const response=await original(...args);
      if(drop&&String(args[0]).includes('/api/ops/fusion')&&args[1]?.method==='POST'&&JSON.parse(args[1].body).action==='create_project'){
        drop=false;await response.text();throw Error('测试：创建响应中断');}return response;};});
    await click('.ref-save-dialog [type="submit"]');
    if(width===390){await until(()=>run(()=>document.querySelector('.ref-error')?.textContent.includes('创建响应中断')),'lost response');await click('.ref-save-dialog [type="submit"]');}
    await until(()=>run(()=>location.hash==='#fusion'&&!document.querySelector('.ref-save-dialog')),'created '+width);
    await until(()=>run(w=>document.querySelector('.original-detail h2')?.textContent==='量化原创 Chrome '+w,width),'opened project '+width);
    const created=await run(async()=>{const id=document.querySelector('.original-card.is-selected [data-local="project-open"]').dataset.key;const response=await api('ops/fusion?project_id='+encodeURIComponent(id));return (response.data||response).project;});
    assert.equal(await run(()=>sessionStorage.getItem('open_original_project_id')),null);
    assert.equal(created.title,'量化原创 Chrome '+width);assert.equal(created.duration_seconds,30);
    assert.deepEqual(Object.keys(created.references).sort(),['hotspot','motion','structure','style']);
    assert.equal(created.references.style.extracted.quant_style.status,'observed');
    assert.deepEqual(await run(()=>window.cspViolations),[]);
  }
  // General entry opens pool by default, then reveals the same new-project controls.
  await run(async id=>await ReferenceShelves.openSaveModal({content_id:id}),cid);
  await ready('.ref-save-dialog [value="new_project"]');
  await run(()=>{const input=document.querySelector('[value="new_project"]');input.click();input.dispatchEvent(new Event('change',{bubbles:true}));});
  assert(await run(()=>!document.querySelector('[data-new-project]').hidden));await noOverflow('generic entry');
  assert.equal(await run(async()=>{const r=await api('ops/fusion');return (r.data||r).projects.length;}),2);
  assert.deepEqual(errors,[]);assert.deepEqual(csp,[]);
  console.log(JSON.stringify({errors,csp,widths,projects:2,svg:true,auto_fill:true}));
}finally{browser.kill();for(const p of pending.values())clearTimeout(p.timer);await new Promise(resolve=>browser.once('close',resolve));await rm(profile,{recursive:true,force:true});}
'''


if __name__=='__main__':
    unittest.main()
