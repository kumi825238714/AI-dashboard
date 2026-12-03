"""Read-only projection of the local intelligence database for anonymous viewers."""

import json
import math
import re
import sqlite3
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .bilibili import VIDEO_ID
from .catalog import PLATFORMS
from .insights import snapshot_metrics, source_quality
from .store import config
from .webintel import SOURCES, valid_article_url
from .xiaohongshu import NOTE_ID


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


def _canonical_url(platform, external_id, kind):
    if not isinstance(external_id, str):
        return None
    if platform == "bilibili" and VIDEO_ID.fullmatch(external_id):
        return f"https://www.bilibili.com/video/{external_id}/"
    if platform == "douyin" and re.fullmatch(r"[1-9][0-9]{0,19}", external_id):
        path = "note" if kind in ("image", "note") else "video"
        return f"https://www.douyin.com/{path}/{external_id}"
    if platform == "xiaohongshu" and NOTE_ID.fullmatch(external_id):
        return f"https://www.xiaohongshu.com/explore/{external_id}"
    return None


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


def _public_news(db):
    news = []
    for row in db.execute("""
        SELECT r.body, s.at, s.analysis, e.source_url,
               json_extract(t.input, '$.source') AS subscription
          FROM raw_content r
          JOIN metric_snapshot s ON s.id = (
              SELECT id FROM metric_snapshot WHERE content=r.id ORDER BY at DESC LIMIT 1)
          JOIN source_evidence e ON e.id=s.evidence AND e.platform='webintel'
          JOIN tasks t ON t.id=e.task AND t.kind='collect'
         WHERE r.platform='webintel'
         ORDER BY s.at DESC, r.id
    """):
        body = json.loads(row["body"])
        source_id = row["subscription"]
        source = SOURCES.get(source_id)
        if not source or body.get("source_id") != source_id or row["source_url"] != source["url"]:
            continue
        if (source["source_type"] not in {"official_news", "official_release"}
                or body.get("source_type") != source["source_type"] or body.get("credibility") != "first_party"
                or body.get("publisher_id") != source["publisher_id"]):
            continue
        title = _public_text(body.get("title"))
        url = body.get("url")
        if not title or not valid_article_url(source_id, url):
            continue
        # These feeds identify articles by path. Tracking and credential query
        # parameters, and fragments, have no place in the anonymous bundle.
        link = urlsplit(url)._replace(query="", fragment="")
        if TOKEN.search(unquote(link.path)):
            continue
        analysis = json.loads(row["analysis"])
        if not isinstance(analysis, dict):
            analysis = {}
        categories = analysis.get("education_categories")
        terms = analysis.get("matched_terms")
        news.append({"title": title, "url": link.geturl(), "source": source["label"],
                     "source_type": source["source_type"], "published_at": _published_time(body.get("published_at")),
                     "last_seen": _number(row["at"]),
                     "categories": [{key: _public_text(c.get(key)) for key in ("category", "subcategory")}
                                    for c in categories if isinstance(c, dict) and _public_text(c.get("category"))]
                                   if isinstance(categories, list) else [],
                     "matched_terms": [text for term in terms if (text := _public_text(term))]
                                      if isinstance(terms, list) else []})
    news.sort(key=lambda item: item["published_at"] or item["last_seen"] or 0, reverse=True)
    return news


def _public_cards(db, items, news):
    latest = db.execute("""select ended, output from tasks where kind='classify' and state='success'
                           order by ended desc limit 1""").fetchone()
    if not latest:
        return []
    official = {r["url"]:r for r in news}
    cards = []
    for card in json.loads(latest["output"] or "{}").get("cards", []):
        if card.get("category") == "D" and not card.get("allow_script"):
            continue
        if card.get("risks") or card.get("category") not in ("A", "B", "C", "D"):
            continue
        for source in card.get("sources", []):
            public = items.get(source.get("content_id")) or official.get(source.get("url"))
            if public and public.get("url") and public.get("title"):
                cards.append({"title":public["title"],"url":public["url"],"category":card["category"],
                              "score":_number(card.get("score")),"classified_at":_number(latest["ended"])})
                break
    return cards


def build_snapshot(db_path):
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
                "url": _canonical_url(platform, row["external_id"], body.get("content_type")),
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
        news = _public_news(db)
        cards = _public_cards(db,items,news)

    return {"generated_at": int(time.time()), "sources": list(sources.values()),
            "items": list(items.values()), "keywords": keywords, "news": news, "hotspots": cards}
