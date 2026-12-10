"""Rebuildable hotspot clusters over immutable source IDs and durable editorial decisions."""
import hashlib
import json
import math
import re
import time
import unicodedata
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urlsplit

ALGORITHM_VERSION = "hotspot-lexical-semantic-v1"
DEFAULT_WEIGHTS = {"title": 30, "semantic": 45, "entities": 10, "keywords": 10, "time": 5}
DEFAULTS = {"event_window_hours": 72, "event_auto_threshold": 0.88, "event_candidate_threshold": 0.52,
            "event_weights": DEFAULT_WEIGHTS}

SCHEMA = """
CREATE TABLE IF NOT EXISTS hotspot_event (
 id TEXT PRIMARY KEY, anchor TEXT NOT NULL UNIQUE REFERENCES raw_content(id),
 title TEXT, algorithm_version TEXT NOT NULL, links TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS hotspot_event_member (
 content TEXT PRIMARY KEY REFERENCES raw_content(id), event TEXT NOT NULL REFERENCES hotspot_event(id) ON DELETE CASCADE);
CREATE INDEX IF NOT EXISTS hotspot_members_by_event ON hotspot_event_member(event);
CREATE TABLE IF NOT EXISTS hotspot_candidate (
 left_id TEXT NOT NULL REFERENCES raw_content(id), right_id TEXT NOT NULL REFERENCES raw_content(id),
 confidence REAL NOT NULL, reasons TEXT NOT NULL, algorithm_version TEXT NOT NULL,
 PRIMARY KEY(left_id,right_id), CHECK(left_id<right_id));
CREATE TABLE IF NOT EXISTS hotspot_decision (
 left_id TEXT NOT NULL REFERENCES raw_content(id), right_id TEXT NOT NULL REFERENCES raw_content(id),
 action TEXT NOT NULL CHECK(action IN ('merge','split')), at REAL NOT NULL,
 PRIMARY KEY(left_id,right_id), CHECK(left_id<right_id));
"""
TOKENS = re.compile(r"[a-z0-9]+(?:\.\d+)*|[\u3400-\u9fff]+|[^\W_]+")
HAN = re.compile(r"[\u3400-\u9fff]+")
# Deterministic action concepts supplement the editable product/subject aliases from the keyword table.
ACTION_WORDS = (("发布", "正式上线", "正式发布", "推出", "上线", "released", "launches", "launched"),
                ("开源", "开放源代码", "开放源码", "open sourced", "open source"),
                ("更新", "升级", "updated", "upgraded"),
                ("教程", "教学指南", "教学", "tutorial", "guide"))
RECENT_PER_FEATURE = 24
NEIGHBORS_PER_ITEM = 48


def _fold(value):
    return unicodedata.normalize("NFKC", value).casefold()


def _features(text):
    features = set()
    for word in TOKENS.findall(text):
        if HAN.fullmatch(word) and len(word) > 1:
            features.update(word[i:i + 2] for i in range(len(word) - 1))
        else:
            features.add(word)
    return features


def _alias_pattern(alias):
    pattern = re.escape(_fold(alias)).replace(r"\ ", r"\s*")
    if alias.isascii() and alias[0].isalnum():
        pattern = r"(?<![a-z0-9])" + pattern
    if alias.isascii() and alias[-1].isalnum():
        pattern += r"(?![a-z0-9])"
    return pattern


def _semantic(title, matched):
    aliases = {alias: words[0] for words in ACTION_WORDS for alias in words}
    for keyword in matched:
        for alias in (keyword["term"], *keyword["synonyms"]):
            aliases[alias] = _fold(keyword["term"])
    # Replace in a single pass so a replacement can never become another term's input.
    ordered = sorted(aliases, key=lambda alias: (-len(alias), alias))
    pattern = "|".join(f"(?P<a{i}>{_alias_pattern(alias)})" for i, alias in enumerate(ordered))
    return re.sub(pattern, lambda m: aliases[ordered[int(m.lastgroup[1:])]], title)


