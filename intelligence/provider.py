"""Per-task DataXAPI spend approvals, frozen requests, and receipt recovery."""
import json
import time
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

from . import dataxapi
from .jobs import Blocked
from .store import config, day, log, pack, stamp, uid

IDEMPOTENCY_SECONDS = 24 * 3600
TERMINAL = {"not_found", "insufficient_balance", "key_budget_exceeded", "account_suspended",
            "key_scope_denied", "forbidden", "invalid_params", "idempotency_conflict"}


def micros(amount):
    if amount is None:
        return None
    try:
        value = Decimal(str(amount)) * 1000000
        if value.is_finite() and value >= 0 and value == value.to_integral_value():
            return int(value)
    except (InvalidOperation, ValueError):
        pass
    return None


@contextmanager
def _lease(store, task):
    token = uid()
    with store.tx() as c:
        c.execute("delete from datax_leases where task=? and until<=?", (task, stamp()))
        claimed = c.execute("insert or ignore into datax_leases values(?,?,?)", (task, token, stamp() + 300))
        if not claimed.rowcount:
            raise Blocked("同一计费请求正在处理")
    try:
        yield token
    finally:
        with store.tx() as c:
            c.execute("delete from datax_leases where task=? and token=?", (task, token))


def _owned(c, task, token):
    if not c.execute("select 1 from datax_leases where task=? and token=? and until>?", (task, token, stamp())).fetchone():
        raise Blocked("计费请求执行租期已到")


def _hold(c):
    row = c.execute("select reason,until from provider_hold where provider='dataxapi'").fetchone()
    if row and (row["until"] is None or row["until"] > stamp()):
        raise Blocked(row["reason"])


def _reserve(store, task, job, module, transport, token):
    # Credential and contract checks precede both budget reservation and outbound HTTP.
    transport.api_key()
    endpoint, params = module.datax_request(job)
    dataxapi._params(endpoint, params)
    cap = micros(dataxapi.CAPABILITIES[endpoint][2])
    with store.tx() as c:
        _owned(c, task, token)
        _hold(c)
        cfg = config(c)
        if c.execute("select 1 from datax_calls where state in ('reserved','unconfirmed')").fetchone():
            raise Blocked("存在待核对的 DataXAPI 请求，请先处理回执")
        today = day()
        used = c.execute("select coalesce(sum(coalesce(actual_micros,cap_micros)),0) from datax_calls where day=?", (today,)).fetchone()[0]
        if cap > micros(cfg["datax_max_call_usd"]) or used + cap > micros(cfg["datax_daily_usd"]):
            raise Blocked("DataXAPI 单次限价或当日费用预算不足")
        usage = c.execute("select count from usage where day=? and kind='request'", (today,)).fetchone()
        if (usage[0] if usage else 0) >= cfg["daily_requests"]:
            raise Blocked("已达到当天请求预算")
        last = c.execute("select max(at) from datax_calls").fetchone()[0]
        at = max(stamp(), last + 1.1) if last else stamp()
        c.execute("""insert into datax_calls(task,endpoint,day,cap_micros,idem,state,at,params,job)
                     values(?,?,?,?,?,'reserved',?,?,?)""",
                  (task, endpoint, today, cap, "edu-" + task, at, pack(params), pack(job)))
        c.execute("insert into usage values(?,'request',1) on conflict(day,kind) do update set count=count+1", (today,))
        log(c, task, "running", f"DataXAPI {endpoint}，本次限价 USD {dataxapi.CAPABILITIES[endpoint][2]}")
        return dict(c.execute("select * from datax_calls where task=?", (task,)).fetchone())


def _legacy(c, row):
    params = json.loads(row["params"])
    original = json.loads(c.execute("select input from tasks where id=?", (row["task"],)).fetchone()[0])
    for key in ("query", "board", "cursor"):
        if key in params:
            original[key] = params[key]
    if "id" in params or "url" in params:
        original["target"] = params.get("id") or params["url"]
    candidates = [r[0] for r in c.execute("select response from source_evidence where task=?", (row["task"],))]
    for attempt in c.execute("select evidence from attempts where task=? and evidence is not null order by at desc", (row["task"],)):
        candidates.append(json.loads(attempt[0]).get("response"))
    envelope = None
    for raw in candidates:
        value = json.loads(raw) if isinstance(raw, str) else raw
        if isinstance(value, dict) and value.get("code"):
            envelope = value
            break
    return original, envelope


