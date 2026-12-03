"""Cross-source analysis uses evidence counts and retains platform-native metrics."""
import json
from collections import defaultdict
from datetime import datetime, timezone

from . import xiaohongshu
from .catalog import match
from .store import config, keywords, stamp

INTERACTION_FIELDS = ("likes", "comments", "favorites", "shares")

def source_quality(status, last_success, as_of, stale_hours):
    if status in ("blocked", "failed"):
        return "failed"
    if status == "partial" or last_success is None:
        return "partial"
    return "stale" if as_of - last_success > stale_hours * 3600 else "fresh"


def searchable(obj):
    keys = ("title","description","summary","body","text","tags","topics","publisher_label","publisher_context")
    return " ".join(" ".join(str(e) for e in x) if isinstance(x,list) else str(x or "") for x in (obj.get(k) for k in keys))

def numeric(v):
    return type(v) in (int,float) and v>=0

def snapshot_metrics(metrics, previous, at, published):
    views, followers = metrics.get("views"), metrics.get("followers")
    rates = {}
    for k in INTERACTION_FIELDS:
        val = metrics.get(k)
        rates[k+"_per_view"] = val/views if numeric(views) and views>0 and numeric(val) else None
    total = sum(metrics[k] for k in INTERACTION_FIELDS) if all(numeric(metrics.get(k)) for k in INTERACTION_FIELDS) else None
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

def douyin_growth(body, derived, rule):
    """Evaluate adjacent observed engagement counts with the current dashboard settings."""
    window = derived.get("window_seconds")
    changes = derived.get("change") or {}
    result = {"is_fast": None, "window_seconds": window, "interaction_change": None,
              "interactions_per_hour": None, "rule": rule}
    if body.get("content_type") == "hot_topic":
        return dict(result, reason="not_applicable")
    if window is None:
        return dict(result, reason="no_previous_snapshot")
    if window < rule["min_window_minutes"] * 60:
        return dict(result, reason="short_window")
    if any(changes.get(k) is None for k in INTERACTION_FIELDS):
        return dict(result, reason="missing_counts")
    if any(changes[k] < 0 for k in INTERACTION_FIELDS):
        return dict(result, reason="counter_decrease")
    total = sum(changes[k] for k in INTERACTION_FIELDS)
    rate = total * 3600 / window
    return dict(result, is_fast=rate >= rule["min_interactions_per_hour"], reason="evaluated",
                interaction_change=total, interactions_per_hour=rate)

def report(con, kind):
    terms = keywords(con)
    cfg = config(con)
    groups, demand, selections, growth = defaultdict(list), defaultdict(list), [], []
    start = stamp()-7*86400
    value_run = None
    values = {}
    if kind in ("topics", "daily"):
        from . import value_scoring
        value_run = value_scoring.listing(con)
        if (value_run["run_id"] and value_run["policy"]["id"] == value_scoring.get_policy(con)["id"]
                and stamp() - value_run["computed_at"] <= cfg["governance"]["stale_hours"] * 3600):
            values = {(v["event_id"], v["card_version"]): v for v in value_run["items"]}
    rows = con.execute("""select r.*, s.analysis, s.metrics, s.derived, s.evidence from raw_content r
     join metric_snapshot s on s.id=(select id from metric_snapshot where content=r.id order by at desc,id desc limit 1)
     where r.last_seen>=? or (?='market' and r.platform='xiaohongshu' and r.external_id in (
        select lower(json_extract(body,'$.parent_external_id')) from raw_content
        where platform='xiaohongshu' and external_id like 'comment:%' and last_seen>=?))
     order by r.last_seen desc""",(start,kind,start)).fetchall()
    comments = xiaohongshu.comments_by_note(con, (r["external_id"] for r in rows if r["platform"]=="xiaohongshu"), since=start)
    for row in rows:
        obj = json.loads(row["body"])
        if row["platform"]=="xiaohongshu" and obj.get("content_type")=="comment":
            continue
        analysis = json.loads(row["analysis"])
        matched = match(searchable(obj),terms)
        if not matched:
            continue
        ref = {"content_id":row["id"],"platform":row["platform"],"title":obj.get("title") or obj.get("publisher_label"),"url":obj.get("url"),"evidence":row["evidence"]}
        in_window = row["last_seen"] >= start
        signals = (analysis.get("demand_signals") or []) if in_window else []
        if row["platform"]=="xiaohongshu" and row["external_id"] in comments:
            signals = [s for s in signals if isinstance(s, dict) and s.get("field") != "comment"]
            for comment in comments[row["external_id"]]:
                categories = defaultdict(list)
                for signal in comment["demand_signals"]:
                    categories[signal["category"]].append(dict(signal, evidence=comment["evidence"], observed_at=comment["observed_at"]))
                signals.extend({"category": k, "sample_count": 1, "sources": v} for k, v in categories.items())
        for signal in signals if isinstance(signals,list) else []:
            if isinstance(signal,dict):
                key = signal.get("category") or signal.get("question") or signal.get("phrase") or "学习提问"
                samples=signal.get("sources") or [signal]
                count=signal.get("sample_count",1)
                demand[str(key)].append(dict(ref,sample_count=count if type(count) is int and count>0 else 1,samples=samples))
        if not in_window:
            continue
        for k in matched:
            groups[k["term"]].append(ref)
        delta = json.loads(row["derived"])
        if row["platform"] == "douyin":
            result = douyin_growth(obj, delta, cfg["douyin_growth"])
            ref = dict(ref, rapid_growth=result)
            growing = result["is_fast"] is True
        else:
            growing = any(v>0 for v in delta["change"].values())
        if delta["window_seconds"] and growing:
            growth.append(dict(ref, change=delta["change"],window_seconds=delta["window_seconds"]))
        score=max(k["priority"] for k in matched)*cfg["priority_weight"]
        if growing:
            score+=cfg["growth_weight"]
        if signals:
            score+=cfg["demand_weight"]
        if kind in ("topics", "daily"):
            from . import hotspots
            card = hotspots.for_content(con, row["id"])
            if not card or card["category"] == "E" or card["category"] in ("C", "D") and not card["allow_script"]:
                continue
            ref = dict(ref, category=card["category"], hotspot_id=card["id"], auto_eligible=card["auto_eligible"])
            if value_run["run_id"]:
                decision = values.get((card["id"], card["version"]))
                ref["total_score"] = decision["total_score"] if decision else None
                ref["value_pool"] = decision["pool"] if decision else "unscored"
                ref["auto_eligible"] = bool(card["auto_eligible"] and decision and decision["auto_eligible"])
        selections.append(dict(ref,score=score,terms=[k["term"] for k in matched],priority=max(k["priority"] for k in matched),
                               idea="围绕「"+matched[0]["term"]+"」设计一个面向初学者的原创演示"))
    selections.sort(key=lambda item:-item["score"])
    if value_run and value_run["run_id"]:
        selections.sort(key=lambda item: (item["total_score"] is None, -(item["total_score"] or 0)))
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
    item=next((candidate for candidate in selections if candidate.get("auto_eligible")),None)
    if item:
        actions.append({"action":item["idea"]+"，提交选题审核","source":item})
    for s in statuses:
        if s["status"] in ("blocked","failed","partial"):
            actions.append({"action":"复核数据源："+s["message"],"platform":s["platform"]})
    if not actions:
        actions.append({"action":"运行重点关键词采集，取得原始证据后再筛选选题"})
    return dict(base,actions=actions,top_terms=coverage[:5])
