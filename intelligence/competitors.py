"""Registry of monitored native accounts and attributed, authorized public observations."""
import json
import math
import re
from urllib.parse import unquote, urlsplit

from . import bilibili, xiaohongshu
from .ai_scope import social_url
from .catalog import integer
from .jobs import observed
from .public_export import TOKEN
from .store import pack, stamp, uid


SCHEMA = """
CREATE TABLE IF NOT EXISTS competitor_group (
    id TEXT PRIMARY KEY NOT NULL, name TEXT NOT NULL COLLATE NOCASE UNIQUE
);
CREATE TABLE IF NOT EXISTS competitor_account (
    id TEXT PRIMARY KEY NOT NULL, platform TEXT NOT NULL, external_id TEXT NOT NULL,
    name TEXT NOT NULL, kind TEXT NOT NULL, group_id TEXT REFERENCES competitor_group(id) ON DELETE SET NULL,
    enabled INTEGER NOT NULL CHECK(enabled IN (0,1)), interval_minutes INTEGER NOT NULL,
    min_samples INTEGER NOT NULL, outlier_ratio REAL NOT NULL,
    created_at REAL NOT NULL, updated_at REAL NOT NULL, archived_at REAL,
    UNIQUE(platform,external_id)
);
CREATE TABLE IF NOT EXISTS competitor_observation (
    id TEXT PRIMARY KEY NOT NULL, account_id TEXT NOT NULL REFERENCES competitor_account(id),
    external_id TEXT NOT NULL, observed_at REAL NOT NULL, body TEXT NOT NULL,
    UNIQUE(account_id,external_id,observed_at)
);
CREATE INDEX IF NOT EXISTS competitor_observation_work ON competitor_observation(external_id,account_id);
"""

ACCOUNT_IDS = {
    "douyin": re.compile(r"[A-Za-z0-9_-]{1,160}"),
    "xiaohongshu": xiaohongshu.NOTE_ID,
    "bilibili": re.compile(r"[1-9][0-9]{0,19}"),
    "weibo": re.compile(r"[1-9][0-9]{0,19}"),
}
PROFILES = {"douyin": "https://www.douyin.com/user/", "xiaohongshu": "https://www.xiaohongshu.com/user/profile/",
            "bilibili": "https://space.bilibili.com/", "weibo": "https://weibo.com/u/"}
METRICS = {"douyin": ("views", "likes", "comments", "favorites", "shares", "followers"),
           "xiaohongshu": tuple(xiaohongshu.METRICS), "bilibili": tuple(bilibili.METRICS),
           "weibo": ("views", "likes", "comments", "reposts", "shares", "followers")}
MEDIA_TYPES = {"bilibili": {"video"}, "xiaohongshu": {"image", "video"},
               "douyin": {"video", "image", "text", "article"}, "weibo": {"text", "image", "video", "article"}}
KINDS = {"creator", "institution", "paid_knowledge", "other"}
OPTIONS = {"kind": "other", "group_id": None, "enabled": True, "interval_minutes": 120,
           "min_samples": 5, "outlier_ratio": 3}
DESCRIPTORS = ("category", "title_format", "cover_style", "promotion", "course_position")
PRIVATE_TEXT = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----|(?:cookie|authorization|sessionid|xsec_token|client_secret|access_key_secret)\s*[:=]|"
                          r"(?:\b(?:AKIA|LTAI)[A-Z0-9]{16,})|(?:\b1[3-9][0-9]{9}\b)|"
                          r"[\w.+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}|"
                          r"(?<![0-9])[0-9]{6}(?:19|20)[0-9]{9}[0-9Xx](?![0-9])", re.I)
ACCOUNT_SELECT = """SELECT a.*,g.name AS group_name FROM competitor_account a
                    LEFT JOIN competitor_group g ON g.id=a.group_id"""


def _fields(data, allowed):
    if not isinstance(data, dict) or set(data) - set(allowed):
        raise ValueError("存在未知字段或数据格式无效")


def _text(value, label, maximum=300):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > maximum:
        raise ValueError(f"{label}须为 1 至 {maximum} 字")
    value = value.strip()
    if TOKEN.search(unquote(value)) or PRIVATE_TEXT.search(unquote(value)):
        raise ValueError(f"{label}含访问凭据或私人联系方式，请仅提交公开信息")
    return value


