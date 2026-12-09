"""Latest-per-work observations, comparable account baselines and explained recommendations."""
import json
import math
import re
from collections import defaultdict
from statistics import mean
from urllib.parse import urlsplit

from . import script_library as library
from .ops_common import number, text, url
from .store import pack, stamp, uid

SCHEMA = """
CREATE TABLE IF NOT EXISTS library_policy(
 id INTEGER PRIMARY KEY CHECK(id=1), min_samples INTEGER NOT NULL CHECK(min_samples>=3),
 percentile REAL NOT NULL CHECK(percentile>=50 AND percentile<=100),
 low_streak INTEGER NOT NULL CHECK(low_streak>=2), window_hours INTEGER NOT NULL CHECK(window_hours>=1));
INSERT OR IGNORE INTO library_policy VALUES(1,4,75,3,24);
CREATE TABLE IF NOT EXISTS library_publication(
 id TEXT PRIMARY KEY, script_id TEXT NOT NULL, version INTEGER NOT NULL,
 account_id TEXT NOT NULL REFERENCES ops_own_account(id), platform TEXT NOT NULL, external_id TEXT NOT NULL,
 published_url TEXT NOT NULL, published_at REAL NOT NULL, observed_at REAL NOT NULL,
 metrics TEXT NOT NULL, provenance TEXT NOT NULL, source_url TEXT NOT NULL, saved_at REAL NOT NULL,
 UNIQUE(platform,external_id,observed_at),
 FOREIGN KEY(script_id,version) REFERENCES library_version(script_id,version));
CREATE INDEX IF NOT EXISTS library_publication_account ON library_publication(account_id,observed_at);
CREATE TABLE IF NOT EXISTS library_promotion(
 script_id TEXT NOT NULL, version INTEGER NOT NULL, publication_id TEXT NOT NULL REFERENCES library_publication(id),
 role TEXT NOT NULL, reason TEXT NOT NULL, evidence TEXT NOT NULL, created_at REAL NOT NULL,
 PRIMARY KEY(script_id,version), FOREIGN KEY(script_id,version) REFERENCES library_version(script_id,version));
"""
COUNTS=('views','likes','comments','favorites','shares','leads','conversions')
RATES=('retention_3s','completion_rate')
PERFORMANCE={'retention_3s':'高前 3 秒留存','completion_rate':'高完播率','interaction_rate':'高赞藏互动','lead_efficiency':'高线索转化'}
HOSTS={'douyin':('douyin.com','iesdouyin.com'),'xiaohongshu':('xiaohongshu.com','rednote.com'),
       'bilibili':('bilibili.com',),'weibo':('weibo.com','weibo.cn'),'weixin':('channels.weixin.qq.com',)}


def policy(c):
    return dict(c.execute('SELECT * FROM library_policy WHERE id=1').fetchone())


def rate(v,k):
    if v is None:
        return None
    if type(v) not in (float,int) or not math.isfinite(v) or not 0<=v<=1:
        raise ValueError(k+'须为 0–1 的比例或 null')
    return v


