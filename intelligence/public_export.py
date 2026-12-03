"""Read-only projection of the local intelligence database for anonymous viewers."""

import json
import math
import re
import sqlite3
import time
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .ai_scope import PLATFORM_NAMES, eligible_body, social_url, valid_social_collection
from .catalog import PLATFORMS
from .insights import snapshot_metrics, source_quality
from .store import config
from .webintel import SOURCES


METRICS = ("views", "likes", "comments", "favorites", "shares", "coins", "danmaku", "followers")
SOURCE_STATES = {"success", "partial", "blocked", "failed", "stale", "idle"}

# Public-facing titles, names and taxonomy labels can themselves contain pasted
# share links or credential-shaped values. Keep the textual labels, strip tokens.
TEXT_URL = re.compile(r"https?://[^\s<>]+", re.IGNORECASE)
TOKEN = re.compile(
    r"\b(?:dx_[a-z0-9]{12,}|sk-[a-z0-9_-]{12,}|Bearer\s+[a-z0-9._~+/=-]{8,}"
    r"|(?:xsec_token|access_token|api[_-]?key|signature)\s*=\s*[^\s&<>]+)",
    re.IGNORECASE,
)


def _public_text(value):
    if not isinstance(value, str) or not value.strip():
        return None
    text = TEXT_URL.sub("[链接]", value.strip())
    return TOKEN.sub("[已隐藏]", text)


def _number(value):
    if type(value) is int and value >= 0:
        return value
    if type(value) is float and math.isfinite(value) and value >= 0:
        return value
    return None


def _published_time(value):
    if isinstance(value, str):
        try:
            published = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if published.tzinfo:
                return published.timestamp()
        except (ValueError, OSError, OverflowError):
            pass
    return None


def _published_date(value):
    if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            pass
    return None


def _public_news(db, taxonomy):
    """Return eligible records indexed by content ID with the exact snapshot used."""
    result = {}
    for row in db.execute("""
        SELECT r.id, r.platform, r.external_id, r.body, s.id snapshot_id, s.at, s.analysis,
               e.id evidence_id, e.source_url, json_extract(t.input, '$.source') subscription
          FROM raw_content r
          JOIN metric_snapshot s ON s.content=r.id AND s.at=r.last_seen
          JOIN source_evidence e ON e.id=s.evidence AND e.platform=r.platform
          JOIN tasks t ON t.id=e.task AND t.kind='collect' AND t.state IN ('success','partial')
          JOIN collection_status cs ON cs.task=t.id AND cs.evidence=e.id AND cs.platform=r.platform
         WHERE cs.status IN ('success','partial') AND cs.count>0
           AND CASE WHEN json_valid(t.input) THEN json_extract(t.input, '$.platform') END=r.platform
    """):
        body = json.loads(row["body"])
        platform = row["platform"]
        if body.get("external_id") != row["external_id"] or not eligible_body(platform, body):
            continue
        title = _public_text(body.get("title"))
        if not title:
            continue
        analysis = json.loads(row["analysis"])
        analysis = analysis if isinstance(analysis, dict) else {}
        if platform == "webintel":
            key = row["subscription"]
            source = SOURCES.get(key)
            if not source or key != body["source_id"] or row["source_url"] != source["url"]:
                continue
            link = urlsplit(body["url"])._replace(query="", fragment="")
            if TOKEN.search(unquote(link.path)):
                continue
            url = link.geturl()
            label, source_type = source["label"], source["source_type"]
            if source.get("format") == "government_html":
                source_type = "government_news"
            terms = analysis.get("matched_terms") or []
            categories = analysis.get("education_categories") or []
        else:
            if not valid_social_collection(platform, row["source_url"]):
                continue
            url = social_url(platform, row["external_id"], body.get("content_type"))
            label, source_type = PLATFORM_NAMES[platform], "social_content"
            terms = [m["term"] for m in analysis.get("keyword_matches") or []
                     if isinstance(m, dict) and isinstance(m.get("term"), str)]
            categories = [taxonomy[term] for term in terms if term in taxonomy]
        categories = [(_public_text(c.get("category")), _public_text(c.get("subcategory")))
                      for c in categories if isinstance(c, dict) and _public_text(c.get("category"))]
        item = {"title": title, "url": url, "source": label, "source_type": source_type,
                "published_at": _published_time(body.get("published_at")),
                "published_date": _published_date(body.get("published_date")), "last_seen": _number(row["at"]),
                "categories": [{"category": c, "subcategory": sub} for c, sub in dict.fromkeys(categories)],
                "matched_terms": [text for term in terms if (text := _public_text(term))]}
        result[row["id"]] = (item, row["snapshot_id"], row["evidence_id"])
    return result


