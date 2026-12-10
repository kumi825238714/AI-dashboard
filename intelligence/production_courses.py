"""Company-provided course directions used as optional inputs by the editorial desk."""
import json
from urllib.parse import parse_qsl, unquote, urlsplit
from . import entities
from .public_export import TOKEN
from .store import pack, uid

SCHEMA = """
CREATE TABLE IF NOT EXISTS dashboard_course(
 id TEXT PRIMARY KEY, title TEXT NOT NULL, direction TEXT NOT NULL, keywords TEXT NOT NULL,
 source_url TEXT NOT NULL, active INTEGER NOT NULL CHECK(active IN (0,1)),
 UNIQUE(title,source_url));
"""


def _row(r):
    return dict(r) | {"keywords":json.loads(r["keywords"]), "active":bool(r["active"])}


def listing(c):
    return {"items":[_row(r) for r in c.execute(
        "SELECT * FROM dashboard_course ORDER BY active DESC,title,id")]}


def save(c, data, course_id=None):
    allowed={"title","direction","keywords","source_url","active"}
    if data.keys()-allowed:
        raise ValueError("课程记录包含不支持的字段")
    old=None
    if course_id:
        old=c.execute("SELECT * FROM dashboard_course WHERE id=?",(course_id,)).fetchone()
        if not old:
            raise LookupError()
    merged=(_row(old) if old else {"active":True}) | data
    title=entities._text(merged.get("title"),"课程名称",120)
    direction=entities._text(merged.get("direction"),"课程方向",1000)
    raw=merged.get("source_url")
    source="" if raw is None or (isinstance(raw,str) and not raw.strip()) else entities._url(raw,"课程资料链接")
    parsed=urlsplit(source)
    sensitive_keys={"token","access_token","api_key","apikey","signature","password","authorization",
                    "x-amz-credential","x-amz-signature","x-oss-credential","x-oss-signature"}
    if parsed.username is not None or parsed.password is not None or TOKEN.search(unquote(source)) or any(
            k.casefold() in sensitive_keys for k,_ in parse_qsl(parsed.query,keep_blank_values=True)):
        raise ValueError("课程资料链接须使用可分享且不含凭证的地址")
    terms=merged.get("keywords")
    if not isinstance(terms,list) or not 1<=len(terms)<=40:
        raise ValueError("请填写 1 至 40 个与课程相关的匹配词")
    terms=list(dict.fromkeys(entities._text(term,"课程匹配词",80) for term in terms))
    if type(merged["active"]) is not bool:
        raise ValueError("课程启用状态须为布尔值")
    if c.execute("SELECT 1 FROM dashboard_course WHERE title=? AND source_url=? AND id!=?",
                 (title,source,course_id or "")).fetchone():
        raise ValueError("相同名称与出处的课程已经登记")
    key=course_id or uid()
    c.execute("""INSERT INTO dashboard_course(id,title,direction,keywords,source_url,active)
                 VALUES(?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                 title=excluded.title,direction=excluded.direction,keywords=excluded.keywords,
                 source_url=excluded.source_url,active=excluded.active""",
              (key,title,direction,pack(terms),source,merged["active"]))
    return _row(c.execute("SELECT * FROM dashboard_course WHERE id=?",(key,)).fetchone())
