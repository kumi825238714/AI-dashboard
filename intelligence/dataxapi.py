"""One authenticated HTTPS GET per call to approved DataXAPI v1 capabilities."""
import json
import os
import re
import subprocess
import sys
from decimal import Decimal
from http.client import HTTPException
from urllib import error, parse, request
from uuid import UUID

ORIGIN = "https://api.dataxapi.com"
BODY_LIMIT = 8 * 1024 * 1024
SORT = ("relevance", "latest", "popular")
WINDOW = ("day", "week", "half_year")
# Required fields, optional enums or scalar parameters, and maximum billable USD.
CAPABILITIES = {
    "douyin.trends.list": ((), {"board": ("hot_search", "rising", "topics", "searches", "music")}, "0.002"),
    "douyin.videos.trending": ((), {"board": ("low_fan", "high_like", "high_completion", "high_follow")}, "0.002"),
    "douyin.videos.search": (("query",), {"sort": SORT, "published_within": WINDOW}, "0.02"),
    "douyin.users.videos.list": ((), {"id": None, "url": None}, "0.002"),
    "douyin.videos.get": ((), {"id": None, "url": None}, "0.002"),
    "xiaohongshu.trends.list": ((), {"board": ("inspiration",)}, "0.02"),
    "xiaohongshu.notes.search": (("query",), {"sort": SORT + ("most_comments", "most_favorites"),
                               "type": ("video", "image"), "published_within": WINDOW}, "0.02"),
    "xiaohongshu.users.notes.list": ((), {"id": None, "url": None}, "0.02"),
    "xiaohongshu.notes.get": ((), {"id": None, "url": None}, "0.02"),
    "xiaohongshu.topics.notes.list": (("id",), {}, "0.02"),
    "xiaohongshu.notes.comments.list": ((), {"id": None, "url": None, "sort": ("latest", "popular")}, "0.02"),
}
PATHS = {"/v1/" + name.replace(".", "/"): name for name in CAPABILITIES}
MONEY = re.compile(r"[0-9]{1,7}(?:\.[0-9]{1,6})?")
IDEMPOTENCY = re.compile(r"[!-~]{1,255}")


class DataXAPIError(RuntimeError):
    pass


class CredentialUnavailable(DataXAPIError):
    pass


class _NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def api_key():
    value = os.environ.get("DATAXAPI_API_KEY")
    if not value and sys.platform == "darwin":
        try:
            result = subprocess.run(
                ["/usr/bin/security", "find-generic-password", "-s", "com.dataxapi.agent", "-a", "local-agent", "-w"],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=12, check=False,
            )
            if result.returncode == 0:
                value = result.stdout.decode("ascii").rstrip("\r\n")
        except (OSError, TimeoutError, subprocess.TimeoutExpired, UnicodeDecodeError):
            pass
    if not isinstance(value, str) or not re.fullmatch(r"[!-~]{1,4096}", value):
        raise CredentialUnavailable("DataXAPI 服务端凭证缺失或格式无效")
    return value


def _uuid(value):
    try:
        parsed = UUID(value)
        return str(parsed) if isinstance(value, str) and value.lower() == str(parsed) else None
    except (ValueError, AttributeError, TypeError):
        return None


def _safe_response(obj, secret):
    """Remove echoed authorization data before any response can be logged or persisted."""
    if isinstance(obj, str):
        return obj.replace(secret, "[redacted]")
    if isinstance(obj, list):
        return [_safe_response(v, secret) for v in obj]
    if isinstance(obj, dict):
        return {k.replace(secret, "[redacted]"): "[redacted]" if k.lower() in {
                    "authorization", "proxy-authorization", "api_key", "x-api-key", "access_token", "set-cookie", "cookie"
                } else _safe_response(v, secret) for k, v in obj.items()}
    return obj


def _read(path, params, headers):
    secret = api_key()
    address = ORIGIN + path
    if params:
        address += "?" + parse.urlencode(sorted(params.items()))
    req = request.Request(address, method="GET", headers={"Accept": "application/json",
                          "Authorization": "Bearer " + secret, **headers})
    status, header_id = 0, None
    try:
        # Never forward the bearer on redirects or inherit a transparent HTTP proxy.
        opener = request.build_opener(request.ProxyHandler({}), _NoRedirect())
        try:
            response = opener.open(req, timeout=35)
        except error.HTTPError as exc:
            response = exc
        with response:
            status = response.getcode()
            header_id = _uuid(response.headers.get("X-Request-Id"))
            body = response.read(BODY_LIMIT + 1)
        if len(body) > BODY_LIMIT:
            raise ValueError("size")
        payload = json.loads(body)
        if not isinstance(payload, dict) or not isinstance(payload.get("code"), str):
            raise ValueError("shape")
        payload = _safe_response(payload, secret)
        if header_id and not payload.get("request_id"):
            payload["request_id"] = header_id
        return payload, status
    except (ValueError, RecursionError):
        # A non-JSON response gives no assurance a payment was released.
        return {"code": "invalid_response", "request_id": header_id, "charged": None}, status
    except (OSError, EOFError, HTTPException):
        raise DataXAPIError("DataXAPI 网络请求未确认，请核对收据") from None


