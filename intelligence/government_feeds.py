"""Read article listings published by Yunnan and Kunming government departments."""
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
    listing = _Listing(source_id)
    listing.feed(payload)
    listing.close()
    if not listing.saw_row:
        raise ValueError("未识别政府官网的资讯列表结构")
    return listing.records
