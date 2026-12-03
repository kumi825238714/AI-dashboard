"""Read-only governance of stored observations. as_of is an observation-time cutoff."""
import json
import math

from . import bilibili, douyin, xiaohongshu
from .store import config, stamp

VERSION = "native-observations-v1"
WINDOWS = {"1h": 3600, "6h": 21600, "24h": 86400, "7d": 604800, "30d": 2592000}
DEFAULTS = {"window_tolerance_ratio": 0.10, "stale_hours": 48, "min_confidence": 0.75}
COUNTERS = {"views", "likes", "comments", "favorites", "shares", "coins", "danmaku"}

# Only load the original payload when the current metadata postdates the historical cutoff.
LATEST = """
    select r.id as content_id,r.platform,r.external_id,r.last_seen,r.body,
           s.id as snapshot_id,s.at,s.evidence as evidence_id,s.metrics,
           case when r.last_seen>? then s.raw end as historical_raw,
           e.id as verified_id,e.source_url,e.collected_at,e.task
    from raw_content r
    left join metric_snapshot s on s.id=(
        select id from metric_snapshot where content=r.id and at<=? order by at desc,id desc limit 1)
    left join source_evidence e on e.id=s.evidence and e.platform=r.platform
"""


def _cutoff(as_of):
    if as_of is None:
        return stamp()
    if type(as_of) not in (int, float) or not math.isfinite(as_of):
        raise ValueError("观测截止时间须为有限的 Unix 时间戳")
    return as_of


def _latest(c, cid, cutoff):
    row = c.execute(LATEST + " where r.id=?", (cutoff, cutoff, cid)).fetchone()
    if row is None:
        raise LookupError(cid)
    return row


def _kind(row, cutoff):
    if row["snapshot_id"] is None:
        return None
    if row["last_seen"] <= cutoff:
        return json.loads(row["body"]).get("content_type")
    platform, external_id = row["platform"], row["external_id"]
    raw = json.loads(row["historical_raw"] or "{}")
    raw = raw if isinstance(raw, dict) else {}
    if platform == "bilibili":
        return "video"
    if platform == "webintel":
        return "release" if external_id.startswith("release:") else "article"
    if platform == "douyin":
        if external_id.startswith("topic-") or raw.get("sentence"):
            return "hot_topic"
        return raw.get("content_type") or raw.get("type") or ("video" if raw.get("aweme_id") else None)
    if platform == "xiaohongshu":
        if external_id.startswith("trend:"):
            return "hot_topic"
        if external_id.startswith("comment:"):
            return "comment"
        try:
            return xiaohongshu.normalize_record(raw)["content_type"]
        except (ValueError, TypeError, KeyError):
            return None
    return None


def _fields(platform, kind):
    if kind == "hot_topic":
        return {"douyin": ("hot_level",), "xiaohongshu": ("heat",)}.get(platform, ())
    if platform == "webintel" or kind == "comment":
        return ()
    return {"douyin": tuple(key for key in douyin.FIELDS if key != "hot_level"),
            "bilibili": tuple(bilibili.METRICS), "xiaohongshu": tuple(xiaohongshu.METRICS)}.get(platform, ())


def _number(value):
    return type(value) in (int, float) and value >= 0 and math.isfinite(value)


def _ref(row):
    if row is None or row["snapshot_id"] is None:
        return None
    return {key: row[key] for key in ("snapshot_id", "evidence_id", "at", "source_url")}