def groups(c):
    return [dict(row) for row in c.execute("SELECT id,name FROM competitor_group ORDER BY name,id")]


def _group(c, group_id):
    row = c.execute("SELECT id,name FROM competitor_group WHERE id=?", (group_id,)).fetchone()
    if row is None:
        raise LookupError("同行分组不存在")
    return dict(row)


def _group_name(c, data, existing_id):
    _fields(data, ("name",))
    name = _text(data.get("name"), "分组名", 120)
    row = c.execute("SELECT id FROM competitor_group WHERE name=?", (name,)).fetchone()
    if row is not None and row["id"] != existing_id:
        raise ValueError("此分组名称已存在")
    return name


def add_group(c, data):
    name = _group_name(c, data, None)
    gid = uid()
    c.execute("INSERT INTO competitor_group(id,name) VALUES(?,?)", (gid, name))
    return _group(c, gid)


def update_group(c, gid, data):
    _group(c, gid)
    name = _group_name(c, data, gid)
    c.execute("UPDATE competitor_group SET name=? WHERE id=?", (name, gid))
    return _group(c, gid)


def delete_group(c, gid):
    _group(c, gid)
    c.execute("DELETE FROM competitor_group WHERE id=?", (gid,))
    return {"id": gid, "deleted": True}


def _account_view(row):
    return dict(row, enabled=bool(row["enabled"]), profile_url=PROFILES[row["platform"]] + row["external_id"])


def accounts(c, group_id=None):
    sql = ACCOUNT_SELECT + " WHERE a.archived_at IS NULL"
    args = ()
    if group_id is not None:
        _group(c, group_id)
        sql += " AND a.group_id=?"
        args = (group_id,)
    return [_account_view(row) for row in c.execute(sql + " ORDER BY a.name,a.id", args)]


def account(c, account_id):
    row = c.execute(ACCOUNT_SELECT + " WHERE a.id=? AND a.archived_at IS NULL", (account_id,)).fetchone()
    if row is None:
        raise LookupError("同行账号不存在或已移除")
    return _account_view(row)


def _author(platform, value):
    if type(value) is int:
        value = str(value)
    if not isinstance(value, str) or not ACCOUNT_IDS[platform].fullmatch(value) or TOKEN.search(value):
        raise ValueError("平台原生账号 ID 无效")
    return value.lower() if platform == "xiaohongshu" else value


def _options(c, data, previous):
    _fields(data, {"name", *OPTIONS, "platform", "external_id"})
    name = _text(data.get("name", previous.get("name")), "账号显示名", 180)
    kind = data.get("kind", previous["kind"])
    if not isinstance(kind, str) or kind not in KINDS:
        raise ValueError("同行账号类型无效")
    gid = data.get("group_id", previous["group_id"])
    if gid is not None:
        if not isinstance(gid, str):
            raise ValueError("同行分组 ID 无效")
        _group(c, gid)
    enabled = data.get("enabled", previous["enabled"])
    if not isinstance(enabled, bool):
        raise ValueError("监控开关须为布尔值")
    minutes = integer(data.get("interval_minutes", previous["interval_minutes"]), 1, 525600)
    samples = integer(data.get("min_samples", previous["min_samples"]), 2, 100000)
    ratio = data.get("outlier_ratio", previous["outlier_ratio"])
    if type(ratio) not in (float, int) or not 1 < ratio <= 1000000:
        raise ValueError("异常倍率应大于 1 且不超过 1000000")
    return (name, kind, gid, enabled, minutes, samples, ratio)


def add_account(c, data):
    _fields(data, {"name", *OPTIONS, "platform", "external_id"})
    platform = data.get("platform")
    if not isinstance(platform, str) or platform not in ACCOUNT_IDS:
        raise ValueError("请选择抖音、小红书、B 站或微博")
    ext = _author(platform, data.get("external_id"))
    opts = _options(c, data, OPTIONS)
    existing = c.execute("SELECT * FROM competitor_account WHERE platform=? AND external_id=?", (platform, ext)).fetchone()
    now = stamp()
    if existing is not None:
        if existing["archived_at"] is None:
            raise ValueError("该平台账号已经在监控列表中")
        aid = existing["id"]
        c.execute("""UPDATE competitor_account SET archived_at=NULL,name=?,kind=?,group_id=?,enabled=?,
                     interval_minutes=?,min_samples=?,outlier_ratio=?,updated_at=? WHERE id=?""", (*opts, now, aid))
    else:
        aid = uid()
        c.execute("""INSERT INTO competitor_account(id,platform,external_id,name,kind,group_id,enabled,
                     interval_minutes,min_samples,outlier_ratio,created_at,updated_at)
                     VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""", (aid, platform, ext, *opts, now, now))
    return account(c, aid)