def _original_url(body, platform):
    from .articles import canonical

    if body.get("content_type") == "hot_topic":
        return None
    try:
        explicit = body.get("original_url")
        url = canonical(explicit or body.get("url") or "")
        if explicit or platform == "webintel":
            return url
        # Only individual item permalinks can identify the target of another report's attribution.
        path = urlsplit(url).path
        patterns = {"douyin": r"/(?:share/)?(?:video|note)/\d+/?", "bilibili": r"/video/(?:BV[\w]+|av\d+)/?",
                    "xiaohongshu": r"/(?:explore|discovery/item)/[0-9a-fA-F]{24}/?"}
        if platform in patterns and re.fullmatch(patterns[platform], path):
            return url
    except (TypeError, ValueError):
        pass
    return None


@dataclass
class Item:
    id: str
    title: str
    standard: str
    lexical: set
    semantic: set
    entities: set
    keywords: set
    numbers: set
    original: str
    at: float
    first_seen: float


def _item(row, vocabulary):
    from . import catalog
    from .insights import searchable

    body = json.loads(row["body"])
    title = body.get("title") or ""
    folded = _fold(title[:512])
    matched = catalog.match(searchable(body)[:8192], vocabulary)
    terms = {k["term"] for k in matched}
    entities = {k["term"] for k in matched if k.get("brand")}
    entities.update(s.strip() for s in body.get("entities") or [] if isinstance(s, str) and s.strip())
    original = _original_url(body, row["platform"])
    observed = row["first_seen"]
    at = observed
    published = body.get("published_at")
    if isinstance(published, str):
        try:
            dt = datetime.fromisoformat(published.replace("Z", "+00:00"))
            if dt.tzinfo:
                at = dt.timestamp()
        except (ValueError, OverflowError, OSError):
            pass
    elif type(published) in (int, float) and math.isfinite(published):
        at = published
    return Item(row["id"], title, " ".join(TOKENS.findall(folded)), _features(folded),
                _features(_semantic(folded, matched)), entities, terms, set(re.findall(r"\d+(?:\.\d+)*", folded)),
                original, at, observed)


def _cosine(a, b):
    return len(a & b) / math.sqrt(len(a) * len(b)) if a and b else 0.0


def _compare(a, b, window, weights):
    if not a.standard or not b.standard:
        return None
    title = _cosine(a.lexical, b.lexical)
    semantic = _cosine(a.semantic, b.semantic)
    measures = {"title": title, "semantic": semantic, "time": 1 - abs(a.at - b.at) / window}
    reasons = [f"标准标题相似度 {title:.2f}", f"同义词向量相似度 {semantic:.2f}"]
    for name, label in (("entities", "实体"), ("keywords", "关键词")):
        x, y = getattr(a, name), getattr(b, name)
        if x or y:
            measures[name] = _cosine(x, y)
            if x & y:
                reasons.append(label + "重合 " + "、".join(sorted(x & y)[:8]))
    reasons.append(f"时间相隔 {abs(a.at - b.at) / 3600:.1f} 小时")
    total = sum(weights[k] for k in measures)
    score = sum(weights[k] * v for k, v in measures.items()) / total if total else 0.0
    if a.standard == b.standard:
        reasons.insert(0, "标准标题一致")
    meaningful = min(len(a.lexical), len(b.lexical)) >= 3 and min(len(a.standard), len(b.standard)) >= 7
    if a.numbers and b.numbers and a.numbers != b.numbers:
        meaningful = False
        reasons.append("标题中的数字或版本不同，需人工核查")
    if not meaningful:
        reasons.append("仅进入人工复核")
    # A shared generic keyword/entity and proximity alone are insufficient to auto-link unrelated titles.
    return min(1., score), meaningful and (title >= 0.72 or semantic >= 0.89), reasons


class _Groups:
    def __init__(self, items, splits):
        self.owner = {item: item for item in items}
        self.members = {item: {item} for item in items}
        self.blocked = {item: set() for item in items}
        self.span = {item.id: (item.at, item.at) for item in items.values()}
        for a, b in splits:
            self.blocked[a].add(b)
            self.blocked[b].add(a)

    def allowed(self, a, b):
        x, y = self.owner[a], self.owner[b]
        return x != y and self.members[x].isdisjoint(self.blocked[y])

    def join(self, a, b, window=None):
        if not self.allowed(a, b):
            return False
        x, y = self.owner[a], self.owner[b]
        start = min(self.span[x][0], self.span[y][0])
        end = max(self.span[x][1], self.span[y][1])
        if window is not None and end - start > window:
            return False
        if len(self.members[x]) < len(self.members[y]):
            x, y = y, x
        for member in self.members[y]:
            self.owner[member] = x
        self.members[x].update(self.members.pop(y))
        self.blocked[x].update(self.blocked.pop(y))
        self.span[x] = (start, end)
        del self.span[y]
        return True


