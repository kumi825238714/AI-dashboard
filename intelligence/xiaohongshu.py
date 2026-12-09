"""Map authorized Xiaohongshu note exports and DataXAPI responses to evidence records."""
import hashlib
import json
import re
from datetime import datetime, timezone
from urllib.parse import urlencode, urlsplit

from .video_metrics import OPTIONAL_METRICS, metric_withheld, withheld_fields

NOTE_ID = re.compile(r"[0-9a-fA-F]{24}")
PLAY_KEYS = ("play_count", "playCount", "plays")
METRICS = {
    "views": ("view_count", "viewCount", *PLAY_KEYS), "likes": ("liked_count", "likedCount"),
    "comments": ("comment_count", "commentCount"), "favorites": ("collected_count", "collectedCount"),
    "shares": ("share_count", "shareCount"), "followers": ("fans_count", "fansCount"),
}
OBSERVED_METRICS = {**METRICS, **OPTIONAL_METRICS}
QUESTION_GROUPS = {
    "学习路径与教程": ("求教程", "怎么学", "如何学"),
    "入门适配": ("适合零基础吗", "零基础可以吗"),
    "学习障碍": ("学不会", "报错"),
    "课程咨询": ("有没有课", "有课程吗"),
}
TEXT_FIELDS = ("text", "body", "desc", "description", "content")
COMMENT_FIELDS = ("comment_samples", "comments", "comment_list")
FIELD_ALIASES = (
    TEXT_FIELDS, COMMENT_FIELDS, ("note_card", "noteCard"), ("title", "display_title", "displayTitle"),
    ("hashtags", "tags", "tag_list", "tagList"), ("author", "user"),
    ("name", "nickname", "nick_name"), ("published_at", "publish_time", "time"),
    ("type", "content_type", "note_type"), ("cover_url", "cover"),
    ("id", "note_id", "noteId", "external_id", "comment_id"),
    ("url", "note_url", "original_url"), ("interact_info", "interactInfo", "metrics"),
    *((key, *aliases) for key, aliases in OBSERVED_METRICS.items() if key != "comments"),
)


def obj(value):
    return value if isinstance(value, dict) else {}


def text(value):
    return value.strip() if isinstance(value, str) and value.strip() else None


def first(mapping, *keys):
    return next((mapping[k] for k in keys if mapping.get(k) is not None), None)


def mask_path(value, parts):
    if isinstance(value, list):
        return [mask_path(item, parts) for item in value]
    if not isinstance(value, dict):
        # A scalar cannot establish a qualified subfield (e.g. comments.text).
        return None
    head, *rest = parts
    aliases = next((group for group in FIELD_ALIASES if head in group), (head,))
    result = value.copy()
    for key in aliases:
        if key in value:
            result[key] = mask_path(value[key], rest) if rest else None
    if not rest and head in ("public", "generated", "deleted"):
        result["public"] = False
    return result


def observed_fields(record, withheld=()):
    fields = set(withheld) | withheld_fields(record)
    observed = record
    for path in sorted(fields):
        observed = mask_path(observed, path.split("."))
    return observed


def web_url(value):
    if not isinstance(value, str) or re.search(r"[\s\x00-\x1f\x7f\\]", value):
        return None
    u = urlsplit(value)
    return value if u.scheme in ("https", "http") and u.hostname and not u.username and not u.password else None


def exact_count(value):
    # Rounded public counters (e.g. "1万+") remain as source evidence only.
    if isinstance(value, str) and re.fullmatch(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)", value):
        value = int(value.replace(",", ""))
    return value if type(value) is int and value >= 0 else None


def published(value):
    if isinstance(value, str):
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        return dt.isoformat() if dt.tzinfo is not None else None
    if type(value) in (int, float) and value > 0:
        try:
            dt = datetime.fromtimestamp(value / 1000 if value >= 100000000000 else value, timezone.utc)
            return dt.isoformat()
        except (OSError, ValueError, OverflowError):
            pass
    return None


