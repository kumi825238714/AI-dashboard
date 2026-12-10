"""Read article listings published by Yunnan and Kunming government departments."""
import json
import re
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit


GOVERNMENT_SOURCES = {
    "yunnan_gov": {
        "label": "云南省科学技术厅 · 工作动态",
        "url": "https://kjt.yn.gov.cn/xwdt/gzdt/",
        "host": "kjt.yn.gov.cn",
        "article_path": r"/xwdt/(?:gzdt|mtjj|tzgg)/\d{6}/t\d{8}_\d+\.html",
        "publisher_id": "yunnan_science_department",
        "source_type": "official_news", "format": "government_html", "public_ai": True,
    },
    "kunming_gov": {
        "label": "昆明市教育体育局 · 教育信息化",
        "url": "https://jtj.km.gov.cn/jygz/jyxxh/",
        "host": "jtj.km.gov.cn",
        "article_path": r"/c/\d{4}-\d{2}-\d{2}/\d+\.shtml",
        "publisher_id": "kunming_education_department",
        "source_type": "official_news", "format": "government_html", "public_ai": True,
    },
}

_LISTS = {
    "yunnan_gov": ("list-text", "li", "span"),
    "kunming_gov": ("list_txtsbg", "dl", "dd"),
}

# The original two feeds retain their strict path contracts and public export scope.
for _key, _label, _url, _publisher in (
    ("yunnan_gov_news", "云南省人民政府 · 云南要闻", "https://www.yn.gov.cn/ywdt/ynyw/", "yunnan_government"),
    ("yunnan_hrss", "云南省人社厅 · 人社动态", "https://hrss.yn.gov.cn/xwzx/rsdt/", "yunnan_hrss"),
    ("yunnan_drc", "云南省发改委 · 发改动态", "https://yndrc.yn.gov.cn/", "yunnan_drc"),
    ("kunming_city", "昆明市人民政府 · 昆明要闻", "https://www.km.gov.cn/", "kunming_government"),
    ("gov_cn_policy", "中国政府网（国务院）· 最新政策", "https://www.gov.cn/zhengce/zuixin/", "state_council"),
    ("moe_cn_news", "中华人民共和国教育部 · 工作动态", "https://www.moe.gov.cn/jyb_xwfb/gzdt_gzdt/", "ministry_of_education"),
):
    GOVERNMENT_SOURCES[_key] = dict(label=_label, url=_url, host=urlsplit(_url).hostname,
        publisher_id=_publisher, source_type="official_news", format="government_html")

GOVERNMENT_SOURCES["yunnan_hrss"]["article_path"] = r"/xwzx/[a-z]+/\d{6}/t\d{8}_\d+\.html"
GOVERNMENT_SOURCES["kunming_city"]["article_path"] = r"/c/\d{4}-\d{2}-\d{2}/\d+\.shtml"
GOVERNMENT_SOURCES["moe_cn_news"].update(
    article_path=r"/jyb_xwfb/(?:[a-z0-9_]+/)*\d{6}/t\d{8}_\d+\.html", article_scheme="http")

RELEVANT = re.compile(r"人工智能|\bAI\b|数字|教育|学校|科技|技能|培训|补贴|就业|创业|人才|大模型|算力", re.I)


class _GeneralListing(HTMLParser):
    """Tolerate portal list layouts without accepting navigation or offsite links."""
    def __init__(self, source_id):
        super().__init__(convert_charrefs=True)
        self.source = GOVERNMENT_SOURCES[source_id]
        self.source_id = source_id
        self.records, self.pending = [], []
        self.anchor = None
        self.row_text = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.hidden += 1
        if tag in ("li", "tr", "dl"):
            self.finish()
        if tag == "a" and not self.hidden:
            self.anchor = dict(attrs)
            self.anchor["text"] = []

    def handle_data(self, data):
        if not self.hidden:
            self.row_text.append(data)
            if self.anchor is not None:
                self.anchor["text"].append(data)

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.hidden = max(0, self.hidden - 1)
        if tag == "a" and self.anchor is not None:
            self.pending.append(self.anchor)
            self.anchor = None
        if tag in ("li", "tr", "dl"):
            self.finish()

    def finish(self):
        text = " ".join(self.row_text)
        for a in self.pending:
            href = a.get("href", "")
            labels = [" ".join(t.split()) for t in (a.get("title") or "", "".join(a["text"]))]
            # HRSS wraps its timestamp inside the anchor; its title attribute
            # is the clean headline. Kunming's carousel sometimes truncates it.
            title = max(labels, key=len) if self.source_id == "kunming_city" else labels[0] or labels[1]
            if len(title) < 6 or re.search(r"[\x00-\x20\x7f\\]", href):
                continue
            try:
                u = urlsplit(urljoin(self.source["url"], href))
                if (u.scheme not in ("http", "https") or u.netloc.lower() != self.source["host"]
                        or u.query or not re.search(r"(?:\d[^/]*\.(?:s?html?|htm)|/content_\w+\.htm)$", u.path, re.I)):
                    continue
                if self.source["host"] == "www.gov.cn" and not u.path.startswith("/zhengce/"):
                    continue
                if self.source.get("article_path") and not re.fullmatch(self.source["article_path"], u.path):
                    continue
                link = u._replace(scheme=self.source.get("article_scheme", "https"), fragment="").geturl()
            except ValueError:
                continue
            dates = re.search(r"(20\d{2})[-年/.](\d{1,2})[-月/.](\d{1,2})日?(?:\s+(\d{2}:\d{2}(?::\d{2})?))?", text)
            raw_date = (f"{dates[1]}-{int(dates[2]):02}-{int(dates[3]):02}" + (" " + dates[4] if dates[4] else "")) if dates else ""
            if not raw_date and self.source_id == "kunming_city":
                raw_date = u.path.split("/")[2]
            published_date, published_at = _publication(raw_date)
            self.records.append(dict(title=title, url=link, description=None, author=None, tags=[],
                published_date=published_date, published_at=published_at,
                relevant=bool(RELEVANT.search(title)), raw=dict(href=href, title=title, date=raw_date or None)))
        self.pending, self.row_text = [], []
