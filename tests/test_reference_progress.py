"""Truthful progress, long-video coverage and synchronous upload compatibility."""
import io
import base64
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from urllib.error import HTTPError
from unittest.mock import MagicMock, patch

from intelligence import reference_codex, reference_file, reference_local, reference_primary, reference_vision, reference_watch, store
from tests import test_reference_upgrade as upgrade
from tests.test_reference_vision import IMAGES, images, transport
from tests.test_reference_search_ui import FIXTURE
from tests.test_guest_lists import CHROME, ROOT


class ProgressTest(unittest.TestCase):
    setUp=upgrade.ReferenceUpgradeTest.setUp
    call=upgrade.ReferenceUpgradeTest.call
    seed=upgrade.ReferenceUpgradeTest.seed
    make_video=upgrade.ReferenceUpgradeTest.make_video
    upload=upgrade.ReferenceUpgradeTest.upload

    def approval(self, duration=2.2):
        item=self.seed()[0]
        with self.db.tx() as c:
            c.execute("UPDATE raw_content SET body=json_set(body,'$.duration_seconds',?) WHERE id=?",(duration,item['content_id']))
            cfg=store.config(c);cfg['daily_model_calls']=50
            c.execute('UPDATE settings SET body=?',(store.pack(cfg),))
        return dict(content_id=item['content_id'],snapshot_id=item['snapshot_id'],provider='codex',authorized=True,approve_calls=16)

    def test_exact_legacy_default_migration_preserves_custom_limits(self):
        with self.db.tx() as c:
            for calls,seconds,reserve,want in [(12,180,.12,(16,600)),(8,180,.12,(8,180)),(12,120,.12,(12,120)),(12,180,.08,(12,180))]:
                c.execute('UPDATE reference_vision_policy SET max_calls=?,max_seconds=?,reserve_usd_per_call=?',(calls,seconds,reserve))
                reference_watch.migrate(c);reference_watch.migrate(c)
                self.assertEqual(tuple(c.execute('SELECT max_calls,max_seconds FROM reference_vision_policy').fetchone()),want)
            # Also exercise the ALTER path, independently of fresh-table defaults.
            c.execute('DROP TABLE reference_watch')
            c.execute("CREATE TABLE reference_watch(id TEXT,state TEXT)")
            c.execute("INSERT INTO reference_watch VALUES('old','success')")
            reference_watch.migrate(c);reference_watch.migrate(c)
            self.assertEqual(tuple(c.execute('SELECT progress_pct,stage_key FROM reference_watch').fetchone()),(100,'complete'))

    def test_stream_ticks_and_model_batches_are_readable_over_http(self):
        data=self.approval();seen=[]
        def browser(db,**cmd):
            for seconds,count in ((.2,1),(1.1,3)):
                cmd['on_progress'](dict(type='progress',current_sec=seconds,duration=2.2,frames=count))
                seen.append(self.call('analysis/'+data['content_id'])['vision'])
            before=seen[-1]
            for event in (dict(current_sec=.1,duration=2.2,frames=1),dict(current_sec=float('nan'),duration=2.2,frames=3),
                          dict(current_sec=3,duration=2.2,frames=4),dict(current_sec=1.2,duration=2.2,frames=True)):
                cmd['on_progress'](event)
            after=self.call('analysis/'+data['content_id'])['vision']
            self.assertEqual((after['current_sec'],after['frame_count'],after['progress_pct']),
                             (before['current_sec'],before['frame_count'],before['progress_pct']))
            return dict(state='success',duration=2.2,frames=images())
        batches=[]
        def model(*args):
            batches.append(self.call('analysis/'+data['content_id'])['vision'])
            return transport(*args)
        with patch.object(reference_codex,'ready',return_value=True):
            result=reference_watch.start(self.db,data,send=browser,transport=model,background=False)
        self.assertEqual([v['progress_pct'] for v in seen],[17,37])
        self.assertEqual([v['current_sec'] for v in seen],[.2,1.1])
        self.assertEqual([v['frame_count'] for v in seen],[1,3])
        self.assertTrue(all(v['stage_key']=='sampling' and v['eta_sec']>=1 for v in seen))
        self.assertEqual((batches[0]['stage_key'],batches[0]['progress_pct'],batches[0]['calls']),('inference',77,1))
        self.assertEqual((result['vision']['state'],result['vision']['progress_pct'],result['vision']['eta_sec']),('success',100,0))

    def test_long_video_adaptive_sampling_and_all_batches(self):
        for duration in (240,420,600):
            with self.subTest(duration=duration):
                data=self.approval(duration)
                times=[i/2 for i in range(7)]+list(range(4,duration,2))+[duration-.25]
                frames=[dict(at=t,jpeg=IMAGES[i%2]) for i,t in enumerate(times)]
                expected=reference_vision.estimate_calls(duration,frames,step=2)
                self.assertLessEqual(expected,16)
                batches=[]
                def browser(db,**cmd):return dict(state='success',duration=duration,frames=frames)
                def model(*args):
                    batches.append(self.call('analysis/'+data['content_id'])['vision'])
                    return transport(*args)
                with patch.object(reference_codex,'ready',return_value=True):
                    result=reference_watch.start(self.db,data,send=browser,transport=model,background=False)
                self.assertEqual(result['vision']['state'],'success',result['vision'])
                self.assertEqual(result['vision']['sampling_step'],2)
                self.assertEqual(len(result['dimensions']),7)
                self.assertEqual(len(batches),expected)
                self.assertEqual([v['progress_pct'] for v in batches],[62+round(30*(s-.5)/expected) for s in range(1,expected+1)])
                self.assertTrue(all(v['eta_sec']>=1 for v in batches[1:]))
                with self.db.tx() as c:
                    c.execute('DELETE FROM reference_vision_call');c.execute('DELETE FROM reference_watch')
                    c.execute('DELETE FROM usage')

    def test_track_tail_and_timer_jitter_pass_plan_and_analyze(self):
        for duration,tail,step in ((101.734,101.038,1),(101.749,101.484,1),(236,235.3,2),(3,2.8,1)):
            with self.subTest(duration=duration):
                times=[0,.5,1,1.5,2,2.5]
                if duration>10:
                    times+=list(range(3,11))+[11.8]+list(range(12,int(tail),step))
                times+=[tail]
                frames=[dict(at=t,jpeg=IMAGES[i%2]) for i,t in enumerate(times)]
                self.assertTrue(reference_vision.plan(duration,frames,step))
                report=reference_vision.analyze('codex',duration,frames,step=step,before_call=lambda:None,transport=transport)
                self.assertEqual(report['frame_count'],len(frames))
                self.assertEqual(report['segments'][-1]['end'],tail)
                self.assertEqual(len(report['dimensions']),7)

    def test_tail_tolerance_and_continuity_still_reject_invalid_evidence(self):
        def frames(times):return [dict(at=t,jpeg=IMAGES[i%2]) for i,t in enumerate(times)]
        for duration,step,slack in ((3,1,.45),(9,1,1.2),(101.734,1,1.6),(236,2,1.8)):
            self.assertAlmostEqual(reference_vision.tail_slack(duration,step),slack)
            tail=round(duration-slack,3)
            times=[t/2 for t in range(int(tail*2)+1)]
            if times[-1]!=tail:times.append(tail)
            self.assertTrue(reference_vision.plan(duration,frames(times),step))
            with self.assertRaisesRegex(ValueError,'结尾'):
                reference_vision.plan(duration,frames([t for t in times if t<tail-.001]+[round(tail-.001,3)]),step)
        with self.assertRaisesRegex(ValueError,'缺帧'):
            reference_vision.plan(30,frames(list(range(11))+list(range(25,31))))
        for times in ([.3,1,2,2.8],[0,1,1,2.8],[0,2,1,2.8]):
            with self.assertRaises(ValueError):reference_vision.plan(3,frames(times))
        with self.assertRaisesRegex(ValueError,'同一画面'):
            reference_vision.plan(3,[dict(at=t,jpeg=IMAGES[0]) for t in (0,1,2,2.8)])

    def test_blocked_sampling_with_zero_calls_retries_same_snapshot_immediately(self):
        data=self.approval()
        browser=MagicMock(side_effect=[dict(state='blocked',message='网页要求安全验证'),
                                       dict(state='success',duration=2.2,frames=images())])
        model=MagicMock(side_effect=transport)
        with patch.object(reference_codex,'ready',return_value=True):
            first=reference_watch.start(self.db,data,send=browser,transport=model,background=False)
            self.assertEqual((first['vision']['state'],first['vision']['calls']),('blocked',0))
            model.assert_not_called()
            second=reference_watch.start(self.db,data,send=browser,transport=model,background=False)
        self.assertEqual(second['vision']['state'],'success')
        self.assertNotEqual(first['vision']['id'],second['vision']['id'])
        self.assertEqual(browser.call_count,2)
        with self.db.connect() as c:
            rows=c.execute('SELECT snapshot_id,state,calls FROM reference_watch ORDER BY started_at').fetchall()
            self.assertEqual([tuple(r) for r in rows],[(data['snapshot_id'],'blocked',0),(data['snapshot_id'],'success',1)])

    def test_over_600_is_http_400_without_work_or_charges(self):
        data=self.approval(601)
        with patch.object(reference_codex,'ready',return_value=True),patch.object(reference_local,'request') as send:
            with self.assertRaises(HTTPError) as error:self.call('watch',data)
            self.assertEqual(error.exception.code,400)
            self.assertIn('600 秒',json.load(error.exception)['error'])
            send.assert_not_called()
        with self.db.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM reference_watch').fetchone()[0],0)
            self.assertEqual(c.execute('SELECT count(*) FROM cost_ledger').fetchone()[0],0)

    def test_async_file_exposes_decode_listen_and_inference_then_report(self):
        data=self.upload();data['async_mode']=True
        data['file']=base64.b64encode(self.make_video(audio=True).read_bytes()).decode()
        entered=threading.Event();release=threading.Event();seen=[]
        listening=[]
        realframes=reference_file.frames
        def frames(source,duration,on_progress=None):
            def tick(event):
                on_progress(event)
                seen.append(self.call('analysis/'+data['content_id'])['vision'])
            return realframes(source,duration,on_progress=tick)
        def analyze(*args,**kwargs):
            entered.set();release.wait(10)
            return reference_vision_real(*args,transport=transport,**kwargs)
        def listen(*args):
            listening.append(self.call('analysis/'+data['content_id'])['vision'])
            raise ValueError('本机分类不可用的可恢复场景')
        reference_vision_real=reference_vision.analyze
        with patch.object(reference_codex,'ready',return_value=True),patch.object(reference_file,'frames',side_effect=frames),\
                patch.object(reference_vision,'analyze',side_effect=analyze),patch.object(reference_file.reference_listen,'_run',side_effect=listen):
            first=self.call('watch-file',data)
            self.assertEqual(first['vision']['state'],'watching')
            self.assertTrue(entered.wait(10))
            try:
                middle=self.call('analysis/'+data['content_id'])['vision']
                self.assertEqual((middle['stage_key'],middle['progress_pct']),('inference',62))
                self.assertTrue(seen)
                self.assertTrue(all(v['stage_key']=='sampling' and 'FFmpeg' in v['message'] for v in seen))
            finally:release.set()
            deadline=time.monotonic()+10
            while time.monotonic()<deadline:
                result=self.call('analysis/'+data['content_id'])
                if result['vision']['state']=='success':break
                time.sleep(.02)
            self.assertEqual(result['vision']['state'],'success',result)
            self.assertEqual(result['vision']['progress_pct'],100)
            self.assertEqual(len(result['dimensions']),7)
            if Path('/usr/bin/swift').is_file():
                self.assertEqual(listening[0]['stage_key'],'sampling')
                self.assertIn('声音分类',listening[0]['message'])

    def test_real_ffmpeg_long_video_retains_dense_opening_and_complete_tail(self):
        original=self.make_video(seconds=240,rate=2)
        duration,audio=reference_file.probe(original,600)
        frames=reference_file.frames(original,duration)
        self.assertFalse(audio)
        self.assertEqual([f['at'] for f in frames[:7]],[0,.5,1,1.5,2,2.5,3])
        self.assertLess(len(frames),130)
        self.assertLessEqual(duration-frames[-1]['at'],.4)
        self.assertLessEqual(reference_vision.estimate_calls(duration,frames,step=2),16)
        # The shared jitter allowance now accepts two-second gaps even at step 1.
        self.assertGreater(reference_vision.estimate_calls(duration,frames,step=1),0)
        with self.assertRaisesRegex(ValueError,'缺帧'):
            reference_vision.estimate_calls(duration,frames[:10]+frames[11:],step=1)

    def test_bridge_consumes_progress_without_changing_final_contract(self):
        bridge=reference_local.Bridge(self.folder)
        event=dict(type='progress',current_sec=1.2,duration=4,frames=3)
        final=dict(state='success',duration=4,frames=[])
        proc=MagicMock();proc.poll.return_value=None;proc.stdin=io.BytesIO()
        proc.stdout=io.BytesIO((store.pack(event)+'\n'+store.pack(final)+'\n').encode())
        bridge.process=proc;seen=[]
        with patch.object(reference_local,'_node',return_value='node'):
            self.assertEqual(bridge.request(dict(action='watch'),on_progress=seen.append),final)
            self.assertEqual(seen,[event])
            proc.stdout=io.BytesIO((store.pack(final)+'\n').encode())
            self.assertEqual(bridge.request(dict(action='watch')),final)

    def test_primary_progress_is_bound_to_claimed_watch_and_not_a_reply(self):
        link=reference_primary.Channel();link.select('client');link.poll('client',0)
        seen=[];result=[]
        worker=threading.Thread(target=lambda:result.append(link.request(dict(action='watch',max_seconds=1),seen.append)))
        worker.start()
        job=link.poll('client',1)
        event=dict(type='progress',current_sec=1,duration=3,frames=2)
        try:
            with self.assertRaises(PermissionError):link.progress('other',job['id'],event)
            with self.assertRaises(ValueError):link.progress('client','stale',event)
            self.assertEqual(link.progress('client',job['id'],event),{'accepted':True})
            self.assertEqual(seen,[event]);self.assertEqual(result,[])
        finally:
            link.reply('client',job['id'],dict(state='success'));worker.join(2)
        self.assertEqual(result,[{'state':'success'}])
        with self.assertRaises(ValueError):link.progress('client',job['id'],event)


