"""Anonymous, read-only projections of verified competitor work and metric observations."""
import math
import re
import unicodedata
from urllib.parse import unquote

from . import competitor_insights, competitors
from .classifier import RISKS
from .public_export import TOKEN, _public_text


ACCOUNT = {"platform", "external_id", "name", "profile_url", "items"}
WORK = {"external_id", "title", "url", "published_at", "history"}
POINT = {"at", "metrics"}
CREDENTIAL_LABEL = re.compile(r"(?:password|passwd|token|session|secret|api[-_]?key|签名密钥|密码|访问令牌)\s*[:=]", re.I)
MOBILE = re.compile(r"(?<![0-9])1[3-9][0-9]{9}(?![0-9])")


def _label(value, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        return None
    # Look inside encoded text before applying the same credential rules as the registry.
    decoded = unicodedata.normalize("NFKC", unquote(unquote(value)))
    if (TOKEN.search(decoded) or competitors.PRIVATE_TEXT.search(decoded) or MOBILE.search(decoded)
            or CREDENTIAL_LABEL.search(decoded) or RISKS["隐私风险"].search(decoded) or re.search(r"[\x00-\x08\x0b-\x1f\x7f]", decoded)):
        return None
    return _public_text(value)


def _account_key(platform, owner):
    if (not isinstance(platform, str) or platform not in competitors.ACCOUNT_IDS or not isinstance(owner, str)
            or not competitors.ACCOUNT_IDS[platform].fullmatch(owner) or not _label(owner, 160)):
        raise ValueError("公开同行账号身份不合法")
    return platform, owner.lower() if platform == "xiaohongshu" else owner


def _link(platform, owner, ext, url):
    if not isinstance(ext, str) or not _label(ext, 160):
        raise ValueError("公开同行作品 ID 不合法")
    return competitors._work_url(platform, ext, url, owner)


def _at(value):
    return type(value) in (int, float) and 0 <= value <= 253402300799 and math.isfinite(value)


def _counter(value):
    return type(value) is int and 0 <= value <= 2**63 - 1


def _fields(obj, fields):
    if not isinstance(obj, dict) or obj.keys() != fields:
        raise ValueError("公开同行数据含未知字段或缺少必填字段")


def validate(rows):
    """Raise on unapproved fields, credentials, off-platform links or duplicate identities."""
    if not isinstance(rows, list):
        raise ValueError("公开同行清单须为数组")
    accounts = set()
    for account in rows:
        _fields(account, ACCOUNT)
        platform, owner = _account_key(account["platform"], account["external_id"])
        key = (platform, owner)
        if (key in accounts or owner != account["external_id"] or account["profile_url"] != competitors.PROFILES[platform] + owner
                or not account["name"] or _label(account["name"], 180) != account["name"] or not isinstance(account["items"], list)):
            raise ValueError("公开同行名称、主页或账号键无效")
        accounts.add(key)
        work_ids = set()
        for work in account["items"]:
            _fields(work, WORK)
            ext = work["external_id"]
            if (_link(platform, owner, ext, work["url"]) != work["url"] or ext in work_ids
                    or (platform == "xiaohongshu" and ext != ext.lower())
                    or not work["title"] or _label(work["title"], 600) != work["title"]
                    or (work["published_at"] is not None and not _at(work["published_at"]))
                    or not isinstance(work["history"], list) or not work["history"]):
                raise ValueError("公开同行作品的链接、标题或历史记录无效")
            work_ids.add(ext)
            times = set()
            for point in work["history"]:
                _fields(point, POINT)
                at, metrics = point["at"], point["metrics"]
                if (not _at(at) or at in times or not isinstance(metrics, dict) or metrics.keys() - set(competitors.METRICS[platform])
                        or any(v is not None and not _counter(v) for v in metrics.values())):
                    raise ValueError("公开同行快照时间或平台指标无效")
                times.add(at)
    return rows


def _ordered(works):
    return sorted(works, key=lambda w: (w["published_at"] if w["published_at"] is not None else w["history"][0]["at"],
                                        w["history"][0]["at"], w["external_id"]), reverse=True)


def _project(platform, owner, name, works):
    try:
        platform, owner = _account_key(platform, owner)
    except ValueError:
        return None
    name = _label(name, 180)
    if not name:
        return None
    items = []
    for work in works:
        ext = work["external_id"]
        if platform == "xiaohongshu" and isinstance(ext, str):
            ext = ext.lower()
        title = _label(work.get("title"), 600)
        if not title:
            continue
        try:
            href = _link(platform, owner, ext, work.get("url"))
        except ValueError:
            continue
        points = {}
        # History from the source is newest/preferred first.
        for observation in reversed(work["history"]):
            at = observation.get("observed_at")
            raw = observation.get("metrics")
            if not _at(at) or not isinstance(raw, dict):
                continue
            points[at] = {"at": at, "metrics": {k: raw[k] if _counter(raw.get(k)) else None
                                               for k in competitors.METRICS[platform]}}
        if not points:
            continue
        publication = work.get("published_at")
        items.append({"external_id": ext, "title": title, "url": href,
                      "published_at": publication if _at(publication) else None,
                      "history": [points[t] for t in sorted(points, reverse=True)]})
    return {"platform": platform, "external_id": owner, "name": name, "profile_url": competitors.PROFILES[platform] + owner,
            "items": _ordered(items)}


def build(db):
    """Use the caller's read-only transaction. Older installations have an empty registry."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='competitor_account'").fetchone():
        return []
    accounts = [a for a in competitors.accounts(db) if a["enabled"]]
    observations = competitor_insights._account_rows(db, accounts)
    rows = []
    for account in accounts:
        histories = competitor_insights._works(observations[account["id"]])
        works = (dict(history[-1], history=list(reversed(history))) for history in histories.values())
        row = _project(account["platform"], account["external_id"], account["name"], works)
        if row:
            rows.append(row)
    return validate(sorted(rows, key=lambda a: (a["platform"], a["external_id"])))