_BEIJING = timezone(timedelta(hours=8))


def _publication(value):
    """Keep a day-only date separate from an observed local clock time."""
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            return date.fromisoformat(value).isoformat(), None
        if re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}(:\d{2})?", value):
            local = datetime.fromisoformat(value).replace(tzinfo=_BEIJING)
            return local.date().isoformat(), local.isoformat()
    except ValueError:
        pass
    return None, None


class _Listing(HTMLParser):
    def __init__(self, source_id):
        super().__init__(convert_charrefs=True)
        self.source = GOVERNMENT_SOURCES[source_id]
        self.container, self.row_tag, self.date_tag = _LISTS[source_id]
        self.depth = 0
        self.saw_row = False
        self.row = None
        self.field = None
        self.records = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "div":
            if self.depth or self.container in (attrs.get("class") or "").split():
                self.depth += 1
        if not self.depth:
            return
        if tag == self.row_tag:
            self.saw_row = True
            self.row = {"href": "", "title": "", "label": [], "date": []}
            self.field = None
        elif self.row is not None:
            if tag == "a" and not self.row["href"]:
                self.row["href"] = attrs.get("href") or ""
                self.row["title"] = attrs.get("title") or ""
                self.field = "label"
            elif tag == self.date_tag and self.field != "label":
                self.field = "date"

    def handle_data(self, data):
        if self.row is not None and self.field:
            self.row[self.field].append(data)

    def handle_endtag(self, tag):
        if not self.depth:
            return
        if tag == "div":
            self.depth -= 1
        if self.row is None:
            return
        if tag == self.row_tag:
            self.finish_row()
            self.row = None
            self.field = None
        elif tag == "a" or (tag == self.date_tag and self.field == "date"):
            self.field = None

    def finish_row(self):
        row = self.row
        title = " ".join((row["title"] or "".join(row["label"])).replace("\u200b", "").split())
        raw_date = " ".join("".join(row["date"]).split())
        href = row["href"]
        if not title or not href or re.search(r"[\x00-\x20\x7f\\]", href):
            return
        try:
            link = urlsplit(urljoin(self.source["url"], href))
        except ValueError:
            return
        if (link.scheme != "https" or link.netloc != self.source["host"]
                or link.query or link.fragment or not re.fullmatch(self.source["article_path"], link.path)):
            return
        published_date, published_at = _publication(raw_date)
        self.records.append({
            "title": title, "url": link.geturl(), "description": None, "author": None, "tags": [],
            "published_date": published_date, "published_at": published_at,
            "raw": {"href": href, "title": row["title"] or "".join(row["label"]), "date": raw_date or None},
        })


def entries(source_id, payload):
    if not isinstance(payload, str):
        raise ValueError("政府资讯栏目未返回 HTML")
    listing = _Listing(source_id) if source_id in _LISTS else _GeneralListing(source_id)
    listing.feed(payload)
    listing.close()
    if isinstance(listing, _GeneralListing):
        listing.finish()
        if not listing.records:
            raise ValueError("未识别政府官网的资讯列表结构")
        unique = {}
        for row in listing.records:
            old = unique.get(row["url"])
            if not old or len(row["title"]) > len(old["title"]):
                unique[row["url"]] = row
        records = list(unique.values())
        if source_id == "yunnan_drc":
            records.sort(key=lambda r: ("/xwdt/fgxw/" not in r["url"], not r["relevant"]))
        return records
    if not listing.saw_row:
        raise ValueError("未识别政府官网的资讯列表结构")
    return listing.records


def policy_json(payload):
    """The State Council latest-policy page publishes its list as linked JSON."""
    data = json.loads(payload) if isinstance(payload, str) else payload
    if not isinstance(data, list):
        raise ValueError("中国政府网最新政策列表格式异常")
    rows = []
    for item in data:
        if not isinstance(item, dict):
            continue
        title, href = item.get("TITLE"), item.get("URL")
        if not isinstance(title, str) or not isinstance(href, str):
            continue
        try:
            u = urlsplit(urljoin(GOVERNMENT_SOURCES["gov_cn_policy"]["url"], href))
            if u.scheme not in ("http", "https") or u.netloc != "www.gov.cn" or not u.path.startswith("/zhengce/"):
                continue
        except ValueError:
            continue
        published_date, published_at = _publication(str(item.get("DOCRELPUBTIME") or ""))
        rows.append(dict(title=title.strip(), url=u._replace(scheme="https",fragment="").geturl(),
            description=None, author=None, tags=[], published_date=published_date, published_at=published_at,
            relevant=bool(RELEVANT.search(title)), raw=item))
    return rows
