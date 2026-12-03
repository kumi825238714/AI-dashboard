"""Account-level observations and comparisons, each bound to an original work and evidence."""
from collections import Counter, defaultdict
from datetime import datetime
import json
import math
import re
from statistics import median

from . import bilibili, douyin, xiaohongshu
from .classifier import RISKS

VERSION = "competitor-native-median-v1"
METRICS = {"douyin": ("likes", "views"), "xiaohongshu": ("favorites", "likes"),
           "bilibili": ("views", "favorites"), "weibo": ("reposts", "shares", "likes")}
PROMOTION = re.compile(r"公开课|报名|招生|试听|私信.{0,6}(?:课程|报名|训练营)")
POSITION = re.compile(r"零基础.{0,6}(?:课程|课|训练营)|企业.{0,6}(?:培训|训练营)|职业.{0,4}(?:进阶课|训练营)")
GAP = re.compile(r"找不到.{0,12}(?:课|教程|资料)|没有.{0,6}(?:适合|系统|完整).{0,6}(?:课|教程)|缺少.{0,8}(?:教程|课|资料)")


def _str_id(value):
    return str(value).strip() if type(value) in (int, str) and str(value).strip() else None


def author_ids(platform, raw, body=None, *, withheld=()):
    """Read author identity fields only. Never use a nickname, work ID, or requested account."""
    raw = raw if isinstance(raw, dict) else {}
    try:
        hidden = xiaohongshu.withheld_fields(raw) | set(withheld)
    except ValueError:
        return set()
    if hidden & {"author", "user", "owner", "author.id", "user.id", "author_id", "owner.mid", "mid"}:
        return set()
    note = raw.get("note_card") or raw.get("noteCard")
    source = note if isinstance(note, dict) else raw
    fields = {
        "douyin": (("author", ("id", "uid", "sec_uid")),),
        "bilibili": (("owner", ("mid",)), ("author", ("id", "mid"))),
        "xiaohongshu": (("user", ("userId", "user_id", "id")), ("author", ("id", "user_id"))),
        "weibo": (("user", ("idstr", "id")), ("author", ("id",))),
    }
    allowed = ["author_id"]
    if platform == "bilibili":
        allowed.append("mid")
    ids = {_str_id(source.get(k)) for k in allowed if k not in hidden}
    for parent, keys in fields.get(platform, ()):
        obj = source.get(parent)
        if isinstance(obj, dict):
            ids.update(_str_id(obj.get(k)) for k in keys if f"{parent}.{k}" not in hidden)
    ids.discard(None)
    # A normalized author ID may only supplement an observation of the same snapshot.
    if not ids and body and not hidden.intersection({"author.uid", "author.sec_uid", "user.user_id", "user.userId", "user.idstr"}) and _str_id(body.get("author_id")):
        ids.add(_str_id(body["author_id"]))
    return {value.lower() for value in ids} if platform == "xiaohongshu" else ids


def _timestamp(value):
    if isinstance(value, str):
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return dt.timestamp() if dt.tzinfo else None
        except (ValueError, OSError, OverflowError):
            return None
    return value if type(value) in (int, float) and math.isfinite(value) and value >= 0 else None


def _title_form(title):
    if not title:
        return None
    if re.search(r"[?？]", title):
        return "提问式"
    if re.search(r"(?:[0-9一二三四五六七八九十]+)\s*(?:步|招|个技巧|种方法)", title):
        return "数字清单"
    if re.search(r"教程|手把手|入门指南", title):
        return "教程式"
    return None


def _questions(analysis):
    samples = []
    for group in analysis.get("demand_signals", []):
        if not isinstance(group, dict):
            continue
        for item in group.get("sources") or [group]:
            if isinstance(item, dict) and (item.get("field") or item.get("kind")) in ("comment", "评论", "弹幕"):
                text = item.get("question") or item.get("text")
                if isinstance(text, str) and text.strip() and not RISKS["隐私风险"].search(text):
                    samples.append(text.strip())
    return list(dict.fromkeys(samples)) or None


def _legacy_body(platform, raw, meta):
    try:
        if platform == "bilibili":
            return bilibili.normalize_record(raw)
        if platform == "xiaohongshu":
            return xiaohongshu.normalize_record(raw, xiaohongshu.withheld_fields(meta))
        if platform == "douyin":
            if raw.get("id") and isinstance(raw.get("author"), dict) and "metrics" in raw:
                return douyin._datax_row(raw, False, meta.get("unavailable", {}))
            return douyin.normalize_record(raw)
    except (ValueError, KeyError, TypeError):
        return None


