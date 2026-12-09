"""Transactional script-library API used by all library navigation entries."""
import json
from copy import deepcopy

from . import script_library as lib, script_performance as perf, ops_favorites, dashboard_production as production
from . import short_script, production_courses, entities
from .ops_common import text, number, paged
from .store import pack, digest, stamp, uid

SCHEMA=lib.SCHEMA+perf.SCHEMA


def metadata(c,role):
    topics=[{k:r.get(k) for k in ('id','version','event_id','title','course_ids')} for r in production.queue(c)['topics'] if r['current'] and r['state']=='accepted']
    return dict(sources=lib.SOURCES,taxonomy=lib.TAGS,hooks=lib.HOOKS,starter=lib.base(),production=production.queue(c),
                courses=production_courses.listing(c)['items'],topics=topics,
                accounts=[dict(r) for r in c.execute('SELECT * FROM ops_own_account ORDER BY name')] if role!='viewer' else [],
                reports=[dict(r) for r in c.execute("SELECT id,json_extract(payload,'$.title') title FROM video_structure_report ORDER BY created_at DESC")])


def read(c,page,query,role):
    allowed={'view','id','version','compare','q','hook_q','hook_type','source','state','favorite','audience','course','archived','account','page',*lib.TAGS}
    if query.keys()-allowed:
        raise ValueError('未知筛选条件')
    enums={'view':('scripts','structureTemplates','originalScripts','scriptHistory','scriptFavorites','retrospective'),
           'source':lib.SOURCES,'state':('draft','published','gold_template'),'hook_type':lib.HOOKS,
           'favorite':('0','1'),'archived':('0','1'),**lib.TAGS}
    if any(query.get(k) and query[k] not in choices for k,choices in enums.items()):
        raise ValueError('筛选枚举无效')
    if query.get('id'):
        row=lib.get(c,query['id'],number(query['version'],'版本',1) if query.get('version') else None)
        history=[lib.get(c,row['id'],r[0]) for r in c.execute('SELECT version FROM library_version WHERE script_id=? ORDER BY version DESC',(row['id'],))]
        result=dict(item=row,history=history,teleprompter=lib.export(row,'teleprompter'),storyboard=lib.export(row),
                    publications=[dict(r,metrics=json.loads(r['metrics'])) for r in c.execute('SELECT * FROM library_publication WHERE script_id=? AND version=? ORDER BY observed_at DESC',(row['id'],row['version']))] if role!='viewer' else [],
                    links=[dict(r,body=json.loads(r['body'])) for r in c.execute('SELECT * FROM library_link WHERE script_id=? AND version=?',(row['id'],row['version']))])
        if query.get('compare'):
            result['diff']=lib.diff(lib.get(c,row['id'],number(query['compare'],'对比版本',1)),row)
        return result
    meta=metadata(c,role)
    tags=perf.tags(c)
    stars={(r['script_id'],r['version']) for r in c.execute('SELECT * FROM ops_script_favorite')}
    view=query.get('view','scripts')
    rows=[]
    for r in c.execute('SELECT script_id,version FROM library_version ORDER BY saved_at DESC,script_id,version DESC'):
        row=lib.get(c,r['script_id'],r['version'])
        if view not in ('scriptHistory','scriptFavorites') and row['version']!=row['head']:
            continue
        row['favorite']=(row['id'],row['version']) in stars
        row['performance']=tags.get((row['id'],row['version']),[] if row['state']!='draft' else ['待发布验证'])
        if view=='structureTemplates' and not row['is_template'] and row['state']!='gold_template':
            continue
        if view=='originalScripts' and (row['is_template'] or row['source']['type']=='external'):
            continue
        if view=='scriptFavorites' and not row['favorite']:
            continue
        if str(int(row['archived']))!=query.get('archived','0'):
            continue
        if query.get('source') and query['source']!=row['source']['type'] or query.get('state') and query['state']!=row['state']:
            continue
        if query.get('favorite') and query['favorite']!=str(int(row['favorite'])):
            continue
        if any(query.get(k) and query[k]!=row['tags'][k] for k in lib.TAGS if k!='performance'):
            continue
        if query.get('performance') and query['performance'] not in row['performance']:
            continue
        if query.get('hook_type') and query['hook_type']!=row['hook']['type'] or query.get('course') and query['course'] not in row['course_ids']:
            continue
        if query.get('audience','').casefold() not in row['audience'].casefold():
            continue
        if query.get('q','').casefold() not in (row['title']+' '+row['text']+' '+row['hook']['formula']).casefold():
            continue
        if query.get('hook_q','').casefold() not in (row['hook']['formula']+' '+row['hook']['line']).casefold():
            continue
        rows.append(row)
    # Legacy scripts remain accessible and importable; none are silently asserted to be structured assets.
    legacy=[]
    for r in c.execute('''SELECT s.*,f.saved_at starred_at FROM script s LEFT JOIN ops_script_favorite f
       ON s.id=f.script_id AND s.version=f.version WHERE NOT EXISTS(SELECT 1 FROM library_asset a WHERE a.id=s.id)
       ORDER BY s.saved_at DESC,s.version DESC'''):
        if view=='scriptFavorites' and not r['starred_at']:
            continue
        if query.get('q','').casefold() not in (r['text'] or '').casefold():
            continue
        legacy.append(dict(r))
    insight=perf.insights(c,query.get('account')) if role!='viewer' else {'private':True}
    return paged(rows,query,**meta,legacy=paged(legacy,query),insights=insight,
                 legacy_publications=entities.list_records(c,'publish_metric') if view=='retrospective' else [])


