"""Bounded, resumable, approval-gated DataX searches; every call uses provider's ledger."""
from . import operation_progress as progress
import json
from . import dataxapi, douyin, jobs, provider, video_scope
from .store import config, day, digest, pack, stamp, uid

ROUTES = {
    'douyin_hot_top20': ('抖音热榜前20', {'scope':'hot','board':'high_like'}),
    'kw_ai_top20': ('AI 关键词前20', {'scope':'keyword','query':'AI','sort':'popular'}),
    'kw_ai_edu_top20': ('AI教培 关键词前20', {'scope':'keyword','query':'AI教培','sort':'popular'}),
}
CORE = ('likes','comments','favorites','shares')
SCHEMA = """
CREATE TABLE IF NOT EXISTS douyin_search_batch(
 id TEXT PRIMARY KEY, request_key TEXT UNIQUE NOT NULL, view TEXT NOT NULL,
 max_pages INTEGER NOT NULL, cap_micros INTEGER NOT NULL, state TEXT NOT NULL,
 created_at REAL NOT NULL, approved_at REAL, approved_by TEXT, token TEXT, lease_until REAL,
 message TEXT NOT NULL DEFAULT '待管理员审批');
CREATE TABLE IF NOT EXISTS douyin_search_step(
 batch_id TEXT REFERENCES douyin_search_batch(id), step_key TEXT NOT NULL,
 task TEXT UNIQUE REFERENCES tasks(id), PRIMARY KEY(batch_id,step_key));
CREATE TABLE IF NOT EXISTS video_search_membership(
 batch_id TEXT REFERENCES douyin_search_batch(id), route TEXT NOT NULL,
 content_id TEXT REFERENCES raw_content(id), position INTEGER NOT NULL,
 PRIMARY KEY(batch_id,route,content_id), UNIQUE(batch_id,route,position));
CREATE INDEX IF NOT EXISTS search_membership_content ON video_search_membership(content_id);
"""


def price(job):
    return provider.micros(dataxapi.CAPABILITIES[douyin.datax_request(job)[0]][2])


def describe(c, key):
    if not isinstance(key,str) or not 1<=len(key)<=128:
        raise ValueError('检索批次 ID 无效')
    row = c.execute('SELECT * FROM douyin_search_batch WHERE id=?',(key,)).fetchone()
    if not row:
        raise LookupError('检索批次不存在')
    result = {k:row[k] for k in ('id','view','max_pages','state','created_at','approved_at','message')}
    result['routes'] = [dict(key=route,label=label,unit_usd=price(job)/1e6,
                             count=c.execute('SELECT count(*) FROM video_search_membership WHERE batch_id=? AND route=?',(key,route)).fetchone()[0])
                        for route,(label,job) in ROUTES.items()]
    result['cap_usd'] = row['cap_micros']/1e6
    result['hydration_unit_usd'] = price({'scope':'snapshot','target':'1'})/1e6
    used = c.execute('SELECT coalesce(sum(coalesce(actual_micros,cap_micros)),0) FROM datax_calls WHERE day=?',(day(),)).fetchone()[0]
    result['remaining_daily_usd'] = max(0,provider.micros(config(c)['datax_daily_usd'])-used)/1e6
    result['spent_usd'] = c.execute('''SELECT coalesce(sum(coalesce(d.actual_micros,d.cap_micros)),0)
        FROM douyin_search_step s JOIN datax_calls d ON d.task=s.task WHERE batch_id=?''',(key,)).fetchone()[0]/1e6
    result['budget_ready'] = result['remaining_daily_usd'] >= result['cap_usd']-result['spent_usd']
    return result


