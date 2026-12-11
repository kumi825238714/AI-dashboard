"""Disposable HTTP integration, real FFmpeg decoding and deterministic retrieval."""
import base64
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from unittest.mock import patch
from uuid import uuid4

from intelligence import (dataxapi, jobs, materials, reference_codex, reference_listen,
                          reference_file, reference_local, reference_search, reference_watch, service, store)
from tests.test_reference_vision import transport, images
from intelligence.reference_vision import analyze as analyze_real


def fixture_vision(*args, **kwargs):
    return analyze_real(*args, transport=transport, **kwargs)


class ReferenceUpgradeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir='/tmp',prefix='reference-upgrade-')
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.db = store.Store(self.folder/'isolated.sqlite')
        self.keys = {role:secrets.token_hex(24) for role in service.ROLES}
        self.server = service.LocalServer(('127.0.0.1',0),self.db,self.keys)
        threading.Thread(target=self.server.serve_forever,daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.origin = f'http://127.0.0.1:{self.server.server_port}'

    def call(self, path, data=None, role='admin', headers=None):
        req = Request(self.origin+'/api/references/'+path,
                      data=store.pack(data).encode() if data is not None else None,
                      headers={'Content-Type':'application/json','Authorization':'Bearer '+self.keys[role],**(headers or {})})
        with urlopen(req,timeout=60) as response:
            return json.load(response)

    def test_profile_directory_requires_one_exact_real_directory(self):
        state = self.folder / "Local State"
        (self.folder / "Profile 1").mkdir()
        (self.folder / "Profile 2").mkdir()
        (self.folder / "Profile 10000").mkdir()
        (self.folder / "Profile 3").symlink_to(self.folder / "Profile 2", target_is_directory=True)
        with patch.dict(os.environ, {"REFERENCE_CHROME_LOCAL_STATE": str(state)}):
            for key, name, expected in [
                ("Profile 2", "内容采集", "Profile 2"), ("Profile 2", "内容采集 ", None),
                ("Profile 2", "Subs", None), ("Profile 10000", "内容采集", None),
                ("../Profile 2", "内容采集", None), ("Profile 3", "内容采集", None),
                ("Profile 4", "内容采集", None),
            ]:
                with self.subTest(key=key, name=name):
                    cache = {"Profile 1": {"name": "Subs", "user_name": "private@example.test"},
                             key: {"name": name}}
                    state.write_text(json.dumps({"profile": {"info_cache": cache}}))
                    self.assertEqual(reference_local.profile_directory(), expected)
                    browser = self.call("status")["browser"]
                    self.assertEqual(browser["profile_name"], "内容采集")
                    self.assertIs(browser["profile_installed"], expected is not None)
                    self.assertNotIn("Subs", str(browser))
                    self.assertNotIn("private@example.test", str(browser))
            state.write_text("{")
            self.assertIsNone(reference_local.profile_directory())

    def test_open_profile_http_only_local_operators_fixed_launch(self):
        with patch.object(reference_local, "profile_directory", return_value="Profile 2") as profile, \
                patch.object(reference_local.sys, "platform", "darwin"), \
                patch.object(reference_local.subprocess, "run") as launch:
            for role in ("admin", "editor"):
                self.call("open-profile", {}, role)
                self.assertEqual(launch.call_args.args[0], [
                    "/usr/bin/open", "-n", "-a", "Google Chrome", "--args",
                    "--profile-directory=Profile 2", self.origin + "/#videoSearch"])
            launch.reset_mock()
            for role, body, headers, code in [
                ("viewer", {}, {}, 403), ("editor", {}, {"X-Forwarded-For": "127.0.0.1"}, 403),
                ("admin", {"target": "https://example.com"}, {}, 400),
            ]:
                with self.assertRaises(HTTPError) as error:
                    self.call("open-profile", body, role, headers)
                self.assertEqual(error.exception.code, code)
            profile.return_value = None
            with self.assertRaises(HTTPError) as error:
                self.call("open-profile", {})
            self.assertEqual(error.exception.code, 400)
            launch.assert_not_called()

    def seed(self):
        rows = [dict(bvid=f'BV{i:010d}',title=t,duration=2.2,
                     stat=dict(like=l,reply=c,favorite=f,share=s),pubdate=int(store.stamp()-60))
                for i,(t,l,c,f,s) in enumerate([
                    ('如何三步学会 AI 教程',1000,80,800,300),('AI 工具教学',2000,60,500,700),
                    ('AI 课程',300,100,1000,100),('城市旧笔记',9000,None,None,None),
                    ('AI 零基础实操',0,0,0,0)])]
        result=jobs.run_free(self.db,'collect',dict(platform='bilibili',scope='keyword',query='AI'),
                             fetch=lambda _:dict(code=0,data=dict(result=rows)))
        self.assertEqual(result['count'],5)
        return self.call('search?q=')['items']

    def payload(self, platforms=('bilibili',)):
        return dict(query='AI 教程',platforms=list(platforms),request_id=str(uuid4()),paid_confirmed=any(p!='bilibili' for p in platforms))

    def test_free_api_http_persists_evidence_and_replays_without_collection(self):
        data=self.payload()
        feed=dict(code=0,data=dict(result=[dict(bvid='BV1234567890',title='AI 教程',stat=dict(like=100,reply=10,favorite=40,share=30))]))
        with patch.object(jobs,'network',return_value=lambda _:feed) as network:
            result=self.call('api-collect',data,role='editor')
            self.assertEqual(result['results'][0]['count'],1)
            self.assertEqual(self.call('api-collect',data,role='editor'),result)
            network.assert_called_once()
        with self.db.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM source_evidence').fetchone()[0],1)
            self.assertEqual(c.execute("SELECT count(*) FROM audit WHERE action='reference_api_approved'").fetchone()[0],1)
            self.assertEqual(c.execute('SELECT count(*) FROM datax_calls').fetchone()[0],0)
        self.assertEqual(self.call('search?q=AI')['total'],1)
        with self.assertRaises(HTTPError) as error:
            self.call('api-collect',dict(data,query='不同输入'))
        self.assertEqual(error.exception.code,400)

    def test_paid_keyword_http_uses_full_metrics_audit_budget_and_spacing(self):
        def paid(endpoint,params,idem,cap):
            self.assertEqual(params['view'],'full')
            self.assertEqual(params['sort'],'popular')
            self.assertEqual(params['query'],'AI 教程')
            self.assertEqual(cap,'0.02')
            self.assertTrue(idem.startswith('edu-'))
            xhs=endpoint.startswith('xiaohongshu')
            if xhs:self.assertEqual(params['type'],'video')
            ext='a'*24 if xhs else '1234567'
            row=dict(id=ext,type='video',title='AI 教程',url=('https://www.xiaohongshu.com/explore/' if xhs else 'https://www.douyin.com/video/')+ext,
                     metrics=dict(likes=1000,comments=60,favorites=400,shares=300),published_at='2026-12-09T00:00:00Z')
            return dict(code='ok',request_id=str(uuid4()),data=dict(items=[row]),meta=dict(capability=endpoint,
                        fetched_at='2026-12-10T00:00:00Z',result_status='complete',billing=dict(currency='USD',amount='0.02'))),200
        with self.db.tx() as c:
            cfg=store.config(c);cfg.update(datax_daily_usd=.04,datax_max_call_usd=.02)
            c.execute('UPDATE settings SET body=?',(store.pack(cfg),))
        data=self.payload(('douyin','xiaohongshu'))
        with patch.object(dataxapi,'api_key',return_value='test'),patch.object(dataxapi,'fetch_paid',side_effect=paid) as fetch:
            result=self.call('api-collect',data)
            self.assertEqual([r['count'] for r in result['results']],[1,1],result)
            self.assertEqual(self.call('api-collect',data),result)
            self.assertEqual(fetch.call_count,2)
        self.assertEqual(result['budget']['remaining_usd'],0)
        with self.db.connect() as c:
            calls=list(c.execute('SELECT * FROM datax_calls ORDER BY at'))
            self.assertGreaterEqual(calls[1]['at']-calls[0]['at'],1.099)
            self.assertEqual(sum(r['actual_micros'] for r in calls),40000)
            self.assertEqual(c.execute("SELECT count(*) FROM logs WHERE message='管理员通过'").fetchone()[0],2)
        self.assertEqual(self.call('search?q=AI&complete_metrics=1')['total'],2)

    def test_paid_validation_precedes_any_outbound_call(self):
        data=self.payload(('douyin',))
        with patch.object(dataxapi,'fetch_paid') as outbound:
            for role,changes in [('editor',{}),('admin',{'paid_confirmed':False}),('viewer',{})]:
                with self.assertRaises(HTTPError) as error:self.call('api-collect',{**data,**changes},role)
                self.assertEqual(error.exception.code,403)
            with self.db.tx() as c:
                cfg=store.config(c);cfg['datax_daily_usd']=.01
                c.execute('UPDATE settings SET body=?',(store.pack(cfg),))
            with self.assertRaises(HTTPError) as error:self.call('api-collect',data)
            self.assertEqual(error.exception.code,400)
            outbound.assert_not_called()
        with self.db.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM datax_calls').fetchone()[0],0)

    def test_api_results_remain_findable_even_when_titles_omit_search_terms(self):
        data=self.payload()
        feed=dict(code=0,data=dict(result=[dict(bvid='BV1234567890',title='画面演示案例',stat=dict(like=20))]))
        with patch.object(jobs,'network',return_value=lambda _:feed):self.call('api-collect',data)
        item=self.call('search?'+urlencode({'q':data['query']}))['items'][0]
        self.assertEqual(item['title'],'画面演示案例')
        self.assertIn('接口实时搜索',item['reason'])

    def test_all_eight_sorts_and_nulls_and_complete_filter(self):
        self.seed()
        expected={'match':'AI 工具教学','heat':'城市旧笔记','likes':'城市旧笔记','comments':'AI 课程',
                  'favorites':'AI 课程','shares':'AI 工具教学','fav_rate':'AI 课程','share_rate':'AI 工具教学'}
        for sort in reference_search.SORTS:
            items=self.call('search?'+urlencode(dict(q='',sort=sort)))['items']
            self.assertEqual(len(items),5)
            if sort in expected:self.assertEqual(items[0]['title'],expected[sort],sort)
            if sort in ('fav_rate','share_rate'):
                self.assertEqual({i['title'] for i in items[-2:]},{'城市旧笔记','AI 零基础实操'})
        items=self.call('search?q=&complete_metrics=1')['items']
        self.assertEqual(len(items),4)
        self.assertTrue(all(all(v['metrics'][k] is not None for k in reference_search.INTERACTIONS) for v in items))
        for path in ('search?sort=unknown','search?complete_metrics=true','search?sort=heat&sort=likes'):
            with self.assertRaises(HTTPError) as error:self.call(path)
            self.assertEqual(error.exception.code,400)

    def test_craft_labels_manual_badge_and_count(self):
        rows=self.seed();item=next(r for r in rows if r['title'].startswith('如何'))
        self.assertEqual(item['craft_signals'],['高收藏干货（收藏率 80%）','高转发共鸣（转发率 30%）','强评论互动','强钩子标题'])
        self.assertIn('structure',item['suggested_boxes']);self.assertIn('hotspot',item['suggested_boxes'])
        self.assertFalse(item['in_manual_library'])
        self.call('manual',dict(action='save',content_id=item['content_id'],snapshot_id=item['snapshot_id'],manual=True,boxes=['structure']))
        self.assertEqual(self.call('status')['manual_count'],1)
        self.assertTrue(next(r for r in self.call('search?q=')['items'] if r['content_id']==item['content_id'])['in_manual_library'])
        self.assertEqual(reference_search.craft_signals(dict(likes=99,favorites=100,shares=100,comments=100),'普通标题')[0],[])
        self.assertEqual(reference_search.craft_signals(dict(likes=100),'普通标题')[0],[])

    def make_video(self, audio=False, seconds=2.2, rate=20):
        target=self.folder/'original.mp4'
        args=[materials.ffmpeg(),'-hide_banner','-loglevel','error','-f','lavfi','-i',f'testsrc2=size=640x360:rate={rate}']
        if audio:args+=['-f','lavfi','-i','sine=frequency=440:sample_rate=44100','-c:a','aac']
        args+=['-t',str(seconds),'-c:v','mpeg4','-y',str(target)]
        subprocess.run(args,check=True,capture_output=True,timeout=20)
        return target

    def upload(self):
        item=self.seed()[0]
        target=self.make_video()
        return dict(content_id=item['content_id'],snapshot_id=item['snapshot_id'],provider='codex',
                    authorized=True,approve_calls=1,same_edition=True,extension='mp4',file=base64.b64encode(target.read_bytes()).decode())

    def test_real_ffmpeg_http_seven_dimensions_accounting_and_idempotence(self):
        data=self.upload()
        with patch.object(reference_codex,'ready',return_value=True),patch('intelligence.reference_vision.analyze',side_effect=fixture_vision) as send:
            result=self.call('watch-file',data)
            self.assertEqual(result['vision']['state'],'success',result)
            self.assertEqual(len(result['dimensions']),7)
            self.assertEqual(result['vision']['duration'],2.2)
            self.assertGreaterEqual(result['vision']['frame_count'],5)
            self.assertIn('无音轨',result['vision']['local_sound_notice'])
            self.assertEqual(self.call('watch-file',data),result)
            self.assertEqual(send.call_count,1)
        self.assertEqual(self.call('analysis/'+data['content_id']),result)
        with self.db.connect() as c:
            self.assertEqual(c.execute("SELECT count FROM usage WHERE kind='model_attempt'").fetchone()[0],1)
            self.assertEqual(c.execute("SELECT state FROM cost_ledger").fetchone()[0],'subscription')
            self.assertEqual(len(c.execute('SELECT frame_digest FROM reference_watch').fetchone()[0]),64)
            self.assertNotIn(data['file'],c.execute('SELECT report FROM reference_watch').fetchone()[0])

    def test_upload_unknown_duration_and_paid_model_budget(self):
        data=self.upload()
        with self.db.tx() as c:
            c.execute("UPDATE raw_content SET body=json_set(body,'$.duration_seconds',NULL)")
        with patch.dict(os.environ,{'KIMI_API_KEY':'test'}),patch('intelligence.reference_vision.analyze',side_effect=fixture_vision):
            result=self.call('watch-file',dict(data,provider='kimi'))
        self.assertEqual(result['vision']['state'],'success',result)
        with self.db.connect() as c:
            row=c.execute('SELECT reserved_usd,provider FROM cost_ledger').fetchone()
            self.assertEqual(tuple(row),(.12,'kimi'))
        with self.db.tx() as c:
            cfg=store.config(c);cfg['daily_model_calls']=1
            c.execute('UPDATE settings SET body=?',(store.pack(cfg),))
        with self.db.connect() as c:self.assertEqual(reference_watch.limits(c,'kimi')['remaining'],0)

    def test_audio_track_automatically_invokes_local_listen_and_removes_temporary_files(self):
        data=self.upload()
        data['file']=base64.b64encode(self.make_video(audio=True).read_bytes()).decode()
        raw=dict(duration=2.2,windows=[dict(start=round(i*.245,3),end=round(i*.245+.975,3),scores=dict(speech=.98,music=.02))
                                      for i in range(6)],levels=[-20]*44,periodic=[180]*44)
        with patch.object(reference_codex,'ready',return_value=True),patch('intelligence.reference_vision.analyze',side_effect=fixture_vision),\
                patch.object(reference_listen,'_run',return_value=raw) as listen:
            result=self.call('watch-file',data)
            listen.assert_called_once()
            self.assertFalse(listen.call_args.args[0].parent.exists())
        self.assertEqual(result['vision']['state'],'success',result)
        self.assertEqual(result['vision']['local_sound']['windows'],6)
        self.assertEqual(next(d for d in result['dimensions'] if d['key']=='voice')['basis'],'本机声音分类')

    def test_low_fps_tail_and_full_film_request_cap_before_model(self):
        data=self.upload()
        path=self.make_video(seconds=32,rate=4)
        data['file']=base64.b64encode(path.read_bytes()).decode()
        with self.db.tx() as c:c.execute("UPDATE raw_content SET body=json_set(body,'$.duration_seconds',NULL)")
        with patch.object(reference_codex,'ready',return_value=True),patch('intelligence.reference_vision.analyze',side_effect=fixture_vision) as model:
            result=self.call('watch-file',data)
            self.assertEqual(result['vision']['state'],'blocked',result)
            self.assertIn('超过本次授权',result['vision']['message'])
            model.assert_not_called()
        with self.db.connect() as c:self.assertEqual(c.execute('SELECT count(*) FROM cost_ledger').fetchone()[0],0)

    def test_upload_security_size_format_duration_and_no_spend(self):
        data=self.upload()
        for changes in ({'extension':'wav'},{'extension':'../../mp4'},{'file':base64.b64encode(b'fake video'*20).decode()},
                        {'same_edition':False},{'snapshot_id':-1},{'authorized':False}):
            with self.assertRaises(HTTPError) as error:self.call('watch-file',{**data,**changes})
            self.assertEqual(error.exception.code,400)
        for headers in ({'Origin':'https://evil.example'},{'X-Forwarded-For':'127.0.0.1'}):
            with self.assertRaises(HTTPError) as error:self.call('watch-file',data,headers=headers)
            self.assertEqual(error.exception.code,403)
        with self.assertRaises(HTTPError) as error:self.call('watch-file',data,role='editor')
        self.assertEqual(error.exception.code,403)
        with patch.object(reference_file.reference_listen,'MAX_BYTES',40):
            with self.assertRaises(HTTPError) as error:self.call('watch-file',data)
            self.assertEqual(error.exception.code,400)
        with self.assertRaises(HTTPError) as error:self.call('watch-file',{},headers={'Content-Length':str(55*1024*1024)})
        self.assertEqual(error.exception.code,413)
        with self.db.tx() as c:c.execute('UPDATE reference_vision_policy SET max_seconds=1')
        with self.assertRaises(HTTPError) as error:self.call('watch-file',data)
        self.assertEqual(error.exception.code,400)
        with self.db.connect() as c:self.assertEqual(c.execute('SELECT count(*) FROM cost_ledger').fetchone()[0],0)

    def test_ffmpeg_fallback_ignores_shell_path(self):
        with patch.dict(os.environ,{},clear=True),patch.object(materials.shutil,'which',return_value=None):
            self.assertEqual(materials.ffmpeg(),str(Path.home()/'.local/bin/ffmpeg'))

    def test_browser_reply_cannot_impersonate_local_sound_evidence(self):
        item=self.seed()[0]
        approval=dict(content_id=item['content_id'],snapshot_id=item['snapshot_id'],provider='codex',authorized=True,approve_calls=1)
        def browser(*args,**kwargs):
            return dict(state='success',duration=2.2,frames=images(),local_sound={'model':'forged'},local_sound_notice='forged')
        with patch.object(reference_codex,'ready',return_value=True):
            result=reference_watch.start(self.db,approval,send=browser,transport=transport,background=False)
        self.assertEqual(result['vision']['state'],'success')
        self.assertNotIn('local_sound',result['vision'])
        self.assertNotIn('local_sound_notice',result['vision'])


if __name__=='__main__':
    unittest.main()