PROGRESS_UI=FIXTURE.split('window.addEventListener("load",async()=>{')[0]
PROGRESS_UI=PROGRESS_UI.replace('let reviewed=true,','let reviewed=false,')
PROGRESS_UI+=r'''
role="admin";
const originalFetch=window.fetch;
let attempt=0,phase="idle";
window.fetch=async(url,opts)=>{
  if(url.includes("references/watch")){
    attempt++;
    if(attempt<=2)return {ok:false,status:attempt===1?400:503,json:async()=>({error:attempt===1?"视频超过本机 600 秒上限，不能只分析前一段":"服务暂时不可用"})};
    phase="sampling";
  }
  if((url.includes("references/analysis/")||url.includes("references/watch"))&&phase!=="idle"){
    const v={state:"watching",stage_key:phase,progress_pct:37,current_sec:120,duration:240,frame_count:65,elapsed_sec:121,eta_sec:120,message:"真实播放器进度"};
    if(phase==="inference")Object.assign(v,{state:"analyzing",progress_pct:77,calls:2,expected:4});
    return {ok:true,status:200,json:async()=>({...item,vision:v,dimensions:[]})};
  }
  return originalFetch(url,opts);
};
window.addEventListener("load",async()=>{
  const one=s=>document.querySelector(s),tick=(ms=20)=>new Promise(r=>setTimeout(r,ms));
  const assert=(v,m)=>{if(!v)throw Error(m)};
  const click=a=>one('[data-ref="'+a+'"]').click();
  const approve=()=>{
    const f=one('.ref-consent');f.elements.calls.value="4";
    for(const n of ['rights','paid'])f.elements[n].checked=true;
    f.dispatchEvent(new Event('change',{bubbles:true}));f.requestSubmit();
  };
  try{
    await tick();click('analysis');await tick();approve();await tick();
    assert(one('.ref-error').textContent.includes('600 秒')&&!one('.ref-error').textContent.includes('待确认'),'400 不应误报未确认');
    click('retry-analysis');await tick();approve();await tick();
    assert(one('.ref-error').textContent.includes('提交结果待确认'),'503 必须保留未确认提示');
    click('retry-analysis');await tick();approve();await tick();
    assert(one('.ref-progress-card progress').value===37&&one('.ref-progress-steps .current').textContent.includes('采样'),'真实采样百分比');
    assert(one('.ref-progress-stats').textContent.includes('65 帧')&&one('.ref-progress-stats').textContent.includes('120'),'秒数帧数预计剩余');
    await tick(1050);
    assert(one('[data-progress-elapsed]').textContent==='02:02'&&one('progress').value===37,'只计已用时不伪造进度');
    phase='inference';await tick(1250);
    assert(one('progress').value===77&&one('.ref-progress-steps .current').textContent.includes('推理'),'1200ms 轮询模型阶段');
    assert(document.documentElement.scrollWidth<=innerWidth+1,'进度卡片移动端不溢出');
    document.body.dataset.progressTest='passed';
  }catch(error){document.body.dataset.progressTest=error.message;}
});
})();
'''