def _load(store, task, token):
    with store.tx() as c:
        _owned(c, task, token)
        if not c.execute("select 1 from logs where task=? and state='queued' and message='管理员通过'", (task,)).fetchone():
            raise Blocked("本次 DataXAPI 调用尚未批准")
        record = c.execute("select * from datax_calls where task=?", (task,)).fetchone()
        if not record:
            return None
        row = dict(record)
        if not row["job"] or not row["response"]:
            job, envelope = _legacy(c, row)
            row["job"] = row["job"] or pack(job)
            row["response"] = row["response"] or (pack(envelope) if envelope else None)
            c.execute("update datax_calls set job=?, response=? where task=?", (row["job"], row["response"], task))
        return row


def _top_up(envelope):
    value = envelope.get("top_up_url")
    if envelope.get("code") != "insufficient_balance" or not isinstance(value, str):
        return ""
    try:
        url = urlsplit(value)
        if (url.scheme == "https" and url.hostname and (url.hostname == "dataxapi.com" or url.hostname.endswith(".dataxapi.com"))
                and not url.username and not url.password):
            return value
    except ValueError:
        pass
    return ""


def _settle(store, row, token, envelope, http):
    success = http == 200 and envelope.get("code") == "ok"
    billing = (envelope.get("meta") or {}).get("billing") or {}
    if success:
        amount = micros(billing.get("amount")) if billing.get("currency") == "USD" else None
    else:
        charged = envelope.get("charged")
        amount = 0 if charged is False else micros(envelope.get("amount")) if charged is True else None
    with store.tx() as c:
        _owned(c, row["task"], token)
        prior = c.execute("select receipt from datax_calls where task=?", (row["task"],)).fetchone()[0]
        proof = json.loads(prior) if prior else {}
        receipt = pack(billing) if billing else prior
        if proof.get("request_id") == envelope.get("request_id") and proof.get("status") in ("settled", "released"):
            amount = micros(proof["charged"])
            receipt = prior
        c.execute("""update datax_calls set actual_micros=coalesce(?,actual_micros),
                  state=case when coalesce(?,actual_micros) is null then 'unconfirmed' else 'settled' end,
                  request_id=coalesce(?,request_id),http_status=?,receipt=coalesce(?,receipt),retry=?,response=? where task=?""",
                  (amount, amount, envelope.get("request_id"), http, receipt,
                   envelope.get("retry"), pack(envelope), row["task"]))
        if http == 402 and envelope.get("code") == "insufficient_balance":
            c.execute("insert or replace into provider_hold values('dataxapi',?,null)",
                      ("余额不足 " + _top_up(envelope),))
        elif http == 429:
            wait = envelope.get("retry_after_seconds")
            seconds = wait if type(wait) is int and wait > 0 else 60
            c.execute("insert or replace into provider_hold values('dataxapi',?,?)", ("供应商限流", stamp() + seconds))
    return amount


def _proof(store, row, token, transport):
    rid = row["request_id"]
    if not rid:
        raise ValueError("此请求缺少供应商回执 ID")
    proof = transport.receipt(rid)
    if proof.get("request_id") != rid or proof.get("capability") != row["endpoint"]:
        raise ValueError("回执与原请求不符")
    amount = micros(proof.get("charged"))
    if proof["status"] in ("settled", "released") and amount is not None:
        with store.tx() as c:
            _owned(c, row["task"], token)
            c.execute("update datax_calls set state='settled',actual_micros=?,receipt=? where task=?",
                      (amount, pack(proof), row["task"]))
    return proof


def reconcile(store, task, transport=None):
    with _lease(store, task) as token:
        row = _load(store, task, token)
        if not row:
            raise ValueError("此任务没有计费请求")
        return _proof(store, row, token, transport or dataxapi)


def _result(module, row, envelope, http):
    source = dataxapi.ORIGIN + "/v1/" + row["endpoint"].replace(".", "/")
    if http != 200 or envelope.get("code") != "ok":
        return {"status": "blocked", "source_url": source, "response": envelope, "items": [],
                "message": ("DataXAPI " + str(envelope.get("code")) + "；" + str(envelope.get("message_zh") or "")
                            + " " + _top_up(envelope)).strip()}
    result = module.datax_result(json.loads(row["job"]), envelope)
    result["observed_at"] = (envelope.get("meta") or {}).get("fetched_at")
    result["message"] += "；数据来源 DataXAPI，取数时间 " + str(result["observed_at"])
    return result


