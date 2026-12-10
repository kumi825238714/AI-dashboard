"""Read-only article intake and a source-attributed teaching desk."""
import hashlib
import json
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from datetime import datetime

from .catalog import match
from .insights import searchable
from .store import keywords


def canonical(url):
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password or parts.port not in (None, 443):
        raise ValueError("文章需要有效的 HTTPS 原始链接")
    args = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
            if not k.lower().startswith("utm_") and k.lower() not in {"fbclid", "gclid"}]
    return urlunsplit(("https", parts.hostname.lower(), parts.path or "/", urlencode(args), ""))


def authorized(record):
    url = canonical(record["url"])
    title = record.get("title")
    if not isinstance(title, str) or not title.strip():
        raise ValueError("缺少文章标题")
    for field in ("description", "author"):
        if record.get(field) is not None and not isinstance(record[field], str):
            raise ValueError("文章摘要和作者须为文本")
    published = record.get("published_at")
    if published is not None:
        if not isinstance(published, str) or not datetime.fromisoformat(published.replace("Z", "+00:00")).tzinfo:
            raise ValueError("发布时间必须含时区")
    original = canonical(record["original_url"]) if record.get("original_url") else url
    return {"external_id": hashlib.sha256(url.encode()).hexdigest(), "url": url, "title": title.strip(),
            "source_url": url, "original_url": original, "description": record.get("description"),
            "author": record.get("author"), "published_at": published, "content_type": "article",
            "source_type": "授权文章导入", "credibility": "待核验", "metrics": {}, "raw": record, "analysis": {}}


def desk(con):
    from .news_workspace import enrich
    terms = keywords(con)
    groups = {}
    saved = {r[0] for r in con.execute("SELECT content_id FROM manual_reference_library")}
    rows = con.execute("""select r.*,s.evidence,s.analysis from raw_content r join metric_snapshot s on s.id=(
        select id from metric_snapshot where content=r.id order by at desc limit 1)
        where r.platform='webintel' order by r.last_seen desc""")
    for row in rows:
        body = json.loads(row["body"])
        original = canonical(body.get("original_url") or body["url"])
        covered = groups.setdefault(original, [])
        matches = match(searchable(body), terms)
        covered.append({"content_id": row["id"], "title": body["title"], "url": body["url"],
                        **enrich(body), "description":body.get("description"), "source_id":body.get("source_id"),
                        "published_date":body.get("published_date"), "search_query":body.get("search_query"),
                        "excerpt":json.loads(row["analysis"]).get("excerpt"), "in_manual_library":row["id"] in saved,
                        "source_type": body.get("source_type"), "credibility": body.get("credibility"),
                        "discovered_at": row["discovered"] or row["first_seen"], "published_at": body.get("published_at"),
                        "source": body.get("source_url"), "evidence": row["evidence"],
                        "categories": [{"term": t["term"], "category": t["category"], "subcategory": t["subcategory"]} for t in matches]})
    output = []
    for original, reports in groups.items():
        lead = next((r for r in reports if canonical(r["url"]) == original), reports[0])
        output.append(dict(lead, original_url=original, coverage=reports, coverage_count=len(reports)))
    return output