def _near_pairs(items, window, weights, threshold):
    # A sliding inverted index bounds scoring work for high-frequency terms / long-running feeds.
    index = defaultdict(lambda: deque(maxlen=RECENT_PER_FEATURE))
    ranked = []
    for item in sorted(items.values(), key=lambda d: (d.at, d.id)):
        features = ({("word", v) for v in item.semantic} | {("entity", v) for v in item.entities}
                    | {("keyword", v) for v in item.keywords})
        counts = Counter()
        for key in sorted(features):
            recent = index[key]
            while recent and item.at - items[recent[0]].at > window:
                recent.popleft()
            counts.update(recent)
            recent.append(item.id)
        for other, _ in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))[:NEIGHBORS_PER_ITEM]:
            result = _compare(item, items[other], window, weights)
            if result and result[0] >= threshold:
                a, b = sorted((item.id, other))
                ranked.append((result[0], a, b, result[1], result[2]))
    return sorted(ranked, key=lambda edge: (-edge[0], edge[1], edge[2]))


def _check_decision(c, action, a, b):
    # Keep the full manual constraint set satisfiable. Never silently drop an earlier manual edge.
    merged = defaultdict(set)
    split = []
    for x, y, previous_action in c.execute("select left_id,right_id,action from hotspot_decision"):
        if (x, y) == (a, b):
            continue
        if previous_action == "split":
            split.append((x, y))
        else:
            merged[x].add(y)
            merged[y].add(x)

    def connected(seed):
        reached, frontier = {seed}, [seed]
        while frontier:
            new = merged[frontier.pop()] - reached
            reached.update(new)
            frontier.extend(new)
        return reached

    left_members = connected(a)
    if action == "split":
        if b in left_members:
            raise ValueError("两条内容仍通过其他人工合并关联，请先拆分其中一条人工关联")
    else:
        combined = left_members | connected(b)
        if any(x in combined and y in combined for x, y in split):
            raise ValueError("合并与已有人工拆分冲突，请先复核该拆分决定")


def decision(c, action, left, right):
    if action not in ("merge", "split") or not all(isinstance(i, str) and i for i in (left, right)) or left == right:
        raise ValueError("请提供合并或拆分操作，以及两个不同的原始内容 ID")
    a, b = sorted((left, right))
    count = c.execute("""select count(*) from raw_content where id in (?,?)
                        and coalesce(json_extract(body,'$.content_type'),'') != 'comment'""", (a, b)).fetchone()[0]
    if count != 2:
        raise ValueError("找不到可关联的原始内容")
    _check_decision(c, action, a, b)
    c.execute("""insert into hotspot_decision values(?,?,?,?) on conflict(left_id,right_id)
                 do update set action=excluded.action, at=excluded.at where action!=excluded.action""",
              (a, b, action, time.time()))
    return {"left": a, "right": b, "action": action}