def _recover(store, row, module, token, transport):
    envelope = json.loads(row["response"]) if row["response"] else {}
    http = row["http_status"]
    if envelope.get("code") == "ok" and http == 200:
        return _result(module, row, envelope, http)
    # A known paid error is final. For unknown charges use the free receipt first.
    if row["actual_micros"] is not None and envelope.get("code") in TERMINAL:
        return _result(module, row, envelope, http)
    if row["request_id"]:
        proof = _proof(store, row, token, transport)
        if proof["status"] == "in_progress":
            raise Blocked("供应商仍在处理请求，请稍后核对收据")
        if proof.get("error_code") in TERMINAL:
            raise Blocked("供应商收据已确认终止性错误：" + proof["error_code"])
        if envelope.get("code") in TERMINAL:
            return _result(module, row, envelope, http)
        if proof["status"] == "settled" and proof.get("result_status") in ("complete", "partial", "empty"):
            # The official stored-result endpoint is free and returns the original envelope.
            rid = dataxapi._uuid(row["request_id"])
            if not rid:
                raise Blocked("供应商请求 ID 无效")
            saved, status = transport._read("/v1/calls/" + rid + "/result", {}, {})
            if status != 200 or saved.get("code") != "ok" or saved.get("request_id") != rid:
                raise Blocked("无法免费取回原结果：" + str(saved.get("code")))
            _settle(store, row, token, saved, status)
            return _result(module, row, saved, status)
    missing = not envelope and http is None
    if envelope.get("code") in TERMINAL or not (missing or row["retry"] == "same_key"):
        if envelope:
            return _result(module, row, envelope, http)
        raise Blocked("供应商未允许重发本次请求")
    if stamp() >= row["at"] + IDEMPOTENCY_SECONDS:
        raise Blocked("原 DataXAPI 幂等键已超过 24 小时有效期")
    return None


def _reserve_retry(store, row, token):
    with store.tx() as c:
        _owned(c, row["task"], token)
        _hold(c)
        if stamp() >= row["at"] + IDEMPOTENCY_SECONDS:
            raise Blocked("原 DataXAPI 幂等键已过期")
        if c.execute("select 1 from datax_calls where task<>? and state in ('reserved','unconfirmed')", (row["task"],)).fetchone():
            raise Blocked("存在其他待核对的 DataXAPI 请求")
        previous = dict(c.execute("select actual_micros,state from datax_calls where task=?", (row["task"],)).fetchone())
        # A released hold may have made funds available to another approved task.
        if previous["actual_micros"] is not None and previous["actual_micros"] < row["cap_micros"]:
            used = c.execute("select coalesce(sum(coalesce(actual_micros,cap_micros)),0) from datax_calls where day=? and task<>?",
                             (row["day"], row["task"])).fetchone()[0]
            if used + row["cap_micros"] > micros(config(c)["datax_daily_usd"]):
                raise Blocked("原请求重新预留费用将超过预算")
        c.execute("update datax_calls set state='reserved',actual_micros=null where task=?", (row["task"],))
        return previous


def collect(store, task, job, module, transport=None):
    transport = transport or dataxapi
    with _lease(store, task) as token:
        row = _load(store, task, token)
        new = row is None
        previous = None
        if new:
            try:
                row = _reserve(store, task, job, module, transport, token)
            except dataxapi.CredentialUnavailable as exc:
                raise Blocked(str(exc)) from None
        else:
            try:
                cached = _recover(store, row, module, token, transport)
                if cached is not None:
                    return cached
                transport.api_key()
            except dataxapi.DataXAPIError as exc:
                raise Blocked(str(exc)) from None
            previous = _reserve_retry(store, row, token)
        time.sleep(max(0, row["at"] - stamp()))
        price = format(Decimal(row["cap_micros"]) / 1000000, "f")
        with store.connect() as c:
            _owned(c, task, token)
        try:
            envelope, http = transport.fetch_paid(row["endpoint"], json.loads(row["params"]), row["idem"], price)
        except (dataxapi.CredentialUnavailable, ValueError) as exc:
            # The transport rejects these locally, before opening a connection.
            if new:
                with store.tx() as c:
                    _owned(c, task, token)
                    c.execute("delete from datax_calls where task=?", (task,))
                    c.execute("update usage set count=count-1 where kind='request' and day=?", (row["day"],))
            elif previous:
                with store.tx() as c:
                    _owned(c, task, token)
                    c.execute("update datax_calls set state=?,actual_micros=? where task=?",
                              (previous["state"], previous["actual_micros"], task))
            raise Blocked(str(exc)) from None
        except (OSError, dataxapi.DataXAPIError):
            with store.tx() as c:
                _owned(c, task, token)
                c.execute("update datax_calls set state='unconfirmed' where task=? and actual_micros is null", (task,))
            raise Blocked("DataXAPI 请求未确认，保留额度及原幂等键") from None
        amount = _settle(store, row, token, envelope, http)
        if amount is None and envelope.get("request_id"):
            try:
                _proof(store, dict(row, request_id=envelope["request_id"]), token, transport)
            except (ValueError, dataxapi.DataXAPIError):
                pass
        return _result(module, row, envelope, http)
