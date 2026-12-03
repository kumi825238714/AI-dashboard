"""Read the public research and news directories of Chinese model developers."""
import re
from datetime import date, datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urljoin


MODEL_SOURCES = {
    "deepseek_news": {
        "label": "DeepSeek 官方新闻", "publisher_id": "deepseek", "host": "api-docs.deepseek.com",
        # Each Chinese news page carries the same, up-to-date news navigation.
        "url": "https://api-docs.deepseek.com/zh-cn/news/news261113/",
        "article_path": r"/zh-cn/news/news\d{4,8}/?",
    },
    "minimax_research": {
        "label": "MiniMax 官方研究", "publisher_id": "minimax", "host": "www.minimax.cn",
        "url": "https://www.minimax.cn/blog", "article_path": r"/blog/[^/]+/?",
    },
    "kimi_research": {
        "label": "月之暗面 Kimi 官方研究", "publisher_id": "moonshot", "host": "www.kimi.com",
        "url": "https://www.kimi.com/blog/", "article_path": r"/(?:en/|zh-cn/)?blog/[^/]+/?",
    },
}
for source in MODEL_SOURCES.values():
    source.update(source_type="official_news", public_ai=True, format="model_html")


class _Directory(HTMLParser):
    """Capture a single publisher listing entry at a time, excluding site navigation."""
    def __init__(self, source_id):
        super().__init__(convert_charrefs=True)
        self.source_id = source_id
        self.root = None
        self.depth = 0
        self.field = None
        self.rows = []

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        classes = (attr.get("class") or "").split()
        if not self.root:
            if self.source_id == "minimax_research":
                match = tag == "a" and attr.get("data-scroll-reveal") == "card"
            elif self.source_id == "kimi_research":
                match = tag == "div" and "menu-card" in classes
            else:
                match = tag == "a" and "menu__link" in classes
            if not match:
                return
            self.root, self.depth = tag, 0
            self.href, self.timestamp = None, None
            self.title_parts, self.date_parts = [], []
        if tag == self.root:
            self.depth += 1
        if tag == "a" and not self.href:
            self.href = attr.get("href")
        if (self.source_id == "deepseek_news" and tag == "a") or tag == "h2":
            self.field = (tag, self.title_parts)
        if tag == "time" or (tag == "p" and "card-date" in classes):
            self.timestamp = attr.get("datetime")
            self.field = (tag, self.date_parts)

    def handle_data(self, value):
        if self.field:
            self.field[1].append(value)

    def handle_endtag(self, tag):
        if self.field and self.field[0] == tag:
            self.field = None
        if tag != self.root:
            return
        self.depth -= 1
        if self.depth:
            return
        self.root = None
        title = " ".join("".join(self.title_parts).split())
        day = "".join(self.date_parts).strip()
        if self.source_id == "deepseek_news":
            match = re.fullmatch(r"(.+?)\s+(\d{4}/\d{2}/\d{2})", title)
            if not match:
                return
            title, day = match.group(1), match.group(2).replace("/", "-")
        if not self.href or not title:
            return
        published_at = None
        try:
            published_date = date.fromisoformat(day).isoformat()
        except ValueError:
            published_date = None
        if self.timestamp:
            try:
                observed = datetime.fromisoformat(self.timestamp.replace("Z", "+00:00"))
                if observed.tzinfo:
                    published_at = observed.astimezone(timezone.utc).isoformat()
            except ValueError:
                pass
        source = MODEL_SOURCES[self.source_id]
        self.rows.append({"url": urljoin(source["url"], self.href), "title": title,
                          "published_at": published_at, "published_date": published_date,
                          "description": None, "author": None, "tags": [],
                          "raw": {"href": self.href, "title": title, "date": day, "datetime": self.timestamp}})


def entries(source_id, payload):
    if not isinstance(payload, str):
        raise ValueError("国内模型官网未返回 HTML")
    parser = _Directory(source_id)
    parser.feed(payload)
    parser.close()
    return parser.rows