def evidence_comments(value):
    if not isinstance(value, list):
        return None
    rows = []
    for comment in value:
        c = observed_fields(comment) if isinstance(comment, dict) else {}
        message = text(first(c, "text", "content")) if c else text(comment)
        if not message or c.get("public") is False or c.get("generated") or c.get("deleted"):
            continue
        cid = text(first(c, "comment_id", "id"))
        rows.append({"id": cid, "text": message})
    return unique_comments(rows)


def unique_comments(samples):
    identified_text = {sample["text"] for sample in samples if sample["id"]}
    unique = {}
    for sample in samples:
        if not sample["id"] and sample["text"] in identified_text:
            continue
        key = ("id", sample["id"]) if sample["id"] else ("text", sample["text"])
        unique.setdefault(key, sample)
    return list(unique.values())


def demands(title, body, comments, source):
    entries = [("title", None, title), ("body", None, body)]
    entries.extend(("comment", c["id"], c["text"]) for c in comments or [])
    result = []
    for field, cid, raw in entries:
        if not raw:
            continue
        for sentence in re.split(r"(?<=[。！？!?])|\n", raw):
            for group, phrases in QUESTION_GROUPS.items():
                phrase = next((p for p in phrases if p in sentence), None)
                if not phrase:
                    continue
                # "报错" in a tutorial headline alone does not express a user's problem.
                if phrase == "报错" and not any(w in sentence for w in ("?", "？", "怎么办", "怎么", "求助", "为什么", "我", "一直")):
                    continue
                result.append({"category": group, "phrase": phrase, "question": sentence.strip(),
                               "field": field, "comment_id": cid, "source": source})
    return result


