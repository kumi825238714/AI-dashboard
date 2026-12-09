"""Evidence-bound manual saves, with atomic reference/project assignment."""
import json
import re
from urllib.parse import urlsplit
from . import reference_boxes, douyin_three_way, jobs
from .store import day, pack, stamp, uid, digest

SCHEMA = """
CREATE TABLE IF NOT EXISTS manual_reference_library(
 id TEXT PRIMARY KEY, content_id TEXT NOT NULL UNIQUE REFERENCES raw_content(id),
 snapshot_id INTEGER NOT NULL REFERENCES metric_snapshot(id), platform TEXT NOT NULL,
 external_id TEXT NOT NULL, title TEXT, author TEXT, original_url TEXT, cover_url TEXT,
 duration_seconds REAL, metrics_json TEXT NOT NULL, search_batches_json TEXT NOT NULL,
 tags_json TEXT NOT NULL, note TEXT NOT NULL, saved_by TEXT NOT NULL,
 saved_at REAL NOT NULL, updated_at REAL NOT NULL);
"""
SORTS=('saved_at','heat','likes','comments','favorites','shares')


def resolve(c, data):
    for field in ('content_id','event_id'):
        if field in data and (not isinstance(data[field],str) or not 1<=len(data[field])<=128):
            raise ValueError('来源 ID 无效')
    if data.get('snapshot_id') is not None and (type(data['snapshot_id']) is not int or data['snapshot_id']<1):
        raise ValueError('快照 ID 无效')
    if data.get('content_id'):
        return reference_boxes._video(c,data['content_id'],data.get('snapshot_id'))
    if data.get('event_id'):
        for row in c.execute('SELECT content FROM hotspot_event_member WHERE event=? ORDER BY content',(data['event_id'],)):
            try:
                return reference_boxes._video(c,row[0],None)
            except ValueError:
                continue
    raise ValueError('没有可核验的来源快照，请先采集作品')


def _text(value,limit,label):
    if not isinstance(value,str) or len(value)>limit:
        raise ValueError(label+'格式或长度无效')
    return value.strip()


def _tags(value):
    if not isinstance(value,list) or len(value)>30 or any(not isinstance(t,str) for t in value):
        raise ValueError('标签须为最多 30 项的数组')
    return list(dict.fromkeys(_text(t,40,'标签') for t in value if t))


def listing(c, filters=None):
    filters=filters or {}
    if set(filters)-{'batch','platform','tag','q','sort'}:
        raise ValueError('不支持的手动库筛选')
    batch,sort=filters.get('batch',''),filters.get('sort','saved_at')
    if batch not in ('','all','other',*douyin_three_way.ROUTES) or sort not in SORTS:
        raise ValueError('不支持的来源批次或排序')
    if filters.get('platform','') not in ('','all','douyin','xiaohongshu','bilibili','webintel'):
        raise ValueError('无效的平台')
    boxes={}
    for row in c.execute('SELECT box,content_id FROM reference_box_item'):
        boxes.setdefault(row['content_id'],[]).append(row['box'])
    projects={}
    for row in c.execute('SELECT id,title,body FROM ops_original_project'):
        for item in json.loads(row['body']).get('references',{}).values():
            cid=item.get('content_id')
            target=projects.setdefault(cid,[])
            if not any(p['id']==row['id'] for p in target):
                target.append({'id':row['id'],'title':row['title']})
    all_items=[]
    for row in c.execute('SELECT * FROM manual_reference_library'):
        item=dict(row)
        for src,dst in (('metrics_json','metrics'),('search_batches_json','search_batches'),('tags_json','tags')):
            item[dst]=json.loads(item.pop(src))
        item.update(boxes=boxes.get(item['content_id'],[]),projects=projects.get(item['content_id'],[]),cover=item['cover_url'],in_manual_library=True)
        observed=c.execute('SELECT at FROM metric_snapshot WHERE id=?',(item['snapshot_id'],)).fetchone()
        item['observed_at']=observed[0]
        core=[item['metrics'].get(k) for k in douyin_three_way.CORE if item['metrics'].get(k) is not None]
        item['heat']=sum(core) if core else None
        all_items.append(item)
    summary={'total':len(all_items),**{k:sum(k in r['search_batches'] for r in all_items) for k in douyin_three_way.ROUTES}}
    items=[r for r in all_items if (batch in ('','all') or (not r['search_batches'] if batch=='other' else batch in r['search_batches']))
           and filters.get('platform','') in ('','all',r['platform']) and (not filters.get('tag') or filters['tag'] in r['tags'])
           and filters.get('q','').casefold() in ' '.join([r['title'] or '',r['author'] or '',r['note'],*r['tags']]).casefold()]
    def rank(item):
        value=item.get(sort) if sort in ('saved_at','heat') else item['metrics'].get(sort)
        return (value is None,-(value or 0),-item['saved_at'],item['id'])
    items.sort(key=rank)
    return {'items':items,'summary':summary,'total':len(items),'sort':sort}