def update_account(c, aid, data):
    old = account(c, aid)
    _fields(data, {"name", *OPTIONS, "platform", "external_id"})
    platform = old["platform"]
    if data.get("platform", platform) != platform or _author(platform, data.get("external_id", old["external_id"])) != old["external_id"]:
        raise ValueError("原生账号身份不可修改，其他账号请单独添加")
    opts = _options(c, data, old)
    c.execute("""UPDATE competitor_account SET name=?,kind=?,group_id=?,enabled=?,interval_minutes=?,
                 min_samples=?,outlier_ratio=?,updated_at=? WHERE id=?""", (*opts, stamp(), aid))
    return account(c, aid)


def delete_account(c, aid):
    account(c, aid)
    now = stamp()
    c.execute("UPDATE competitor_account SET enabled=0,archived_at=?,updated_at=? WHERE id=?", (now, now, aid))
    return {"id": aid, "deleted": True}


def _work_url(platform, ext, url, author):
    if not isinstance(url, str) or len(url) > 4096 or re.search(r"[\x00-\x20\x7f\\]", url):
        raise ValueError("请提供作品的 HTTPS 原始链接")
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc != parts.hostname:
        raise ValueError("作品原始链接不合法")
    path = parts.path.rstrip("/")
    if platform == "weibo":
        if (not re.fullmatch(r"[0-9A-Za-z]{1,32}", ext) or parts.hostname not in {"weibo.com", "www.weibo.com"}
                or path != f"/{author}/{ext}"):
            raise ValueError("微博链接须包含该博主 UID 与所填作品 ID")
        return "https://weibo.com" + path
    content_type = "note" if path.startswith("/note/") else "video"
    canonical = social_url(platform, ext, content_type)
    if canonical:
        original = urlsplit(canonical)
        paths = {original.path.rstrip("/")}
        if platform == "xiaohongshu":
            paths.add("/discovery/item/" + ext)
            path = path.lower()
        if parts.hostname in {original.hostname, original.hostname.removeprefix("www.")} and path in paths:
            return canonical
    raise ValueError("作品 ID、平台与原始链接不匹配")


def _time(value):
    from_time = observed(value)
    if from_time <= 0 or not math.isfinite(from_time):
        raise ValueError("作品时间无效")
    return from_time


def _price(value):
    if value is None:
        return None
    _fields(value, ("amount", "currency", "unit"))
    amount = value.get("amount")
    if type(amount) not in (int, float) or not 0 <= amount <= 1e15:
        raise ValueError("请填写有效的公开价格")
    currency = value.get("currency")
    if not isinstance(currency, str) or not re.fullmatch("[A-Z]{3}", currency):
        raise ValueError("价格货币须为三位大写货币代码")
    return {"amount": amount, "currency": currency, "unit": _text(value.get("unit"), "计价单位", 60)}


def _metrics(platform, raw):
    names = METRICS[platform]
    raw = {} if raw is None else raw
    _fields(raw, names)
    return {k: integer(raw[k], 0, 2**63-1) if raw.get(k) is not None else None for k in names}


