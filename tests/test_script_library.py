"""Script library contract and browser workflows on fresh disposable SQLite databases."""
import base64
import io
import json
import os
import sqlite3
import unittest
import wave
from copy import deepcopy
from urllib.error import HTTPError
from urllib.parse import urlencode
from unittest.mock import patch

from intelligence import script_library as lib, script_performance as perf, operations, video_structures
from intelligence import ops_script_library as api, store, dashboard_production as production
from tests import test_operations
from tests import test_dashboard_production
from tests import test_video_structures


class ScriptLibraryTest(unittest.TestCase):
    def setUp(self):
        self.h=test_operations.OperationsTest(); self.h.setUp(); self.addCleanup(self.h.doCleanups)
        self.db=self.h.db; self.call=self.h.call

    def write(self,action,role='editor',**data):
        return self.call('scriptLibrary',dict(action=action,**data),role)

    def read(self,**q):
        return self.call('scriptLibrary?'+urlencode(q))

    def create(self,**data):
        d=lib.base();d.update(data)
        return self.write('create',source_type='manual',script=d)

    def account(self,name='account',platform='douyin'):
        return self.write('account',platform=platform,external_id=name,name=name,authorized=True)['id']

    def publish(self,row,aid,eid='100',value=.5,at=None,**metrics):
        at=at or store.stamp()-3600
        return self.write('publish',publication=dict(script_id=row['id'],version=row['version'],account_id=aid,platform='douyin',
          external_id=eid,published_url='https://www.douyin.com/video/'+eid,published_at=at-3600,observed_at=at,
          metrics=dict(views=100,likes=10,comments=0,favorites=0,shares=0,leads=0,retention_3s=value,completion_rate=value,**metrics),
          source_url='https://example.org/authorized-export',provenance='隔离测试回执，非真实业务数据'))

    def bad(self,action,code=400,role='editor',**data):
        with self.assertRaises(HTTPError) as error:
            self.write(action,role,**data)
        self.assertEqual(error.exception.code,code)

    def test_roles_atomic_audit_and_idempotency(self):
        d=dict(source_type='manual',script=lib.base(),request_id='once')
        self.bad('create',403,'viewer',**d)
        row=self.write('create',**d)
        self.assertEqual(row,self.write('create',**d))
        self.bad('create',**dict(d,script=dict(lib.base(),title='different')))
        self.bad('policy',403,min_samples=3,percentile=75,low_streak=3,window_hours=24)
        with self.db.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM library_asset').fetchone()[0],1)
            self.assertEqual(c.execute("SELECT count(*) FROM audit WHERE action='script_library:create'").fetchone()[0],1)
        # Rollback business records if audit insertion fails in the same transaction.
        with self.db.tx() as c:
            c.execute("CREATE TRIGGER reject_library_audit BEFORE INSERT ON audit WHEN NEW.action='script_library:create' BEGIN SELECT RAISE(ABORT,'test audit failure'); END")
        self.bad('create',source_type='manual',script=lib.base('Rollback'))
        self.assertEqual(self.read()['total'],1)

    def test_four_layers_validation_and_system_tags(self):
        for field in ('view','source','state','performance','duration','hook_type'):
            with self.assertRaises(HTTPError) as error:
                self.read(**{field:'invalid'})
            self.assertEqual(error.exception.code,400)
        for change in ({'performance':['高完播率']},{'state':'gold_template'},{'timings':[]}):
            self.bad('create',source_type='manual',script=dict(lib.base(),**change))
        for mutate in ('gap','hook','course','tag','rate','asset'):
            d=lib.base()
            if mutate=='gap':d['shots'][1]['start_ms']+=1
            if mutate=='hook':d['hook']['line']='different'
            if mutate=='course':d['course_ids']=['unknown']
            if mutate=='tag':d['tags']['performance']=['高完播率']
            if mutate=='rate':d['shots'][0]['end_ms']=True
            if mutate=='asset':d['shots'][0]['asset_ids']=['unknown']
            self.bad('create',source_type='manual',script=d)
        d=lib.base();d['shots'][1]['narration']='这是过长口播。'*100
        row=self.create(**d)
        self.assertTrue(self.read(**row)['item']['validation']['warnings'])

    def test_frozen_history_diff_favorite_and_old_api(self):
        row=self.create();self.write('star',**row)
        edited=self.write('edit',**row,script={'title':'第二版'})
        detail=self.read(**edited,compare=1)
        self.assertEqual([h['version'] for h in detail['history']],[2,1])
        self.assertIn('+  "title": "第二版"',detail['diff'])
        self.assertEqual(self.read(view='scriptFavorites')['items'][0]['version'],1)
        self.assertEqual(self.call('scriptFavorites')['items'][0]['version'],1)
        self.bad('edit',**row,script={'title':'过期覆盖'})
        with self.db.tx() as c:
            with self.assertRaises(sqlite3.IntegrityError):
                c.execute("UPDATE library_version SET body='{}' WHERE script_id=?",(row['id'],))
        self.write('unstar',**row);self.write('star',**row)
        self.assertEqual(self.read(view='scriptFavorites')['total'],1)

    def test_combined_seven_dimensions_paging_and_hook_search(self):
        for i in range(26):self.create(title='检索'+str(i))
        self.assertEqual(len(self.read()['items']),25)
        self.assertEqual(len(self.read(page=2)['items']),1)
        q={k:v[0] for k,v in lib.TAGS.items()}
        self.assertEqual(self.read(**q,q='检索',hook_q='哪一步',source='manual',state='draft',audience='AI')['total'],26)
        self.assertEqual(self.read(**dict(q,goal=lib.TAGS['goal'][1]))['total'],0)

    def test_batch_import_all_or_nothing(self):
        items=[{'source_type':'manual','script':lib.base('first')},{'source_type':'manual','script':lib.base('second')}]
        items[1]['script']['shots'][1]['start_ms']=1
        self.bad('batch_import',items=items)
        self.assertEqual(self.read()['total'],0)
        items[1]['script']=lib.base('second')
        self.assertEqual(len(self.write('batch_import',items=items)['items']),2)

    def test_extract_copy_archive_delete_and_references(self):
        row=self.create(); detail=self.read(**row)
        self.assertEqual(detail['teleprompter'],'哪一步错了？\n核对条件。\n试试这一步。')
        self.assertIn('音效',detail['storyboard'])
        mother=self.write('extract',**row);template=self.read(**mother)['item']
        self.assertTrue(template['is_template']);self.assertEqual(template['duration_seconds'],15)
        self.assertEqual(template['source']['parent_id'],row['id'])
        self.bad('delete',**row)
        self.write('archive',**row,archived=True)
        self.assertTrue(self.read(**row)['item']['archived'])
        self.write('archive',**row,archived=False)
        self.assertFalse(self.read(**row)['item']['archived'])
        self.write('delete',**mother)
        self.write('delete',**row)
        self.assertEqual(self.read()['total'],0)

    def test_full_duration_handoff_and_seedance_gate(self):
        d=lib.base(seconds=75);row=self.create(**d)
        self.assertEqual(self.read(**row)['item']['tags']['duration'],'60 秒以上')
        self.bad('handoff',**row,kind='seedance',owner='测试',due_date='2026-12-20')
        for kind in ('editPlan','shootPlan'):
            result=self.write('handoff',**row,kind=kind,owner='测试',due_date='2026-12-20')
            self.assertIn('75000',result['document'])
            self.assertEqual(self.call(kind)['total'],1)
        self.bad('delete',**row)

    def test_real_wav_measurements_freeze_and_invalidate_on_rewrite(self):
        row=self.create();asset=self.read(**row)['item'];audio=io.BytesIO()
        with wave.open(audio,'wb') as w:
            w.setparams((1,2,8000,0,'NONE','NONE'));w.writeframes(b'\x00\x10\x00\xf0'*2000)
        recordings=[dict(shot_id=s['shot_id'],narration_sha256=s['narration_sha256'],audio_base64=base64.b64encode(audio.getvalue()).decode()) for s in asset['shots']]
        measured=self.write('measure',**row,recordings=recordings)
        self.assertEqual(measured['version'],2)
        self.assertTrue(self.read(**measured)['item']['validation']['measured_ok'])
        shots=deepcopy(asset['shots']);shots[1]['narration']='改了台词'
        changed=self.write('edit',**measured,script={'shots':shots})
        self.assertFalse(self.read(**changed)['item']['validation']['measured_ok'])
        self.assertEqual(self.read(**row)['item']['timings'],[])

    def test_publish_unknown_zero_idempotency_and_identity(self):
        row=self.create();aid=self.account();pub=self.publish(row,aid,value=0)
        self.assertIsNone(pub['metrics']['conversions']);self.assertEqual(pub['metrics']['leads'],0)
        self.assertEqual(self.read(**row)['item']['state'],'published')
        self.assertEqual(self.publish(row,aid,value=0,at=pub['observed_at'])['id'],pub['id'])
        self.bad('delete',**row)
        data={k:v for k,v in pub.items() if k not in ('id','saved_at')}
        for altered in ({'published_url':'https://evil.example/video/100'},{'published_url':'https://www.douyin.com/video/999'},{'metrics':{'completion_rate':1.5}},{'metrics':{'views':-1}},{'observed_at':0}):
            self.bad('publish',publication=dict(data,**altered))
        another=self.create(title='其他版本')
        self.bad('publish',publication=dict(data,script_id=another['id']))

    def test_account_insufficient_gate_and_no_cross_account_leak(self):
        aid=self.account(); other=self.account('other');row=self.create()
        for i in range(5):self.publish(row,other,str(i),.1)
        self.publish(row,aid,'100',.9)
        report=self.read(account=aid)['insights']
        self.assertEqual(report['top'],[]);self.assertIn('不足',report['message'])
        self.assertEqual(report['current'],1)
        self.assertNotIn('高完播率',self.read()['items'][0]['performance'])

    def test_performance_tags_promotion_recommendation_and_low_streak(self):
        aid=self.account();baseline=self.create(title='基线')
        for i in range(5):self.publish(baseline,aid,str(i),.2)
        d=lib.base('高表现结构');d['tags']['narrative']=lib.TAGS['narrative'][1]
        row=self.create(**d)
        for i in range(5,9):self.publish(row,aid,str(i),.9)
        self.assertEqual(self.read(**row)['item']['state'],'gold_template')
        self.assertIn('高完播率',next(x for x in self.read()['items'] if x['id']==row['id'])['performance'])
        insight=self.read(account=aid)['insights']
        self.assertEqual(len(insight['top']),1);self.assertEqual(insight['top'][0]['samples'],4)
        self.assertTrue(insight['top'][0]['evidence_ids']);self.assertTrue(insight['warnings'])
        # Repeated snapshots of one work never increase sample count.
        old=insight['current'];pub=insight['publications'][0]
        revision={k:v for k,v in pub.items() if k not in ('id','saved_at')}
        revision['observed_at']+=10
        self.write('publish',publication=revision)
        self.assertEqual(self.read(account=aid)['insights']['current'],old)

    def test_manual_gold_requires_admin_real_bound_receipt_and_reason(self):
        row=self.create();aid=self.account();pub=self.publish(row,aid)
        self.bad('promote',403,**row,publication_id=pub['id'],reason='真实回执核准')
        self.bad('promote',role='admin',**row,publication_id='missing',reason='不存在')
        self.write('promote','admin',**row,publication_id=pub['id'],reason='已核对授权导出高表现')
        self.assertEqual(self.read(**row)['item']['state'],'gold_template')

    def test_weibo_weixin_and_legacy_accounts_listing(self):
        for platform in ('weibo','weixin'):
            aid=self.account(platform,platform);row=self.create(title=platform);now=store.stamp()-3600
            url='https://weibo.com/123/abc' if platform=='weibo' else 'https://channels.weixin.qq.com/platform/post/abc'
            self.write('publish',publication=dict(script_id=row['id'],version=1,account_id=aid,platform=platform,external_id='abc',
               published_url=url,published_at=now-3600,observed_at=now,metrics={'views':0},provenance='隔离回执',source_url='https://example.org/export'))
        accounts=self.call('ownAccounts')['accounts']
        self.assertEqual(len(accounts),2)
        self.assertIsNone(next(a for a in accounts if a['platform']=='weixin')['url'])

    def test_browser_library_edit_favorite_copy_and_mobile(self):
        with patch.dict(os.environ,{'OPS_TEST_WIDTH':'390'}):
            self.browser_flow()

    def test_browser_library_desktop(self):
        with patch.dict(os.environ,{'OPS_TEST_WIDTH':'1440'}):
            self.browser_flow()

    def browser_flow(self):
        row=self.create(title='浏览器隔离脚本')
        self.h.browser('''
          await go("scripts");check(text().includes("浏览器隔离脚本"),"脚本列表");
          click("star");await wait(()=>!!$('[data-local="unstar"]'));
          await go("scriptFavorites");check(text().includes("浏览器隔离脚本"),"冻结收藏");
          click("open");await wait(()=>!!$('[data-library="edit"]'));
          const segments=[...document.querySelectorAll('.library-detail .shot-timeline-segment')];
          const track=$('.library-detail .shot-timeline-track').getBoundingClientRect();
          check(segments.length===3&&segments.every((segment,i)=>Math.abs(segment.querySelector('rect').getBoundingClientRect().width/track.width-[.2,.6,.2][i])<.005),"时间轴按真实 3/9/3 秒比例呈现");
          check(document.querySelectorAll('.library-detail .shot-card').length===3,"结构化分镜卡片");
          check(document.querySelector('.library-detail').scrollWidth<=document.querySelector('.library-detail').clientWidth,"详情弹窗无横向溢出");
          $('[data-library="edit"]').click();await submit({title:"浏览器第二版"});
          await go("scriptHistory");check(text().includes("浏览器第二版")&&text().includes("浏览器隔离脚本"),"双版本历史");
          click("open");await wait(()=>!!$('[data-library="diff"]'));$('[data-library="diff"]').click();
          await wait(()=>$("#library-diff").textContent.includes("浏览器第二版"));
          let copied="";Object.defineProperty(navigator,"clipboard",{configurable:true,value:{writeText:async t=>{copied=t;}}});
          $('[data-library="copyText"]').click();await wait(()=>copied.includes("核对条件"));
          $('[data-library="copyBoard"]').click();await wait(()=>copied.includes("转场"));
          $("#close").click();await go("structureTemplates");await go("retrospective");await go("fusion");
          check(text().includes("脚本库结构套用"),"融合入口");
          await go("scripts");click("account");await submit({platform:"douyin",external_id:"ui-account",name:"UI 隔离账号",authorized:true});
          click("open");await wait(()=>!!$('[data-library="publish"]'));$('[data-library="publish"]').click();
          await submit({external_id:"123456",published_url:"https://www.douyin.com/video/123456",published_at:"2026-12-01T10:00",observed_at:"2026-12-02T10:00",views:"100",leads:"0",completion_rate:"0.5",source_url:"https://example.org/export",provenance:"隔离 UI 回执"});
          check(text().includes("已发布实战稿"),"发布状态");
          click("open");await wait(()=>!!$('[data-library="handoff"]'));$('[data-library="handoff"]').click();
          await submit({kind:"shootPlan",owner:"UI 测试",due_date:"2026-12-20"});await go("shootPlan");
          check(text().includes("浏览器第二版"),"真人拍摄通告联通");
          check(document.documentElement.scrollWidth<=innerWidth,"页面无横向溢出");
        ''')

    def test_browser_viewer_cannot_mutate(self):
        self.create(title='游客冻结可读')
        self.h.browser('''
          await go("scripts");check(text().includes("游客冻结可读"),"游客可读");
          check(!$('[data-local="new"]')&&!$('[data-local="star"]'),"无写入按钮");
          click("open");await wait(()=>!!$('[data-library="copyText"]'));
          check(!$('[data-library="edit"]')&&!$('[data-library="publish"]'),"无版本写入按钮");
        ''',guest=True)