def _fields(data,allowed):
    if set(data)-{'action','request_id',*allowed}:
        raise ValueError('请求包含未知字段')


def _perform(c,data,role):
    action=data.get('action')
    if action in ('create','import','batch_import'):
        _fields(data,{'source_type','script','report_id','production_id','production_version','items'})
        batch=data.get('items') if action=='batch_import' else [data]
        if not isinstance(batch,list) or not 1<=len(batch)<=25:
            raise ValueError('每批支持 1–25 条脚本')
        result=[]
        for item in batch:
            if not isinstance(item,dict):
                raise ValueError('导入项须为对象')
            _fields(item,{'source_type','script','report_id','production_id','production_version'})
            body=lib.import_source(c,item)
            if item.get('source_type')!='manual':
                existing=c.execute("SELECT script_id,version FROM library_version WHERE json_extract(body,'$.source')=?",(pack(body['source']),)).fetchone()
                if existing:
                    result.append({'id':existing[0],'version':existing[1]}); continue
            row=lib.save(c,body)
            result.append({'id':row['id'],'version':row['version']})
        return {'items':result} if action=='batch_import' else result[0]
    if action=='policy':
        _fields(data,{'min_samples','percentile','low_streak','window_hours'})
        if role!='admin':
            raise PermissionError('仅管理员可修改基线规则')
        c.execute('UPDATE library_policy SET min_samples=?,percentile=?,low_streak=?,window_hours=? WHERE id=1',
                  (number(data.get('min_samples'),'样本门槛',3,100),number(data.get('percentile'),'高分位',50,100),
                   number(data.get('low_streak'),'连续低表现数',2,30),number(data.get('window_hours'),'可比观测窗口小时',1,720)))
        perf.recompute(c)
        return perf.policy(c)
    if action=='account':
        _fields(data,{'platform','external_id','name','authorized'})
        if data.get('authorized') is not True or data.get('platform') not in perf.HOSTS:
            raise ValueError('须确认自有账号管理授权与平台')
        eid=text(data.get('external_id'),'平台账号 ID',160)
        if not all(x.isalnum() or x in '_.-' for x in eid):
            raise ValueError('账号 ID 无效')
        c.execute('INSERT OR IGNORE INTO ops_own_account VALUES(?,?,?,?,?)',(uid(),data['platform'],eid,text(data.get('name'),'账号名',80),stamp()))
        return dict(c.execute('SELECT * FROM ops_own_account WHERE platform=? AND external_id=?',(data['platform'],eid)).fetchone())
    if action=='publish':
        _fields(data,{'publication'})
        return perf.record(c,data.get('publication'))
    allowed={'edit':{'script'},'archive':{'archived'},'delete':set(),'star':set(),'unstar':set(),
             'extract':set(),'measure':{'recordings'},'apply':{'event_id','topic_id','topic_version'},
             'handoff':{'kind','owner','due_date'},'promote':{'publication_id','reason'}}
    if action not in allowed:
        raise ValueError('未知脚本库操作')
    _fields(data,{'id','version',*allowed[action]})
    row=lib.get(c,text(data.get('id'),'脚本 ID'),number(data.get('version'),'版本',1))
    key=(row['id'],row['version'])
    if action=='edit':
        saved=lib.save(c,lib.normalize(c,data.get('script'),row['source'],row),row)
        return {'id':saved['id'],'version':saved['version']}
    if action in ('star','unstar'):
        return ops_favorites.write(c,'scriptFavorites',{'action':action,'id':row['id'],'version':row['version']},role)
    if action=='archive':
        if type(data.get('archived')) is not bool or row['head']!=row['version']:
            raise ValueError('须对最新版本设置布尔归档标记')
        c.execute('UPDATE library_asset SET archived=? WHERE id=?',(int(data['archived']),row['id']))
        return {'archived':data['archived']}
    if action=='delete':
        if row['head']!=row['version'] or c.execute("SELECT 1 FROM library_version WHERE script_id=? AND state!='draft'",(row['id'],)).fetchone():
            raise ValueError('仅未发布、未引用草稿可删除')
        if c.execute('SELECT 1 FROM library_link WHERE script_id=? OR target_id=?',(row['id'],row['id'])).fetchone() or c.execute("SELECT 1 FROM library_version WHERE json_extract(body,'$.source.parent_id')=?",(row['id'],)).fetchone():
            raise ValueError('已有生产或母版引用，仅可归档')
        if c.execute('SELECT 1 FROM ops_script_favorite WHERE script_id=?',(row['id'],)).fetchone():
            raise ValueError('已有冻结收藏引用，仅可归档')
        c.execute('DELETE FROM library_version WHERE script_id=?',(row['id'],))
        c.execute('DELETE FROM library_asset WHERE id=?',(row['id'],))
        c.execute('DELETE FROM production_draft_version WHERE task_id=?',(row['id'],))
        c.execute('DELETE FROM tasks WHERE id=?',(row['id'],))
        return {'deleted':True}
    if action=='extract':
        saved=lib.save(c,lib.extract(c,row))
        return {'id':saved['id'],'version':saved['version']}
    if action=='measure':
        from . import speech_timing
        if row['head']!=row['version'] or row['archived']:
            raise ValueError('请在当前版本试读')
        recordings=data.get('recordings')
        if recordings is not None:
            spoken={s['shot_id'] for s in row['shots'] if s['narration'].strip()}
            if not isinstance(recordings,list) or any(not isinstance(r,dict) for r in recordings) or len(recordings)!=len(spoken) or {r.get('shot_id') for r in recordings}!=spoken:
                raise ValueError('须为全部口播镜头提供对应录音')
            if sum(len(r.get('audio_base64','')) for r in recordings)>7*1024*1024:
                raise ValueError('录音总大小超过限制')
        timings=[]
        for offset in range(0,len(row['shots']),30):
            shots=row['shots'][offset:offset+30]
            ids={s['shot_id'] for s in shots}
            timings.extend(speech_timing.measure(shots,[r for r in recordings if r['shot_id'] in ids] if recordings is not None else None))
        body=json.loads(c.execute('SELECT body FROM library_version WHERE script_id=? AND version=?',key).fetchone()[0])
        body.update(short_script.derived(row,row['shots'],timings))
        saved=lib.save(c,body,row)
        c.execute('INSERT INTO script_reading_evidence VALUES(?,?,?,?,?,?,?)',(uid(),saved['id'],saved['version'],stamp(),
                  'script_library_measurement',pack(timings),pack(saved['validation'])))
        return {'id':saved['id'],'version':saved['version']}
    if action=='apply':
        return lib.apply_template(c,row,data,role)
    if action=='promote':
        perf.promote(c,row,text(data.get('publication_id'),'发布回执'),data.get('reason'),role)
        return {'state':'gold_template'}
    if action=='handoff':
        from datetime import date
        kind=data.get('kind')
        if kind not in ('editPlan','shootPlan','seedance') or row['archived'] or row['is_template']:
            raise ValueError('请选择可执行的具体脚本与交付方式')
        if kind=='seedance':
            if not 5<=row['duration_seconds']<=30:
                raise ValueError('Seedance 仅接受 5–30 秒；长稿请选择剪映或真人制作')
            source=row['source']
            pid=source.get('production_id')
            event=source.get('event_id')
            if not pid:
                link=c.execute("SELECT body FROM library_link WHERE kind='apply' AND target_id=?",(row['id'],)).fetchone()
                if link:
                    linked=json.loads(link[0]);pid=linked.get('production_id');event=linked.get('event_id')
            if not pid or not event:
                raise ValueError('请先套用到已采纳选题，再进入生产工作台完成真实试读、管理员审核与模型门禁')
            state=production.event_state(c,event,include_topic_inputs=False)
            script=next((s for s in state['scripts'] if s['id']==pid and s['current']),None)
            fields=('start_ms','end_ms',*short_script.TEXT_KEYS)
            if not script or [[s[k] for k in fields] for s in row['shots']]!=[[s[k] for k in fields] for s in script.get('shots',[])]:
                raise ValueError('关联生产脚本已变更，请重新套用当前版本')
            result={'event_id':event,'production_id':pid,'stage':'scripts','message':'进入现有生产工作台继续试读、审核与模型能力校验'}
            lid=digest([*key,kind,pid])
            c.execute('INSERT OR IGNORE INTO library_link VALUES(?,?,?,?,?,?,?)',(lid,*key,kind,pid,pack(result),stamp()))
            return result
        owner=text(data.get('owner'),'负责人',80); due=text(data.get('due_date'),'截止日期',10)
        if date.fromisoformat(due).isoformat()!=due:
            raise ValueError('日期须为 YYYY-MM-DD')
        title='剪映剪辑执行单' if kind=='editPlan' else '真人拍摄通告'
        doc=title+'\n负责人：'+owner+'\n截止日期：'+due+'\n草稿执行单，拍摄及交付前需核稿与试读\n'+lib.export(row)
        lid=digest([*key,kind,owner,due])
        c.execute('INSERT OR IGNORE INTO library_link VALUES(?,?,?,?,?,?,?)',(lid,*key,kind,lid,pack({'document':doc,'title':row['title'],'owner':owner,'due_date':due}),stamp()))
        return {'id':lid,'document':doc}