def _free(path):
    payload, status = _read(path, {}, {})
    if status != 200 or payload.get("code") != "ok" or not isinstance(payload.get("data"), dict):
        code = payload.get("code", "")
        label = code if isinstance(code, str) and re.fullmatch(r"[a-z_]{1,60}", code) else "invalid_response"
        raise DataXAPIError(f"DataXAPI 免费查询失败（HTTP {status}，{label}）")
    return payload["data"]


def account():
    data = _free("/v1/account")
    balance = data.get("balance")
    if not isinstance(balance, str) or not re.fullmatch(r"-?[0-9]{1,30}(?:\.[0-9]{1,12})?", balance) or data.get("currency") != "USD":
        raise DataXAPIError("DataXAPI 余额响应格式异常")
    return {"balance": balance, "currency": "USD"}


def receipt(request_id):
    rid = _uuid(request_id)
    if not rid:
        raise ValueError("DataXAPI 收据 ID 必须为 UUID")
    data = _free("/v1/calls/" + rid)
    state = data.get("status")
    amount = data.get("charged")
    if (_uuid(data.get("request_id")) != rid or state not in ("in_progress", "settled", "released")
            or not isinstance(data.get("capability"), str)
            or (amount is None and state != "in_progress")
            or (amount is not None and (not isinstance(amount, str) or not re.fullmatch(r"[0-9]{1,30}(?:\.[0-9]{1,12})?", amount)))):
        raise DataXAPIError("DataXAPI 收据字段不完整或与请求不符")
    return {k: data.get(k) for k in ("request_id", "capability", "status", "charged", "result_status", "error_code",
                                      "started_at", "finished_at", "result_expires_at")}


def _params(name, values):
    required, options, _ = CAPABILITIES[name]
    allowed = {**dict.fromkeys(required), **options, "view": ("compact", "standard", "full"), "fields": None}
    if not name.endswith(".get") and name != "xiaohongshu.topics.notes.list":
        allowed["cursor"] = None
    if not isinstance(values, dict) or set(values) - allowed.keys() or set(required) - values.keys():
        raise ValueError("DataXAPI 查询参数与能力契约不符")
    if "url" in options and sum(k in values for k in ("id", "url")) != 1:
        raise ValueError("DataXAPI 需提供 ID 或链接其中一项")
    query = {}
    for key, value in values.items():
        if key == "fields":
            if isinstance(value, (list, tuple)):
                if not value or not all(isinstance(v, str) for v in value):
                    raise ValueError("DataXAPI 字段列表无效")
                value = ",".join(value)
            if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_.]+(?:,[a-zA-Z0-9_.]+)*", value):
                raise ValueError("DataXAPI 字段列表无效")
        if not isinstance(value, str) or not value.strip() or len(value) > 4096 or any(ord(c) < 32 for c in value):
            raise ValueError("DataXAPI 查询值无效")
        if allowed[key] and value not in allowed[key]:
            raise ValueError("DataXAPI 查询枚举无效")
        if key == "id":
            pattern = r"[0-9a-fA-F]{24}" if name.startswith("xiaohongshu.") else (
                      r"MS4w[A-Za-z0-9_=-]+" if ".users." in name else r"[0-9]{1,30}")
            if not re.fullmatch(pattern, value):
                raise ValueError("DataXAPI 平台 ID 格式无效")
        if key == "url":
            link = parse.urlsplit(value)
            domains = ("douyin.com", "iesdouyin.com") if name.startswith("douyin.") else ("xiaohongshu.com", "xhslink.com")
            if not (link.scheme == "https" and link.hostname and not link.username and not link.password
                    and link.port in (443, None) and any(link.hostname == d or link.hostname.endswith("." + d) for d in domains)):
                raise ValueError("DataXAPI 目标必须为对应平台的 HTTPS 链接")
        query[key] = value
    return query


def fetch_paid(endpoint, params, idem, max_price):
    """Return (envelope, HTTP status). No retries; the caller persists the key before dispatch."""
    if not isinstance(endpoint, str):
        raise ValueError("DataXAPI 能力未开放")
    capability = PATHS.get(endpoint, endpoint)
    if capability not in CAPABILITIES:
        raise ValueError("DataXAPI 能力未开放")
    query = _params(capability, params)
    if not isinstance(idem, str) or not IDEMPOTENCY.fullmatch(idem):
        raise ValueError("需要稳定、有效的 DataXAPI 幂等键")
    price = str(max_price)
    if not MONEY.fullmatch(price) or not 0 < Decimal(price) <= Decimal(CAPABILITIES[capability][2]):
        raise ValueError("DataXAPI 单次限价超出本地契约")
    return _read("/v1/" + capability.replace(".", "/"), query,
                 {"Idempotency-Key": idem, "X-Max-Price": price, "X-Source": "ai-edu-intelligence"})