def normalize_record(record, withheld=()):
    if not isinstance(record, dict):
        raise ValueError("笔记必须是对象")
    raw = record
    withheld = set(withheld) | withheld_fields(record)
    record = observed_fields(record, withheld)
    card = obj(first(record, "note_card", "noteCard"))
    if card:
        withheld.update(withheld_fields(card))
    # Normalize provider paths relative to the note as well as the outer record.
    withheld.update(path.partition(".")[2] for path in tuple(withheld)
                    if path.startswith(("note_card.", "noteCard.")))
    note = observed_fields(card or record, withheld)
    nid = first(note, "note_id", "noteId", "external_id", "id") or first(record, "external_id", "id")
    link = first(note, "original_url", "url", "note_url") or first(record, "original_url", "url", "note_url")
    original_link = link
    if link:
        if not web_url(link):
            raise ValueError("无效的笔记链接")
        u = urlsplit(link)
        if (u.netloc.lower() != u.hostname or
                u.hostname not in ("xiaohongshu.com", "www.xiaohongshu.com", "www.rednote.com", "rednote.com")):
            raise ValueError("笔记链接域名无效，请使用原始笔记长链接")
        match = re.fullmatch(r"/(?:explore|discovery/item)/([0-9a-fA-F]{24})/?", u.path)
        if not match or (nid and str(nid).lower() != match[1].lower()):
            raise ValueError("笔记 ID 与链接不一致")
        nid = match[1]
    if not isinstance(nid, str) or not NOTE_ID.fullmatch(nid):
        raise ValueError("缺少有效的笔记 ID")
    nid = nid.lower()
    link = original_link or "https://www.xiaohongshu.com/explore/" + nid
    source = web_url(record.get("source_url")) or link
    title = text(first(note, "title", "display_title", "displayTitle"))
    body = text(first(note, "body", "desc", "description", "text"))
    raw_comments = first(note, "comment_samples", "comments", "comment_list")
    comments = evidence_comments(raw_comments)
    interaction = obj(first(note, "interact_info", "interactInfo"))
    user = obj(first(note, "user", "author"))
    sources = [obj(note.get("metrics")), interaction, note]
    note_type = first(note, "content_type", "note_type", "type")
    content_type = {"normal":"image", "image":"image", "图文":"image", "video":"video", "视频":"video"}.get(str(note_type))
    metrics = {}
    for key, aliases in OBSERVED_METRICS.items():
        candidates = [first(s, key, *aliases) for s in sources]
        if key == "views" and content_type == "video":
            # A note view can be counted before playback starts. Only use explicit plays
            # or the normalized video metric, never a generic note view_count.
            plays = [first(s, *PLAY_KEYS) for s in sources]
            candidates = plays if any(value is not None for value in plays) else [s.get("views") for s in sources]
        if key == "followers":
            candidates.append(first(user, "followers", "fans_count", "fansCount"))
        metrics[key] = next((n for n in (exact_count(v) for v in candidates) if n is not None), None)
        if key == "shares" and metrics[key] is None and not metric_withheld(withheld, key, (*aliases, "reposts")):
            metrics[key] = next((n for n in (exact_count(s.get("reposts")) for s in sources) if n is not None), None)
        if (metric_withheld(withheld, key, aliases) or
                (key == "followers" and withheld & {"author.followers", "author"})):
            metrics[key] = None
    cover = first(note, "cover", "cover_url") or obj(note.get("ext")).get("cover_url")
    if withheld & {"cover", "cover_url", "ext.cover_url", "cover.url", "cover.urlDefault", "cover.url_default"}:
        cover = None
    if isinstance(cover, dict):
        cover = first(cover, "url_default", "urlDefault", "url")
    tags = first(note, "tags", "tag_list", "tagList", "hashtags")
    tags = [text(v.get("name")) if isinstance(v, dict) else text(v) for v in tags] if isinstance(tags, list) else None
    visibility = {"body_available": body is not None, "comments_available": bool(comments),
                  "public_comment_samples": len(comments or []), "cover_url_available": bool(web_url(cover))}
    analyses = {"visibility": visibility, "demand_signals": demands(title, body, comments, link),
                "title_structure": ("提问式" if title and ("？" in title or "?" in title) else None),
                "cover_design": None, "shot_analysis": None, "generated_summary": None}
    if body:
        analyses["step_excerpts"] = [line.strip() for line in body.splitlines()
                                     if re.match(r"\s*(?:第[一二三四五六七八九十\d]+步|[1-9][\d]*[、.．)）])", line)]
    else:
        analyses["step_excerpts"] = None
    duration = obj(note.get("ext")).get("duration")
    return {"duration_seconds": duration if type(duration) in (int, float) and 0 <= duration < float("inf") else None,
            "images": [u for u in note["images"] if web_url(u)] if isinstance(note.get("images"), list) else None,
            "external_id": nid, "url": link, "original_url": original_link,
            "url_kind": "original" if original_link else "canonical_from_id", "source_url": source, "title": title, "body": body,
            "description": body, "summary": text(note.get("source_summary")),
            "publisher_label": text(record.get("publisher_label")),
            "publisher_context": text(record.get("publisher_context")),
            "evidence_kind": text(record.get("evidence_kind")) or "authorized_record",
            "author": text(first(user, "nickname", "nick_name", "name")) or text(note.get("author")),
            "content_type": content_type, "cover": web_url(cover), "tags": [v for v in tags if v] if tags is not None else None,
            "published_at": published(first(note, "published_at", "time", "publish_time")),
            "metrics": metrics, "analysis": analyses, "raw": raw}


def result(status, message, source, response=None, items=None):
    return {"status": status, "message": message, "source_url": source, "response": response, "items": items or []}


ENDPOINTS = {"hot":"xiaohongshu.trends.list", "keyword":"xiaohongshu.notes.search",
             "account":"xiaohongshu.users.notes.list", "snapshot":"xiaohongshu.notes.get",
             "topic":"xiaohongshu.topics.notes.list", "comments":"xiaohongshu.notes.comments.list"}


