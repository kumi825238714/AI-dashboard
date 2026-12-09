"""Owned accounts and authorized daily snapshots, independent of competitor records."""
from datetime import date
from . import competitors
from .ops_common import text, number, paged
from .store import stamp, day, uid

SCHEMA="""
CREATE TABLE IF NOT EXISTS ops_own_account(
 id TEXT PRIMARY KEY, platform TEXT NOT NULL, external_id TEXT NOT NULL, name TEXT NOT NULL,
 created_at REAL NOT NULL, UNIQUE(platform,external_id)
);
CREATE TABLE IF NOT EXISTS ops_account_day(
 account_id TEXT NOT NULL REFERENCES ops_own_account(id), date TEXT NOT NULL,
 version INTEGER NOT NULL, followers INTEGER, views INTEGER, likes INTEGER, leads INTEGER,
 source TEXT NOT NULL, recorded_at REAL NOT NULL, PRIMARY KEY(account_id,date,version)
);
"""
COLUMNS=("followers","views","likes","leads")


def accounts(c):
    rows=[]
    for row in c.execute("SELECT * FROM ops_own_account ORDER BY created_at DESC"):
        prefix=competitors.PROFILES.get(row['platform']) or {'weibo':'https://weibo.com/u/'}.get(row['platform'])
        rows.append(dict(row,url=prefix+row['external_id'] if prefix else None))
    return rows


def history(c,aid):
    return [dict(r) for r in c.execute("""SELECT a.* FROM ops_account_day a WHERE account_id=?
            AND NOT EXISTS (SELECT 1 FROM ops_account_day newer WHERE newer.account_id=a.account_id
            AND newer.date=a.date AND newer.version>a.version) ORDER BY date DESC""",(aid,))]


def read(c,page,query,role):
    if role=="viewer":
        return {"private":True}
    from .account_forecast import forecast
    choices=accounts(c)
    aid=query.get("account") or (choices[0]["id"] if choices else None)
    selected=next((r for r in choices if r["id"]==aid),None)
    if aid and not selected:
        raise ValueError("未找到自有账号")
    rows=history(c,aid) if aid else []
    latest=rows[0] if rows else None
    days_old=(date.fromisoformat(day())-date.fromisoformat(latest["date"])).days if latest else None
    stats={}
    if page=="accountForecast":
        for metric in ("followers","views"):
            stats[metric]=forecast(rows,metric,number(query.get("horizon",1),"预测天数",1,7),
                                       number(query.get("window",30),"历史窗口",7,90))
    return paged(rows,query,accounts=choices,selected=selected,latest=latest,forecast=stats,
                 days_old=days_old,as_of=day())


def write(c,page,data,role):
    if page!="ownAccounts" or role not in ("admin","editor"):
        raise PermissionError("仅运营人员可在账号监测页登记数据")
    action=data.get("action")
    if action=="add":
        platform=data.get("platform")
        if platform not in competitors.ACCOUNT_IDS or data.get("authorized") is not True:
            raise ValueError("请确认账号平台及管理授权")
        eid=competitors._author(platform,data.get("external_id"))
        name=text(data.get("name"),"账号名称",80)
        c.execute("INSERT OR IGNORE INTO ops_own_account VALUES(?,?,?,?,?)",(uid(),platform,eid,name,stamp()))
        return dict(c.execute("SELECT id,name FROM ops_own_account WHERE platform=? AND external_id=?",(platform,eid)).fetchone())
    if action not in ("record","correct"):
        raise ValueError("未知记录操作")
    aid=text(data.get("account_id"),"账号")
    if not c.execute("SELECT 1 FROM ops_own_account WHERE id=?",(aid,)).fetchone():
        raise ValueError("请选择有效的自有账号")
    batch=data.get("rows")
    if not isinstance(batch,list) or not 1<=len(batch)<=366 or (action=="correct" and len(batch)!=1):
        raise ValueError("每批请提供 1–366 天数据，更正时一次只能处理一天")
    source=text(data.get("source"),"数据依据",200)
    added=0
    for row in batch:
        if not isinstance(row,dict) or set(row)-{"date",*COLUMNS}:
            raise ValueError("仅接受日期、粉丝、当日播放、点赞和线索数")
        key=text(row.get("date"),"日期",10)
        if date.fromisoformat(key).isoformat()!=key or key>day():
            raise ValueError("日期应为有效的历史或当日日期")
        fields=[number(row[k],k) if row.get(k) not in ("",None) else None for k in COLUMNS]
        if not any(v is not None for v in fields):
            raise ValueError("至少填入一项实际观测值")
        prev=c.execute("SELECT * FROM ops_account_day WHERE account_id=? AND date=? ORDER BY version DESC LIMIT 1",
                       (aid,key)).fetchone()
        if prev and fields==[prev[k] for k in COLUMNS] and prev["source"]==source:
            continue
        if action=="correct":
            if not prev or number(data.get("version"),"修订版本",1)!=prev["version"]:
                raise ValueError("原记录已变化，请刷新后更正")
        elif prev:
            raise ValueError(key+" 已有不同数据，请单独更正。整批未写入。")
        c.execute("INSERT INTO ops_account_day VALUES(?,?,?,?,?,?,?,?,?)",
                  (aid,key,prev["version"]+1 if prev else 1,*fields,source,stamp()))
        added+=1
    return {"inserted":added,"unchanged":len(batch)-added}
