"""All model receipts here are synthetic unit-test fixtures in a temporary database."""
import copy
import hashlib
import hmac
import io
import json
import os
import sqlite3
import struct
import zlib
import subprocess
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from intelligence import seedance_prompts as director, seedance_registry as registry

MODEL='unit-test-only-seedance'
KEY='unit-test-secret-value-for-signing-not-a-real-service'
def png():
    def chunk(kind,data):
        return struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data))
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',1,1,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(b'\0\xff\0\0'))+chunk(b'IEND',b'')


def source(durations):
    shots=[]
    timings=[]
    end=0
    for i,ms in enumerate(durations):
        line='先做对照。' if not i else '只改一项。'
        s=dict(shot_id='s'+str(i),start_ms=end,end_ms=end+ms,role='演示',narration=line,subtitle=line,
               action='向右移动示例卡',visual='对照两个原创纸模型',material_source='自制场景与后期字幕',independent_generation=True,
               core_point='保持对照条件一致',source_ids=['test-source'],asset_ids=[],sound='卡片轻响',transition='动作匹配剪辑')
        end+=ms
        shots.append(s)
        timings.append(dict(shot_id=s['shot_id'],duration_ms=600,method='human_recording',
                            evidence=dict(audio_sha256='1'*64,sample_rate=16000,frames=9600),narration_sha256=hashlib.sha256(line.encode()).hexdigest()))
    script=dict(id='s-test',version=2,state='approved',current=True,format_version='short-script-v1',
                core_point='保持对照条件一致',source_ids=['test-source'],duration_seconds=end/1000,shots=shots,timings=timings,
                timing_policy={'reserve_ms':200},validation={'measured_ok':True,'can_submit':True})
    board=dict(id='b-test',version=1,script_id='s-test',script_version=2,state='approved',shots=copy.deepcopy(shots))
    return script,board


class SeedanceTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir=Path(d.name)
        self.db=sqlite3.connect(self.dir/'test.sqlite')
        self.addCleanup(self.db.close)
        env=patch.dict(os.environ,{'SEEDANCE_ATTESTOR':'test-gateway','SEEDANCE_ATTESTATION_KEY':KEY,
                                   'SEEDANCE_MODEL_IDS':MODEL,'SEEDANCE_RECEIPT_MAX_AGE_DAYS':'30','ARK_API_KEY':'fake-fixture'})
        env.start()
        self.addCleanup(env.stop)
        registry.initialize(self.db)
        self.n=0

    def receipt(self,duration,**opts):
        self.n+=1
        mode=opts.pop('mode','text_to_video')
        profile=dict(duration_ms=duration,mode=mode,ratio='9:16',resolution='test-res',native_audio=False,max_shots=1,references=[])
        profile.update(opts)
        now=time.time()
        return dict(schema=registry.VERSION,issuer='test-gateway',task_id=f'test-{self.n}',family='seedance',model_id=MODEL,
                    status='succeeded',observed_at=now-300,expires_at=now+86400,observed=profile)

    def register(self,body):
        envelope=dict(receipt=body,hmac_sha256=hmac.new(KEY.encode(),registry.canonical(body),hashlib.sha256).hexdigest())
        registry.import_attestation(self.db,envelope)

    def cap(self,duration,**opts):
        self.register(self.receipt(duration,**opts))

    def build(self,durations,*args,**opts):
        script,board=source(durations)
        return director.build(self.db,script,board,dict(model_id=MODEL,**opts))

    def image(self):
        p=self.dir/'道具原图.png'
        p.write_bytes(png())
        return registry.register_asset(self.db,p,['subject','first_frame','last_frame'],'测试用自有示例图片')

    def test_missing_and_readonly_export(self):
        s,b=source([5000])
        self.assertEqual(director.studio(self.db)['models'],[])
        preview=director.build(self.db,s,b)
        self.assertFalse(preview['ready'])
        self.assertIn('model_id',[x['field'] for x in preview['checks']])
        self.assertTrue(preview['global_prompt'] and preview['shot_prompts'][0]['prompt'])
        with self.assertRaisesRegex(ValueError,'成功回执'):
            director.export(self.db,s,b,{})

    def test_attestor_rejects_forged_revoked_stale_and_inconsistent(self):
        b=self.receipt(5000)
        with self.assertRaisesRegex(ValueError,'验签失败'):
            registry.import_attestation(self.db,{'receipt':b,'hmac_sha256':'forged'})
        with self.assertRaisesRegex(ValueError,'模式与参考素材'):
            self.cap(5000,mode='extend')
        self.register(b)
        self.assertEqual(len(director.studio(self.db)['models']),1)
        with patch.dict(os.environ,{'SEEDANCE_MODEL_IDS':'different-model'}):
            self.assertEqual(director.studio(self.db)['models'],[])
        with patch.dict(os.environ,{'SEEDANCE_ATTESTATION_KEY':'different-test-key-which-is-at-least-32-bytes'}):
            self.assertFalse(self.build([5000])['ready'])
        with patch.object(registry.time,'time',return_value=b['expires_at']+1):
            self.assertFalse(self.build([5000])['ready'])
        self.db.execute("UPDATE seedance_capability_receipt SET body=replace(body,'5000','9000')")
        self.assertEqual(director.studio(self.db)['models'],[])

    def test_non_greedy_exact_segmentation_and_independent_prompts(self):
        for ms,num in [(5000,1),(8000,2),(7000,2)]:
            self.cap(ms,max_shots=num)
        p=self.build([5000,3000,4000])
        self.assertTrue(p['ready'],p['checks'])
        self.assertEqual([x['duration_ms'] for x in p['segments']],[5000,7000])
        self.assertEqual([x['independently_renderable'] for x in p['shot_prompts']],[True,False,False])
        self.assertEqual(p['postproduction']['audio_strategy'],'postproduction')
        self.assertIn('片内 3～7 秒',p['segments'][1]['prompt'])
        self.cap(12000,max_shots=3)
        self.assertEqual(len(self.build([5000,3000,4000])['segments']),1)

    def test_no_cross_product_or_implicit_multishot_or_midshot_cuts(self):
        self.cap(5000)
        self.cap(3000,resolution='other')
        self.cap(8000,max_shots=1)
        self.assertFalse(self.build([5000,3000])['ready'])
        self.assertFalse(self.build([10000])['ready'])
        self.assertFalse(self.build([5000],ratio='16:9')['ready'])

    def test_live_asset_hash_grant_and_frame_bindings(self):
        aid=self.image()
        refs=[{'type':'image','purpose':'first_frame'},{'type':'image','purpose':'last_frame'}]
        self.cap(5000,mode='first_last_frame',references=refs)
        s,b=source([5000])
        b['shots'][0]['asset_ids']=[aid]
        opts={'model_id':MODEL,'bindings':[dict(shot_index=0,asset_id=aid,purpose=r['purpose']) for r in refs]}
        p=director.export(self.db,s,b,opts)
        self.assertEqual(len(p['frame_references']),2)
        self.assertIn('道具原图.png',p['full_prompt'])
        self.assertEqual(p['assets'][0]['shots'],[0])
        self.assertEqual(p['assets'][0]['uses'],['first_frame','last_frame'])
        self.assertNotIn('path',p['assets'][0])
        with self.assertRaisesRegex(ValueError,'未获授权'):
            director.export(self.db,s,b,dict(opts,bindings=[dict(shot_index=0,asset_id=aid,purpose='voice')]))
        path=Path(self.db.execute('SELECT path FROM seedance_asset').fetchone()[0])
        original=path.read_bytes()
        path.write_bytes(b'replaced')
        with self.assertRaisesRegex(ValueError,'指纹变化'):
            director.export(self.db,s,b,opts)
        path.write_bytes(original)
        self.db.execute('UPDATE seedance_asset SET revoked=1')
        with self.assertRaisesRegex(ValueError,'授权'):
            director.export(self.db,s,b,opts)

    def test_stale_or_modified_script_and_unmatched_reading(self):
        self.cap(5000)
        for stage,key,value in [('board','state','draft'),('board','script_version',9),('script','state','review'),
                    ('script','current',False),('script','source_ids',[]),('script','timings',[])]:
            s,b=source([5000])
            (s if stage=='script' else b)[key]=value
            self.assertFalse(director.build(self.db,s,b,{'model_id':MODEL})['ready'])
        s,b=source([5000])
        b['shots'][0]['narration']='改过的台词'
        self.assertFalse(director.build(self.db,s,b,{'model_id':MODEL})['ready'])
        b['shots'][0]['narration']=s['shots'][0]['narration']
        s['timings'][0]['duration_ms']=5000
        self.assertFalse(director.build(self.db,s,b,{'model_id':MODEL})['ready'])

    def test_resolved_audio_and_placeholders(self):
        self.cap(5000,native_audio=True)
        p=self.build([5000],audio_strategy='native')
        self.assertEqual(p['postproduction']['audio_strategy'],'mixed')
        self.assertEqual(p['postproduction']['voiceover'][0]['delivery'],'postproduction')
        self.assertEqual(p['postproduction']['sound'][0]['delivery'],'native')
        self.assertTrue(p['segments'][0]['model_parameters']['generate_audio'])
        self.assertFalse(self.build([5000],consistency={'subject':'参考图 1 中的人物'})['ready'])
        self.assertFalse(self.build([5000],consistency={'scene':'missing.png'})['ready'])

    def test_recording_only_with_real_recording_and_exact_model_clip(self):
        self.cap(5000)
        s,b=source([5000,3000])
        b['shots'][1]['independent_generation']=False
        pkg=director.build(self.db,s,b,{'model_id':MODEL})
        self.assertIn('shots[1].screen_recording',[r['field'] for r in pkg['checks']])
        self.assertEqual(pkg['segments'][1]['production_method'],'postproduction')

    def test_screen_recording_decode_and_duration(self):
        binary=os.environ.get('INTEL_FFMPEG') or shutil.which('ffmpeg')
        p=self.dir/'真实录屏.mp4'
        p.write_bytes(b'\x00\x00\x00\x18ftypisom'+b'\0'*20)
        with self.assertRaises(ValueError):
            registry.register_asset(self.db,p,['screen_recording'],'单测授权证据')
        if not binary:
            self.skipTest('需本机 FFmpeg 生成并解码时长测试素材')
        subprocess.run([binary,'-nostdin','-loglevel','error','-f','lavfi','-i','color=black:s=32x32:r=10:d=1',
                        '-an','-c:v','mpeg4','-y',str(p)],check=True)
        aid=registry.register_asset(self.db,p,['screen_recording'],'单测授权证据')
        s,b=source([5000,3000])
        self.cap(5000)
        b['shots'][1]['independent_generation']=False
        opts=dict(model_id=MODEL,bindings=[dict(shot_index=1,asset_id=aid,purpose='screen_recording')])
        package=director.build(self.db,s,b,opts)
        self.assertFalse(package['ready'])
        self.assertIn('短于',str(package['checks']))
        s,b=source([5000,1000])
        b['shots'][1]['independent_generation']=False
        self.assertTrue(director.export(self.db,s,b,opts)['ready'])

    def test_all_output_fields_check_actual_asset_references(self):
        self.cap(5000)
        for field in ('sound','transition','narration','subtitle','role'):
            s,b=source([5000])
            b['shots'][0][field]='后期加入 demo.wav'
            self.assertFalse(director.build(self.db,s,b,dict(model_id=MODEL))['ready'])
        s,b=source([5000])
        s['target_audience']='参考图 1'
        self.assertFalse(director.build(self.db,s,b,dict(model_id=MODEL))['ready'])
        s,b=source([5000])
        del s['timings'][0]['evidence']
        self.assertFalse(director.build(self.db,s,b,dict(model_id=MODEL))['ready'])

    def test_ark_reads_existing_task_and_plays_no_paid_request(self):
        now=int(time.time()-30)
        req={'model':MODEL,'content':[{'type':'text','text':'虚构演示者将教具从左推向右'}],
             'ratio':'9:16','resolution':'test-res','duration':5,'generate_audio':False}
        archive={'request':req,'response':{'id':'example-existing-task'}}
        result=dict(status='succeeded',id='example-existing-task',content={'video_url':'https://example.invalid/video'},
                    updated_at=now,**{k:req[k] for k in ('model','ratio','resolution','generate_audio')},duration='5')
        opener=Mock()
        opener.open.return_value=io.BytesIO(json.dumps(result).encode())
        with patch.object(registry,'build_opener',return_value=opener):
            registry.verify_ark(self.db,'example-existing-task',archive)
        actual=opener.open.call_args.args[0]
        self.assertEqual(actual.get_method(),'GET')
        self.assertTrue(actual.full_url.startswith(registry.ARK))
        self.assertEqual(director.studio(self.db)['models'],[])
        root=self.dir/'readonly-platform-archive'
        root.mkdir()
        archived=root/'existing.json'
        archived.write_text(json.dumps(archive))
        archived.chmod(0o400)
        root.chmod(0o500)
        self.addCleanup(root.chmod,0o700)
        with patch.dict(os.environ,{'SEEDANCE_ARK_ARCHIVE_ROOT':str(root)}),patch.object(registry,'build_opener',return_value=opener):
            opener.open.return_value=io.BytesIO(json.dumps(result).encode())
            verified=registry.verify_ark(self.db,'example-existing-task',archive,archive_path=archived)
        self.assertEqual(verified['status'],'verified')
        self.assertEqual(director.studio(self.db)['models'][0]['capabilities'][0]['max_shots'],1)
        with self.assertRaisesRegex(ValueError,'创建回执'):
            registry.verify_ark(self.db,'some-other-task',archive)
        with patch.dict(os.environ,{'ARK_API_KEY':''}):
            self.assertEqual(director.studio(self.db)['models'],[])