def write(c,page,data,role):
    # Called inside operations.handle's IMMEDIATE transaction, including audit and failures.
    if role not in ('editor','admin'):
        raise PermissionError('需要编辑权限')
    if not isinstance(data,dict):
        raise ValueError('须提交 JSON 对象')
    payload={k:v for k,v in data.items() if k!='request_id'}
    fingerprint=digest(json.dumps(payload,sort_keys=True,ensure_ascii=False,allow_nan=False))
    request=text(data.get('request_id') or uid(),'请求 ID',128)
    previous=c.execute('SELECT * FROM library_request WHERE request_key=?',(request,)).fetchone()
    if previous:
        if previous['fingerprint']!=fingerprint:
            raise ValueError('请求 ID 已用于其他输入')
        # Replays cannot bypass stronger permissions.
        if data.get('action') in ('policy','promote') and role!='admin':
            raise PermissionError('仅管理员可执行此操作')
        return json.loads(previous['result'])
    result=_perform(c,data,role)
    c.execute('INSERT INTO library_request VALUES(?,?,?)',(request,fingerprint,pack(result)))
    c.execute('INSERT INTO audit(at,role,action,resource) VALUES(?,?,?,?)',
              (stamp(),role,'script_library:'+str(data.get('action')),pack({'request_id':request,'id':data.get('id'),'result':result})))
    return result
