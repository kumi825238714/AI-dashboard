"""Frozen script assets; deterministic imports and reusable, evidence-bound structures."""
import difflib
import json
import re
from copy import deepcopy

from . import short_script, dashboard_production as production, production_courses
from .ops_common import number, text
from .store import config, digest, pack, stamp, uid

SCHEMA = """
CREATE TABLE IF NOT EXISTS library_asset(
 id TEXT PRIMARY KEY REFERENCES tasks(id), head INTEGER NOT NULL,
 archived INTEGER NOT NULL DEFAULT 0 CHECK(archived IN (0,1)), created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS library_version(
 script_id TEXT NOT NULL REFERENCES library_asset(id), version INTEGER NOT NULL,
 body TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'draft' CHECK(state IN ('draft','published','gold_template')),
 saved_at REAL NOT NULL, PRIMARY KEY(script_id,version),
 FOREIGN KEY(script_id,version) REFERENCES production_draft_version(task_id,version));
CREATE TRIGGER IF NOT EXISTS library_frozen BEFORE UPDATE OF body ON library_version
BEGIN SELECT RAISE(ABORT,'脚本内容版本不可覆盖'); END;
CREATE TABLE IF NOT EXISTS library_request(
 request_key TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, result TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS library_link(
 id TEXT PRIMARY KEY, script_id TEXT NOT NULL, version INTEGER NOT NULL,
 kind TEXT NOT NULL, target_id TEXT NOT NULL, body TEXT NOT NULL, created_at REAL NOT NULL,
 UNIQUE(script_id,version,kind,target_id),
 FOREIGN KEY(script_id,version) REFERENCES library_version(script_id,version));
"""
SOURCES = {'external': '外部爆款结构', 'ai_original': '热点原创稿', 'manual': '团队精修 / 历史归档'}
TAGS = {
 'track': ['AI 工具实操','大模型动态解读','AI 职场办公提效','AI 编程/Agent','AI 视频/视觉创作','企业落地案例','零基础 AI 科普'],
 'genre': ['讲师痛点口播','软件同屏实操','前后对比','行业快讯解读','情景短剧','图文概念卡'],
 'narrative': ['痛点-反例-解法型','结果前置演示型','常见误区盘点型','热点借势拆解型','对比测评型','自测引流型'],
 'goal': ['破圈涨粉','高赞藏互动养号','评论/私信引流留资','训练营/正价课转化','品牌专业背书'],
 'duration': ['5–15 秒','15–30 秒','30–60 秒','60 秒以上'],
 'delivery': ['Seedance AI 视频生成','真人出镜拍摄','真实录屏 + 剪映混剪','纯配音动画图卡'],
 'performance': ['待发布验证','高前 3 秒留存','高完播率','高赞藏互动','高线索转化']}
HOOKS = ['痛点提问','结果前置','反常识','误区避坑','自测挑战']
FIELDS = {'title','audience','course_ids','tags','hook','slots','shots','ending','provenance','is_template'}


def band(seconds):
    return TAGS['duration'][0 if seconds <= 15 else 1 if seconds <= 30 else 2 if seconds <= 60 else 3]


def strings(value, label, maximum=40):
    if not isinstance(value, list) or len(value) > maximum:
        raise ValueError(label+'须为列表')
    return list(dict.fromkeys(text(v,label,160) for v in value))


def get(c, sid, version=None):
    row = c.execute('''SELECT v.*,a.head,a.archived FROM library_version v JOIN library_asset a
       ON a.id=v.script_id WHERE v.script_id=? AND v.version=coalesce(?,a.head)''',(sid,version)).fetchone()
    if not row:
        raise ValueError('脚本库版本不存在')
    return dict(json.loads(row['body']), id=sid, version=row['version'], state=row['state'],
                saved_at=row['saved_at'], head=row['head'], archived=bool(row['archived']))