def _public_cards(db, records, classification_id=None, scoring_id=None):
    latest = db.execute("""select ended, output from tasks where kind='classify' and state='success'
                           and (? is null or id=?) order by ended desc, rowid desc limit 1""",
                        (classification_id, classification_id)).fetchone()
    if not latest:
        if classification_id is not None:
            raise ValueError("指定的分类任务尚无成功结果")
        return []
    batch = db.execute("""select id from tasks where kind='score' and state='success'
        and (? is null or id=?) order by ended desc,rowid desc limit 1""", (scoring_id, scoring_id)).fetchone()
    if scoring_id is not None and not batch:
        raise ValueError("指定的评分任务尚无成功结果")
    scores = {}
    if batch:
        from . import value_scoring
        run = value_scoring.listing(db, batch["id"])
        scores = {(x["event_id"], x["card_version"]): x for x in run["items"]}
    cards = []
    for card in json.loads(latest["output"] or "{}").get("cards", []):
        if card.get("category") == "D" and not card.get("allow_script"):
            continue
        if card.get("risks") or card.get("category") not in ("A", "B", "C", "D"):
            continue
        # Category and score depend on the entire event. Every contributing
        # source must have passed this scope, at exactly the observation classified.
        refs = card.get("sources") or []
        if not refs or any(ref.get("content_id") not in records or
                           records[ref["content_id"]][1:] != (ref.get("snapshot_id"), ref.get("evidence_id"))
                           for ref in refs):
            continue
        lead = (card.get("summary_source") or {}).get("content_id")
        if not any(ref["content_id"] == lead and ref.get("category") == card["category"] for ref in refs):
            continue
        item = records[lead][0]
        value = scores.get((card.get("id"), card.get("version")))
        cards.append({"title": item["title"], "url": item["url"], "category": card["category"],
                      "source": item["source"], "published_at": item["published_at"],
                      "published_date": item["published_date"], "last_seen": item["last_seen"],
                      "score": _number(card.get("score")), "classified_at": _number(latest["ended"])})
        if value:
            # Publish the allowed event's scores and canonical article links only.
            # The operational dashboard retains the full frozen source evidence.
            cards[-1]["value_score"] = {
                "total_score": value["total_score"], "status": value["status"], "pool": value["pool"],
                "confidence": value["confidence"], "confidence_level": value["confidence_level"],
                "computed_at": value["computed_at"], "policy_version": run["policy"]["version"],
                "gate_reasons": [_public_text(reason) for reason in value["gate_reasons"]],
                "indicators": {key: {"value": fact["value"], "reason": _public_text(fact["reason"])}
                               for key, fact in value["indicators"].items()},
                "missing": value["missing"],
                "factors": {key: {**{field: fact[field] for field in ("value","weight","effective_weight")},
                                  "reason": _public_text(fact["reason"])}
                            for key, fact in value["factors"].items()},
                "sources": list(dict.fromkeys(records[r["content_id"]][0]["url"] for r in refs)),
            }
    return cards


def _recent(item):
    # Order by the Shanghai publication day; unknown time stays unknown in the payload.
    at = item["published_at"]
    local = timezone(timedelta(hours=8))
    observed = item["last_seen"] or 0
    day = item["published_date"] or datetime.fromtimestamp(at if at is not None else observed, local).date().isoformat()
    return day, at if at is not None else -1, observed


def build_snapshot(db_path, *, classification_id=None, scoring_id=None, baseline=None):
    """Return one coherent snapshot, using a read-only SQLite connection."""
    uri = Path(db_path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, isolation_level=None)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        sources = {p: {"platform": p, "status": "idle", "at": None, "content_count": 0}
                   for p in PLATFORMS}
        items = {}
        for row in db.execute("""
            SELECT id, platform, external_id, body, first_seen, last_seen
              FROM raw_content ORDER BY last_seen DESC, id
        """):
            platform = row["platform"]
            if platform not in sources:
                continue
            body = json.loads(row["body"])
            author = body.get("author")
            if isinstance(author, dict):
                author = author.get("name")
            items[row["id"]] = {
                "platform": platform,
                "title": _public_text(body.get("title")) or _public_text(body.get("publisher_label")),
                "author": _public_text(author),
                "url": social_url(platform, row["external_id"], body.get("content_type")),
                "first_seen": _number(row["first_seen"]), "last_seen": _number(row["last_seen"]),
                "snapshots": [],
            }
            sources[platform]["content_count"] += 1

        for row in db.execute("""
            SELECT content, at, metrics FROM metric_snapshot ORDER BY content, at DESC
        """):
            item = items.get(row["content"])
            if item is None:
                continue
            native = json.loads(row["metrics"])
            metrics = {k: _number(native.get(k)) for k in METRICS}
            at = _number(row["at"])
            rates = snapshot_metrics(metrics, None, at, None)["rates"]
            item["snapshots"].append({"at": at, "metrics": metrics, "rates": rates})

        stale_hours = config(db)["governance"]["stale_hours"]
        for platform, source in sources.items():
            row = db.execute("""
                SELECT status, at FROM collection_status WHERE platform=?
                ORDER BY at DESC, rowid DESC LIMIT 1
            """, (platform,)).fetchone()
            if row:
                source["status"] = row["status"] if row["status"] in SOURCE_STATES else "unknown"
                source["at"] = _number(row["at"])
            last = db.execute("""select max(at) from collection_status where platform=? and
                                 status in ('success','partial') and count>0""",(platform,)).fetchone()[0]
            source["last_success_at"] = _number(last)
            source["quality_status"] = source_quality(source["status"],last,time.time(),stale_hours)

        keywords = []
        for row in db.execute("""
            SELECT term, json_extract(body,'$.category') AS category,
                   json_extract(body,'$.subcategory') AS subcategory
              FROM keywords ORDER BY category, subcategory, term
        """):
            keywords.append({key: _public_text(row[key]) for key in ("term", "category", "subcategory")})
        records = _public_news(db, {k["term"]: k for k in keywords})
        from . import public_competitors
        snapshot = {"generated_at": int(time.time()), "sources": list(sources.values()),
                    "competitors": public_competitors.build(db),
                    "items": list(items.values()), "keywords": keywords,
                    "news": [r[0] for r in records.values()], "hotspots": _public_cards(db, records, classification_id, scoring_id)}
        if baseline is not None:
            from .public_continuity import carry_forward, read_baseline
            carry_forward(snapshot, read_baseline(baseline), db, stale_hours)
        for name in ("news", "hotspots"):
            snapshot[name].sort(key=_recent, reverse=True)
        snapshot["hotspots"].sort(key=lambda item: (
            (item.get("value_score") or {}).get("total_score") is None,
            -((item.get("value_score") or {}).get("total_score") or 0)))
        return snapshot
