"""Government and news reading workspace; deterministic enrichment, no model calls."""
from . import operation_progress as progress
import hashlib
import json
import re
from html.parser import HTMLParser
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit

from . import news_safety
from .store import config, digest, pack, stamp, uid

GROUPS = {
    "yunnan_policy":"云南政务与本地红利", "national_policy":"国家部委重大政策",
    "news_search":"全网 AI 新闻检索", "ai_official":"AI 大模型与工具官方", "tech_media":"AI 垂直科技媒体与研报",
}
PRESETS = ["云南 人工智能", "AI 教育培训", "云南 职业技能补贴", "教育部 人工智能", "大模型 最新应用", "昆明 数字经济"]
SOURCE_ALIASES = {"minimax_news":"minimax_research", "kimi_tech":"kimi_research"}
SCENARIOS = {
    "本地政策与补贴": r"政策|通知|意见|实施方案|补贴|扶持|人社|发改",
    "K12与高校AI教育": r"教育|学校|中小学|青少年|中职|高校|大学|课堂|教研|竞赛|教师|素养|\bK12\b|classroom|educator",
    "职场与成人技能培训": r"培训|技能|就业|考证|办公|提效|实操|教程|学习|开放大学|老年开放学院|tutorial|course",
    "政企数字化与行业落地": r"数字经济|数字化|政务|转型|园区|企业|产业|赋能|医疗|文旅|制造",
    "大模型与工具上新": r"DeepSeek|Kimi|Qwen|通义|豆包|OpenAI|GPT|Gemini|Claude|Codex|Agent|大模型|开源|版本发布|人工智能|\bAI\b",
    "行业数据与趋势报告": r"报告|白皮书|研报|数据|规模|增长|融资|排行榜|趋势|report",
}


def group_for(body):
    from .webintel import SOURCES
    if body.get("channel_group") in GROUPS:
        return body["channel_group"]
    key = body.get("source_id", "")
    if key.startswith(("yunnan_", "kunming_")):
        return "yunnan_policy"
    if key in ("gov_cn_policy", "moe_cn_news"):
        return "national_policy"
    if key in ("qbitai_rss", "ithome_rss"):
        return "tech_media"
    if key in SOURCES:
        return "ai_official"
    host = urlsplit(body.get("original_url") or body.get("url") or "").hostname or ""
    if host.endswith(("yn.gov.cn", "km.gov.cn")):
        return "yunnan_policy"
    if host.endswith("gov.cn"):
        return "national_policy"
    return "news_search"


def enrich(body):
    from .webintel import SOURCES
    group = group_for(body)
    publisher = body.get("publisher_label") or body.get("author") or SOURCES.get(body.get("source_id"), {}).get("label") or urlsplit(body.get("url", "")).hostname
    text = " ".join(str(body.get(k) or "") for k in ("title", "description")) + " " + (publisher or "")
    scores = {label:len(re.findall(pattern, text, re.I)) for label, pattern in SCENARIOS.items()}
    if group == "yunnan_policy":
        scores["本地政策与补贴"] += 3
    if body.get("source_id") in ("kunming_gov", "moe_cn_news"):
        scores["K12与高校AI教育"] += 3
    labels = sorted((k for k in scores if scores[k]), key=lambda k: -scores[k])[:2]
    if not labels:
        labels = [{"ai_official":"大模型与工具上新", "tech_media":"行业数据与趋势报告",
                   "national_policy":"本地政策与补贴"}.get(group, "政企数字化与行业落地")]
    title = body.get("title", "该资讯")
    if group == "yunnan_policy" and "K12与高校AI教育" in labels:
        idea = f"【本地官方背书口播】引用{publisher}《{title}》，切入云南本地学校/家长最关心的 AI 素养趋势与实操准备"
    elif "本地政策与补贴" in labels:
        idea = f"【政策三问】引用{publisher}《{title}》，讲清谁适用、可获得什么支持、到哪里核对申请条件；以官网细则为准"
    elif "大模型与工具上新" in labels:
        idea = f"【新工具首发实测】围绕《{title}》录制 30 秒痛点对比 + 三步上手演示教程"
    elif "K12与高校AI教育" in labels:
        idea = f"【课堂实操案例】围绕《{title}》，演示一项师生可复现的 AI 素养练习，并说明适用年级与核验方法"
    elif "职场与成人技能培训" in labels:
        idea = f"【职场技能实操】围绕《{title}》，用一项真实办公任务演示操作前后差异，拆解三步练习"
    elif "行业数据与趋势报告" in labels:
        idea = f"【趋势一分钟】引用《{title}》中的已核验数据，解释对 AI 学习方向的影响，标明统计时间和样本范围"
    else:
        idea = f"【行业落地拆解】从《{title}》选一个政企业务场景，讲清原有痛点、AI 应用步骤与可验证的成效"
    return dict(channel_group=group, group_label=GROUPS[group], publisher_label=publisher,
                scenario_tags=labels, teaching_idea=idea,
                relevant=bool(re.search(r"人工智能|\bAI\b|数字|教育|学校|科技|技能|培训|补贴|大模型|算力|DeepSeek|Kimi|Qwen|GPT|Gemini|Codex", text, re.I)))