def normalize(c, data, source, old=None):
    if not isinstance(data,dict) or data.keys()-FIELDS:
        raise ValueError('脚本包含未知字段；来源与实测表现由系统维护')
    d = {k: deepcopy(old[k]) for k in FIELDS if old and k in old} | deepcopy(data)
    if old and 'tags' not in data:
        d['tags'].pop('duration',None)
    title = text(d.get('title'),'标题',160)
    audience = text(d.get('audience'),'受众',160)
    provenance = text(d.get('provenance'),'来源说明',2000)
    courses = strings(d.get('course_ids',[]),'课程',20)
    for course in courses:
        if not c.execute('SELECT 1 FROM dashboard_course WHERE id=? AND active=1',(course,)).fetchone():
            raise ValueError('课程未登记或已停用')
    tags = d.get('tags',{})
    if not isinstance(tags,dict) or tags.keys()-{'track','genre','narrative','goal','delivery'}:
        raise ValueError('时长和实测标签由系统计算')
    for k in ('track','genre','narrative','goal','delivery'):
        if tags.get(k) not in TAGS[k]:
            raise ValueError('请选择有效分类：'+k)
    hook = d.get('hook')
    if not isinstance(hook,dict) or set(hook)!={'type','formula','first_frame','line'} or hook['type'] not in HOOKS:
        raise ValueError('开场须含类型、句式、首帧与台词')
    hook = {k:text(v,'开场 '+k,1200) for k,v in hook.items()}
    slots = d.get('slots')
    if not isinstance(slots,list) or not 1<=len(slots)<=60:
        raise ValueError('须提供 1–60 个叙事槽位')
    slots = [text(s,'叙事槽位',600) for s in slots]
    ending = d.get('ending')
    if not isinstance(ending,dict) or set(ending)!={'interaction','conversion','course_anchor'}:
        raise ValueError('结尾须含互动、转化与课程锚点')
    ending = {k: (text(v,'结尾 '+k,600) if v else '') for k,v in ending.items()}
    if ending['course_anchor'] and not courses:
        raise ValueError('课程锚点须关联登记课程')
    incoming = d.get('shots')
    if not isinstance(incoming,list) or not 1<=len(incoming)<=120:
        raise ValueError('须提供 1–120 个镜头')
    shots=[]
    previous=0
    for i,s in enumerate(incoming):
        if not isinstance(s,dict) or s.keys()-{'start_ms','end_ms','role',*short_script.TEXT_KEYS,'asset_ids','independent_generation','shot_id','source_ids','core_point','speech_estimate','narration_sha256'}:
            raise ValueError('镜头包含未知字段')
        start=number(s.get('start_ms'),'镜头起点',0,3600000)
        end=number(s.get('end_ms'),'镜头终点',1,3600000)
        if start!=previous or end<=start:
            raise ValueError('镜头时间轴须从零开始连续、无重叠')
        previous=end
        row=dict(shot_id='shot-'+str(i+1),start_ms=start,end_ms=end,role=text(s.get('role',slots[min(i,len(slots)-1)]),'镜头用途',600))
        for k in short_script.TEXT_KEYS:
            value=s.get(k,'')
            row[k]=text(value,k,1200) if value else ''
        if not row['visual'] or not row['action']:
            raise ValueError('每镜须填写画面和动作')
        row['asset_ids']=strings(s.get('asset_ids',[]),'素材',20)
        if row['asset_ids']:
            from .seedance_prompts import asset_exists
            if any(not asset_exists(c,a) for a in row['asset_ids']):
                raise ValueError('素材未登记或授权已失效')
        if type(s.get('independent_generation',False)) is not bool:
            raise ValueError('独立生成标记须为布尔值')
        row.update(independent_generation=s.get('independent_generation',False),source_ids=source.get('source_ids',[]),core_point=title)
        shots.append(row)
    if previous<5000 or previous%1000:
        raise ValueError('总时长须为 5–3600 整秒')
    if shots[0]['narration'] != hook['line']:
        raise ValueError('开场台词须与第一镜口播一致')
    if type(d.get('is_template',False)) is not bool:
        raise ValueError('母版标记须为布尔值')
    policy=config(c)['script_timing']
    timings=old.get('timings',[]) if old else []
    shell=dict(duration_seconds=previous//1000,timing_policy=policy)
    derived=short_script.derived(shell,shots,timings)
    return dict(title=title,audience=audience,course_ids=courses,tags=tags|{'duration':band(previous/1000)},
                hook=hook,slots=slots,ending=ending,provenance=provenance,is_template=d.get('is_template',False),
                source=source,**shell,**derived)


def save(c, body, old=None, identity=None):
    sid=old['id'] if old else identity or uid()
    version=old['version']+1 if old else 1
    now=stamp()
    if old:
        if old['archived'] or old['head']!=old['version']:
            raise ValueError('只能修改未归档的最新版本')
    else:
        c.execute("INSERT INTO tasks(id,kind,state,input,created,due) VALUES(?,'script','draft',?,?,?)",
                  (sid,pack({'workflow':'script_library'}),now,now))
        c.execute('INSERT INTO library_asset(id,head,created_at) VALUES(?,?,?)',(sid,version,now))
    draft=dict(body,source_url=body['source'].get('url'),display_title=body['title'])
    c.execute('INSERT INTO production_draft_version VALUES(?,?,?,?,?,?)',(sid,version,now,'script_library',None,pack(draft)))
    c.execute('INSERT INTO library_version(script_id,version,body,saved_at) VALUES(?,?,?,?)',(sid,version,pack(body),now))
    c.execute('UPDATE library_asset SET head=? WHERE id=?',(version,sid))
    return get(c,sid,version)


def base(title='新脚本',seconds=15):
    shots=[]
    for i,(name,start,end) in enumerate([('开场',0,3000),('演示',3000,seconds*1000-3000),('结尾',seconds*1000-3000,seconds*1000)]):
        shots.append(dict(role=name,start_ms=start,end_ms=end,visual='展示自制对照卡',action='指向对应条件',
                          narration=['哪一步错了？','核对条件。','试试这一步。'][i],subtitle='',sound='',transition='硬切',material_source='团队原创'))
    return dict(title=title,audience='AI 学习者',provenance='团队原创',course_ids=[],
                tags={k:v[0] for k,v in TAGS.items() if k not in ('duration','performance')},
                hook=dict(type=HOOKS[0],formula='{{痛点}}？',first_frame='首帧呈现问题与演示对象',line=shots[0]['narration']),
                slots=['抛出误区','正反例对照与最小实操','一句话结论'],shots=shots,
                ending=dict(interaction='自测练习',conversion='',course_anchor=''),is_template=False)


def import_source(c, data):
    kind=data.get('source_type')
    if kind=='manual':
        return normalize(c,data.get('script'),{'type':'manual'})
    if kind=='external':
        from . import video_structures
        r=video_structures.get_report(c,text(data.get('report_id'),'结构报告'))
        d=base('结构提炼 · '+r['title'][:120])
        matched=next((t for t in r.get('templates',[]) if t.get('matched') and t.get('key') in video_structures.TEMPLATES),None)
        if matched:
            d['slots']=list(video_structures.TEMPLATES[matched['key']][2])
        d.update(is_template=True,provenance='从报告提炼通用教学结构；不复制原视频具体文案，未观测画面不推断')
        d['hook'].update(formula='{{问题}}能验证吗？',line='{{问题}}能验证吗？')
        d['shots'][0]['narration']=d['hook']['line']
        d['shots'][1].update(narration='核对{{条件}}。',visual='用自制样例演示{{知识点}}')
        return normalize(c,d,dict(type=kind,report_id=r['id'],snapshot_id=r.get('snapshot_id'),
                                  source_ids=[r['content_id']],url=r['url'],report_version=r['version'],
                                  report_scope=r.get('scope'),evidence_ids=[e['id'] for e in r.get('evidence',[])],
                                  timing_basis='通用创作建议；原片具体镜头切点未转录，须根据报告证据人工核对'))
    if kind=='ai_original':
        sid=text(data.get('production_id'),'生产脚本')
        version=number(data.get('production_version'),'生产版本',1)
        row=c.execute('SELECT draft FROM production_draft_version WHERE task_id=? AND version=?',(sid,version)).fetchone()
        task=c.execute('SELECT input FROM tasks WHERE id=?',(sid,)).fetchone()
        if not row or not task:
            raise ValueError('来源生产版本不存在')
        p=json.loads(row[0]); inp=json.loads(task[0])
        if inp.get('workflow')!='dashboard_production' or not p.get('shots'):
            raise ValueError('请选择有热点来源与逐镜结构的原创生产稿')
        state=production.event_state(c,inp['event_id'],include_topic_inputs=False)
        t=next((t for t in state['topics'] if t['id']==p.get('topic_id')),None)
        if not t:
            raise ValueError('来源选题不存在')
        d=base(p.get('display_title') or t['title'])
        d.update(audience=p.get('target_audience') or d['audience'],shots=p['shots'],
                 course_ids=(p.get('topic_brief') or {}).get('course_ids',[]),provenance='冻结生产脚本 '+sid+' v'+str(version))
        d['hook']['line']=p['shots'][0]['narration']
        source=dict(type=kind,production_id=sid,production_version=version,event_id=inp['event_id'],
                    topic_id=p['topic_id'],topic_version=p['topic_version'],source_ids=p['source_ids'],url=p['source_url'])
        normalized=normalize(c,d,source)
        # Read-only import of recorded measurements; input JSON can never assert a measurement.
        normalized.update(short_script.derived(normalized,normalized['shots'],p.get('timings',[])))
        return normalized
    raise ValueError('未知入库来源')


def extract(c, original):
    d={k:deepcopy(original[k]) for k in FIELDS}
    d['tags'].pop('duration',None)
    d.update(title='通用母版 · '+original['title'][:120],is_template=True,course_ids=[],
             provenance='结构抽离自 '+original['id']+' v'+str(original['version']))
    formulas={'痛点提问':'{{问题}}？','结果前置':'先看{{知识点}}的结果。','反常识':'{{问题}}就一定对吗？','误区避坑':'别漏掉{{条件}}。','自测挑战':'你能核对{{条件}}吗？'}
    formula=original['hook']['formula'] if '{{' in original['hook']['formula'] else formulas[original['hook']['type']]
    d['hook'].update(line=formula,formula=formula,first_frame='首帧展示{{对象}}与{{问题}}')
    for i,s in enumerate(d['shots']):
        s.update(visual='自制画面展示{{知识点}}',action='按槽位执行：'+original['slots'][min(i,len(original['slots'])-1)],
                 narration=formula if i==0 else '{{知识点}}。',subtitle='{{要点}}',asset_ids=[],material_source='待登记自有素材')
    d['ending']={'interaction':'{{互动引导}}','conversion':'{{转化话术}}','course_anchor':''}
    source=dict(original['source'],parent_id=original['id'],parent_version=original['version'],derivation='structure_extraction')
    return normalize(c,d,source)


def export(row, kind='storyboard'):
    if kind=='teleprompter':
        return '\n'.join(s['narration'] for s in row['shots'])
    lines=[row['title']+' · v'+str(row['version']),f"总时长 {row['duration_seconds']} 秒",'出处：'+row['provenance']]
    for i,s in enumerate(row['shots'],1):
        lines.append(f"\n第 {i} 镜 {s['start_ms']}–{s['end_ms']} ms · {s['role']}")
        lines.extend(label+'：'+s[key] for key,label in [('visual','画面'),('action','动作'),('narration','口播'),('subtitle','字幕'),('sound','音效'),('transition','转场'),('material_source','素材')])
    return '\n'.join(lines)


def diff(before, after):
    return '\n'.join(difflib.unified_diff(json.dumps(before,ensure_ascii=False,indent=2,sort_keys=True).splitlines(),
         json.dumps(after,ensure_ascii=False,indent=2,sort_keys=True).splitlines(),fromfile='v'+str(before['version']),tofile='v'+str(after['version']),lineterm=''))


def apply_template(c, row, data, role):
    event=text(data.get('event_id'),'热点')
    state,saved_revision=production._saved(c,event)
    card=production._card(c,event)
    if not card['allow_script']:
        raise ValueError(card['gate_reason'] or '热点尚未通过准入')
    topic=production._require(state,'topics',data.get('topic_id'),card)
    if topic['state']!='accepted' or topic['version']!=number(data.get('topic_version'),'选题版本',1):
        raise ValueError('请使用已采纳的当前选题版本')
    if row['archived']:
        raise ValueError('归档资产不能套用')
    courses={r['id']:r for r in production_courses.listing(c)['items'] if r['active']}
    active=set(courses)
    if set(row['course_ids'])-active or set(topic.get('course_ids',[]))-active:
        raise ValueError('关联课程已停用，请更新后套用')
    key=digest([row['id'],row['version'],event,topic['id'],topic['version'],card['source_version']])
    prev=c.execute("SELECT body FROM library_link WHERE id=?",(key,)).fetchone()
    if prev:
        return json.loads(prev[0])
    d={k:deepcopy(row[k]) for k in FIELDS}
    d['tags'].pop('duration',None)
    d.update(title=topic['title'],is_template=False,course_ids=topic.get('course_ids',[]) or row['course_ids'],
             provenance='按冻结脚本结构本地生成原创草稿；须人工核稿')
    replacements={'问题':topic.get('target_problem') or topic['title'],'知识点':topic.get('core_point') or topic['title'],
                  '痛点':topic.get('target_problem') or topic['title'],'结果':topic.get('core_point') or topic['title'],
                  '对象':topic.get('subject') or topic['title'],'条件':topic.get('exercise') or '适用条件',
                  '要点':topic.get('core_point') or topic['title'],'互动引导':'完成自测后核对结果','转化话术':'了解课程学习目标'}
    if d['course_ids']:
        course=courses[d['course_ids'][0]]
        replacements['课程卖点']=course['direction'][:500]
        replacements['课程']=course['title']
    # Generalize concrete scripts first, so old topical claims never leak into a new draft.
    generalized=row if row['is_template'] else extract(c,row)
    for k in ('hook','shots','ending'):
        d[k]=deepcopy(generalized[k])
    for s in d['shots']:
        for field in short_script.TEXT_KEYS:
            s[field]=re.sub(r'\{\{([^{}]+)\}\}',lambda m:replacements.get(m[1],replacements['知识点']),s[field])
    for field in d['hook']:
        d['hook'][field]=re.sub(r'\{\{([^{}]+)\}\}',lambda m:replacements.get(m[1],replacements['知识点']),d['hook'][field])
    d['ending']={k:re.sub(r'\{\{([^{}]+)\}\}',lambda m:replacements.get(m[1],'待填写'),v) for k,v in d['ending'].items()}
    if d['course_ids']:
        d['ending']['course_anchor']=courses[d['course_ids'][0]]['title']+'：'+courses[d['course_ids'][0]]['direction'][:300]
    source=dict(type='ai_original',parent_id=row['id'],parent_version=row['version'],event_id=event,
                topic_id=topic['id'],topic_version=topic['version'],source_version=card['source_version'],
                source_ids=topic.get('source_ids') or [topic['source']['content_id']],url=topic['source']['url'],generator='local_rules')
    new=save(c,normalize(c,d,source))
    result={'id':new['id'],'version':new['version'],'event_id':event,'production_id':None}
    if new['duration_seconds']<=30:
        options=short_script.options(topic,{},production._text,config(c)['script_timing'])
        sid=production._task(c,'script',card,topic['source'],topic['id'],[topic['task_id']],{'generation_key':key,'library_id':new['id']})
        values=dict(options,id=sid,script_id=sid,hotspot_id=event,topic_id=topic['id'],topic_version=topic['version'],
                    duration_seconds=new['duration_seconds'],display_title=topic['title'],version=1,state='draft',
                    generation_key=key,variant=0,source_version=card['source_version'],library_id=new['id'],library_version=1)
        item={}
        production._history(item,**values,**short_script.derived(values,new['shots'],[]))
        state['scripts'].append(item)
        production._draft(c,item,topic['source'])
        state['last_input']=card; state['inputs'][card['source_version']]=card
        revision=saved_revision+1
        c.execute('UPDATE dashboard_production_event SET revision=?,body=? WHERE event_id=?',(revision,pack(state),event))
        c.execute('INSERT INTO dashboard_production_action VALUES(?,?,?,?,?,?,?,?,?)',(uid(),event,revision,key,key,'library_apply',role,None,stamp()))
        result['production_id']=sid
    c.execute('INSERT INTO library_link VALUES(?,?,?,?,?,?,?)',(key,row['id'],row['version'],'apply',new['id'],pack(result),stamp()))
    return result
