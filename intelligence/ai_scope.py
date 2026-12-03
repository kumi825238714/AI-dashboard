"""Source and subject rules shared by collection, classification and public export."""
import re
import unicodedata
from urllib.parse import urlsplit

from .bilibili import VIDEO_ID
from .classifier import AI, CAPABILITY, rule
from .dataxapi import PATHS
from .xiaohongshu import NOTE_ID


PLATFORM_NAMES = {"douyin": "抖音", "xiaohongshu": "小红书", "bilibili": "哔哩哔哩"}
# Domestic model and product names whose unqualified spelling can also be common
# words (豆包、盘古、混元、星火) require context or an unambiguous branded name.
MODEL_NAMES = rule(r"通义千问|通义万相|文心一言|文心大模型|智谱清言|讯飞星火|腾讯混元|华为盘古|深度求索|"
                   r"豆包(?:大?模型|助手|智能体)|(?:使用|用)豆包(?:生成|写|画|做|编程)|月之暗面|"
                   r"\b(?:Qwen|DeepSeek|GLM|MiniMax|Kimi|ERNIE|Seedance|Hunyuan)(?:[- ]?\d[\w.-]*)?\b|"
                   r"\bAIGC\b|大规模语言模型|视觉语言|强化学习|\breinforcement learning\b|文生图|文生视频|图生视频")
CODEX = rule(r"(?<![a-z])codex(?![a-z])")
WEB_LINK = re.compile(r"https?://[^\s<>]+", re.I)


def is_ai_content(body):
    """Check observed content only; collector names, author bios and queries supply no topic evidence."""
    if not isinstance(body, dict):
        return False
    fields = []
    for key in ("title", "description", "body", "text", "tags", "topics"):
        value = body.get(key)
        if isinstance(value, list):
            value = " ".join(v for v in value if isinstance(v, str))
        if isinstance(value, str):
            fields.append(unicodedata.normalize("NFKC", value))
    content = "\n".join(fields)
    if CODEX.search(content):
        return False
    content = WEB_LINK.sub(" ", content)
    return bool(AI.search(content) or CAPABILITY.search(content) or MODEL_NAMES.search(content))


def social_url(platform, external_id, content_type):
    if not isinstance(external_id, str):
        return None
    if platform == "bilibili" and VIDEO_ID.fullmatch(external_id):
        return f"https://www.bilibili.com/video/{external_id}/"
    if platform == "douyin" and re.fullmatch(r"[1-9][0-9]{0,19}", external_id):
        path = "note" if content_type in ("image", "note") else "video"
        return f"https://www.douyin.com/{path}/{external_id}"
    if platform == "xiaohongshu" and NOTE_ID.fullmatch(external_id):
        return f"https://www.xiaohongshu.com/explore/{external_id}"
    return None


def _https_parts(value):
    if not isinstance(value, str) or re.search(r"[\s\x00-\x1f\x7f\\]", value):
        return None
    try:
        parts = urlsplit(value)
        if parts.scheme == "https" and parts.netloc == parts.hostname:
            return parts
    except ValueError:
        pass
    return None


def eligible_body(platform, body):
    if not is_ai_content(body):
        return False
    if platform == "webintel":
        from .webintel import SOURCES, valid_article_url
        key = body.get("source_id")
        source = SOURCES.get(key)
        return bool(source and source.get("public_ai") is True
                    and body.get("publisher_id") == source["publisher_id"]
                    and body.get("source_type") == source["source_type"]
                    and body.get("credibility") == "first_party"
                    and valid_article_url(key, body.get("url")))
    ext = body.get("external_id")
    safe_url = social_url(platform, ext, body.get("content_type"))
    original = _https_parts(body.get("url"))
    if not safe_url or not original:
        return False
    canonical = urlsplit(safe_url)
    if original.hostname not in (canonical.hostname, canonical.hostname.removeprefix("www.")):
        return False
    paths = [canonical.path.rstrip("/")]
    if platform == "xiaohongshu":
        paths.append(f"/discovery/item/{ext}")
    return original.path.rstrip("/") in paths


def valid_social_collection(platform, source_url):
    parts = _https_parts(source_url)
    if not parts:
        return False
    if platform == "bilibili":
        return parts.hostname == "api.bilibili.com" and parts.path.startswith("/x/")
    return (parts.hostname == "api.dataxapi.com" and parts.path in PATHS
            and PATHS[parts.path].split(".")[0] == platform)