def datax_request(job):
    scope = job.get("scope")
    if scope not in ENDPOINTS:
        raise ValueError("不支持的小红书查询范围")
    params = {"view":"full"}
    if scope == "hot":
        params["board"] = "inspiration"
    elif scope == "keyword":
        params["query"] = text(job.get("query"))
        if job.get("video_scope"):
            params["type"] = "video"
        if not params["query"]:
            raise ValueError("缺少搜索关键词")
        if job.get("sort") is not None:
            if job["sort"] not in ("relevance", "latest", "popular", "most_comments", "most_favorites"):
                raise ValueError("不支持的笔记排序")
            params["sort"] = job["sort"]
    else:
        target = text(job.get("target"))
        if not target:
            raise ValueError("缺少查询目标")
        if NOTE_ID.fullmatch(target):
            params["id"] = target
        elif scope != "topic" and web_url(target) and urlsplit(target).scheme == "https":
            u = urlsplit(target)
            short = u.hostname in ("xhslink.com", "xhslink.cn") and bool(u.path.strip("/"))
            path = r"/user/profile/[a-fA-F0-9]{24}/?" if scope == "account" else r"/(?:explore|discovery/item)/[a-fA-F0-9]{24}/?"
            if not short and not (u.hostname in ("xiaohongshu.com", "www.xiaohongshu.com", "www.rednote.com", "rednote.com") and re.fullmatch(path,u.path)):
                raise ValueError("查询目标与接口不匹配")
            params["url"] = target
        else:
            raise ValueError("请提供有效的小红书编号或链接")
    if job.get("cursor"):
        if scope not in ("hot","keyword","account","comments") or not text(job["cursor"]):
            raise ValueError("此范围不支持该分页游标")
        params["cursor"] = job["cursor"]
    return ENDPOINTS[scope], params


def datax_trend(record, source, withheld=()):
    raw = record
    record = observed_fields(raw, withheld)
    title = text(record.get("name"))
    if not title:
        raise ValueError("趋势缺少名称")
    topic_id = text(record.get("id"))
    derived = not topic_id
    stable_id = topic_id or hashlib.sha256(title.encode()).hexdigest()
    heat = exact_count(record.get("heat"))
    return {"external_id":"trend:" + stable_id, "platform_topic_id":topic_id, "id_from_name":derived,
            "title":title, "content_type":"hot_topic", "author":None, "tags":None, "published_at":None,
            "url":"https://www.xiaohongshu.com/search_result?" + urlencode({"keyword":title}), "url_kind":"topic_search",
            "source_url":source, "metrics":{"heat":heat}, "rank":exact_count(record.get("rank")),
            "analysis":{"scope":"创作灵感榜话题，热度沿用平台口径"}, "raw":raw}


def target_note_id(target):
    if target and NOTE_ID.fullmatch(target):
        return target.lower()
    if web_url(target):
        match = re.fullmatch(r"/(?:explore|discovery/item)/([a-fA-F0-9]{24})/?", urlsplit(target).path)
        if match:
            return match[1].lower()
    return None


def datax_comment(record, job, source, withheld=()):
    raw = record
    record = observed_fields(raw, withheld)
    cid = text(record.get("id"))
    expected = target_note_id(job.get("target"))
    nid = text(record.get("post_id")) or expected
    if not cid or not nid or not NOTE_ID.fullmatch(nid) or (expected and expected != nid.lower()):
        raise ValueError("评论缺少可核实的归属笔记")
    nid = nid.lower()
    url = "https://www.xiaohongshu.com/explore/" + nid
    sample = evidence_comments([record])
    if not sample:
        raise ValueError("未取得公开评论文本")
    return {"external_id":"comment:" + cid, "parent_external_id":nid, "content_type":"comment", "title":None,
            "body":sample[0]["text"], "url":url, "url_kind":"parent_note", "source_url":source,
            "author":text(obj(record.get("author")).get("name")), "published_at":published(record.get("published_at")),
            "metrics":{}, "raw":raw, "analysis":{"demand_signals": demands(None, None, sample, url),
            "visibility":{"public_comment_samples":1, "comments_available":True}}}