def _native(c, platform, owners):
    keyword_groups = {r["id"]: json.loads(r["body"]).get("category") for r in c.execute("select id,body from keywords")}
    rows = c.execute("""
        select r.id content_id,r.external_id,r.last_seen,r.body,s.id snapshot_id,s.at,s.raw,s.metrics,s.analysis,
               e.id evidence_id,e.collected_at,e.source_url,e.task,json_extract(e.response,'$.meta') meta
        from raw_content r join metric_snapshot s on s.content=r.id
        join source_evidence e on e.id=s.evidence and e.platform=r.platform
        join collection_status cs on cs.task=e.task and cs.evidence=e.id
        where r.platform=? and e.source_url is not null and cs.status in ('success','partial')
        order by r.external_id,s.at,s.id
    """, (platform,))
    for row in rows:
        raw = json.loads(row["raw"] or "null")
        raw = raw if isinstance(raw, dict) else {}
        latest = json.loads(row["body"])
        body = latest if row["at"] == row["last_seen"] else None
        try:
            meta = json.loads(row["meta"] or "{}")
            hidden = xiaohongshu.withheld_fields(meta)
        except (ValueError, AttributeError, TypeError):
            continue
        matched = owners & author_ids(platform, raw, body, withheld=hidden)
        if not matched:
            continue
        body = body or _legacy_body(platform, raw, meta)
        if not body:
            # Old raw snapshots can lack normalized text. Preserve their measured
            # counters with the work's permanent URL, without copying later text.
            body = {"url":latest.get("url"), "content_type":"video" if platform == "bilibili" else None}
        if row["external_id"].startswith(("comment:", "topic-", "trend:")) or body.get("content_type") in ("comment", "hot_topic") or not body.get("url"):
            continue
        analysis = json.loads(row["analysis"])
        categories = [k.get("category") for k in analysis.get("education_categories", []) if isinstance(k, dict)]
        categories += [keyword_groups.get(k.get("id")) for k in analysis.get("keyword_matches", []) if isinstance(k, dict)]
        title = body.get("title")
        text = " ".join(t for t in (title, body.get("description") or body.get("body")) if isinstance(t, str))
        promo = list(dict.fromkeys(PROMOTION.findall(text)))
        position = POSITION.search(text) if promo else None
        proof = {"id":row["evidence_id"], "kind":"collector", "content_id":row["content_id"],
                 "snapshot_id":row["snapshot_id"], "task_id":row["task"], "source_url":row["source_url"],
                 "url":body["url"], "observed_at":row["at"], "collected_at":row["collected_at"]}
        yield matched, {"external_id":row["external_id"], "title":title, "url":body["url"],
               "published_at":_timestamp(body.get("published_at")), "observed_at":row["at"],
               "media_type":body.get("content_type"), "metrics":json.loads(row["metrics"]),
               "category":next((k for k in categories if k), None), "title_format":_title_form(title),
               "duration_seconds":body.get("duration_seconds"), "cover_style":None,
               "promotion":"、".join(promo) or None, "course_position":position.group() if position else None,
               "price":None, "real_questions":_questions(analysis), "evidence":proof}


def _manual(c, ac):
    from . import competitors
    for entry in competitors.manual_observations(c, ac["id"]):
        if entry["author_id"] != ac["external_id"]:
            continue
        record = {k:entry.get(k) for k in ("external_id","title","url","observed_at","metrics","category","title_format",
                                           "duration_seconds","cover_style","promotion","course_position","price","real_questions")}
        record["published_at"] = _timestamp(entry.get("published_at"))
        record["media_type"] = entry.get("media_type") or ("video" if ac["platform"] == "bilibili" else None)
        record["title_format"] = record["title_format"] or _title_form(record["title"])
        record["evidence"] = {"id":entry["id"], "kind":"authorized_observation", "provenance":entry.get("provenance"),
                              "source_url":entry.get("source_url") or entry["url"], "url":entry["url"],
                              "observed_at":entry["observed_at"],
                              "collected_at":entry.get("recorded_at") or entry["observed_at"]}
        yield record