def write(c,data,role):
    c.execute('SAVEPOINT manual_library_write')
    try:
        result=_write(c,data,role)
        c.execute('RELEASE manual_library_write')
        return result
    except BaseException:
        c.execute('ROLLBACK TO manual_library_write')
        c.execute('RELEASE manual_library_write')
        raise


def _write(c,data,role):
    if role not in ('editor','admin'):
        raise PermissionError('请切换至内容运营或管理员角色')
    if set(data)-{'action','content_id','event_id','snapshot_id','manual','boxes','project_id','tags','note','reason','sync',
                  'clip_start_sec','clip_end_sec','query'}:
        raise ValueError('不支持的手动库字段')
    action=data.get('action','save')
    if action not in ('save','update','remove'):
        raise ValueError('不支持的手动库操作')
    cid=data.get('content_id')
    if cid is not None and (not isinstance(cid,str) or not 1<=len(cid)<=128):
        raise ValueError('内容 ID 无效')
    previous=c.execute('SELECT * FROM manual_reference_library WHERE content_id=?',(cid,)).fetchone() if cid else None
    if action in ('update','remove') and not previous:
        raise ValueError('视频尚未存入手动库')
    if action=='remove':
        c.execute('DELETE FROM manual_reference_library WHERE content_id=?',(cid,))
        return {'removed':True,'content_id':cid}
    if 'manual' in data and type(data['manual']) is not bool or 'sync' in data and type(data['sync']) is not bool:
        raise ValueError('保存及同步选项须为布尔值')
    tags=_tags(data['tags']) if 'tags' in data else json.loads(previous['tags_json']) if previous else []
    note=_text(data.get('note',data.get('reason',previous['note'] if previous else '')),1000,'备注')
    if action=='update' and not data.get('sync'):
        c.execute('UPDATE manual_reference_library SET tags_json=?,note=?,updated_at=? WHERE content_id=?',(pack(tags),note,stamp(),cid))
        return {'content_id':cid,'updated':True}
    video=resolve(c,{k:v for k,v in data.items() if k!='snapshot_id'} if data.get('sync') else data)
    cid=video['content_id']
    previous=c.execute('SELECT * FROM manual_reference_library WHERE content_id=?',(cid,)).fetchone()
    choices=data.get('boxes',[])
    if not isinstance(choices,list) or any(not isinstance(k,str) or k not in reference_boxes.BOXES for k in choices) or len(set(choices))!=len(choices):
        raise ValueError('请选择有效参考框')
    manual=data.get('manual',True)
    if not manual and not choices and not data.get('project_id'):
        raise ValueError('请选择手动保存库、参考框或原创项目')
    if data.get('project_id') and not choices:
        choices=['hotspot']
    items={}
    if choices:
        payload={k:data[k] for k in ('clip_start_sec','clip_end_sec','query') if k in data}
        items=reference_boxes.write(c,dict(payload,action='save',boxes=choices,content_id=cid,snapshot_id=video['snapshot_id'],reason=note),role)['items']
    if data.get('project_id'):
        from . import ops_fusion
        ops_fusion.write(c,'fusion',{'action':'bind_references','project_id':data['project_id'],
                                   'references':{k:v['id'] for k,v in items.items()}},role)
    if manual:
        if previous and action=='save':
            tags=list(dict.fromkeys([*json.loads(previous['tags_json']),*tags]))
            if 'note' not in data and 'reason' not in data:
                note=previous['note']
        batches=list(dict.fromkeys([*(json.loads(previous['search_batches_json']) if previous else []),*douyin_three_way.labels(c,cid)]))
        ext=c.execute('SELECT external_id FROM raw_content WHERE id=?',(cid,)).fetchone()[0]
        now=stamp()
        c.execute('''INSERT INTO manual_reference_library VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(content_id) DO UPDATE SET snapshot_id=excluded.snapshot_id,title=excluded.title,author=excluded.author,
            original_url=excluded.original_url,cover_url=excluded.cover_url,duration_seconds=excluded.duration_seconds,
            metrics_json=excluded.metrics_json,search_batches_json=excluded.search_batches_json,tags_json=excluded.tags_json,
            note=excluded.note,updated_at=excluded.updated_at''',
            (previous['id'] if previous else uid(),cid,video['snapshot_id'],video['platform'],ext,video['title'],video['author'],
             video['original_url'],video['cover'],video['duration_seconds'],pack(video['metrics']),pack(batches),pack(tags),note,
             role,now,now))
    return {'content_id':cid,'snapshot_id':video['snapshot_id'],'observed_at':video['observed_at'],'manual':manual,'items':items}


