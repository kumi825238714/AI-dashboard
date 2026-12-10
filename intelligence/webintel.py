"""Collect explicitly configured first-party news feeds and project releases."""
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.error import HTTPError
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit, urlunsplit
from xml.etree import ElementTree

from . import china_models, government_feeds, news_safety
from .catalog import integer, match

SOURCES = {
    **china_models.MODEL_SOURCES,
    **government_feeds.GOVERNMENT_SOURCES,
    "openai": {"label": "OpenAI 官方新闻", "url": "https://openai.com/news/rss.xml",
               "publisher_id": "openai", "source_type": "official_news", "host": "openai.com"},
    "google_ai": {"label": "Google AI 官方博客",
                  "url": "https://blog.google/innovation-and-ai/technology/ai/rss/",
                  "publisher_id": "google", "source_type": "official_news", "host": "blog.google"},
    "github_codex": {"label": "OpenAI Codex 官方版本发布",
                     "url": "https://api.github.com/repos/openai/codex/releases?per_page=10",
                     "publisher_id": "openai", "source_type": "official_release",
                     "host": "github.com", "repo": "openai/codex", "project": "OpenAI Codex"},
    "github_qwen_code": {"label": "通义千问 Qwen Code 官方版本发布",
                         "url": "https://api.github.com/repos/QwenLM/qwen-code/releases?per_page=10",
                         "publisher_id": "qwen", "source_type": "official_release",
                         "host": "github.com", "repo": "QwenLM/qwen-code", "project": "Qwen Code"},
}
SOURCES.update({
    "qbitai_rss": dict(label="量子位 QbitAI 官方订阅", url="https://www.qbitai.com/feed", host="www.qbitai.com",
                       publisher_id="qbitai", source_type="tech_media"),
    "ithome_rss": dict(label="IT之家 科技订阅", url="https://www.ithome.com/rss/", host="www.ithome.com",
                       article_hosts=["www.ithome.com", "ithome.com"], publisher_id="ithome", source_type="tech_media"),
})
DYNAMIC_SOURCES = {"google_news", "bing_news", "import_url"}
MAX_BYTES = 8 * 1024 * 1024
ATOM = "{http://www.w3.org/2005/Atom}"
DC = "{http://purl.org/dc/elements/1.1/}"
TRACKING = {"gclid", "fbclid"}
# Only classify actual teaching terms. Training a model is not a training course.
TEACHING_TERMS = re.compile(
    r"教程|入门指南|课程|教学|课堂|工作坊|培训班|学习路径|"
    r"\b(?:tutorials?|courses?|workshops?|educators?|classrooms?|lesson plans?|learning paths?)\b", re.I)


def _article_url(source, value):
    if not isinstance(value, str) or len(value) > 4096 or re.search(r"[\x00-\x20\x7f\\]", value):
        return None
    try:
        parts = urlsplit(value)
        allowed_http = parts.scheme == "http" and parts.hostname in news_safety.HTTP_OFFICIAL_HOSTS
        if (parts.scheme != "https" and not allowed_http
                or parts.netloc.lower() not in source.get("article_hosts", [source["host"]])):
            return None
        path = unquote(parts.path)
        if len(path.strip("/")) == 0 or any(p in (".", "..") for p in path.split("/")):
            return None
        if re.search(r"[\x00-\x1f\x7f\\]", path) or "//" in path:
            return None
        if source.get("article_path") and not re.fullmatch(source["article_path"], path):
            return None
        if "repo" in source:
            prefix = "/" + source["repo"].lower() + "/releases/tag/"
            if not path.lower().startswith(prefix) or not path[len(prefix):].strip("/"):
                return None
        query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True, max_num_fields=100)
                 if not k.lower().startswith("utm_") and k.lower() not in TRACKING]
        return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path, urlencode(query), ""))
    except ValueError:
        return None


def valid_article_url(source_key, value):
    """Validate an article against its own feed or exact GitHub project."""
    if source_key in DYNAMIC_SOURCES:
        try:
            return news_safety.public_url(value) == value
        except ValueError:
            return False
    return source_key in SOURCES and _article_url(SOURCES[source_key], value) is not None


class _PlainText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.hidden += 1
        elif tag in ("p", "li", "br", "div"):
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.hidden = max(0, self.hidden - 1)
        elif tag in ("p", "li", "div"):
            self.parts.append(" ")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def _text(value):
    if isinstance(value, str):
        return value.strip() or None
    return None


def _plain(value):
    if not isinstance(value, str):
        return None
    parser = _PlainText()
    try:
        parser.feed(value)
        parser.close()
    except (AssertionError, NotImplementedError) as exc:
        raise ValueError("摘要包含无效的 HTML 声明") from exc
    return " ".join("".join(parser.parts).split()) or None