def _account_rows(c, accounts):
    owners = defaultdict(dict)
    rows = {}
    for ac in accounts:
        owners[ac["platform"]][ac["external_id"]] = ac["id"]
        rows[ac["id"]] = list(_manual(c, ac))
    for platform, by_owner in owners.items():
        for matches, record in _native(c, platform, by_owner.keys()):
            for owner in matches:
                rows[by_owner[owner]].append(record)
    for history in rows.values():
        history.sort(key=lambda r:(r["observed_at"], r["evidence"]["kind"] == "authorized_observation", str(r["evidence"]["id"])))
    return rows


def _observations(c, ac):
    return _account_rows(c, [ac])[ac["id"]]


def _metric(row, name):
    value = (row["metrics"] or {}).get(name)
    return value if type(value) in (int, float) and math.isfinite(value) and value >= 0 else None


def _anomalies(ac, works):
    result = []
    for ext, history in works.items():
        found = None
        for sample in history:
            if sample["published_at"] is None or sample["published_at"] > sample["observed_at"]:
                continue
            for metric in METRICS[ac["platform"]]:
                value = _metric(sample, metric)
                if value is None:
                    continue
                baseline = []
                for other, peers in works.items():
                    if other == ext:
                        continue
                    prior = next((p for p in reversed(peers) if p["published_at"] is not None and
                                  p["published_at"] < sample["published_at"] and
                                  p["published_at"] <= p["observed_at"] <= sample["observed_at"] and
                                  p["evidence"].get("collected_at", p["observed_at"]) <=
                                  sample["evidence"].get("collected_at", sample["observed_at"]) and
                                  p["media_type"] == sample["media_type"] and _metric(p, metric) is not None), None)
                    if prior:
                        baseline.append({"external_id":other, "title":prior["title"], "url":prior["url"],
                                         "value":_metric(prior, metric), "observed_at":prior["observed_at"],
                                         "published_at":prior["published_at"], "evidence":prior["evidence"]})
                if len(baseline) < ac["min_samples"]:
                    continue
                middle = median(r["value"] for r in baseline)
                if middle <= 0 or value < middle * ac["outlier_ratio"]:
                    continue
                found = {"version":VERSION, "account_id":ac["id"], "platform":ac["platform"],
                         "external_id":ext, "title":sample["title"], "url":sample["url"],
                         "metric":metric, "value":value, "median":middle, "ratio":value/middle,
                         "sample_count":len(baseline), "min_samples":ac["min_samples"], "ratio_threshold":ac["outlier_ratio"],
                         "observed_at":sample["observed_at"], "evidence":sample["evidence"], "baseline":baseline,
                         "reason":"与此账号较早发布的同类作品逐条对照，每条取判定时可见的最近同指标。作品曝光时长可能不同。"}
                break
            if found:
                result.append(found)
                break
    return sorted(result, key=lambda item:(-item["observed_at"],item["external_id"]))


def _followers(rows):
    times = defaultdict(list)
    for row in rows:
        n = _metric(row, "followers")
        if n is not None:
            times[row["observed_at"]].append((n, row["evidence"]))
    previous = None
    output = []
    for at, samples in sorted(times.items()):
        counts = {n for n, _ in samples}
        count = counts.pop() if len(counts) == 1 else None
        output.append({"at":at, "followers":count, "change":count-previous if previous is not None and count is not None else None,
                       "evidence":samples[0][1], "sources":[proof for _, proof in samples]})
        if count is not None:
            previous = count
    return output


def _works(rows):
    works = defaultdict(list)
    for row in rows:
        works[row["external_id"]].append(row)
    return works


def _linked_questions(c, works, counts):
    # Each comment remains attributed to its own collection, not the note snapshot.
    for ext, comments in xiaohongshu.comments_by_note(c, works).items():
        for comment in comments:
            signals = _questions({"demand_signals":comment.get("demand_signals") or []})
            if not signals:
                continue
            row = c.execute("""
                select e.id,e.task,e.source_url,s.id snapshot_id,s.at from source_evidence e
                join metric_snapshot s on s.evidence=e.id join raw_content r on r.id=s.content
                join collection_status cs on cs.task=e.task and cs.evidence=e.id
                where e.id=? and e.platform=r.platform and e.platform='xiaohongshu'
                and cs.status in ('success','partial') and e.source_url is not null
                and r.external_id in (?, ?) order by (r.external_id=?) desc,s.id desc limit 1
            """,(comment["evidence"], ext, "comment:" + str(comment.get("id")), "comment:" + str(comment.get("id")))).fetchone()
            if row:
                proof = {"id":row["id"], "kind":"collector", "snapshot_id":row["snapshot_id"], "task_id":row["task"],
                         "source_url":row["source_url"], "url":comment["source"], "observed_at":row["at"]}
                for question in signals:
                    counts[question][ext] = proof