def register_existing(store,data,role):
    if role not in ('editor','admin'):
        raise PermissionError('请切换至内容运营或管理员角色')
    if set(data)-{'action','target','tags','note'}:
        raise ValueError('请提交链接或内容 ID，以及标签备注')
    target=_text(data.get('target'),1000,'链接或内容 ID')
    with store.tx() as c:
        rows=c.execute('''SELECT id FROM raw_content WHERE id=? OR external_id=? OR json_extract(body,'$.url')=?
                           OR json_extract(body,'$.original_url')=?''',(target,target,target,target)).fetchall()
        if not rows and target.startswith(('http://','https://')):
            u=urlsplit(target)
            platform=('douyin' if u.hostname in ('douyin.com','www.douyin.com','v.douyin.com','www.iesdouyin.com') else
                      'xiaohongshu' if u.hostname in ('xiaohongshu.com','www.xiaohongshu.com','rednote.com','www.rednote.com','xhslink.com','xhslink.cn') else
                      'bilibili' if u.hostname in ('bilibili.com','www.bilibili.com','m.bilibili.com') else None)
            if not platform or u.username or u.password or u.port or u.scheme!='https':
                raise ValueError('请提供规范 HTTPS 作品链接')
            if platform=='bilibili':
                if not re.fullmatch(r'/video/(?:BV[0-9A-Za-z]{10}|av[1-9][0-9]*)/?',u.path):
                    raise ValueError('请提供 B 站作品长链接')
            else:
                from . import douyin, xiaohongshu
                (douyin if platform=='douyin' else xiaohongshu).datax_request({'scope':'snapshot','target':target})
            ext=u.path.rstrip('/').split('/')[-1]
            rows=c.execute('SELECT id FROM raw_content WHERE platform=? AND external_id=?',(platform,ext)).fetchall()
            if not rows:
                task=jobs.create(c,'collect',{'platform':platform,'scope':'snapshot','target':target},dedup='manual-register:'+digest([platform,target,day()]))
                state=c.execute('SELECT state FROM tasks WHERE id=?',(task,)).fetchone()[0]
                if state in ('success','partial'):
                    found=c.execute('''SELECT DISTINCT s.content FROM metric_snapshot s JOIN source_evidence e ON e.id=s.evidence
                        WHERE e.task=?''',(task,)).fetchall()
                    if len(found)==1:
                        return write(c,dict(action='save',content_id=found[0][0],**{k:data[k] for k in ('tags','note') if k in data}),role)
                claimed=jobs.claim_created(c,task) if platform=='bilibili' and state=='queued' else None
            else:
                task=None
        elif not rows:
            raise ValueError('未找到此内容 ID，请输入已采集 ID 或规范作品链接')
        else:
            task=None
        if rows:
            if len(rows)!=1:
                raise ValueError('此 ID 匹配多个平台，请使用作品链接')
            return write(c,dict(action='save',content_id=rows[0][0],**{k:data[k] for k in ('tags','note') if k in data}),role)
    if claimed:
        jobs.run_claimed(store,claimed)
        with store.connect() as c:
            state=c.execute('SELECT state FROM tasks WHERE id=?',(task,)).fetchone()[0]
        if state in ('success','partial'):
            return register_existing(store,data,role)
    return {'task':task,'state':state,'message':'单作品快照任务已创建；采集成功后用同一链接入库。付费任务须管理员审批。'}