def record(c, data):
    allowed={'script_id','version','account_id','platform','external_id','published_url','published_at','observed_at','metrics','provenance','source_url'}
    if not isinstance(data,dict) or set(data)!=allowed:
        raise ValueError('发布登记字段不完整或含未知字段')
    row=library.get(c,data['script_id'],number(data['version'],'版本',1))
    if row['is_template']:
        raise ValueError('通用结构须先填入具体内容，再绑定发布作品')
    account=c.execute('SELECT * FROM ops_own_account WHERE id=?',(text(data['account_id'],'自有账号'),)).fetchone()
    platform=data['platform']
    if not account or account['platform']!=platform or platform not in HOSTS:
        raise ValueError('请选择与平台匹配的已授权自有账号')
    href=url(data['published_url']); parts=urlsplit(href)
    eid=text(data['external_id'],'作品 ID',256)
    if not any(parts.hostname==h or parts.hostname.endswith('.'+h) for h in HOSTS[platform]):
        raise ValueError('作品链接与平台不匹配')
    paths={'douyin':r'/(?:share/)?(?:video|note)/([^/]+)/?', 'xiaohongshu':r'/(?:explore|discovery/item)/([^/]+)/?',
           'bilibili':r'/video/([^/]+)/?', 'weibo':r'/[^/]+/([^/]+)/?', 'weixin':r'/platform/post/([^/]+)/?'}
    match=re.fullmatch(paths[platform],parts.path)
    if not match or match[1]!=eid:
        raise ValueError('请填写可校验作品 ID 的完整发布链接；短链须先解析')
    for key in ('published_at','observed_at'):
        v=data[key]
        if type(v) not in (int,float) or not math.isfinite(v) or not 0<v<=stamp()+60:
            raise ValueError('发布时间和观测时间须为有效历史时间戳')
    if data['observed_at']<data['published_at']:
        raise ValueError('观测不能早于发布')
    metrics=data['metrics']
    if not isinstance(metrics,dict) or metrics.keys()-set(COUNTS+RATES) or not any(v is not None for v in metrics.values()):
        raise ValueError('至少填写一项真实指标')
    values={k:None if metrics.get(k) is None else number(metrics[k],k) for k in COUNTS}
    values.update({k:rate(metrics.get(k),k) for k in RATES})
    if values['views']==0 and any(values[k] and values[k]>0 for k in RATES):
        raise ValueError('零播放不能登记正留存率或完播率')
    normalized=dict(script_id=row['id'],version=row['version'],account_id=account['id'],platform=platform,
                    external_id=eid,published_url=href,published_at=data['published_at'],observed_at=data['observed_at'],
                    metrics=values,provenance=text(data['provenance'],'指标出处',2000),source_url=url(data['source_url']))
    existing=c.execute('SELECT * FROM library_publication WHERE platform=? AND external_id=? ORDER BY observed_at DESC',(platform,eid)).fetchall()
    for prev in existing:
        if (prev['script_id'],prev['version'],prev['account_id'],prev['published_at'])!=(row['id'],row['version'],account['id'],data['published_at']):
            raise ValueError('作品已绑定其他版本、账号或发布时间')
        if prev['observed_at']==data['observed_at']:
            saved=dict(prev,metrics=json.loads(prev['metrics']))
            if any(saved[k]!=v for k,v in normalized.items()):
                raise ValueError('相同观测时间已有不同数据')
            return saved
    result=dict(normalized,id=uid(),saved_at=stamp())
    c.execute('''INSERT INTO library_publication VALUES(:id,:script_id,:version,:account_id,:platform,:external_id,
       :published_url,:published_at,:observed_at,:metrics,:provenance,:source_url,:saved_at)''',dict(result,metrics=pack(values)))
    c.execute("UPDATE library_version SET state=CASE WHEN state='draft' THEN 'published' ELSE state END WHERE script_id=? AND version=?",(row['id'],row['version']))
    recompute(c)
    return result


def observations(c):
    return [dict(r,metrics=json.loads(r['metrics'])) for r in c.execute('''SELECT p.* FROM library_publication p
        WHERE NOT EXISTS(SELECT 1 FROM library_publication n WHERE n.platform=p.platform AND n.external_id=p.external_id
                         AND n.observed_at>p.observed_at) ORDER BY p.published_at DESC,p.id''')]


def values(row):
    m=row['metrics']; views=m['views']
    return {**{k:m[k] for k in RATES},
            'interaction_rate':sum(m[k] for k in ('likes','comments','favorites','shares'))/views if views and all(m[k] is not None for k in ('likes','comments','favorites','shares')) else None,
            'lead_efficiency':m['leads']/views*1000 if views and m['leads'] is not None else None}