@unittest.skipUnless(Path(CHROME).is_file(),'需要 Chrome')
class ProgressUITest(unittest.TestCase):
    def test_truthful_progress_and_validation_error_copy(self):
        import re
        with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
            folder=Path(tmp)
            page=re.sub(r'<script\b[^>]*></script>|<link\b[^>]*>','',(ROOT/'web/index.html').read_text())
            assets=('style.css','dashboard14.css','reference_search.css','reference_search.js','operations.js','ops_audio.js','app.js')
            for name in assets:shutil.copyfile(ROOT/'web'/name,folder/name)
            script=folder/'reference_search.js';script.write_text('(function(location){\n'+script.read_text()+'\n})(window.fixtureLocation);')
            (folder/'fixture.js').write_text(PROGRESS_UI)
            page=page.replace('</head>',''.join(f'<link rel="stylesheet" href="{n}">' for n in assets if n.endswith('.css'))+
                              '<script src="fixture.js"></script>'+''.join(f'<script defer src="{n}"></script>' for n in assets if n.endswith('.js'))+'</head>')
            (folder/'index.html').write_text(page)
            for width in (390,1440):
                proc=subprocess.run([CHROME,'--headless','--disable-gpu','--disable-background-networking','--no-first-run',
                                     f'--user-data-dir={folder}/chrome-{width}',f'--window-size={width},1000','--virtual-time-budget=5000',
                                     '--dump-dom',(folder/'index.html').as_uri()+'#videoSearch'],capture_output=True,text=True,timeout=30,check=True)
                self.assertIn('data-progress-test="passed"',proc.stdout,proc.stdout[-2000:])
