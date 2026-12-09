"""Read Bilibili's publicly accessible JSON responses and authorized exports."""
import html
import math
import re
from collections import defaultdict
from datetime import datetime, timezone
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit

from .catalog import match
from .video_metrics import OPTIONAL_METRICS, metric_withheld, withheld_fields

API = "https://api.bilibili.com"
VIDEO_ID = re.compile(r"(?:BV[0-9A-Za-z]{10}|av[1-9][0-9]*)")
DENIED = {-101, -102, -111, -352, -403, -412, -509, -799}
METRICS = {
    "views": ("view", "play", "play_count", "plays"), "likes": ("like",), "coins": ("coin",),
    "favorites": ("favorite",), "danmaku": ("video_review",),
    "comments": ("reply", "review", "comment"), "shares": ("share", "reposts"),
    "followers": ("follower", "fans"),
}


def _video_id(value):
    if not isinstance(value, str):
        return None
    if VIDEO_ID.fullmatch(value):
        return value
    if re.search(r"[\s\x00-\x1f\x7f\\]", value):
        return None
    url = urlsplit(value)
    if (url.netloc.lower() != url.hostname or url.scheme not in ("http", "https") or
            url.hostname not in ("bilibili.com", "www.bilibili.com", "m.bilibili.com")):
        return None
    parts = url.path.strip("/").split("/")
    if len(parts) == 2 and parts[0] == "video" and VIDEO_ID.fullmatch(parts[1]):
        return parts[1]
    return None


def _count(value):
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,19}", value):
        value = int(value)
    if type(value) is int and 0 <= value <= 9223372036854775807:
        return value
    return None


def _text(value):
    if isinstance(value, str):
        return html.unescape(re.sub(r"</?em(?:\s+class=[\"']keyword[\"'])?>", "", value)).strip() or None
    return None


def _duration(value):
    count = _count(value)
    if count is not None:
        return count
    if isinstance(value, str) and re.fullmatch(r"(?:[0-9]{1,6}:)?[0-9]{1,6}:[0-5]?[0-9]", value):
        parts = list(map(int, value.split(":")))
        if len(parts) == 2 or parts[1] < 60:
            seconds = 0
            for part in parts:
                seconds = 60 * seconds + part
            return seconds
    return None


def _date(value):
    try:
        stamp = _count(value)
        dt = datetime.fromtimestamp(stamp, timezone.utc) if stamp else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc).isoformat() if dt.tzinfo else None
    except (OverflowError, ValueError, OSError):
        return None


def _tags(record):
    tags = record.get("tags") or record.get("tag")
    if isinstance(tags, str):
        tags = tags.split(",")
    if not isinstance(tags, list):
        return []
    return list(dict.fromkeys(v for v in (
        _text(t.get("tag_name")) if isinstance(t, dict) else _text(t) for t in tags
    ) if v))


def _url(value):
    if not isinstance(value, str):
        return None
    if value.startswith("//"):
        value = "https:" + value
    parsed = urlsplit(value)
    return value if parsed.scheme in ("https", "http") and parsed.hostname and not parsed.username and not parsed.password else None


def _signals(record, source):
    signals = defaultdict(list)
    for kind, field in (("评论", "comments"), ("弹幕", "danmaku_messages")):
        samples = record.get(field)
        if not isinstance(samples, list):
            continue
        seen = set()
        for index, entry in enumerate(samples):
            if isinstance(entry, str):
                message, identity = entry, entry
            elif isinstance(entry, dict):
                content = entry.get("content")
                message = entry.get("text") or (content.get("message") if isinstance(content, dict) else content)
                identity = entry.get("id") or entry.get("rpid") or message
            else:
                continue
            if not isinstance(message, str) or str(identity) in seen:
                continue
            seen.add(str(identity))
            for name, pattern in (
                ("操作与学习路径", r"怎么|如何|求教程|能教|求教|从哪"),
                ("操作障碍", r"报错|学不会|不懂|看不懂|失败|不明白"),
                ("课程与系列需求", r"有没有课|下一[集期]|系列课|适合零基础"),
            ):
                if re.search(pattern, message):
                    signals[name].append({"kind": kind, "sample_index": index, "text": message, "source": source})
    return [{"category": key, "sample_count": len(rows), "sources": rows} for key, rows in signals.items()]


def _segments(record, duration):
    entries = record.get("subtitles") or record.get("transcript")
    native = record.get("subtitle")
    if entries is None and isinstance(native, dict):
        entries = native.get("body")
    if isinstance(entries, dict):
        entries = entries.get("body") or entries.get("segments")
    if not isinstance(entries, list):
        return []
    segments = []
    for row in entries:
        if not isinstance(row, dict):
            continue
        start = row.get("start", row.get("from"))
        end = row.get("end", row.get("to"))
        content = _text(row.get("text") or row.get("content"))
        if not content or any(type(v) not in (int, float) or not math.isfinite(v) for v in (start, end)):
            continue
        if 0 <= start < end and (duration is None or end <= duration):
            segments.append({"start": start, "end": end, "evidence_text": content})
    return segments