def rebuild(c, cfg):
    from . import operation_progress as progress
    telemetry = progress.current_kind() == "operation"
    if telemetry:
        progress.declare("events", "重算热点事件", ["读取原始记录与治理规则", "计算跨源聚类与人工决策", "保存事件与来源关联"])
        progress.advance(0, 20)
    from .store import keywords, pack

    settings = {**DEFAULTS, **cfg.get("governance", {})}
    window = settings["event_window_hours"] * 3600
    vocabulary = keywords(c)
    rows = c.execute("""select id,platform,body,first_seen from raw_content
                       where coalesce(json_extract(body,'$.content_type'),'') != 'comment'""")
    items = {row["id"]: _item(row, vocabulary) for row in rows}
    decisions = [r for r in c.execute("select * from hotspot_decision order by at desc,left_id,right_id")
                 if r["left_id"] in items and r["right_id"] in items]
    groups = _Groups(items, [(r["left_id"], r["right_id"]) for r in decisions if r["action"] == "split"])
    accepted = []

    def link(a, b, mode, score, reasons, max_window=None):
        if groups.join(a, b, max_window):
            accepted.append(dict(left=a, right=b, method=mode, confidence=score, reasons=reasons))

    for r in decisions:
        if r["action"] == "merge":
            link(r["left_id"], r["right_id"], "manual", None, ["人工确认合并"])
    # Direct original-URL matches remain valid outside the approximate publishing-time window.
    originals = defaultdict(list)
    for item in sorted(items.values(), key=lambda d: (d.first_seen, d.id)):
        if item.original:
            representatives = originals[item.original]
            for previous in representatives:
                if groups.owner[item.id] == groups.owner[previous] or groups.allowed(item.id, previous):
                    link(item.id, previous, "original_url", 1.0, ["相同原文链接", item.original])
                    break
            else:
                representatives.append(item.id)

    if telemetry:
        progress.advance(1, 62)
    near = _near_pairs(items, window, {**DEFAULT_WEIGHTS, **settings["event_weights"]},
                       settings["event_candidate_threshold"])
    for score, a, b, eligible, reasons in near:
        if eligible and score >= settings["event_auto_threshold"]:
            link(a, b, "similarity", score, reasons, window)
    candidates = [(a, b, round(score, 4), pack(reasons), ALGORITHM_VERSION)
                  for score, a, b, _, reasons in near if groups.allowed(a, b)]
    links = defaultdict(list)
    for edge in accepted:
        links[groups.owner[edge["left"]]].append(edge)
    if telemetry:
        progress.advance(2, 92)
    previous = {r["anchor"]: r["id"] for r in c.execute("select id,anchor from hotspot_event")}
    c.execute("delete from hotspot_candidate")
    c.execute("delete from hotspot_event_member")
    c.execute("delete from hotspot_event")
    for group, members in groups.members.items():
        ordered = sorted(members, key=lambda i: (items[i].first_seen, i))
        anchor = next((i for i in ordered if i in previous), ordered[0])
        event = previous.get(anchor) or "evt-" + hashlib.sha256(anchor.encode()).hexdigest()[:32]
        title = next((items[i].title for i in ordered if items[i].title), None)
        c.execute("insert into hotspot_event values(?,?,?,?,?)",
                  (event, anchor, title, ALGORITHM_VERSION, pack(links[group])))
        c.executemany("insert into hotspot_event_member values(?,?)", ((i, event) for i in ordered))
    c.executemany("insert into hotspot_candidate values(?,?,?,?,?)", candidates)
    return {"event_count": len(groups.members), "candidate_count": len(candidates), "algorithm_version": ALGORITHM_VERSION}


def listing(c):
    events = {r["id"]: {"id": r["id"], "title": r["title"], "algorithm_version": r["algorithm_version"],
                        "links": json.loads(r["links"]), "members": []}
              for r in c.execute("select * from hotspot_event")}
    rows = c.execute("""select m.event,r.id,r.platform,r.first_seen,json_extract(r.body,'$.title') title,
                        json_extract(r.body,'$.url') url,json_extract(r.body,'$.published_at') published_at
                        from hotspot_event_member m join raw_content r on r.id=m.content order by r.first_seen,r.id""")
    for row in rows:
        member = dict(row)
        events[member.pop("event")]["members"].append(member)
    for event in events.values():
        members = event["members"]
        platforms = sorted({r["platform"] for r in members})
        first_seen = members[0]["first_seen"]
        first_platforms = sorted({r["platform"] for r in members if r["first_seen"] == first_seen})
        event.update(first_seen=first_seen, first_platform=first_platforms[0] if len(first_platforms) == 1 else None,
                     first_platforms=first_platforms, platforms=platforms, platform_count=len(platforms),
                     content_count=len(members))
    candidates = [dict(left=r["left_id"], right=r["right_id"], confidence=r["confidence"],
                       reasons=json.loads(r["reasons"]), algorithm_version=r["algorithm_version"])
                  for r in c.execute("select * from hotspot_candidate order by confidence desc,left_id,right_id")]
    return {"events": sorted(events.values(), key=lambda e: (-e["first_seen"], e["id"])), "candidates": candidates}
