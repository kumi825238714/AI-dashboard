"""Local receipt ledger. No provider calls or currency conversion."""
import re
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from .store import day, stamp, uid

SCHEMA = """
CREATE TABLE IF NOT EXISTS ops_receipt (
 id TEXT PRIMARY KEY NOT NULL,
 kind TEXT NOT NULL CHECK (kind IN ('video','ad','revenue')),
 project TEXT NOT NULL, date TEXT NOT NULL, currency TEXT NOT NULL CHECK (currency IN ('CNY','USD')),
 micros INTEGER NOT NULL CHECK (micros>=0), source TEXT NOT NULL, created_at REAL NOT NULL,
 voided_at REAL, void_reason TEXT, corrects TEXT UNIQUE REFERENCES ops_receipt(id)
);
CREATE UNIQUE INDEX IF NOT EXISTS ops_receipt_active ON ops_receipt(kind,project,source)
 WHERE voided_at IS NULL;
CREATE INDEX IF NOT EXISTS ops_receipt_calendar ON ops_receipt(date DESC,created_at DESC);
"""
PAGES = {"videoCost": "video", "adCost": "ad", "roi": None}
KINDS = ("video", "ad", "revenue")
CURRENCIES = ("CNY", "USD")
FIELDS = {"kind", "project", "date", "currency", "amount", "source"}
SCALE = 1000000


def _text(value, label, limit):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= limit or not value.isprintable():
        raise ValueError(f"{label}须为 1 至 {limit} 个可见字符")
    return value.strip()


def _date(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("日期须为 YYYY-MM-DD")
    try:
        date.fromisoformat(value)
    except ValueError:
        raise ValueError("请填写有效日期") from None
    return value


def _money(micros):
    if micros is None:
        return None
    integer, fraction = divmod(abs(micros), SCALE)
    return ("-" if micros < 0 else "") + f"{integer}." + f"{fraction:06d}".rstrip("0").ljust(2, "0")


def _entry(data, page):
    kind, currency, amount = data.get("kind"), data.get("currency"), data.get("amount")
    if kind not in KINDS or (PAGES[page] and kind != PAGES[page]):
        raise ValueError("收支类别与页面不符")
    if currency not in CURRENCIES:
        raise ValueError("请选择 CNY 或 USD")
    if type(amount) not in (str, int) or not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,6})?", str(amount)):
        raise ValueError("请用十进制文本输入非负金额，整数最多 9 位，小数最多 6 位")
    booking = _date(data.get("date"))
    if booking > day():
        raise ValueError("已发生收支不能使用未来日期")
    return {"kind": kind, "project": _text(data.get("project"), "项目", 80), "date": booking,
            "currency": currency, "micros": int(Decimal(amount) * SCALE),
            "source": _text(data.get("source"), "凭据编号", 200)}


def _same(row, entry):
    return row is not None and all(row[k] == value for k, value in entry.items())


def write(c, page, data, role, *, linked=False):
    """Run in a caller-owned immediate transaction, including replacement of a voided row."""
    if page not in PAGES:
        raise LookupError()
    if role != "admin":
        raise PermissionError("记账与纠错仅限管理员")
    action = data.get("action")
    if action not in ("add", "correct", "void"):
        raise ValueError("未知记账操作")
    fields = {"action"} | (FIELDS if action != "void" else set()) | ({"id", "reason"} if action != "add" else set())
    if set(data) != fields:
        raise ValueError("请核对记账字段")
    entry = _entry(data, page) if action != "void" else None
    if entry and entry["source"].startswith("AD#") and not linked:
        raise ValueError("投流回执须从投流效果复盘登记")
    parent = None
    now = stamp()
    if action != "add":
        parent = _text(data["id"], "原凭据 ID", 64)
        reason = _text(data["reason"], "作废或纠错原因", 200)
        prior = c.execute("SELECT * FROM ops_receipt WHERE id=?", (parent,)).fetchone()
        if not prior or (PAGES[page] and prior["kind"] != PAGES[page]):
            raise LookupError("找不到原凭据")
        if prior["source"].startswith("AD#") and not linked:
            raise ValueError("关联回执请从投流效果复盘更正")
        if prior["voided_at"] is not None:
            replacement = c.execute("SELECT * FROM ops_receipt WHERE corrects=?", (parent,)).fetchone()
            if prior["void_reason"] == reason:
                if action == "void" and not replacement:
                    return {"id": parent, "inserted": False}
                if action == "correct" and _same(replacement, entry):
                    return {"id": replacement["id"], "inserted": False}
            raise ValueError("该凭据已作废或已被纠正，请刷新后核对")
        if action == "correct" and _same(prior, entry):
            raise ValueError("纠错须修改至少一个字段")
    if entry:
        rows = c.execute("""SELECT * FROM ops_receipt WHERE kind=:kind AND project=:project AND source=:source
                            ORDER BY (voided_at IS NULL) DESC, created_at DESC""", entry)
        for row in rows:
            if row["id"] == parent:
                continue
            if action == "add" and _same(row, entry) and row["voided_at"] is None:
                return {"id": row["id"], "inserted": False}
            if row["voided_at"] is None or action == "add":
                raise ValueError("项目与类别下凭据编号已使用，请从原记录纠错，或填写新的凭据编号")
    if parent:
        c.execute("UPDATE ops_receipt SET voided_at=?,void_reason=? WHERE id=?", (now, reason, parent))
        if action == "void":
            return {"id": parent, "inserted": True}
    key = uid()
    c.execute("""INSERT INTO ops_receipt(id,kind,project,date,currency,micros,source,created_at,corrects)
                 VALUES(:id,:kind,:project,:date,:currency,:micros,:source,:created_at,:corrects)""",
              dict(entry, id=key, created_at=now, corrects=parent))
    return {"id": key, "inserted": True}