def _summary(c, ac, works, items):
    from . import competitors
    categories = Counter(item["category"] for item in items if item["category"])
    counts = defaultdict(dict)
    for ext, history in works.items():
        for row in history:
            for text in row["real_questions"] or []:
                counts[text].setdefault(ext, row["evidence"])
    if ac["platform"] == "xiaohongshu":
        _linked_questions(c, works, counts)
    questions = [{"question":text, "sample_count":len(proofs), "scope":"不同作品数", "evidence":list(proofs.values())}
                 for text, proofs in counts.items()]
    questions.sort(key=lambda q:(-q["sample_count"],q["question"]))
    gaps = [q for q in questions if GAP.search(q["question"])]
    competition = defaultdict(lambda: defaultdict(dict))
    peers = competitors.accounts(c, ac["group_id"]) if ac["group_id"] and categories else [ac]
    peer_rows = _account_rows(c, [peer for peer in peers if peer["id"] != ac["id"]])
    for peer in peers:
        history = works if peer["id"] == ac["id"] else _works(peer_rows[peer["id"]])
        for ext, records in history.items():
            row = records[-1]
            if row["category"] in categories:
                competition[row["category"]][peer["id"]][(peer["platform"], ext)] = row["evidence"]
    coverage = []
    for category, accounts in competition.items():
        distinct = {work:e for by_work in accounts.values() for work,e in by_work.items()}
        coverage.append({"category":category,"account_count":len(accounts),"sample_count":len(distinct),
                         "evidence":list(distinct.values())})
    coverage.sort(key=lambda r:(-r["account_count"],-r["sample_count"],r["category"]))
    overlap = [row for row in coverage if row["account_count"] > 1 and row["sample_count"] > 1]
    trend = None
    if overlap:
        lead = overlap[0]
        trend = f"已监控的同组样本中，“{lead['category']}”有 {lead['account_count']} 个账号发布，共 {lead['sample_count']} 条作品。"
    rank = []
    for metric in METRICS[ac["platform"]]:
        for row in items:
            value = _metric(row, metric)
            if value is not None:
                rank.append({k:row[k] for k in ("external_id","title","url","evidence")} | {"metric":metric,"value":value})
        if rank:
            break
    rank.sort(key=lambda r:(-r["value"],r["external_id"]))
    return {"categories":[{"category":k,"count":n} for k,n in categories.most_common()],
            "questions":questions, "performance":rank, "competition":trend, "competition_samples":overlap,
            "category_coverage":coverage, "comparison_group_id":ac["group_id"],
            "unmet_demand":f"有 {len(gaps)} 种真实提问明确提到资料或课程缺口，是否已获解决仍待核实。" if gaps else None,
            "unmet_demand_samples":gaps}


def detail(c, account_id):
    from . import competitors
    ac = competitors.account(c, account_id)
    rows = _observations(c, ac)
    works = _works(rows)
    items = [dict(history[-1], history=list(reversed(history))) for history in works.values()]
    items.sort(key=lambda r:(r["published_at"] is None,-(r["published_at"] or 0),-r["observed_at"],r["external_id"]))
    published = sorted(s for row in items if (s := row["published_at"]) is not None and s <= row["observed_at"])
    span = published[-1] - published[0] if published else 0
    frequency = {"sample_count":len(published),"first_published_at":published[0] if published else None,
                 "last_published_at":published[-1] if published else None,
                 "posts_per_week":round((len(published)-1)*604800/span, 3) if span else None}
    return {"account":ac, "items":items, "follower_history":_followers(rows), "frequency":frequency,
            "summary":_summary(c, ac, works, items), "anomalies":_anomalies(ac, works)}


def research(c, account_id, external_id):
    from . import competitors
    ac = competitors.account(c, account_id)
    anomalies = _anomalies(ac, _works(_observations(c, ac)))
    for item in anomalies:
        if item["external_id"] == external_id:
            return item
    raise LookupError("没有符合该账号阈值且可追溯的异常样本")