def windows(c, cid, as_of=None):
    """Compare the nearest actual sample within tolerance of latest observation minus duration."""
    cutoff = _cutoff(as_of)
    end = _latest(c, cid, cutoff)
    fields = _fields(end["platform"], _kind(end, cutoff))
    current = json.loads(end["metrics"] or "{}")
    ratio = config(c).get("governance", {}).get("window_tolerance_ratio", DEFAULTS["window_tolerance_ratio"])
    previous = end["at"] is not None and c.execute(
        "select 1 from metric_snapshot where content=? and at<? limit 1", (cid, end["at"])
    ).fetchone() is not None
    result = {}
    for label, duration in WINDOWS.items():
        baseline = None
        if previous and fields:
            target = end["at"] - duration
            margin = duration * ratio
            baseline = c.execute("""
                select s.id as snapshot_id,s.at,s.evidence as evidence_id,s.metrics,e.source_url
                from metric_snapshot s left join source_evidence e on e.id=s.evidence and e.platform=?
                where s.content=? and s.at<? and s.at between ? and ?
                order by abs(s.at-?),s.at,s.id limit 1
            """, (end["platform"], cid, end["at"], target - margin, target + margin, target)).fetchone()
        change = dict.fromkeys(fields)
        if end["snapshot_id"] is None:
            status = "no_snapshot"
        elif not fields:
            status = "not_applicable"
        elif baseline is None:
            status = "outside_tolerance" if previous else "no_baseline"
        else:
            before = json.loads(baseline["metrics"])
            if baseline["source_url"] and end["source_url"]:
                for key in fields:
                    if _number(before.get(key)) and _number(current.get(key)):
                        change[key] = current[key] - before[key]
            status = "partial" if None in change.values() else "observed"
        result[label] = {"target_seconds": duration, "actual_seconds": end["at"] - baseline["at"] if baseline else None,
                         "start": _ref(baseline), "end": _ref(end), "change": change, "status": status, "version": VERSION}
    return result


def _stream(scope, params):
    # keyword_id is stable across scheduled runs. Distinct variants cover different searches.
    if scope == "keyword":
        return (scope, params.get("keyword_id") or params.get("query"), params.get("variant", 0), params.get("sort"))
    if scope == "hot":
        return (scope, params.get("board"))
    return (scope, params.get("target"))


def _source(c, row, cutoff):
    """Follow the originating stream and direct refreshes of this item, including archived retry failures."""
    origin = c.execute("""
        select cs.*,case when t.kind='collect' then t.input end as params
        from collection_status cs left join tasks t on t.id=cs.task where cs.task=?
    """, (row["task"],)).fetchone()
    scope = origin["scope"] if origin else None
    # Imports from the same platform can belong to completely unrelated datasets.
    origin_key = _stream(scope, json.loads(origin["params"] or "{}")) if origin and scope != "import" else None
    targets = {row["external_id"], json.loads(row["body"]).get("url")} - {None}
    since = origin["at"] if origin else row["at"]
    latest = {}
    if since is not None and since <= cutoff:
        for item in c.execute("""
            with history as (
                select task,platform,scope,status,message,at,evidence from collection_status
                union all
                select task,json_extract(status,'$.platform'),json_extract(status,'$.scope'),
                       json_extract(status,'$.status'),json_extract(status,'$.message'),
                       json_extract(status,'$.at'),json_extract(status,'$.evidence') from attempts where status is not null)
            select h.*,t.input as params from history h join tasks t on t.id=h.task
            where h.platform=? and h.scope in ('snapshot',?) and h.scope!='import' and h.at>? and h.at<=?
            order by h.at desc,h.task desc
        """, (row["platform"], scope, since, cutoff)):
            params = json.loads(item["params"])
            key = _stream(item["scope"], params)
            if item["scope"] == "snapshot" and params.get("target") in targets:
                latest.setdefault("direct", item)
            elif key == origin_key:
                latest.setdefault("origin", item)
    adverse = [item for item in latest.values() if item["status"] != "success"]
    source = max(adverse or latest.values(), key=lambda item: item["at"], default=origin)
    if source is None:
        return None
    return {key: source[key] for key in ("task", "scope", "status", "message", "at", "evidence")}