def _check_owner(c, acct, work_id):
    other = c.execute("""SELECT 1 FROM competitor_observation o JOIN competitor_account a ON a.id=o.account_id
                        WHERE a.platform=? AND o.external_id=? AND a.id!=? LIMIT 1""",
                      (acct["platform"], work_id, acct["id"])).fetchone()
    if other:
        raise ValueError("作品历史已有其他原生作者归属")
    native = c.execute("""SELECT r.body,r.last_seen,s.at,s.raw,
                                CASE WHEN s.evidence IS NULL THEN '{}'
                                     WHEN json_valid(e.response) THEN coalesce(json_extract(e.response,'$.meta'),'{}')
                                END AS meta
                         FROM raw_content r
                         LEFT JOIN metric_snapshot s ON s.content=r.id
                         LEFT JOIN source_evidence e ON e.id=s.evidence AND e.platform=r.platform
                         WHERE r.platform=? AND r.external_id=? ORDER BY s.at DESC,s.id DESC""",
                       (acct["platform"], work_id))
    for snapshot in native:
        from .competitor_insights import author_ids
        body = json.loads(snapshot["body"]) if snapshot["at"] in (None, snapshot["last_seen"]) else None
        try:
            hidden = xiaohongshu.withheld_fields(json.loads(snapshot["meta"]))
        except (ValueError, TypeError, AttributeError):
            continue
        known = author_ids(acct["platform"], json.loads(snapshot["raw"] or "{}"), body, withheld=hidden)
        if known:
            if acct["external_id"] not in known:
                raise ValueError("作品原始快照已标注其他原生作者")
            break



def add_observation(c, aid, data):
    acct = account(c, aid)
    platform = acct["platform"]
    _fields(data, {"author_id", "external_id", "title", "url", "observed_at", "published_at", "provenance",
                   "metrics", "media_type", "duration_seconds", "price", "real_questions", *DESCRIPTORS})
    author = _author(platform, data.get("author_id"))
    if author != acct["external_id"]:
        raise ValueError("作品原生作者 ID 与监控账号不匹配")
    work_id = _text(data.get("external_id"), "作品 ID", 160)
    if platform == "xiaohongshu":
        work_id = work_id.lower()
    url = _work_url(platform, work_id, data.get("url"), author)
    _check_owner(c, acct, work_id)
    at = _time(data.get("observed_at"))
    published = _time(data["published_at"]) if data.get("published_at") is not None else None
    if published is not None and published > at:
        raise ValueError("发布时间晚于实际观测时间")
    media_type = data.get("media_type")
    if media_type is not None and (not isinstance(media_type, str) or media_type not in MEDIA_TYPES[platform]):
        raise ValueError("作品类型不在该平台支持的范围内")
    duration = data.get("duration_seconds")
    if duration is not None and (type(duration) not in (int, float) or not 0 <= duration <= 365*86400):
        raise ValueError("作品时长须为有限非负秒数")
    questions = data.get("real_questions")
    if questions is not None:
        if not isinstance(questions, list) or len(questions) > 200:
            raise ValueError("真实公开问题须为最多 200 条的列表")
        questions = list(dict.fromkeys(_text(v, "公开提问", 600) for v in questions))
    body = {"platform": platform, "author_id": author, "title": _text(data.get("title"), "作品标题", 600),
            "url": url, "published_at": published, "media_type": media_type,
            "metrics": _metrics(platform, data.get("metrics", {})),
            "provenance": _text(data.get("provenance"), "公开或授权来源说明", 1000),
            "price": _price(data.get("price")), "real_questions": questions, "duration_seconds": duration}
    body.update({k: _text(data[k], k, 600) if data.get(k) is not None else None for k in DESCRIPTORS})
    previous = c.execute("SELECT id,body FROM competitor_observation WHERE account_id=? AND external_id=? AND observed_at=?",
                         (aid, work_id, at)).fetchone()
    if previous is not None:
        stored = json.loads(previous["body"])
        recorded_at = stored.pop("recorded_at", None)
        stored.setdefault("media_type", None)
        stored["metrics"] = _metrics(platform, stored["metrics"])
        if stored != body:
            raise ValueError("同一作品在该观测时间已存有不同证据，请核对原始记录")
        body["recorded_at"] = recorded_at
        oid = previous["id"]
    else:
        oid = uid()
        body["recorded_at"] = stamp()
        c.execute("INSERT INTO competitor_observation VALUES(?,?,?,?,?)", (oid, aid, work_id, at, pack(body)))
    return dict(body, id=oid, account_id=aid, external_id=work_id, observed_at=at, inserted=previous is None)


def manual_observations(c, account_id):
    return [dict({"recorded_at": None, "media_type": None}, **json.loads(row["body"]),
                 id=row["id"], account_id=row["account_id"], external_id=row["external_id"],
                 observed_at=row["observed_at"])
            for row in c.execute("SELECT * FROM competitor_observation WHERE account_id=? ORDER BY observed_at DESC,id", (account_id,))]