def listing(c):
    from .articles import desk
    from .webintel import SOURCES
    items = desk(c)
    statuses = {}
    for row in c.execute("SELECT * FROM collection_status WHERE platform='webintel' ORDER BY at DESC"):
        statuses.setdefault(row["scope"].removeprefix("feed/"), dict(row))
    source_details = {}
    for key, value in SOURCES.items():
        source_details[key] = dict(value, channel_group=group_for(dict(source_id=key)), last_status=statuses.get(key))
    return dict(items=items, sources={k:v["label"] for k,v in SOURCES.items()}, source_details=source_details,
        groups=[dict(id=k, label=v, count=sum(a["channel_group"] == k for a in items)) for k,v in GROUPS.items()],
        categories_summary=[dict(label=k, count=sum(k in a["scenario_tags"] for a in items)) for k in SCENARIOS],
        search_presets=PRESETS, source_aliases=SOURCE_ALIASES)


def validate_dynamic(job):
    if job["source"] == "import_url":
        news_safety.public_url(job.get("url"))
    elif not isinstance(job.get("query"), str) or not 1 <= len(job["query"].strip()) <= 120:
        raise ValueError("新闻检索词须为 1–120 字")


class _Article(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack, self.title, self.text, self.focus, self.paragraphs = [], [], [], [], []
        self.meta = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "meta":
            self.meta[attrs.get("name", attrs.get("property", "")).lower()] = attrs.get("content", "")
        if tag not in ("meta", "link", "br", "img", "input", "hr", "source", "wbr"):
            self.stack.append((tag, attrs.get("id", "") + " " + attrs.get("class", "")))
        if tag in ("p", "br", "div"):
            self.handle_data(" ")

    def handle_endtag(self, tag):
        for i in range(len(self.stack)-1, -1, -1):
            if self.stack[i][0] == tag:
                self.stack = self.stack[:i]
                break

    def handle_data(self, data):
        tags = [v[0] for v in self.stack]
        if "title" in tags:
            self.title.append(data)
        if any(t in tags for t in ("script", "style", "nav", "header", "footer", "noscript", "svg", "head", "form")):
            return
        self.text.append(data)
        if "p" in tags:
            self.paragraphs.append(data)
        if any(t in ("article", "main") or re.search(r"TRS_Editor|article[-_]?content|content[-_]?detail|zoom|UCAP-CONTENT", a, re.I) for t,a in self.stack):
            self.focus.append(data)


def article_text(payload):
    if not isinstance(payload, str):
        raise ValueError("新闻页面未返回 HTML")
    news_safety.challenge(payload)
    parser = _Article()
    parser.feed(payload)
    plain = lambda values: " ".join("".join(values).split())
    title = plain(parser.title) or parser.meta.get("og:title")
    text = plain(parser.focus) or plain(parser.paragraphs) or parser.meta.get("description") or plain(parser.text)
    return title, text[:600] or None


def collect_dynamic(job, cfg, fetch):
    from . import webintel
    source = job["source"]
    result = dict(status="failed", items=[], source_url=None, response=None, message="")
    try:
        validate_dynamic(job)
        query = job.get("query", "").strip()
        if source == "import_url":
            endpoint = news_safety.public_url(job["url"])
        elif source == "google_news":
            endpoint = "https://news.google.com/rss/search?" + urlencode(dict(q=query, hl="zh-CN", gl="CN", ceid="CN:zh-Hans"))
        else:
            endpoint = "https://www.bing.com/news/search?" + urlencode(dict(q=query, format="rss"))
        result["source_url"] = endpoint
        payload = fetch(endpoint)
        result["response"] = payload
        news_safety.challenge(payload)
        if source == "import_url":
            title, description = article_text(payload)
            if not title:
                raise ValueError("未读取到文章标题，请在浏览器直接查看")
            rows = [dict(title=title, description=description, url=endpoint, published_at=None,
                         publisher_label=urlsplit(endpoint).hostname, raw=dict(html=payload), tags=[])]
        else:
            rows = []
            for entry in webintel._feed_entries(payload):
                try:
                    row = webintel._feed_record(entry)
                    media = entry.findtext("source")
                    if not media:
                        media = next((n.text for n in entry.iter() if n.tag.rsplit("}", 1)[-1].lower() == "source" and n.text), None)
                    row["publisher_label"] = media or row.get("author")
                    parts = urlsplit(row["url"] or "")
                    if parts.hostname == "www.bing.com":
                        original = parse_qs(parts.query).get("url", [None])[0]
                        if original:
                            row["url"] = news_safety.public_url(original)
                    rows.append(row)
                except (ValueError, TypeError):
                    continue
        seen = set()
        for row in rows:
            try:
                url = news_safety.public_url(row["url"])
                parts = urlsplit(url)
                key = parts._replace(path=parts.path.rstrip("/")).geturl()
                if not row["title"] or key in seen:
                    continue
                seen.add(key)
                row.update(url=url, source_url=url, original_url=url,
                    external_id="article:" + hashlib.sha256(key.encode()).hexdigest(), source_id=source,
                    publisher_id=urlsplit(url).hostname, feed_url=endpoint, search_query=query or None,
                    source_type="public_article" if source == "import_url" else "news_search",
                    credibility="公开页面" if source == "import_url" else "新闻聚合（需核对原文）", content_type="article", metrics={})
                row["channel_group"] = group_for(row) if source == "import_url" else "news_search"
                row["analysis"] = dict(webintel._analyze(row, cfg.get("keywords", [])), **enrich(row))
                result["items"].append(row)
                if len(result["items"]) >= cfg.get("feed_item_limit", 30):
                    break
            except (ValueError, TypeError):
                continue
        result.update(status="success", message=f"取得 {len(result['items'])} 条资讯" if result["items"] else "未检索到通过链接校验的资讯")
    except news_safety.Blocked as exc:
        result.update(status="blocked", message=str(exc), response=exc.response)
    except HTTPError as exc:
        result.update(status="blocked" if exc.code in (401,403,429) else "failed", message=f"网站 HTTP {exc.code}，请在浏览器直接查看")
    except (ValueError, TypeError, OSError, webintel.ElementTree.ParseError) as exc:
        result.update(message=str(exc)[:240])
    return result


def excerpt(store, data):
    progress.declare('news_excerpt', '读取官网原文摘要', ['连接官网原文', '安全解析正文与摘要', '缓存入库'])
    progress.advance(0, 25)
    from . import jobs
    if set(data) != {"content_id"} or not isinstance(data["content_id"], str):
        raise ValueError("摘要读取仅接受已入库的 content_id")
    with store.connect() as c:
        row = c.execute("""SELECT r.body,s.id,s.analysis,s.evidence FROM raw_content r JOIN metric_snapshot s
            ON s.id=(SELECT id FROM metric_snapshot WHERE content=r.id ORDER BY at DESC,id DESC LIMIT 1)
            WHERE r.id=? AND r.platform='webintel'""", (data["content_id"],)).fetchone()
        if not row:
            raise ValueError("资讯不存在或没有来源快照")
        body, analysis = json.loads(row["body"]), json.loads(row["analysis"])
        if analysis.get("excerpt"):
            return dict(analysis["excerpt"], cached=True)
        evidence = c.execute("SELECT sha256 FROM source_evidence WHERE id=?", (row["evidence"],)).fetchone()
        if not evidence or not re.fullmatch(r"[a-f0-9]{64}", evidence[0] or ""):
            raise ValueError("资讯缺少已核验来源证据")
        target = news_safety.public_url(body.get("original_url") or body["url"])
    result = dict(status="failed", text=None, url=target, fetched_at=stamp())
    payload = None
    try:
        progress.advance(0, 25, "连接官网原文")
        payload = jobs.network(store, "webintel")(target)
        progress.advance(1, 72, "安全解析正文与摘要")
        _, text = article_text(payload)
        if not text:
            raise ValueError("官网未提供可提取正文，请打开原文查看")
        result.update(status="success", text=text, message="已读取官网正文前 600 字")
    except news_safety.Blocked as exc:
        result.update(status="blocked", message=str(exc))
        payload = exc.response
    except HTTPError as exc:
        result.update(status="blocked" if exc.code in (401,403,429) else "failed", message=f"网站 HTTP {exc.code}，请打开原文查看")
    except (ValueError, OSError) as exc:
        result.update(message=str(exc)[:240])
    with store.tx() as c:
        task = jobs.create(c, "collect", dict(platform="webintel", scope="feed", source="import_url", url=target))
        eid = uid()
        c.execute("INSERT INTO source_evidence VALUES(?,?,?,?,?,?,?)", (eid, task, "webintel", target, stamp(), pack(payload), digest(payload)))
        jobs.change(c, task, result["status"], result["message"])
        c.execute("UPDATE tasks SET output=? WHERE id=?", (pack(result), task))
        progress.advance(2, 95, "缓存入库")
        result["evidence"] = eid
        latest = c.execute("SELECT analysis FROM metric_snapshot WHERE id=?", (row["id"],)).fetchone()
        analysis = json.loads(latest[0])
        analysis["excerpt"] = result
        c.execute("UPDATE metric_snapshot SET analysis=? WHERE id=?", (pack(analysis), row["id"]))
    return result


def write(store, action, data):
    from . import jobs, webintel
    if not isinstance(data, dict):
        raise ValueError("无效资讯请求")
    if action == "excerpt":
        return excerpt(store, data)
    if action == "collect":
        if set(data) == {"source"} and isinstance(data["source"],str) and SOURCE_ALIASES.get(data["source"],data["source"]) in webintel.SOURCES:
            selected = [SOURCE_ALIASES.get(data["source"],data["source"])]
        elif set(data) == {"group"} and isinstance(data["group"],str) and data["group"] in GROUPS:
            selected = [k for k in webintel.SOURCES if group_for(dict(source_id=k)) == data["group"]]
        else:
            raise ValueError("请选择一个来源或一级分类")
        inputs = [dict(source=k) for k in selected]
    elif action == "search":
        if set(data) - {"query", "engines"}:
            raise ValueError("新闻搜索参数无效")
        engines = data.get("engines", ["google_news", "bing_news"])
        if not isinstance(engines, list) or not engines or any(e not in ("google_news", "bing_news") for e in engines):
            raise ValueError("请选择 Google News 或 Bing News")
        inputs = [dict(source=k, query=data.get("query")) for k in dict.fromkeys(engines)]
        for job in inputs:
            validate_dynamic(job)
    elif action == "import-url":
        if set(data) != {"url"}:
            raise ValueError("请输入公开新闻原始 URL")
        inputs = [dict(source="import_url", url=news_safety.public_url(data["url"]))]
    else:
        raise LookupError()
    progress.declare("news", "公开资讯采集与检索", ["校验来源与检索词", "逐源抓取与解析", "教培场景打标与入库"])
    progress.advance(0, 15)
    results = []
    for index, job in enumerate(inputs):
        label = webintel.SOURCES.get(job["source"], {}).get("label", {"google_news":"Google News","bing_news":"Bing News","import_url":"官网原文"}.get(job["source"],job["source"]))
        progress.advance(1, 25+60*index/len(inputs), "抓取与解析 "+label, unit_current=index, unit_total=len(inputs), unit_label="个公开来源")
        result = jobs.run_free(store, "collect", dict(platform="webintel", scope="feed", **job))
        results.append(dict(result, source=job["source"]))
        progress.advance(1, 25+60*(index+1)/len(inputs), "已核对 "+label, unit_current=index+1, unit_total=len(inputs), unit_label="个公开来源")
    progress.advance(2, 100, unit_current=len(inputs), unit_total=len(inputs), unit_label="个公开来源")
    return dict(results=results, count=sum(r["count"] for r in results), added=sum(r["added"] for r in results))