def _published(value):
    if not _text(value):
        return None
    try:
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            dt = parsedate_to_datetime(value)
        return dt.astimezone(timezone.utc).isoformat() if dt.tzinfo else None
    except (TypeError, ValueError, OverflowError):
        return None


class _FeedTree(ElementTree.TreeBuilder):
    def __init__(self):
        super().__init__()
        self.depth = 0
        self.nodes = 0

    def start(self, tag, attrs):
        self.depth += 1
        self.nodes += 1
        if self.depth > 48 or self.nodes > 100_000:
            raise ValueError("XML 订阅结构超出限额")
        return super().start(tag, attrs)

    def end(self, tag):
        self.depth -= 1
        return super().end(tag)


def _feed_entries(payload):
    if not isinstance(payload, str):
        raise ValueError("官方资讯订阅格式异常")
    if "\0" in payload or re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", payload, re.I):
        raise ValueError("订阅包含不支持的 XML 声明")
    root = ElementTree.fromstring(payload, parser=ElementTree.XMLParser(target=_FeedTree()))
    if root.tag == ATOM + "feed":
        return root.findall(ATOM + "entry")
    if root.tag == "rss" and root.find("channel") is not None:
        return root.findall("./channel/item")
    raise ValueError("未取得有效 RSS 或 Atom 订阅")


def _feed_record(entry):
    if entry.tag == ATOM + "entry":
        prefix = ATOM
        link = next((node.get("href") for node in entry.findall(ATOM + "link")
                     if node.get("rel", "alternate") == "alternate" and node.get("href")), None)
        summary = entry.find(ATOM + "summary")
        if summary is None:
            summary = entry.find(ATOM + "content")
        description = " ".join(summary.itertext()) if summary is not None else None
        date = entry.findtext(ATOM + "published")
        tags = [node.get("term") for node in entry.findall(ATOM + "category")]
    else:
        prefix = ""
        link = entry.findtext("link")
        description = entry.findtext("description") or entry.findtext("{http://purl.org/rss/1.0/modules/content/}encoded")
        date = entry.findtext("pubDate") or entry.findtext(DC + "date")
        tags = [node.text for node in entry.findall("category")]
    authors = [_text(author.findtext(prefix + "name") or author.text) for author in entry.findall(prefix + "author")]
    author = ", ".join(v for v in authors if v) or _text(entry.findtext(DC + "creator"))
    title_node = entry.find(prefix + "title")
    title = " ".join(title_node.itertext()) if title_node is not None else None
    if title_node is not None and title_node.get("type") == "html":
        title = _plain(title)
    return {"url": _text(link), "title": _text(title),
            "description": _plain(description), "published_at": _published(date), "author": author,
            "tags": list(dict.fromkeys(tag.strip() for tag in tags if _text(tag))),
            "raw": {"xml": ElementTree.tostring(entry, encoding="unicode")}}


def _release_record(entry):
    if not isinstance(entry, dict) or type(entry.get("id")) is not int or entry["id"] <= 0 or entry.get("draft"):
        raise ValueError("无效的公开版本记录")
    author = entry.get("author")
    return {"url": entry.get("html_url"), "title": _text(entry.get("name")) or _text(entry.get("tag_name")),
            "description": _text(entry.get("body")), "published_at": _published(entry.get("published_at")),
            "author": _text(author.get("login")) if isinstance(author, dict) else None,
            "tags": [], "prerelease": entry.get("prerelease") if type(entry.get("prerelease")) is bool else None,
            "raw": entry}


def _analyze(item, terms):
    text = " ".join([item["title"], item["description"] or "", *item["tags"], item.get("publisher_context", "")])
    matched = sorted(match(text, terms), key=lambda k: -k["priority"])
    classes = {}
    for k in matched:
        classes.setdefault((k["category"], k["subcategory"]), []).append(k["term"])
    teaching = list(dict.fromkeys(m.group() for m in TEACHING_TERMS.finditer(text)))
    ideas = []
    if matched:
        term = matched[0]["term"]
        ideas.append({"idea": f"围绕「{term}」设计一项课堂练习，结合《{item['title']}》核对适用条件",
                      "basis": f"官方来源命中监测词「{term}」", "source": item["url"]})
    return {"matched_terms": [k["term"] for k in matched],
            "education_categories": [{"category": cat, "subcategory": sub, "terms": hits}
                                     for (cat, sub), hits in classes.items()],
            "teaching_terms": teaching, "topic_ideas": ideas}