def comparable(row, p):
    return (row['account_id'],int((row['observed_at']-row['published_at'])//(p['window_hours']*3600)))


def evaluate(c):
    p=policy(c); rows=observations(c); evidence={}; cohorts=defaultdict(list)
    for r in rows:
        cohorts[comparable(r,p)].append(r)
    for row in rows:
        peers=[r for r in cohorts[comparable(row,p)] if r['id']!=row['id']]
        result={}
        for metric,value in values(row).items():
            valid=[(r,values(r)[metric]) for r in peers if values(r)[metric] is not None]
            baseline=mean(v for _,v in valid) if valid else None
            pct=100*sum(1 if v<value else .5 if v==value else 0 for _,v in valid)/len(valid) if valid and value is not None else None
            result[metric]=dict(value=value,baseline=baseline,samples=len(valid),required=p['min_samples'],percentile=pct,
              qualified=value is not None and value>0 and len(valid)>=p['min_samples'] and value>baseline and pct>=p['percentile'],
              evidence_ids=[r['id'] for r,_ in valid])
        evidence[row['id']]=result
    return rows,evidence


def tags(c):
    rows,evidence=evaluate(c); result=defaultdict(set)
    for row in rows:
        key=(row['script_id'],row['version'])
        result[key].update(PERFORMANCE[k] for k,v in evidence[row['id']].items() if v['qualified'])
    return {k:sorted(v) for k,v in result.items()}


def recompute(c):
    rows,ev=evaluate(c)
    for r in rows:
        if any(v['qualified'] for k,v in ev[r['id']].items() if k!='retention_3s'):
            c.execute("UPDATE library_version SET state='gold_template' WHERE script_id=? AND version=?",(r['script_id'],r['version']))
            c.execute('INSERT OR IGNORE INTO library_promotion VALUES(?,?,?,?,?,?,?)',
                      (r['script_id'],r['version'],r['id'],'system','高于同账号同观测时长基线高分位',pack(ev[r['id']]),stamp()))


def promote(c,row,publication_id,reason,role):
    if role!='admin':
        raise PermissionError('仅管理员可核准晋升')
    pub=c.execute('SELECT * FROM library_publication WHERE id=? AND script_id=? AND version=?',(publication_id,row['id'],row['version'])).fetchone()
    if not pub or row['state']=='draft':
        raise ValueError('晋升须绑定该版本的真实发布回执')
    metrics=json.loads(pub['metrics'])
    if not any((metrics.get(k) or 0)>0 for k in ('completion_rate','likes','favorites','leads','conversions')):
        raise ValueError('回执没有有效高表现指标')
    c.execute("UPDATE library_version SET state='gold_template' WHERE script_id=? AND version=?",(row['id'],row['version']))
    c.execute('INSERT OR IGNORE INTO library_promotion VALUES(?,?,?,?,?,?,?)',(row['id'],row['version'],publication_id,role,
                text(reason,'高表现核准依据',2000),pack(dict(pub)),stamp()))


def insights(c, account_id):
    p=policy(c); rows,ev=evaluate(c)
    selected=[r for r in rows if r['account_id']==account_id] if account_id else []
    groups=defaultdict(list)
    for r in selected:
        a=library.get(c,r['script_id'],r['version'])
        if a['archived']:
            continue
        groups[(a['tags']['narrative'],a['hook']['type'],a['tags']['duration'])].append((r,a))
    recommendations=[]; warnings=[]; available=0
    for key,items in groups.items():
        valid=[]; metrics={}
        for metric in ('completion_rate','interaction_rate','lead_efficiency'):
            comparable_rows=[(r,ev[r['id']][metric]) for r,_ in items if ev[r['id']][metric]['samples']>=p['min_samples'] and ev[r['id']][metric]['value'] is not None]
            available=max(available,len(comparable_rows))
            if len(comparable_rows)>=p['min_samples']:
                metrics[metric]=dict(value=mean(v['value'] for _,v in comparable_rows),baseline=mean(v['baseline'] for _,v in comparable_rows),samples=len(comparable_rows))
                valid.extend(r['id'] for r,_ in comparable_rows)
                recent=comparable_rows[:p['low_streak']]
                if len(recent)==p['low_streak'] and all(v['value']<v['baseline'] for _,v in recent):
                    warnings.append(dict(structure=key,metric=metric,message='连续低于同账号可比基线，建议停用复核',evidence_ids=[r['id'] for r,_ in recent]))
        if metrics and any(v['value']>v['baseline'] for v in metrics.values()):
            recommendations.append(dict(structure=key,samples=len(set(valid)),metrics=metrics,evidence_ids=list(dict.fromkeys(valid)),
               script_id=items[0][1]['id'],version=items[0][1]['version'],score=mean((v['value']-v['baseline'])/(v['baseline'] or 1) for v in metrics.values())))
    recommendations.sort(key=lambda r:(-r['score'],-r['samples']))
    comparable_count=sum(any(v['samples']>=p['min_samples'] and v['value'] is not None for v in ev[r['id']].values()) for r in selected)
    return dict(account_id=account_id,current=len(selected),comparable=comparable_count,required=p['min_samples'],top=recommendations[:3],warnings=warnings,
                message=('可比样本不足（当前 '+str(available)+' 条 / 需 '+str(p['min_samples'])+' 条）' if available<p['min_samples'] else
                         '按同账号、同观测时长窗口比较；每种结构至少达到样本门槛' if recommendations else '已达到可比样本门槛；暂无高于基线的结构'),
                policy=p,publications=selected,evidence={r['id']:ev[r['id']] for r in selected})
