"""Local video cards. Keep platform permalinks distinct from collection endpoints."""
import re
from urllib.parse import urlsplit

from .ai_scope import social_url


COUNTERS = ("impressions", "views", "likes", "shares", "comments", "favorites")
COVER_DOMAINS = ("hdslb.com", "biliimg.com", "douyinpic.com", "douyincdn.com",
                 "byteimg.com", "pstatp.com", "xhscdn.com", "xiaohongshu.com")
IMAGE_SOURCES = " ".join(f"https://{domain} https://*.{domain}" for domain in COVER_DOMAINS)


def _web(value):
    if not isinstance(value, str) or re.search(r"[\s\x00-\x1f\x7f\\]", value):
        return None
    try:
        parsed = urlsplit(value)
        if parsed.scheme in ("http", "https") and parsed.hostname and parsed.netloc.lower() == parsed.hostname:
            return parsed
    except ValueError:
        pass
    return None


def _cover(value):
    parsed = _web(value)
    if parsed and any(parsed.hostname == d or parsed.hostname.endswith("." + d) for d in COVER_DOMAINS):
        return parsed._replace(scheme="https").geturl()
    return None


def permalink(platform, external_id, body):
    """Prefer the supplied share URL, including any platform-required query string."""
    ext = str(external_id)
    for value in (body.get("original_url"), body.get("url")):
        parsed = _web(value)
        if not parsed:
            continue
        host, path = parsed.hostname, parsed.path.rstrip("/")
        if platform == "douyin":
            if host == "v.douyin.com" and re.fullmatch(r"/[\w-]+", path):
                return value
            if host in ("douyin.com", "www.douyin.com", "www.iesdouyin.com") and path in (
                    "/video/" + ext, "/share/video/" + ext, "/note/" + ext, "/share/note/" + ext):
                return value
        if platform == "bilibili" and host in ("bilibili.com", "www.bilibili.com", "m.bilibili.com"):
            if path == "/video/" + ext or (body.get("video_id_alias") and path == "/video/" + body["video_id_alias"]):
                return value
        if platform == "xiaohongshu" and host in ("xiaohongshu.com", "www.xiaohongshu.com", "rednote.com", "www.rednote.com"):
            if path.lower() in ("/explore/" + ext.lower(), "/discovery/item/" + ext.lower()):
                return value
    return social_url(platform, ext, "video")


def display_title(body):
    """Presentation fallback only; never rewrite the collected body or evidence."""
    title = body.get("title")
    if isinstance(title, str) and title.strip():
        return title
    for key in ("description", "text"):
        value = body.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip().splitlines()[0].strip()[:80]
    return None


def card(cid, platform, external_id, body, metrics):
    return {
        "content_id": cid, "platform": platform, "title": display_title(body), "author": body.get("author"),
        "cover": _cover(body.get("cover") or body.get("cover_url")), "published_at": body.get("published_at"),
        "original_url": permalink(platform, external_id, body),
        "metrics": {key: metrics.get(key) for key in COUNTERS},
    }