def collect(job, cfg, fetch):
    if job.get("source") in DYNAMIC_SOURCES:
        from .news_workspace import collect_dynamic
        return collect_dynamic(job, cfg, fetch)
    result = {"status": "failed", "items": [], "source_url": None, "response": None, "message": ""}
    source_id = job.get("source")
    if source_id not in SOURCES:
        return dict(result, message="未知的官方资讯来源")
    source = SOURCES[source_id]
    result["source_url"] = source["url"]
    try:
        limit = integer(cfg.get("feed_item_limit", 30), 1, 200)
        payload = fetch(source["url"])
        if isinstance(payload, bytes):
            if len(payload) > MAX_BYTES:
                raise ValueError("资讯响应超出 8 MiB 限额")
            payload = payload.decode("utf-8-sig")
        if isinstance(payload, str) and len(payload.encode("utf-8")) > MAX_BYTES:
            raise ValueError("资讯响应超出 8 MiB 限额")
        result["response"] = payload
        news_safety.challenge(payload)
        release = "repo" in source
        format_name = source.get("format")
        if format_name == "model_html":
            rows = china_models.entries(source_id, payload)
        elif format_name == "government_html":
            if source_id == "gov_cn_policy" and isinstance(payload,str) and '"./ZUIXINZHENGCE.json"' in payload:
                data_url = source["url"] + "ZUIXINZHENGCE.json"
                policy_data = fetch(data_url)
                result["response"] = {"listing_html":payload, "data_url":data_url, "data":policy_data}
                news_safety.challenge(policy_data)
                rows = government_feeds.policy_json(policy_data)
            else:
                rows = government_feeds.entries(source_id, payload)
        elif release:
            rows = json.loads(payload) if isinstance(payload, str) else payload
            if not isinstance(rows, list):
                raise ValueError("未取得 GitHub 官方版本列表")
        else:
            rows = _feed_entries(payload)
        seen_urls = set()
        seen_ids = set()
        skipped = 0
        off_topic = scheduled = 0
        observed_at = datetime.now(timezone.utc)
        china_day = observed_at.astimezone(timezone(timedelta(hours=8))).date().isoformat()
        for entry in rows:
            try:
                if format_name in ("model_html", "government_html"):
                    item = entry
                else:
                    item = _release_record(entry) if release else _feed_record(entry)
                url = _article_url(source, item["url"])
                if not item["title"] or not url:
                    raise ValueError("缺少有效标题或原文")
                parts = urlsplit(url)
                key = parts._replace(path=parts.path.rstrip("/")).geturl()
                if release:
                    external_id = "release:" + source["repo"].lower() + ":" + str(entry["id"])
                    item["publisher_context"] = source["project"]
                else:
                    external_id = "article:" + hashlib.sha256(key.encode()).hexdigest()
                if key in seen_urls or external_id in seen_ids:
                    continue
                seen_urls.add(key)
                seen_ids.add(external_id)
                item.update(external_id=external_id, source_id=source_id, publisher_id=source["publisher_id"],
                            url=url, source_url=url, feed_url=source["url"], publisher_label=source["label"],
                            source_type=source["source_type"], content_type="release" if release else "article",
                            credibility="first_party", metrics={})
                if source.get("public_ai"):
                    from .ai_scope import is_ai_content
                    precise_date = item.get("published_at")
                    if (precise_date and datetime.fromisoformat(precise_date) > observed_at
                            or not precise_date and (item.get("published_date") or "") > china_day):
                        scheduled += 1
                        continue
                    if not is_ai_content(item):
                        off_topic += 1
                        continue
                item["analysis"] = _analyze(item, cfg.get("keywords", []))
                result["items"].append(item)
            except (TypeError, ValueError):
                skipped += 1
            if len(result["items"]) == limit:
                break
        count = len(result["items"])
        status = ("partial" if skipped else "success") if count or off_topic or scheduled else "failed"
        message = f"{source['label']}取得 {count} 条资讯，{skipped} 条未通过校验，单次最多 {limit} 条"
        if source.get("public_ai"):
            message += f"，范围外 {off_topic} 条，尚未到发布时间 {scheduled} 条"
        result.update(status=status, message=message)
    except news_safety.Blocked as exc:
        result.update(status="blocked", message=str(exc), response=exc.response)
    except HTTPError as exc:
        result.update(status="blocked" if exc.code in (401, 403, 429) else "failed", message=f"官方资讯 HTTP {exc.code}")
    except (ElementTree.ParseError, OSError, TypeError, ValueError) as exc:
        result["message"] = str(exc)[:240]
    return result
