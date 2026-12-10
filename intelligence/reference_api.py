"""Explicit, idempotent reference searches through existing free/paid collectors."""
from . import operation_progress as progress
import json
import re

from . import jobs, reference_search
from .store import config, day, digest, pack, stamp

SCHEMA = """
CREATE TABLE IF NOT EXISTS reference_api_request(
 id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, created REAL NOT NULL,
 state TEXT NOT NULL, result TEXT);
"""


def budget(c):
    cfg = config(c)
    used = c.execute("SELECT coalesce(sum(coalesce(actual_micros,cap_micros)),0) FROM datax_calls WHERE day=?", (day(),)).fetchone()[0]
    return dict(remaining_usd=max(0, round(cfg['datax_daily_usd']-used/1e6, 6)),
                daily_usd=cfg['datax_daily_usd'], max_call_usd=cfg['datax_max_call_usd'], search_cap_usd=.02)


def collect(store, data, role, *, fetch=None):
    progress.declare('reference_api', '跨平台采集候选视频', ['校验检索词与配额账本', '请求平台接口采集候选视频', '清洗互动指标与去重入库'])
    progress.advance(0, 15)
    if set(data) != {'query', 'platforms', 'request_id', 'paid_confirmed'}:
        raise ValueError('请提交关键词、平台、本次请求 ID 与费用确认')
    query = reference_search.clean(data['query'])
    platforms, rid = data['platforms'], data['request_id']
    if (not query or len(query)>100 or not isinstance(platforms, list) or not 1<=len(platforms)<=3
            or any(p not in ('bilibili','douyin','xiaohongshu') for p in platforms)
            or len(set(platforms)) != len(platforms) or not isinstance(rid,str)
            or not re.fullmatch(r'[A-Za-z0-9_-]{16,80}',rid) or type(data['paid_confirmed']) is not bool):
        raise ValueError('请提供有效关键词、平台与本次请求 ID')
    paid = len([p for p in platforms if p!='bilibili'])
    if paid and (role!='admin' or data['paid_confirmed'] is not True):
        raise PermissionError('DataX 按词搜索须由管理员明确勾选并批准费用')
    fingerprint = digest([query, sorted(platforms), data['paid_confirmed']])
    with store.tx() as c:
        prior = c.execute('SELECT * FROM reference_api_request WHERE id=?',(rid,)).fetchone()
        if prior:
            if prior['fingerprint']!=fingerprint:
                raise ValueError('本次请求 ID 已用于其他搜索条件')
            return json.loads(prior['result']) if prior['result'] else dict(query=query,state='running',results=[],message='原请求已受理，请核对任务记录，勿重复付费')
        limits = budget(c)
        if paid and (limits['max_call_usd']<.02 or limits['remaining_usd']+1e-9<paid*.02):
            raise ValueError('DataX 单次限价或当日剩余预算不足')
        c.execute('INSERT INTO reference_api_request VALUES(?,?,?,?,NULL)',(rid,fingerprint,stamp(),'running'))
        c.execute('INSERT INTO audit(at,role,action,resource) VALUES(?,?,?,?)',
                  (stamp(),role,'reference_api_approved',pack(dict(request_id=rid,query=query,platforms=platforms,cap_usd=paid*.02))))
    results = []
    for index, platform in enumerate(platforms):
        progress.advance(1, 30+50*index/len(platforms), "检索 "+platform, unit_current=index, unit_total=len(platforms), unit_label="个平台")
        job = dict(platform=platform,scope='keyword',query=query)
        try:
            if platform=='bilibili':
                result = jobs.run_free(store,'collect',job,fetch=fetch)
            else:
                job.update(sort='popular',video_scope='all')
                with store.tx() as c:
                    task = jobs.create(c,'collect',job,dedup='reference-api:'+rid+':'+platform)
                    jobs.review(c,task,True)
                    claimed = jobs.claim_created(c,task)
                jobs.run_claimed(store,claimed)
                with store.connect() as c:
                    row = c.execute('SELECT state,output FROM tasks WHERE id=?',(task,)).fetchone()
                    output = json.loads(row['output'] or '{}')
                result = dict(task=task,state=row['state'],count=output.get('snapshots_added',0),message=output.get('message'))
            results.append(dict(platform=platform,**result))
        except Exception as exc:
            results.append(dict(platform=platform,state='failed',count=0,message='采集未完成（'+type(exc).__name__+'），请核对任务记录'))
    progress.advance(2, 88, unit_current=len(platforms), unit_total=len(platforms), unit_label="个平台")
    states = {r['state'] for r in results}
    result = dict(query=query,results=results,state=next(iter(states)) if len(states)==1 else 'partial')
    with store.tx() as c:
        result['budget'] = budget(c)
        c.execute('UPDATE reference_api_request SET state=?,result=? WHERE id=?',(result['state'],pack(result),rid))
    return result
