"""Real telemetry contracts. Temporary SQLite and injected external transports only."""
import base64
import json
from pathlib import Path
import re
import secrets
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import patch

from intelligence import operation_progress as progress, service, store, yyl_teardown

ROOT = Path(__file__).resolve().parents[1]


class UnifiedProgressTests(unittest.TestCase):
    def test_positional_stage_keys_with_span_offsets_and_unknown_key(self):
        key = 'keys_' + secrets.token_hex(8)
        with progress.bind(key, span=(15, 100, 2, 5)):
            progress.declare('skill', '原生步骤', [dict(key=k, label=k) for k in ('read', 'render', 'save')])
            progress.advance('render', 50, '完成第一章', unit_current=1, unit_total=3, unit_label='章静帧')
            value = progress.get(key)
            self.assertEqual((value['stage_index'], value['stage_key'], value['progress_pct']), (3, 'render', 57.5))
            self.assertEqual((value['unit_current'], value['unit_total'], value['unit_label']), (1, 3, '章静帧'))
            progress.advance('unknown', 20)
            self.assertEqual(progress.get(key)['stage_index'], 3)
            self.assertEqual(progress.get(key)['progress_pct'], 57.5)
            progress.advance(stage_key='save', pct=95)
            self.assertEqual(progress.get(key)['stage_index'], 4)
        self.assertEqual(progress.get(key)['state'], 'success')

    def test_archive_and_brief_actions_with_http_progress_headers(self):
        import shutil
        from intelligence import yyl_studio
        from tests.test_yyl_verbatim_parity import SAMPLE
        db, keys, base = self.server()
        destination = Path(db.path).parent / 'benchmarks' / 'source.md'
        destination.parent.mkdir()
        shutil.copyfile(SAMPLE, destination)
        project = yyl_studio.write(db, dict(action='create_project'))['project']
        for action, params, kind in (
            ('load_benchmark_archive', dict(archive_relpath='source.md'), 'yyl_archive'),
            ('draft_step4_brief', dict(provider='local_rules', title='用 AI 给宠物写故事'), 'yyl_thumbnail_brief'),
        ):
            key = 'joint_' + secrets.token_hex(8)
            seen = []
            original = progress.advance
            def observe(*args, **kwargs):
                original(*args, **kwargs)
                seen.append(progress.get(key))
            request = Request(base+'/api/yyl-studio', method='POST',
                data=json.dumps(dict(action=action, project_id=project['id'], **params)).encode(),
                headers={'Authorization': 'Bearer '+keys['editor'], 'Content-Type': 'application/json',
                         'X-Local-Dashboard': 'view', 'X-Progress-Id': key, 'X-Progress-Span': '15,100,0,4'})
            with patch.object(progress, 'advance', side_effect=observe), urlopen(request) as response:
                result = json.load(response)['project']
            self.assertEqual(progress.get(key)['kind'], kind)
            self.assertEqual(progress.get(key)['state'], 'success')
            self.assertEqual([s['stage_index'] for s in seen if s['kind'] == kind], [0, 1, 2, 3])
            self.assertEqual([s['progress_pct'] for s in seen], sorted(s['progress_pct'] for s in seen))
            self.assertTrue(all(len(s['stages']) == 4 for s in seen))
            if action == 'load_benchmark_archive':
                self.assertEqual(result['step1']['markdown_report'], yyl_teardown.normalize_identity(SAMPLE.read_text()))
            else:
                self.assertEqual(len(result['step4_brief']['brand_checklist']), 6)

    def test_frontend_static_gate_and_native_progress(self):
        for file in (ROOT/'web').glob('*.js'):
            text = file.read_text()
            self.assertIsNone(re.search(r'正在处理|请稍等|请稍候|请稍后|请保留(?:这个|此)?页面', text), file.name)
            self.assertIsNone(re.search(r'toast\(["\x27`]正在', text), file.name)
            self.assertNotRegex(text, r'<[^>]*\bstyle\s*=', file.name)
        component = (ROOT/'web/app.js').read_text().split('window.ProgressUI=', 1)[1].split('async function api(', 1)[0]
        self.assertIn('<progress value=', component)
        self.assertIn('data-ops-elapsed', component)
        self.assertIn('ops-progress-steps', component)
        self.assertNotRegex(component, r'\bstyle\s*=')

    def test_monotonic_spans_eta_failure_and_thread_isolation(self):
        def work(index):
            key = 'thread_'+secrets.token_hex(8)
            values = []
            for span in ((0,48,0,6),(48,100,3,6)):
                with progress.bind(key, role='editor', span=span):
                    progress.declare('test','真实步骤',['读入','计算','保存'])
                    for step, pct in enumerate((15,60,95)):
                        progress.advance(step,pct,unit_current=step+1,unit_total=4,unit_label='项')
                        values.append(progress.get(key)['progress_pct'])
                    progress.advance(pct=0)
                    self.assertEqual(values[-1], progress.get(key)['progress_pct'])
            result = progress.get(key)
            self.assertEqual(result['state'], 'success')
            self.assertEqual(result['progress_pct'], 100)
            self.assertEqual(result['stage_index'], 5)
            self.assertEqual(values, sorted(values))
            return key
        with ThreadPoolExecutor(max_workers=6) as pool:
            keys = list(pool.map(work, range(12)))
        self.assertEqual(len(set(keys)), 12)
        key='eta_'+secrets.token_hex(8)
        with progress.bind(key):
            progress.declare('eta','测时',['读取','保存'])
            progress.advance(0,20)
            self.assertIsNone(progress.get(key)['eta_sec'])
            with progress._lock:
                progress._records[key]['started_at']-=2
            progress.advance(1,50,unit_current=1,unit_total=3)
            self.assertGreaterEqual(progress.get(key)['eta_sec'],4)
        failed='failed_'+secrets.token_hex(8)
        with self.assertRaisesRegex(ValueError,'实测失败'):
            with progress.bind(failed):
                progress.declare('fail','失败',['读入','保存'])
                raise ValueError('实测失败')
        self.assertEqual(progress.get(failed)['state'],'failed')
        self.assertEqual(progress.get(failed)['detail'],'实测失败')
        with progress.bind(None):
            progress.declare('noop','无绑定',['测试'])
            progress.advance(0,90)
        self.assertIsNone(progress.current_kind())

    def test_registry_capacity_expiry_and_memory_read_latency(self):
        with patch.object(progress, '_records', {}), patch.object(progress, 'LIMIT', 3):
            for index in range(4):
                with progress.bind('capacity_'+str(index)):
                    progress.declare('test', '容量测试', ['读取', '保存'])
            self.assertEqual(len(progress._records), 3)
            self.assertIsNone(progress.get('capacity_0'))
            started=time.perf_counter()
            for _ in range(500):
                self.assertEqual(progress.get('capacity_3')['state'], 'success')
            self.assertLess((time.perf_counter()-started)/500, .002)
            progress._records['capacity_3']['updated_at']-=progress.TTL+1
            self.assertIsNone(progress.get('capacity_3'))

    def server(self):
        directory=tempfile.TemporaryDirectory(dir='/tmp',prefix='unified-test-')
        self.addCleanup(directory.cleanup)
        db=store.Store(Path(directory.name)/'test.sqlite')
        keys={r:secrets.token_hex(24) for r in service.ROLES}
        server=service.LocalServer(('127.0.0.1',0),db,keys)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        return db, keys, 'http://127.0.0.1:'+str(server.server_port)

    def test_http_auth_validation_pending_and_no_database_access(self):
        db,keys,base=self.server()
        def request(path,auth=True,headers=None):
            return urlopen(Request(base+path,headers={**({'Authorization':'Bearer '+keys['editor']} if auth else {}),**(headers or {})}))
        with self.assertRaises(HTTPError) as error:
            request('/api/progress/valid_1234',False)
        self.assertEqual(error.exception.code,401)
        with self.assertRaises(HTTPError) as error:
            request('/api/progress/bad!')
        self.assertEqual(error.exception.code,400)
        with self.assertRaises(HTTPError) as error:
            request('/api/progress/valid_1234',headers={'Origin':'https://example.org'})
        self.assertEqual(error.exception.code,403)
        with patch.object(db,'connect',side_effect=AssertionError('progress must not open SQLite')):
            result=json.load(request('/api/progress/valid_1234'))
        self.assertEqual((result['state'],result['progress_pct']),('pending',4))

    def test_http_headers_bind_real_write_and_reject_bad_span(self):
        db,keys,base=self.server()
        key='http_'+secrets.token_hex(8)
        headers={'Authorization':'Bearer '+keys['editor'],'Content-Type':'application/json','X-Progress-Id':key}
        with urlopen(Request(base+'/api/yyl-studio',data=b'{"action":"create_project"}',headers=headers)) as response:
            self.assertIn('project',json.load(response))
        self.assertEqual(progress.get(key)['state'],'success')
        for invalid in ('oops','100,0,0,3','0,100,3,3','0,100,0,999'):
            with self.assertRaises(HTTPError) as error:
                urlopen(Request(base+'/api/yyl-studio',data=b'{}',headers=dict(headers,**{'X-Progress-Span':invalid})))
            self.assertEqual(error.exception.code,400)

    def test_background_calculation_keeps_progress_running_until_worker_finishes(self):
        from intelligence import jobs
        db,keys,base=self.server()
        key='background_'+secrets.token_hex(8)
        entered,release=threading.Event(),threading.Event()
        original=jobs.run_claimed
        def slow(*args,**kwargs):
            entered.set()
            release.wait(5)
            return original(*args,**kwargs)
        with patch.object(jobs,'run_claimed',side_effect=slow):
            headers={'Authorization':'Bearer '+keys['admin'],'Content-Type':'application/json','X-Progress-Id':key}
            result=json.load(urlopen(Request(base+'/api/tasks',data=b'{"kind":"classify","input":{}}',headers=headers)))
            self.assertTrue(result['progress_async']);self.assertTrue(entered.wait(1))
            self.assertEqual(progress.get(key)['state'],'running')
            release.set()
            deadline=time.monotonic()+5
            while progress.get(key)['state']=='running' and time.monotonic()<deadline:
                time.sleep(.01)
            self.assertEqual(progress.get(key)['state'],'success')
            self.assertEqual(progress.get(key)['progress_pct'],100)

    def trace(self,fn):
        key='business_'+secrets.token_hex(8);snapshots=[];original=progress.advance
        def observe(*args,**kwargs):
            original(*args,**kwargs)
            snapshots.append(progress.get(key))
        with progress.bind(key,role='admin'),patch.object(progress,'advance',side_effect=observe):
            result=fn()
        self.assertGreaterEqual(len(snapshots),2)
        self.assertEqual([s['progress_pct'] for s in snapshots],sorted(s['progress_pct'] for s in snapshots))
        self.assertGreater(len({s['stage_index'] for s in snapshots}),1)
        self.assertEqual(progress.get(key)['state'],'success')
        return result,snapshots

    def test_business_studio_fusion_structures_and_priority(self):
        from tests import test_yyl_studio_joint as yyl, test_fusion_v2_director as fusion, test_video_structures as structure
        from intelligence import video_structures, priority_topics
        fixture=yyl.JointContracts();fixture.setUp();self.addCleanup(fixture.doCleanups)
        self.trace(lambda:fixture.run_step(1,pasted_text='先写下输入。再核对结果。'))
        fixture2=fusion.FusionV2Test();fixture2.setUp();self.addCleanup(fixture2.doCleanups)
        self.trace(lambda:fixture2.call('ai_compose_project',engine='local_rules'))
        fixture3=structure.StructureTests();fixture3.setUp();self.addCleanup(fixture3.doCleanups)
        fixture3.collect()
        item=video_structures.candidates(fixture3.c)['items'][0]
        self.trace(lambda:video_structures.analyze(fixture3.c,item['content_id']))
        self.trace(lambda:priority_topics.generate(fixture3.c,'admin'))

    def test_business_news_counts_sound_and_three_way(self):
        from intelligence import jobs, news_workspace, reference_listen, reference_schedule, douyin_three_way
        from tests import test_reference_vision as sound, test_hotspot_manual_library as three
        db,_,_=self.server()
        with patch.object(jobs,'run_free',return_value=dict(state='success',count=1,added=1)):
            _,seen=self.trace(lambda:news_workspace.write(db,'collect',{'group':'yunnan_policy'}))
        counts=[s['unit_current'] for s in seen if s.get('unit_total')]
        self.assertEqual(counts,sorted(counts));self.assertGreater(max(counts),1)
        fixture=sound.VisionTest();fixture.setUp();self.addCleanup(fixture.doCleanups)
        watched=fixture.run_watch()
        payload=dict(content_id=fixture.data['content_id'],snapshot_id=fixture.data['snapshot_id'],watch_id=watched['vision']['id'],extension='mp4',same_edition=True,file=base64.b64encode(b'0000ftyp'+b'0'*70).decode())
        with patch.object(reference_listen,'_run',return_value=fixture.sound_fixture()):
            self.trace(lambda:reference_schedule.write(fixture.db,'sound',payload,'admin'))
        fixture2=three.ManualAndThreeWayTests();fixture2.setUp();self.addCleanup(fixture2.doCleanups)
        _,seen=self.trace(lambda:fixture2.run_batch())
        counts=[s['unit_current'] for s in seen if s.get('unit_label')=='条视频补全']
        self.assertEqual(counts,list(range(21)))