def comments_by_note(con, parent_ids, *, since=None, as_of=None):
    """Return the latest visible comment samples with evidence for each requested note."""
    parent_ids = {nid.lower() for nid in parent_ids if isinstance(nid, str) and NOTE_ID.fullmatch(nid)}
    if not parent_ids:
        return {}
    ids = json.dumps(sorted(parent_ids))
    rows = con.execute("""select r.external_id, json_extract(r.body,'$.parent_external_id') parent_id,
                 s.at, s.raw, s.evidence, json_extract(e.response,'$.meta') meta
             from raw_content r join metric_snapshot s on s.id=(
                 select id from metric_snapshot where content=r.id and (? is null or at<=?)
                 order by at desc,id desc limit 1)
             join source_evidence e on e.id=s.evidence
             where r.platform='xiaohongshu' and (? is null or s.at>=?) and
                 (r.external_id in (select value from json_each(?)) or
                  (r.external_id like 'comment:%' and lower(json_extract(r.body,'$.parent_external_id'))
                   in (select value from json_each(?))))
             order by s.at desc,r.external_id""", (as_of, as_of, since, since, ids, ids))
    found = {nid: [] for nid in parent_ids}
    for row in rows:
        standalone = row["external_id"].startswith("comment:")
        nid = (row["parent_id"] if standalone else row["external_id"]).lower()
        raw = json.loads(row["raw"])
        if not isinstance(raw, dict):
            continue
        try:
            meta = json.loads(row["meta"] or "{}")
            withheld = withheld_fields(meta)
            record = observed_fields(raw, withheld)
            if standalone:
                parent = text(record.get("post_id"))
                samples = evidence_comments([record]) if not parent or parent.lower() == nid else []
            else:
                card = obj(first(record, "note_card", "noteCard"))
                note = observed_fields(card, withheld | withheld_fields(raw)) if card else record
                samples = evidence_comments(first(note, *COMMENT_FIELDS))
        except (ValueError, TypeError):
            continue
        source = "https://www.xiaohongshu.com/explore/" + nid
        for sample in samples or []:
            found[nid].append(dict(sample, source=source, observed_at=row["at"], evidence=row["evidence"],
                                   demand_signals=demands(None, None, [sample], source)))
    return {nid: unique_comments(samples) for nid, samples in found.items()}


def linked_comments(con, parent_external_id, *, since=None, as_of=None):
    return comments_by_note(con, [parent_external_id], since=since, as_of=as_of).get(str(parent_external_id).lower(), [])


def datax_result(job, envelope):
    endpoint, _ = datax_request(job)
    expected = target_note_id(job.get("target")) if job["scope"] == "snapshot" else None
    source = "https://api.dataxapi.com/v1/" + endpoint.replace(".", "/")
    if not isinstance(envelope, dict) or envelope.get("code") != "ok":
        return result("failed", "DataXAPI 未返回成功响应", source, envelope)
    meta = obj(envelope.get("meta"))
    try:
        withheld = withheld_fields(meta)
    except ValueError as exc:
        return result("failed", str(exc), source, envelope)
    if meta.get("capability") and meta["capability"] != endpoint:
        return result("failed", "DataXAPI 返回的能力与任务不一致", source, envelope)
    data = obj(envelope.get("data"))
    if job["scope"] == "snapshot":
        records = [data["item"]] if isinstance(data.get("item"), dict) else [] if "item" in data and data["item"] is None else None
    else:
        records = data.get("items")
    if not isinstance(records, list):
        return result("failed", "DataXAPI 返回对象结构无效", source, envelope)
    items = []
    rejected = 0
    for record in records:
        try:
            if not isinstance(record, dict):
                raise ValueError("返回项必须是对象")
            if job["scope"] == "hot":
                item = datax_trend(record, source, withheld)
            elif job["scope"] == "comments":
                item = datax_comment(record, job, source, withheld)
            else:
                item = normalize_record(record, withheld)
                if expected and expected != item["external_id"]:
                    raise ValueError("详情与目标笔记不一致")
                item["source_url"] = source
            item["evidence_kind"] = "dataxapi"
            items.append(item)
        except (ValueError, TypeError):
            rejected += 1
    partial = rejected or meta.get("result_status") == "partial" or envelope.get("warnings") or data.get("missing")
    if job["scope"] == "snapshot" and not items:
        partial = True
    status = "failed" if rejected and not items else "partial" if partial else "success"
    return result(status, f"DataXAPI 返回 {len(records)} 条，校验通过 {len(items)} 条", source, envelope, items)