class ScriptLibrarySourceTest(unittest.TestCase):
    def test_external_report_import_strips_original_and_is_idempotent(self):
        h=test_video_structures.StructureTests();h.setUp();self.addCleanup(h.doCleanups);h.collect(subtitles=h.cues)
        report=video_structures.analyze(h.c,video_structures.candidates(h.c)['items'][0]['content_id'])
        # initialize runs DDL; use a separate initialized connection after the fixture transaction.
        h.c.commit()
        with h.store.connect() as c:
            from intelligence import production_courses
            operations.initialize(c);c.executescript(production_courses.SCHEMA)
        with h.store.tx() as c:
            data=dict(action='import',source_type='external',report_id=report['id'])
            row=api.write(c,'scripts',data,'editor');again=api.write(c,'scripts',data,'editor')
            self.assertEqual(row,again);asset=lib.get(c,**{'sid':row['id'],'version':1})
            self.assertEqual(asset['source']['snapshot_id'],report['snapshot_id'])
            self.assertNotIn(h.cues[0]['text'],pack(asset))
            self.assertTrue(asset['is_template'])

    def test_ai_import_apply_fusion_and_production_gate(self):
        h=test_dashboard_production.ProductionTest();h.setUp();self.addCleanup(h.doCleanups);h.script()
        with h.store.connect() as c:
            from intelligence import production_courses
            operations.initialize(c);c.executescript(video_structures.SCHEMA+production_courses.SCHEMA)
        with h.store.tx() as c:
            course=production_courses.save(c,{'title':'授权测试课程','direction':'使用自己的文档核验 RAG 检索结果',
                'keywords':['RAG'],'source_url':'https://example.org/course','active':True})
            data=dict(action='import',source_type='ai_original',production_id=h.sid,production_version=1)
            row=api.write(c,'scripts',data,'editor');asset=lib.get(c,row['id'],1)
            self.assertEqual(asset['source']['event_id'],h.event)
            self.assertTrue(asset['source']['source_ids'])
            template=api.write(c,'scripts',dict(action='extract',**row),'editor')
            from intelligence import ops_fusion
            form=dict(action='apply_script_template',**template,event_id=h.event,topic_id=h.topic,topic_version=1)
            result=ops_fusion.write(c,'fusion',form,'editor')
            self.assertEqual(result,ops_fusion.write(c,'fusion',form,'editor'))
            saved=production.event_state(c,h.event)['scripts'][-1]
            self.assertEqual(saved['id'],result['production_id']);self.assertEqual(saved['state'],'draft')
            self.assertEqual([s['end_ms'] for s in saved['shots']],[s['end_ms'] for s in asset['shots']])
            with self.assertRaises(ValueError):
                production.apply(c,h.event,dict(action='submit_script',script_id=saved['id'],revision=production.event_state(c,h.event)['revision']),'editor')
            with self.assertRaises(ValueError):
                ops_fusion.write(c,'fusion',dict(form,topic_version=2),'editor')
            self.assertEqual(c.execute('SELECT count(*) FROM cost_ledger').fetchone()[0],0)
            handoff=api.write(c,'scripts',dict(action='handoff',id=result['id'],version=1,kind='seedance',owner='测试',due_date='2026-12-20'),'editor')
            self.assertEqual(handoff['production_id'],saved['id'])
            long_shots=deepcopy(asset['shots']);long_shots[-1]['end_ms']=90000
            longer=api.write(c,'scripts',dict(action='edit',**row,script={'shots':long_shots}),'editor')
            longer=api.write(c,'scripts',dict(action='edit',**longer,script={'course_ids':[course['id']]}),'editor')
            long_result=api.write(c,'scripts',dict(action='apply',**longer,event_id=h.event,topic_id=h.topic,topic_version=1),'editor')
            self.assertIsNone(long_result['production_id'])
            self.assertEqual(lib.get(c,long_result['id'],1)['duration_seconds'],90)
            self.assertIn('授权测试课程',lib.get(c,long_result['id'],1)['ending']['course_anchor'])
            self.assertIn(course['id'],lib.get(c,long_result['id'],1)['course_ids'])


def pack(value):
    return json.dumps(value,ensure_ascii=False)