def get(c, cid, as_of=None):
    """Quality of the latest observation. Retain successful evidence even when its source later fails."""
    cutoff = _cutoff(as_of)
    row = _latest(c, cid, cutoff)
    rule = {**DEFAULTS, **config(c).get("governance", {})}
    kind = _kind(row, cutoff)
    fields = _fields(row["platform"], kind)
    metrics = json.loads(row["metrics"] or "{}")
    missing = [key for key in fields if not _number(metrics.get(key))]
    source = _source(c, row, cutoff)
    source_state = source["status"] if source else None
    # Reference the latest successful observation, including a valid item from a partial batch.
    good = c.execute("""
        select s.at from metric_snapshot s join source_evidence e on e.id=s.evidence and e.platform=?
        join collection_status cs on cs.task=e.task and cs.status in ('success','partial')
        where s.content=? and s.at<=? and e.source_url is not null order by s.at desc,s.id desc limit 1
    """, (row["platform"], cid, cutoff)).fetchone()
    # An intermediate withheld field cannot erase the last actual count.
    pending = {key for key in fields if key in COUNTERS and _number(metrics.get(key))}
    baselines = {}
    if pending:
        for old in c.execute("""
            select s.id as snapshot_id,s.at,s.evidence as evidence_id,s.metrics,e.source_url
            from metric_snapshot s join source_evidence e on e.id=s.evidence and e.platform=?
            where s.content=? and s.at<? and e.source_url is not null order by s.at desc,s.id desc
        """, (row["platform"], cid, row["at"])):
            values = json.loads(old["metrics"])
            for key in sorted(pending):
                if _number(values.get(key)):
                    baselines[key] = dict(_ref(old), value=values[key])
                    pending.remove(key)
            if not pending:
                break
    decreases = [key for key in fields if key in baselines and metrics[key] < baselines[key]["value"]]
    issues = []
    if row["snapshot_id"] is None:
        issues.append("no_snapshot")
    if not row["verified_id"] or not row["source_url"]:
        issues.append("missing_evidence")
    if source_state in ("failed", "blocked"):
        issues.append("source_failed")
    elif source_state == "partial":
        issues.append("source_partial")
    elif source_state != "success":
        issues.append("missing_source_status")
    if row["at"] is not None and cutoff - row["at"] > rule["stale_hours"] * 3600:
        issues.append("stale_observation")
    if not kind:
        issues.append("missing_content_type")
    if missing:
        issues.append("missing_metrics")
    if decreases:
        issues.append("counter_decrease")

    if row["snapshot_id"] is None or "source_failed" in issues:
        status = "failed"
    elif "stale_observation" in issues:
        status = "stale"
    else:
        status = "partial" if issues else "fresh"
    checks = [bool(row["verified_id"] and row["source_url"]), source_state == "success",
              row["at"] is not None and "stale_observation" not in issues, bool(kind)]
    if fields:
        checks.append(1 - len(missing) / len(fields))
    if COUNTERS.intersection(fields):
        checks.append(bool(baselines) and not decreases)
    confidence = round(sum(checks) / len(checks), 3) if row["snapshot_id"] is not None else 0.0
    return {"status": status, "last_success_at": good["at"] if good else None, "confidence": confidence,
            "auto_eligible": status == "fresh" and confidence >= rule["min_confidence"], "issues": issues,
            "missing_metrics": missing, "regressed_metrics": decreases,
            "regression_baselines": {key: baselines[key] for key in decreases}, "observation": _ref(row),
            "source": source, "version": VERSION}


def percentiles(c, cid, as_of=None):
    """Midrank percentiles (0–100) of latest evidenced values in the same platform and content type."""
    cutoff = _cutoff(as_of)
    row = _latest(c, cid, cutoff)
    kind = _kind(row, cutoff)
    fields = _fields(row["platform"], kind)
    values = json.loads(row["metrics"] or "{}")
    samples = {key: [] for key in fields}
    if kind and fields:
        peers = c.execute(LATEST + " where r.platform=? and s.id is not null and e.source_url is not null",
                          (cutoff, cutoff, row["platform"]))
        for peer in peers:
            if _kind(peer, cutoff) == kind:
                counts = json.loads(peer["metrics"])
                for key in fields:
                    if _number(counts.get(key)):
                        samples[key].append(counts[key])
    ranks = {}
    for key, group in samples.items():
        value = values.get(key)
        value = value if _number(value) and row["source_url"] else None
        percentile = None
        if value is not None and len(group) > 1 and kind:
            lower = sum(v < value for v in group)
            tied = group.count(value)
            percentile = round(100 * (lower + (tied - 1) / 2) / (len(group) - 1), 2)
        ranks[key] = {"value": value, "percentile": percentile, "sample_size": len(group)}
    return {"version": VERSION, "platform": row["platform"], "content_type": kind, "as_of": cutoff,
            "observation": _ref(row), "metrics": ranks}
