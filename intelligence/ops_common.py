"""Validation and paging shared by the local workbench."""
import re
from urllib.parse import urlsplit


def text(value, label, limit=120):
    if not isinstance(value,str) or not value.strip() or len(value.strip())>limit or not value.strip().isprintable():
        raise ValueError(f"{label}须为 1 至 {limit} 个可见字符")
    return value.strip()


def number(value, label, low=0, high=10**12):
    if type(value) not in (int,str) or not re.fullmatch("[0-9]{1,14}",str(value)) or not low<=int(value)<=high:
        raise ValueError(f"{label}须为 {low} 至 {high} 的整数")
    return int(value)


def url(value):
    value = text(value,"来源链接",2048)
    parts = urlsplit(value)
    if parts.scheme not in ("http","https") or not parts.hostname or parts.username is not None or parts.password is not None or " " in value or "\\" in value:
        raise ValueError("请提供有效的公开来源链接")
    _ = parts.port
    return value


def paged(rows, query, **extra):
    total = len(rows)
    pages = max(1,(total+24)//25)
    page = min(pages,number(query.get("page",1),"页码",1))
    return dict(items=rows[25*(page-1):25*page],total=total,page=page,pages=pages,**extra)
