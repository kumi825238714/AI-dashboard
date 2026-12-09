import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from intelligence import (douyin, xiaohongshu, douyin_three_way as three, manual_library as manual,
                          jobs, operations, ops_fusion, provider, dashboard_workspace, dashboard14,
                          reference_boxes, metric_repair, dataxapi, reference_schedule, video_structures)
from intelligence.store import Store, stamp, config, digest, pack


class Transport:
    def __init__(self):
        self.calls=[]
        self.fail_once=False
        self.base=stamp()-1000

    def api_key(self):
        return 'test-only'

    @staticmethod
    def item(i,kind='video',hydrated=True):
        return {'id':str(i),'type':kind,'title':f'AI教培实操教程 {i}',
                'url':f'https://www.douyin.com/{"note" if kind=="image" else "video"}/{i}',
                'author':{'name':'隔离测试作者'},'ext':{'duration':30},
                'metrics':{'likes':i,'comments':3 if hydrated else None,'favorites':4 if hydrated else None,'shares':287784 if hydrated else None}}

    def fetch_paid(self,endpoint,params,idem,price):
        self.calls.append((endpoint,params,idem))
        if self.fail_once:
            self.fail_once=False
            raise OSError('模拟网络中断')
        unavailable={'metrics.reposts':'platform'}
        if endpoint.endswith('trending'):
            rows=([self.item(900,'image')]+[self.item(i,hydrated=False) for i in range(100,110)] if 'cursor' not in params
                  else [self.item(i,hydrated=False) for i in range(110,124)])
            data={'items':rows,'next_cursor':'page2' if 'cursor' not in params else None}
            unavailable.update({f'metrics.{k}':'platform' for k in ('comments','favorites','shares')})
        elif endpoint.endswith('.get'):
            item=self.item(int(params['id']))
            if params['id']=='100':
                unavailable['metrics.comments']='platform'
            data={'item':item}
        else:
            start=100 if params['query']=='AI' else 200
            # Both keyword routes also need pagination; AI overlaps the hot route.
            start+=10 if 'cursor' in params else 0
            data={'items':[self.item(i) for i in range(start,start+10)],'cursor':'more' if 'cursor' not in params else None}
        pagination={}
        if endpoint.endswith('.search'):
            pagination={'next_cursor':data.pop('cursor'),'has_more':'cursor' not in params}
        return {'code':'ok','data':data,'page':pagination,'request_id':'test-'+str(len(self.calls)),
                'meta':{'capability':endpoint,'fetched_at':datetime.fromtimestamp(self.base+len(self.calls)*2,timezone.utc).isoformat(),
                        'unavailable':unavailable,'billing':{'currency':'USD','amount':price}}},200


class ManualAndThreeWayTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(dir='/tmp',prefix='hotspot-manual-unit-')
        self.addCleanup(tmp.cleanup)
        self.store=Store(Path(tmp.name)/'test.sqlite')
        with self.store.connect() as c:
            dashboard_workspace.initialize(c)
            operations.initialize(c)
            c.executescript(reference_schedule.SCHEMA+video_structures.SCHEMA)
        self.transport=Transport()
        sleep=patch.object(provider.time,'sleep')
        sleep.start();self.addCleanup(sleep.stop)

    def batch(self,**kwargs):
        return three.create(self.store,dict(view='education',**kwargs))

    def run_batch(self,**kwargs):
        batch=self.batch(**kwargs)
        return three.run(self.store,batch['id'],'admin',transport=self.transport)

    def test_three_routes_order_pagination_video_only_hydration_and_labels(self):
        result=self.run_batch()
        self.assertEqual(result['state'],'success',result)
        self.assertEqual([r['count'] for r in result['routes']],[20,20,20])
        calls=self.transport.calls
        self.assertEqual([c[0] for c in calls[:2]],['douyin.videos.trending']*2)
        self.assertEqual([c[0] for c in calls[2:22]],['douyin.videos.get']*20)
        self.assertEqual([c[1]['query'] for c in calls[22:]],['AI','AI','AI教培','AI教培'])
        self.assertTrue(all(c[1]['view']=='full' for c in calls))
        self.assertEqual(calls[1][1]['cursor'],'page2')
        self.assertEqual(calls[22][1]['sort'],'popular')
        with self.store.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM raw_content').fetchone()[0],40)
            self.assertEqual(c.execute("SELECT count(*) FROM raw_content WHERE json_extract(body,'$.content_type')='image'").fetchone()[0],0)
            cid=c.execute("SELECT id FROM raw_content WHERE external_id='101'").fetchone()[0]
            self.assertEqual(set(three.labels(c,cid)),{'douyin_hot_top20','kw_ai_top20'})
            hydrated=c.execute("SELECT metrics FROM metric_snapshot s JOIN source_evidence e ON e.id=s.evidence JOIN datax_calls d ON d.task=e.task WHERE d.endpoint='douyin.videos.get' AND json_extract(d.params,'$.id')='100'").fetchone()
            self.assertIsNone(json.loads(hydrated[0])['comments'])
            self.assertEqual(json.loads(hydrated[0])['shares'],287784)
            self.assertEqual(c.execute('SELECT count(*) FROM datax_calls').fetchone()[0],26)
            self.assertFalse(c.execute("SELECT 1 FROM datax_calls WHERE state!='settled'").fetchone())
            self.assertEqual(c.execute('SELECT count(*) FROM source_evidence').fetchone()[0],26)
            data=dashboard14.list_view(c,{'view':'education','search_batch':'douyin_hot_top20','sort':'favorites'})
            self.assertEqual(data['video_total'],20)
        self.assertEqual(three.run(self.store,result['id'],'admin',transport=self.transport)['state'],'success')
        self.assertEqual(len(calls),26)

    def test_approval_gates_idempotency_budgets_and_resume_same_call(self):
        with ThreadPoolExecutor(2) as pool:
            a,b=list(pool.map(lambda _:self.batch(),range(2)))
        self.assertEqual(a['id'],b['id'])
        self.assertEqual(a['cap_usd'],0.166)
        with self.assertRaises(PermissionError):
            three.run(self.store,a['id'],'editor',transport=self.transport)
        self.assertFalse(self.transport.calls)
        self.transport.fail_once=True
        result=three.run(self.store,a['id'],'admin',transport=self.transport)
        self.assertEqual(result['state'],'blocked')
        self.assertEqual(len(self.transport.calls),1)
        result=three.run(self.store,a['id'],'admin',transport=self.transport)
        self.assertEqual(result['state'],'success',result)
        self.assertEqual(self.transport.calls[0][2],self.transport.calls[1][2])
        with self.store.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM datax_calls').fetchone()[0],26)

    def test_page_limit_and_budget_stop_before_payment(self):
        batch=self.batch(max_pages=1)
        with self.store.tx() as c:
            cfg=config(c);cfg['datax_daily_usd']=0.01
            c.execute('UPDATE settings SET body=?',(pack(cfg),))
        with self.assertRaisesRegex(ValueError,'预算'):
            three.run(self.store,batch['id'],'admin',transport=self.transport)
        self.assertEqual(len(self.transport.calls),0)
        with self.store.tx() as c:
            cfg=config(c);cfg['datax_daily_usd']=0.3
            c.execute('UPDATE settings SET body=?',(pack(cfg),))
        result=three.run(self.store,batch['id'],'admin',transport=self.transport)
        self.assertEqual(result['state'],'partial')
        self.assertEqual([r['count'] for r in result['routes']],[10,10,10])

    def seed(self):
        self.run_batch(max_pages=1)
        with self.store.connect() as c:
            return c.execute("SELECT id FROM raw_content WHERE external_id='101'").fetchone()[0]

    def test_manual_crud_filter_atomic_binding_frozen_project_and_bad_input(self):
        cid=self.seed()
        with self.store.tx() as c:
            with self.assertRaises(PermissionError):
                manual.write(c,{'content_id':cid},'viewer')
            first=manual.write(c,{'action':'save','content_id':cid,'tags':['AI实操'],'note':'借鉴节奏'},'editor')
            manual.write(c,{'action':'save','content_id':cid,'tags':['爆款开头']},'editor')
            self.assertEqual(manual.listing(c)['summary']['total'],1)
            row=manual.listing(c,{'tag':'AI实操','batch':'kw_ai_top20','sort':'favorites'})['items'][0]
            self.assertEqual(row['note'],'借鉴节奏')
            self.assertEqual(row['metrics']['shares'],287784)
            project=ops_fusion.write(c,'fusion',{'action':'create_project','title':'原创测试','idea':'自有讲师演示'},'editor')
            result=manual.write(c,{'content_id':cid,'boxes':list(reference_boxes.BOXES),'project_id':project['id']},'editor')
            self.assertEqual(len(result['items']),4)
            row=manual.listing(c)['items'][0]
            self.assertEqual(len(row['boxes']),4)
            self.assertEqual(row['projects'][0]['id'],project['id'])
            before=c.execute('SELECT body FROM ops_original_project WHERE id=?',(project['id'],)).fetchone()[0]
            manual.write(c,{'action':'update','content_id':cid,'tags':['选题备选'],'note':'更新','sync':True},'editor')
            self.assertEqual(manual.listing(c)['items'][0]['tags'],['选题备选'])
            manual.write(c,{'action':'remove','content_id':cid},'editor')
            self.assertEqual(manual.listing(c)['summary']['total'],0)
            self.assertEqual(before,c.execute('SELECT body FROM ops_original_project WHERE id=?',(project['id'],)).fetchone()[0])
            c.execute('DELETE FROM reference_box_item')
            with self.assertRaises((LookupError,ValueError)):
                manual.write(c,{'content_id':cid,'boxes':['motion'],'project_id':'missing'},'editor')
            self.assertEqual(c.execute('SELECT count(*) FROM reference_box_item').fetchone()[0],0)
            self.assertEqual(manual.listing(c)['summary']['total'],0)
            for values in ({'boxes':[{}]},{'snapshot_id':True},{'tags':'bad'},{'metrics':{'shares':0}}):
                with self.assertRaises(ValueError):
                    manual.write(c,dict(content_id=cid,**values),'editor')
            self.assertTrue(first['snapshot_id'])

    def test_fallback_keeps_original_snapshot_metadata_and_event_resolution(self):
        cid=self.seed()
        with self.store.tx() as c:
            original=manual.resolve(c,{'content_id':cid})
            job={'platform':'douyin','scope':'snapshot','target':'101'}
            task=jobs.create(c,'collect',job)
            normalized=douyin.normalize_record({'external_id':'101','title':'失败刷新标题','metrics':{'likes':1}})
            jobs.record_collection(c,task,job,dict(status='failed',observed_at=stamp()-1,items=[normalized],
                response={},source_url='https://www.douyin.com/video/101'),config(c))
            result=manual.write(c,{'content_id':cid,'snapshot_id':999999},'editor')
            self.assertEqual(result['snapshot_id'],original['snapshot_id'])
            saved=manual.listing(c)['items'][0]
            self.assertEqual(saved['title'],original['title'])
            self.assertEqual(saved['observed_at'],original['observed_at'])
            event=c.execute('SELECT event FROM hotspot_event_member WHERE content=?',(cid,)).fetchone()[0]
            self.assertTrue(manual.resolve(c,{'event_id':event})['snapshot_id'])
            boxes=manual.write(c,{'content_id':cid,'boxes':['hotspot','motion']},'editor')['items']
            self.assertEqual(boxes['hotspot']['snapshot_id'],original['snapshot_id'])
            self.assertNotIn('失败刷新标题',str(boxes['hotspot']['extracted']))

    def test_http_permissions_read_filters_and_audit(self):
        import threading
        from urllib.request import Request, urlopen
        from urllib.error import HTTPError
        from intelligence import service
        cid=self.seed()
        server=service.LocalServer(('127.0.0.1',0),self.store,{'viewer':'qa-viewer','editor':'qa-editor','admin':'qa-admin'})
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        def request(path, data=None, role=None):
            headers={'X-Local-Dashboard':'view','Content-Type':'application/json'}
            if role:
                headers['Authorization']='Bearer qa-'+role
            req=Request(f'http://127.0.0.1:{server.server_port}/api/'+path,headers=headers,
                        data=pack(data).encode() if data is not None else None)
            with urlopen(req,timeout=10) as response:
                return json.load(response)
        self.assertEqual(request('references/manual')['summary']['total'],0)
        with self.assertRaises(HTTPError) as denied:
            request('references/manual',{'content_id':cid},'viewer')
        self.assertEqual(denied.exception.code,403)
        request('references/manual',{'content_id':cid,'tags':['HTTP']},'editor')
        self.assertEqual(request('ops/manualLibrary?sort=favorites&tag=HTTP')['total'],1)
        self.assertEqual(request('references/resolve?content_id='+cid)['content_id'],cid)
        with self.assertRaises(HTTPError) as denied:
            request('dashboard/collect-douyin-three-way',{'action':'approve_run','id':self.batch()['id']},'editor')
        self.assertEqual(denied.exception.code,403)
        with self.store.connect() as c:
            self.assertTrue(c.execute("SELECT 1 FROM audit WHERE role='editor' AND resource='/api/references/manual'").fetchone())

    def test_register_existing_and_new_paid_link_never_collects_unapproved(self):
        cid=self.seed()
        result=manual.register_existing(self.store,{'target':cid},'editor')
        self.assertEqual(result['content_id'],cid)
        for target in ('https://www.douyin.com/note/987654','https://v.douyin.com/abc123/',
                       'https://www.xiaohongshu.com/explore/123456789012345678901234'):
            a=manual.register_existing(self.store,{'target':target},'editor')
            b=manual.register_existing(self.store,{'target':target},'editor')
            self.assertEqual((a['state'],a['task']),('approval',b['task']))
        for target in ('https://evil.invalid/video/123','https://www.douyin.com/user/abc','unknown-id'):
            with self.assertRaises(ValueError):
                manual.register_existing(self.store,{'target':target},'editor')

    def test_bilibili_registration_collects_free_snapshot_and_deduplicates(self):
        target='https://www.bilibili.com/video/BV1fmKc6DEWk/'
        response={'code':0,'data':{'bvid':'BV1fmKc6DEWk','title':'免费快照验收','stat':{'like':7,'reply':2,'favorite':3,'share':0}}}
        with patch.object(jobs,'network',return_value=lambda url:response) as network:
            first=manual.register_existing(self.store,{'target':target},'editor')
            second=manual.register_existing(self.store,{'target':target},'editor')
        self.assertEqual(first['content_id'],second['content_id'])
        self.assertEqual(network.call_count,1)
        with self.store.connect() as c:
            row=manual.listing(c)['items'][0]
            self.assertEqual(row['metrics']['shares'],0)
            self.assertEqual(c.execute('SELECT count(*) FROM datax_calls').fetchone()[0],0)

    def test_unconfirmed_receipt_stops_next_route_without_bypassing_ledger(self):
        original=self.transport.fetch_paid
        def unpaid(endpoint,params,idem,price):
            envelope,status=original(endpoint,params,idem,price)
            envelope['meta'].pop('billing')
            envelope.pop('request_id')
            return envelope,status
        self.transport.fetch_paid=unpaid
        result=self.run_batch(max_pages=1)
        self.assertEqual(result['state'],'blocked')
        self.assertEqual(len(self.transport.calls),1)
        self.assertIn('回执',result['message'])
        with self.store.connect() as c:
            self.assertEqual(c.execute('SELECT state FROM datax_calls').fetchone()[0],'unconfirmed')

    def test_shares_withheld_safety_and_deterministic_repair(self):
        for module,raw in ((douyin,{'external_id':'123','metrics':{'shares':287784}}),
                           (xiaohongshu,{'id':'123456789012345678901234','type':'video','metrics':{'shares':287784}})):
            for withheld in ({'metrics.reposts'},):
                self.assertEqual(module.normalize_record(raw,withheld)['metrics']['shares'],287784)
            for field in ('metrics.shares','metrics.share_count','metrics','metrics.shareCount'):
                self.assertIsNone(module.normalize_record(raw,{field})['metrics']['shares'])
            self.assertIsNone(module.normalize_record(dict(raw,approximate=[{'field':'metrics.shares'}]))['metrics']['shares'])
        self.seed()
        with self.store.tx() as c:
            row=c.execute("SELECT s.id,s.raw FROM metric_snapshot s WHERE json_extract(s.metrics,'$.shares')=287784 LIMIT 1").fetchone()
            c.execute("UPDATE metric_snapshot SET metrics=json_set(metrics,'$.shares',null) WHERE id=?",(row['id'],))
            self.assertEqual(metric_repair.repair_shares(c),[{'snapshot_id':row['id'],'content_id':c.execute('SELECT content FROM metric_snapshot WHERE id=?',(row['id'],)).fetchone()[0],'shares':287784}])
            self.assertIsNone(json.loads(c.execute('SELECT metrics FROM metric_snapshot WHERE id=?',(row['id'],)).fetchone()[0])['shares'])
            metric_repair.repair_shares(c,apply=True)
            self.assertEqual(metric_repair.repair_shares(c),[])
            self.assertEqual(row['raw'],c.execute('SELECT raw FROM metric_snapshot WHERE id=?',(row['id'],)).fetchone()[0])


if __name__=='__main__':
    unittest.main()