def description_chapters(description, duration, source):
    chapters = []
    for line in (description or "").splitlines():
        match = re.fullmatch(r"\s*(?:(\d{1,3}):)?(\d{1,3}):([0-5]\d)\s+(.+?)\s*", line)
        if not match:
            continue
        hour, minutes, second, label = match.groups()
        if hour is not None and int(minutes) >= 60:
            continue
        start = int(hour or 0) * 3600 + int(minutes) * 60 + int(second)
        if (duration is not None and start >= duration) or (chapters and start <= chapters[-1]["start"]):
            continue
        chapters.append({"start": start, "label": label, "basis": "作者简介中的章节目录",
                         "source": f"{source}?t={start}"})
    return chapters


def normalize_record(record):
    """Accept one native video object or a canonical authorized record."""
    if not isinstance(record, dict):
        raise ValueError("B 站视频记录必须是对象")
    withheld = withheld_fields(record)
    supplied_id = None if "external_id" in withheld else record.get("external_id")
    bvid = None if "bvid" in withheld else record.get("bvid")
    vid = _video_id(supplied_id or bvid)
    if (supplied_id or bvid) and not vid:
        raise ValueError("无效的 B 站视频 ID")
    canonical_link = record.get("original_url") or record.get("url") or record.get("arcurl")
    if withheld & {"original_url", "url", "arcurl"}:
        canonical_link = None
    link_id = _video_id(canonical_link) if canonical_link else None
    if canonical_link and (not link_id or not _url(canonical_link)):
        raise ValueError("无效的 B 站视频链接")
    aid = None if "aid" in withheld else _count(record.get("aid"))
    avid = f"av{aid}" if aid else None
    vid = vid or link_id or avid
    if not vid:
        raise ValueError("B 站视频缺少 ID")
    # An av/BV pair is only usable as an alias when the native aid confirms it.
    identifiers = {v for v in (vid, link_id, avid, _video_id(bvid)) if v}
    if len(identifiers) > 1 and not (len(identifiers) == 2 and avid and any(v.startswith("BV") for v in identifiers)):
        raise ValueError("B 站视频 ID 与链接不一致")
    alias = next(iter(identifiers - {vid}), None)
    title = None if "title" in withheld else _text(record.get("title"))
    source = f"https://www.bilibili.com/video/{vid}/"
    stat = record.get("stat") if isinstance(record.get("stat"), dict) else {}
    metrics = record.get("metrics") if isinstance(record.get("metrics"), dict) else {}
    counts = {}
    for name, aliases in {**METRICS, **OPTIONAL_METRICS}.items():
        values = (group.get(key) for group in (metrics, stat, record) for key in (name, *aliases))
        counts[name] = None if metric_withheld(withheld, name, aliases) else next(
            (n for n in map(_count, values) if n is not None), None)
    duration = _duration(record.get("duration_seconds", record.get("duration", record.get("length"))))
    cover = _url(record.get("cover_url") or record.get("cover") or record.get("pic"))
    if withheld & {"cover", "cover_url", "pic"}:
        cover = None
    author = record.get("owner")
    name = _text(author.get("name")) if isinstance(author, dict) else None
    if not name:
        byline = record.get("author")
        name = _text(byline.get("name") if isinstance(byline, dict) else byline)
    if withheld & {"author", "author.name", "owner", "owner.name"}:
        name = None
    published = None if withheld & {"published_at", "pubdate", "created"} else _date(
        record.get("published_at") or record.get("pubdate") or record.get("created"))
    description = None if withheld & {"description", "desc"} else _text(record.get("description") or record.get("desc"))
    segments = _segments(record, duration)
    series = record.get("ugc_season")
    series_title = _text(series.get("title")) if isinstance(series, dict) else None
    analysis = {
        "evidence_level": "timestamped_text" if segments else "metadata",
        "topic_ideas": [{"idea": f"为初学者设计与「{title}」主题相关的独立演示", "basis": "标题", "source": source}] if title else [],
        "segments": segments, "description_chapters": description_chapters(description, duration, source),
        "demand_signals": _signals(record, source),
        "series_evidence": {"title": series_title, "source": source, "sample_count": 1} if series_title else None,
        "cost": {"analysis_tokens": 0, "transcription_cost": 0, "method": "确定性元数据与已提供文本分析"},
    }
    return {"external_id": vid, "video_id_alias": alias, "url": source, "source_url": source, "title": title,
            "original_url": canonical_link or source, "url_kind": "original" if canonical_link else "canonical_from_id",
            "description": description, "cover": cover, "cover_url": cover, "author": name,
            "author_id": author.get("mid") if isinstance(author, dict) else record.get("mid"),
            "published_at": published,
            "duration": duration, "duration_seconds": duration, "tags": _tags(record),
            "metrics": counts, "raw": record, "analysis": analysis, "content_type": "video"}