def create(store, data):
    if set(data)-{'action','view','max_pages','request_key'} or data.get('view','all') not in video_scope.SCOPES:
        raise ValueError('请选择有效的视频范围')
    pages = data.get('max_pages',3)
    if type(pages) is not int or not 1<=pages<=5:
        raise ValueError('每路最大页数须为 1–5')
    key = data.get('request_key')
    if key is not None and (not isinstance(key,str) or not 1<=len(key)<=128):
        raise ValueError('无效的批次幂等键')
    view=data.get('view','all')
    # The implicit key shares a short observation window; failed batches always resume by ID.
    request_key=key or digest(['three-way-v1',view,pages,int(stamp()//600)])
    cap=sum(price(job)*pages for _,job in ROUTES.values())+20*price({'scope':'snapshot','target':'1'})
    with store.tx() as c:
        old=c.execute('SELECT * FROM douyin_search_batch WHERE request_key=?',(request_key,)).fetchone()
        if old and (old['view']!=view or old['max_pages']!=pages):
            raise ValueError('幂等键已用于其他参数')
        if not old:
            old=c.execute("SELECT * FROM douyin_search_batch WHERE state IN ('approval','running','blocked') ORDER BY created_at DESC LIMIT 1").fetchone()
        batch=old['id'] if old else uid()
        if not old:
            c.execute('''INSERT INTO douyin_search_batch(id,request_key,view,max_pages,cap_micros,state,created_at)
                         VALUES(?,?,?,?,?,'approval',?)''',(batch,request_key,view,pages,cap,stamp()))
        return dict(describe(c,batch),reused=bool(old))


def labels(c, cid):
    return [r[0] for r in c.execute('SELECT DISTINCT route FROM video_search_membership WHERE content_id=? ORDER BY route',(cid,))]


def latest_members(c, route):
    return {r[0] for r in c.execute('''SELECT content_id FROM video_search_membership WHERE route=? AND batch_id=(
        SELECT b.id FROM douyin_search_batch b JOIN video_search_membership m ON m.batch_id=b.id
        WHERE m.route=? ORDER BY b.created_at DESC LIMIT 1)''',(route,route))}


def _call(store, batch, token, step, job, *, route=None, transport=None):
    job=dict(job,platform='douyin',three_way_batch=batch)
    with store.tx() as c:
        b=c.execute('SELECT * FROM douyin_search_batch WHERE id=? AND token=? AND lease_until>?',(batch,token,stamp())).fetchone()
        if not b or not b['approved_at']:
            raise jobs.Blocked('批次执行租期或审批已失效')
        c.execute('UPDATE douyin_search_batch SET lease_until=? WHERE id=?',(stamp()+600,batch))
        row=c.execute('SELECT task FROM douyin_search_step WHERE batch_id=? AND step_key=?',(batch,step)).fetchone()
        task=row[0] if row else None
        if task:
            status=c.execute('SELECT state FROM tasks WHERE id=?',(task,)).fetchone()[0]
            if status in ('success','partial'):
                envelope=json.loads(c.execute('SELECT response FROM datax_calls WHERE task=?',(task,)).fetchone()[0])
                return douyin.datax_result(job,envelope)
            if status in ('failed','blocked'):
                jobs.retry(c,task)
            elif status=='running':
                # Exclusive batch lease permits recovery after a dead executor, never a new paid task.
                c.execute("UPDATE tasks SET state='queued',token=NULL WHERE id=?",(task,))
        else:
            used=c.execute('''SELECT coalesce(sum(d.cap_micros),0) FROM douyin_search_step s
                JOIN datax_calls d ON d.task=s.task WHERE batch_id=?''',(batch,)).fetchone()[0]
            if used+price(job)>b['cap_micros']:
                raise jobs.Blocked('本批次已批准预算不足')
            task=jobs.create(c,'collect',job,dedup='three-way:'+batch+':'+step)
            c.execute('INSERT INTO douyin_search_step VALUES(?,?,?)',(batch,step,task))
            jobs.review(c,task,True)
        claimed=jobs.claim_created(c,task)
        if not claimed:
            raise jobs.Blocked('批次子任务尚未就绪')
    try:
        result=provider.collect(store,task,job,douyin,transport=transport)
        with store.tx() as c:
            if route:
                members={r[0] for r in c.execute('''SELECT r.external_id FROM video_search_membership m
                    JOIN raw_content r ON r.id=m.content_id WHERE batch_id=? AND route=?''',(batch,route))}
                selected=[]
                for item in result['items']:
                    # Require the actual provider type, not a guessed URL type.
                    if item.get('raw',{}).get('type')!='video' or item['external_id'] in members:
                        continue
                    if len(members)>=20:
                        break
                    selected.append(item)
                    members.add(item['external_id'])
                result=dict(result,items=selected)
            state,out=jobs.record_collection(c,task,job,result,config(c))
            jobs.change(c,task,state,out['message'],out)
            if route:
                position=c.execute('SELECT count(*) FROM video_search_membership WHERE batch_id=? AND route=?',(batch,route)).fetchone()[0]
                for item in result['items']:
                    found=c.execute('SELECT id FROM raw_content WHERE platform=\'douyin\' AND external_id=?',(item['external_id'],)).fetchone()
                    if found:
                        position+=1
                        c.execute('INSERT OR IGNORE INTO video_search_membership VALUES(?,?,?,?)',(batch,route,found[0],position))
        if state not in ('success','partial'):
            raise jobs.Blocked(out['message'])
        return result
    except Exception as exc:
        with store.tx() as c:
            if c.execute("SELECT 1 FROM tasks WHERE id=? AND state='running'",(task,)).fetchone():
                jobs.change(c,task,'blocked',str(exc) if isinstance(exc,(ValueError,jobs.Blocked)) else type(exc).__name__)
        raise


def run(store, key, role, *, transport=None):
    progress.declare('douyin_three_way', '抖音三路检索与指标补全', ['① 抖音热榜前 20 与指标补全', '② AI 关键词前 20 检索', '③ AI教培关键词前 20 检索', '④ 汇总入库与回执核验'])
    progress.advance(0, 5)
    if role!='admin':
        raise PermissionError('仅管理员可以批准并执行三路付费检索')
    token=uid()
    with store.tx() as c:
        status=describe(c,key)
        if status['state'] in ('success','partial'):
            return status
        row=c.execute('SELECT * FROM douyin_search_batch WHERE id=?',(key,)).fetchone()
        if row['token'] and row['lease_until']>stamp():
            return status
        if not row['approved_at'] and not status['budget_ready']:
            raise ValueError('当日预算不足以容纳本批次上限，请先在设置中调整')
        c.execute("UPDATE douyin_search_batch SET state='running',approved_at=coalesce(approved_at,?),approved_by='admin',token=?,lease_until=? WHERE id=?",
                  (stamp(),token,stamp()+600,key))
        c.execute('INSERT INTO audit(at,role,action,resource) VALUES(?,?,?,?)',(stamp(),role,'approve_three_way',key))
    try:
        with store.connect() as c:
            unsettled=[r[0] for r in c.execute('''SELECT d.task FROM datax_calls d JOIN douyin_search_step s ON s.task=d.task
                WHERE s.batch_id=? AND d.state='unconfirmed' AND d.request_id IS NOT NULL''',(key,))]
        for task in unsettled:
            proof=provider.reconcile(store,task,transport=transport)
            if proof.get('status') not in ('settled','released'):
                raise jobs.Blocked('供应商收据尚未结算，请稍后继续原批次')
        for route_index, (route,(_,job)) in enumerate(ROUTES.items()):
            progress.advance(route_index, 10+30*route_index, "检索 "+ROUTES[route][0])
            cursor=None
            seen=set()
            for page in range(row['max_pages']):
                result=_call(store,key,token,f'{route}:page:{page}',dict(job,**({'cursor':cursor} if cursor else {})),route=route,transport=transport)
                with store.connect() as c:
                    count=c.execute('SELECT count(*) FROM video_search_membership WHERE batch_id=? AND route=?',(key,route)).fetchone()[0]
                envelope=result.get('response') or {}
                data=envelope.get('data') or {}
                pagination=envelope.get('page') or data.get('page') or data
                cursor=pagination.get('next_cursor') or pagination.get('cursor') or envelope.get('next_cursor') or envelope.get('cursor')
                if count>=20 or cursor in (None,'',0) or str(cursor) in seen or pagination.get('has_more') is False:
                    break
                cursor=str(cursor)
                seen.add(cursor)
            if route=='douyin_hot_top20':
                with store.connect() as c:
                    candidates=c.execute('''SELECT r.external_id,s.metrics FROM video_search_membership m
                        JOIN raw_content r ON r.id=m.content_id JOIN metric_snapshot s ON s.id=(
                        SELECT id FROM metric_snapshot WHERE content=r.id ORDER BY at DESC,id DESC LIMIT 1)
                        WHERE m.batch_id=? AND m.route=? ORDER BY m.position''',(key,route)).fetchall()
                missing=[item for item in candidates if any(json.loads(item["metrics"]).get(k) is None for k in CORE)]
                progress.advance(0, 16, "逐条补全缺失互动指标", unit_current=0, unit_total=len(missing), unit_label="条视频补全")
                for index, item in enumerate(missing):
                    _call(store,key,token,"hydrate:"+item["external_id"],{"scope":"snapshot","target":item["external_id"]},transport=transport)
                    progress.advance(0, 16+20*(index+1)/len(missing), unit_current=index+1, unit_total=len(missing), unit_label="条视频补全")
        with store.tx() as c:
            if c.execute('''SELECT 1 FROM douyin_search_step s JOIN datax_calls d ON d.task=s.task
                WHERE s.batch_id=? AND d.state!='settled' ''',(key,)).fetchone():
                raise jobs.Blocked('存在未核对的批次收据，请核对后继续原批次')
            progress.advance(3, 99, "汇总入库")
            counts=[r['count'] for r in describe(c,key)['routes']]
            c.execute('UPDATE douyin_search_batch SET state=?,message=? WHERE id=?',
                      ('success' if counts==[20,20,20] else 'partial','三路顺序检索完成；缺失指标保留为空',key))
    except Exception as exc:
        with store.tx() as c:
            c.execute("UPDATE douyin_search_batch SET state='blocked',message=? WHERE id=?",
                      (str(exc) if isinstance(exc,(ValueError,jobs.Blocked)) else type(exc).__name__,key))
    finally:
        with store.tx() as c:
            c.execute('UPDATE douyin_search_batch SET token=NULL,lease_until=NULL WHERE id=? AND token=?',(key,token))
    with store.connect() as c:
        return describe(c,key)
