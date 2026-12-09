"""Independent, free-only reference collector. A database lease coordinates local servers."""
import json
import sys
import threading

from . import jobs, reference_search
from .store import pack, stamp

SCHEMA = """
CREATE TABLE IF NOT EXISTS reference_schedule(
 id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL DEFAULT 0 CHECK(enabled IN (0,1)),
 query TEXT NOT NULL, interval_minutes INTEGER NOT NULL DEFAULT 60 CHECK(interval_minutes>=1),
 next_at REAL, ranking TEXT NOT NULL DEFAULT '{}');
INSERT OR IGNORE INTO reference_schedule(id,query) VALUES(1,'近期热门的知识科普类视频');
CREATE TABLE IF NOT EXISTS reference_run(
 id INTEGER PRIMARY KEY, trigger_kind TEXT NOT NULL, query TEXT NOT NULL, started_at REAL NOT NULL,
 ended_at REAL, state TEXT NOT NULL, message TEXT NOT NULL, count INTEGER NOT NULL DEFAULT 0,
 tasks TEXT NOT NULL DEFAULT '[]');
CREATE UNIQUE INDEX IF NOT EXISTS reference_one_run ON reference_run(state) WHERE state='running';
"""
LEASE_SECONDS = 600


def policy(c):
    overrides = json.loads(c.execute("SELECT ranking FROM reference_schedule WHERE id=1").fetchone()[0])
    rules = reference_search.DEFAULTS.copy()
    for k, v in overrides.items():
        if k in rules and type(v) in (int,float) and 0 <= v <= 365:
            if k in ("limit","days") and (type(v) != int or v < 1):
                continue
            rules[k] = v
    return rules


def status(c):
    result = dict(c.execute("SELECT enabled,query,interval_minutes,next_at FROM reference_schedule WHERE id=1").fetchone())
    last = c.execute("SELECT id,query,started_at,ended_at,state,message,count,trigger_kind FROM reference_run ORDER BY id DESC LIMIT 1").fetchone()
    result.update(enabled=bool(result["enabled"]), last_run=dict(last) if last else None,
                  running=bool(last and last["state"]=="running"))
    return result


def settings(c, enabled, query):
    if type(enabled) is not bool:
        raise ValueError("请指定是否每小时搜集")
    query = reference_search.clean(query)
    previous = status(c)
    next_at = None
    if enabled:
        next_at = previous["next_at"] if previous["enabled"] and previous["query"] == query else stamp()
    c.execute("UPDATE reference_schedule SET enabled=?,query=?,next_at=? WHERE id=1", (enabled,query,next_at))
    return status(c)


def _claim(store, manual):
    with store.tx() as c:
        now = stamp()
        c.execute("""UPDATE reference_run SET state='failed',ended_at=?,message='上次搜集中断，已保留历史结果'
                     WHERE state='running' AND started_at<=?""", (now,now-LEASE_SECONDS))
        state = status(c)
        if state["running"]:
            if manual is not None and state["last_run"]["query"] != manual:
                raise ValueError("已有其他需求正在搜集，请稍后再试")
            return None, state
        if manual is None and (not state["enabled"] or (state["next_at"] or 0)>now):
            return None, state
        query = state["query"] if manual is None else manual
        run = c.execute("""INSERT INTO reference_run(trigger_kind,query,started_at,state,message)
                           VALUES(?,?,?,'running','正在查询哔哩哔哩公开数据')""",
                        ("hourly" if manual is None else "manual",query,now)).lastrowid
        if state["enabled"] and state["query"] == query:
            c.execute("UPDATE reference_schedule SET next_at=? WHERE id=1", (now+state["interval_minutes"]*60,))
        return run, status(c)


def _run(store, run, query, fetch):
    tasks = []
    count = 0
    state, message = "failed", "公开源搜集失败，已保留历史结果"
    try:
        with store.connect() as c:
            plan = reference_search.intent(query, policy(c))
        term = reference_search.keyword(plan)
        request = {"platform":"bilibili","video_scope":"all","video_sort":"heat","reference_query":query}
        if term:
            search_request = dict(request,scope="keyword",query=term)
            if plan["recent"]:
                search_request["order"] = "pubdate"
            tasks.append(jobs.run_free(store,"collect",search_request,fetch=fetch))
        if not tasks or not tasks[-1]["count"]:
            tasks.append(jobs.run_free(store,"collect",dict(request,scope="hot"),fetch=fetch))
        result = tasks[-1]
        count = sum(t["count"] for t in tasks)
        state = result["state"]
        prefix = ""
        if len(tasks)>1:
            prefix = "关键词接口"+("受限" if tasks[0]["state"]=="blocked" else
                     "失败" if tasks[0]["state"]=="failed" else "未取得匹配视频")+"，已尝试公开热榜。"
        if state in ("success","partial"):
            if not count or prefix:
                state = "partial"
            message = prefix + (f"本轮记录 {count} 条视频快照，已更新本地候选。" if count else "本轮没有匹配的新快照，已保留历史结果。")
        else:
            message = prefix + (result.get("message") or "公开源暂不可用")[:150] + "。已保留历史结果。"
    except Exception as exc:
        message = "搜集未完成，已保留历史结果（"+type(exc).__name__+"）"
    finally:
        with store.tx() as c:
            c.execute("""UPDATE reference_run SET ended_at=?,state=?,message=?,count=?,tasks=?
                         WHERE id=? AND state='running'""",
                      (stamp(),state,message,count,pack([t["task"] for t in tasks]),run))


def start(store, manual=None, *, fetch=None, background=True):
    if manual is not None:
        manual = reference_search.clean(manual)
    run, state = _claim(store, manual)
    if not run:
        return state
    args = store,run,state["last_run"]["query"],fetch
    if background:
        threading.Thread(target=_run,args=args,name="reference-collect",daemon=True).start()
        return state
    _run(*args)
    with store.connect() as c:
        return status(c)


def loop(store, stop):
    while not stop.is_set():
        try:
            with store.connect() as c:
                status_now = status(c)
            last = status_now["last_run"]
            if (status_now["enabled"] and (status_now["next_at"] or 0) <= stamp()
                    or status_now["running"] and last["started_at"] <= stamp()-LEASE_SECONDS):
                start(store)
        except Exception as exc:
            print("参考视频调度异常",type(exc).__name__,file=sys.stderr,flush=True)
        stop.wait(10)


def read(c, path, params):
    from . import reference_analysis, reference_boxes
    if any(len(values)!=1 for values in params.values()) or set(params)-({"q","platform"} if path=="search" else set()):
        raise ValueError("搜索条件重复或不受支持")
    if path == "status":
        return status(c)
    if path == "boxes":
        return reference_boxes.list_boxes(c)
    if path == "search":
        query = params["q"][0] if "q" in params else status(c)["query"]
        return reference_search.search(c,query,params.get("platform",[""])[0],policy=policy(c))
    if path.startswith("analysis/") and path.count("/")==1:
        return reference_analysis.analyze(c,path.split("/")[1])
    raise LookupError()


def write(store, path, data, role):
    from . import reference_boxes
    if role not in ("editor","admin"):
        raise PermissionError("需要内容运营或管理员权限")
    if path == "collect":
        if set(data)!={"query"}:
            raise ValueError("请仅提交搜集需求")
        return start(store,reference_search.clean(data["query"]))
    with store.tx() as c:
        if path == "settings":
            if set(data)!={"enabled","query"}:
                raise ValueError("请提交搜集开关和需求")
            return settings(c,data["enabled"],data["query"])
        if path == "boxes":
            return reference_boxes.write(c,data,role)
    raise LookupError()