def _endpoint(job):
    scope = job.get("scope")
    target = str(job.get("target") or "").strip()
    if scope == "hot":
        # The public AI feed keeps its technology source. Local all-industry
        # collection uses the cross-category ranking, without AI keywords.
        rid = 188 if job.get("public_ai_only") else 0
        return API + f"/x/web-interface/ranking/v2?rid={rid}&type=all"
    if scope == "keyword":
        query = str(job.get("query") or "").strip()
        if not query or len(query) > 256:
            raise ValueError("请输入有效搜索词")
        params = {"search_type": "video", "keyword": query}
        if job.get("order") == "pubdate":
            params["order"] = "pubdate"
        return API + "/x/web-interface/search/type?" + urlencode(params)
    if scope == "account":
        if target.startswith("https://space.bilibili.com/"):
            target = urlsplit(target).path.strip("/").split("/")[0]
        if not re.fullmatch(r"[1-9][0-9]{0,19}", target):
            raise ValueError("请填写 UP 主 UID 或其空间链接")
        return API + "/x/space/arc/search?" + urlencode({"mid": target, "pn": 1, "ps": 20, "order": "pubdate"})
    if scope == "snapshot":
        vid = _video_id(target)
        if not vid:
            raise ValueError("请填写 BV/av 视频 ID 或 B 站视频链接")
        param = {"bvid": vid} if vid.startswith("BV") else {"aid": vid[2:]}
        return API + "/x/web-interface/view?" + urlencode(param)
    raise ValueError("未知的 B 站采集范围")


def collect(job, config, fetch):
    result = {"status": "failed", "items": [], "message": "", "source_url": None, "response": None}
    try:
        url = _endpoint(job)
        result["source_url"] = url
        payload = fetch(url)
        result["response"] = payload
        if not isinstance(payload, dict) or type(payload.get("code")) is not int:
            raise ValueError("返回格式异常，未取得有效 JSON 数据")
        if payload["code"] != 0:
            result.update(status="blocked" if payload["code"] in DENIED else "failed",
                          message=f"B 站返回 {payload['code']}，{str(payload.get('message') or '无提示')[:160]}")
            return result
        data = payload["data"]
        scope = job["scope"]
        if scope == "snapshot":
            records = [data]
        elif scope == "keyword":
            records = data["result"]
        elif scope == "account":
            records = data["list"]["vlist"]
        else:
            records = data["list"]
        if not isinstance(records, list):
            raise ValueError("视频列表格式异常")
        skipped = 0
        off_topic = 0
        other_types = 0
        for position, record in enumerate(records, 1):
            if scope == "keyword" and isinstance(record, dict) and record.get("type", "video") != "video":
                other_types += 1
                continue
            try:
                item = normalize_record(record)
            except (ValueError, TypeError):
                skipped += 1
                continue
            if job.get("public_ai_only"):
                from .ai_scope import is_ai_content
                if not is_ai_content(item):
                    off_topic += 1
                    continue
            if scope == "snapshot":
                target_vid = _video_id(str(job["target"]).strip())
                if target_vid not in (item["external_id"], item["video_id_alias"]):
                    skipped += 1
                    continue
            metadata = " ".join([item["title"] or "", item["description"] or "", *item["tags"]])
            terms = match(metadata, config.get("keywords", []))
            analysis = item["analysis"]
            if scope == "hot":
                analysis["ranking_position"] = position
            analysis["matched_terms"] = [k["term"] for k in terms]
            favorites = item["metrics"]["favorites"]
            threshold = config.get("track_min_favorites", 100)
            if favorites is not None and favorites >= threshold and re.search(r"教程|教学|入门|实战", metadata):
                analysis["demand_signals"].append({"category": "高收藏教程", "sample_count": 1,
                    "favorites": favorites, "threshold": threshold, "sources": [item["url"]]})
            if analysis["series_evidence"]:
                analysis["demand_signals"].append({"category": "系列内容", "sample_count": 1,
                    "sources": [item["url"]], "series_title": analysis["series_evidence"]["title"]})
            result["items"].append(item)
        status = "success" if not skipped else ("partial" if result["items"] else "failed")
        result.update(status=status, message=f"已取得 {len(result['items'])} 条视频，略过 {other_types} 条其他内容，{skipped} 条记录未通过校验")
        if job.get("public_ai_only"):
            result["message"] += f"，范围外 {off_topic} 条"
    except HTTPError as exc:
        result.update(status="blocked" if exc.code in (401, 403, 412, 429) else "failed",
                      message=f"B 站 HTTP {exc.code}")
    except (KeyError, TypeError, ValueError, OSError) as exc:
        result["message"] = str(exc)[:220]
    return result
