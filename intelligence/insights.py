"""Cross-source analysis uses evidence counts and retains platform-native metrics."""
import json
from collections import defaultdict
from datetime import datetime, timezone

from .catalog import match
from .store import config, keywords, stamp

def searchable(obj):
    keys = ("title","description","summary","body","text","tags","topics","publisher_label","publisher_context")
    return " ".join(" ".join(str(e) for e in x) if isinstance(x,list) else str(x or "") for x in (obj.get(k) for k in keys))

def numeric(v):
    return type(v) in (int,float) and v>=0

def snapshot_metrics(metrics, previous, at, published):
    views, followers = metrics.get("views"), metrics.get("followers")
    rates = {}
    fields = ("likes","comments","favorites","shares")
    for k in fields:
        val = metrics.get(k)
        rates[k+"_per_view"] = val/views if numeric(views) and views>0 and numeric(val) else None
    total = sum(metrics[k] for k in fields) if all(numeric(metrics.get(k)) for k in fields) else None
    rates["interactions_per_view"] = total/views if total is not None and numeric(views) and views>0 else None
    rates["interactions_per_follower"] = total/followers if total is not None and numeric(followers) and followers>0 else None
    last = json.loads(previous["metrics"]) if previous else {}
    changes = {k:v-last[k] for k,v in metrics.items() if numeric(v) and numeric(last.get(k))}
    try:
        if isinstance(published,str):
            p = datetime.fromisoformat(published.replace("Z","+00:00"))
            published = p.timestamp() if p.tzinfo else None
        age = at-published if numeric(published) and published<=at else None
    except (ValueError,TypeError,OverflowError):
        age = None
    return {"rates":rates,"change":changes,"window_seconds":at-previous["at"] if previous else None,"content_age_seconds":age}

def report(con, kind):
    terms = keywords(con)
    cfg = config(con)
    groups, demand, selections, growth = defaultdict(list), defaultdict(list), [], []
    start = stamp()-7*86400
    rows = con.execute("""select r.*, s.analysis, s.metrics, s.derived, s.evidence from raw_content r
     join metric_snapshot s on s.id=(select id from metric_snapshot where content=r.id order by at desc,id desc limit 1)
     where r.last_seen>=? order by r.last_seen desc""",(start,))
    for row in rows:
        obj = json.loads(row["body"])
        analysis = json.loads(row["analysis"])
        matched = match(searchable(obj),terms)
        if not matched:
            continue
        ref = {"content_id":row["id"],"platform":row["platform"],"title":obj.get("title") or obj.get("publisher_label"),"url":obj.get("url"),"evidence":row["evidence"]}
        for k in matched:
            groups[k["term"]].append(ref)
        signals = analysis.get("demand_signals") or []
        for signal in signals if isinstance(signals,list) else []:
            if isinstance(signal,dict):
                key = signal.get("category") or signal.get("question") or signal.get("phrase") or "学习提问"
                samples=signal.get("sources") or [signal]
                count=signal.get("sample_count",1)
                demand[str(key)].append(dict(ref,sample_count=count if type(count) is int and count>0 else 1,samples=samples))
        delta = json.loads(row["derived"])
        if delta["window_seconds"] and any(v>0 for v in delta["change"].values()):
            growth.append(dict(ref, change=delta["change"],window_seconds=delta["window_seconds"]))
        score=max(k["priority"] for k in matched)*cfg["priority_weight"]
        if any(v>0 for v in delta["change"].values()):
            score+=cfg["growth_weight"]
        if signals:
            score+=cfg["demand_weight"]
        selections.append(dict(ref,score=score,terms=[k["term"] for k in matched],priority=max(k["priority"] for k in matched),
                               idea="围绕「"+matched[0]["term"]+"」设计一个面向初学者的原创演示"))
    selections.sort(key=lambda item:-item["score"])
    ranked = sorted(groups.items(),key=lambda entry:-len(entry[1]))
    coverage = [{"term":k,"sample_count":len(v),"platforms":sorted({r["platform"] for r in v}),"sources":v[:10]} for k,v in ranked]
    base = {"window_days":7,"matched_content":len(selections),"keyword_version":len(terms),"from_time":start}
    if kind=="trend":
        return dict(base,topics=coverage,observed_growth=growth[:30])
    if kind=="market":
        return dict(base, demand=[{"category":k,"observations":sum(x["sample_count"] for x in v),"distinct_content":len({r["content_id"] for r in v}),"sources":v[:10]} for k,v in demand.items()],
                    monitored_topics=coverage,interpretation="计数仅描述当前采集样本")
    if kind=="topics":
        return dict(base,candidates=selections[:30])
    statuses = list(con.execute("""select platform,status,message from collection_status where rowid in
        (select max(rowid) from collection_status group by platform,scope)"""))
    actions = []
    if selections:
        item=selections[0]
        actions.append({"action":item["idea"]+"，提交选题审核","source":item})
    for s in statuses:
        if s["status"] in ("blocked","failed","partial"):
            actions.append({"action":"复核数据源："+s["message"],"platform":s["platform"]})
    if not actions:
        actions.append({"action":"运行重点关键词采集，取得原始证据后再筛选选题"})
    return dict(base,actions=actions,top_terms=coverage[:5])