def _summary(currency, rows):
    # Never let one project's income fill another project's missing revenue.
    totals, projects = {}, {}
    for row in rows:
        kind = row["kind"]
        totals[kind] = totals.get(kind, 0) + row["micros"]
        projects.setdefault(row["project"], set()).add(kind)
    missing = [k for k in KINDS if k not in totals or any(k not in kinds for kinds in projects.values())]
    cost = None if "video" in missing or "ad" in missing else totals["video"] + totals["ad"]
    profit = totals["revenue"] - cost if not missing else None
    pct = None
    if profit is not None and cost:
        pct = str((Decimal(profit * 100) / cost).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    return {**{kind: _money(totals.get(kind)) for kind in KINDS}, "currency": currency,
            "profit": _money(profit), "cost": _money(cost), "roi_pct": pct, "missing": missing,
            "count": len(rows), "project_count": len(projects)}


def _item(row, role):
    item = {k: row[k] for k in ("id", "kind", "project", "date", "currency", "created_at", "voided_at", "corrects")}
    item.update(amount=_money(row["micros"]), voided=row["voided_at"] is not None)
    if role == "admin":
        item.update(source=row["source"], void_reason=row["void_reason"])
    return item


def read(c, page, query, role):
    if page not in PAGES:
        raise LookupError()
    if set(query) - {"project", "month", "currency", "page"}:
        raise ValueError("未知筛选项")
    number = query.get("page", "1")
    if not isinstance(number, str) or not re.fullmatch(r"[1-9][0-9]{0,8}", number):
        raise ValueError("请输入有效页码")
    where, args = ["1=1"], []
    if query.get("project"):
        where.append("project=?")
        args.append(_text(query["project"], "项目", 80))
    if query.get("month"):
        month = _text(query["month"], "月份", 7)
        _date(month + "-01")
        where.append("date LIKE ?")
        args.append(month + "-%")
    currencies = CURRENCIES
    if query.get("currency"):
        if query["currency"] not in CURRENCIES:
            raise ValueError("币种须为 CNY 或 USD")
        currencies = (query["currency"],)
        where.append("currency=?")
        args.append(query["currency"])
    sql = " FROM ops_receipt WHERE " + " AND ".join(where)
    summary = []
    for currency in currencies:
        rows = c.execute("SELECT project,kind,micros" + sql + " AND currency=? AND voided_at IS NULL",
                         [*args, currency]).fetchall()
        summary.append(_summary(currency, rows))
    if PAGES[page]:
        sql += " AND kind=?"
        args.append(PAGES[page])
    total = c.execute("SELECT count(*)" + sql, args).fetchone()[0]
    pages = max(1, (total + 24) // 25)
    number = min(int(number), pages)
    items = c.execute("SELECT *" + sql + " ORDER BY date DESC,created_at DESC,id DESC LIMIT 25 OFFSET ?",
                      [*args, (number - 1) * 25])
    return {"items": [_item(row, role) for row in items], "total": total, "page": number, "pages": pages,
            "summary": summary, "projects": [r[0] for r in c.execute("SELECT DISTINCT project FROM ops_receipt ORDER BY project")]}
