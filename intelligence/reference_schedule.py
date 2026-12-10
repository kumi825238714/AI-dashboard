"""Independent, free-only reference collector. A database lease coordinates local servers."""
from . import operation_progress as progress
import json
import sys
import threading

from . import jobs, reference_search, reference_local, reference_watch, reference_api, reference_quant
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
SCHEMA += reference_local.SCHEMA + reference_watch.SCHEMA + reference_api.SCHEMA
SCHEMA += reference_quant.SCHEMA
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
    if enabled and not query:
        raise ValueError("请填写网页搜集需求")
    previous = status(c)
    next_at = None
    if enabled:
        next_at = previous["next_at"] if previous["enabled"] and previous["query"] == query else stamp()
    c.execute("UPDATE reference_schedule SET enabled=?,query=?,next_at=? WHERE id=1", (enabled,query,next_at))
    return status(c)


def _claim(store, manual, platform=""):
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
                           VALUES(?,?,?,'running','正在本机 Chrome 搜索视频')""",
                        ("hourly" if manual is None else "manual",query,now)).lastrowid
        if not platform and state["enabled"] and state["query"] == query:
            c.execute("UPDATE reference_schedule SET next_at=? WHERE id=1", (now+state["interval_minutes"]*60,))
        return run, status(c)


def _run(store, run, query, platform, send):
    progress.declare("reference_collect", "跨平台网页采集", ["校验检索需求", "逐平台采集与核对", "清洗去重与保存"])
    progress.advance(0, 15)
    results = []
    state,message = "failed","本机网页搜集失败，已保留历史结果"
    try:
        with store.connect() as c:
            plan = reference_search.intent(query,policy(c))
        term = reference_search.keyword(plan) or "热门视频"
        sites = [platform] if platform else list(reference_local.PLATFORMS)
        for index, site in enumerate(sites):
            progress.advance(1, 25+60*index/len(sites), "采集 "+reference_local.PLATFORMS[site], unit_current=index, unit_total=len(sites), unit_label="个平台")
            try:
                results.append(reference_local.collect(store,run,site,term,send))
            except Exception as exc:
                results.append(dict(state="failed",count=0,message=reference_local.PLATFORMS[site]+" 未完成（"+type(exc).__name__+"）"))
            progress.advance(1, 25+60*(index+1)/len(sites), unit_current=index+1, unit_total=len(sites), unit_label="个平台")
        progress.advance(2, 95)
        states = {r["state"] for r in results}
        state = results[0]["state"] if len(states)==1 else "partial"
        message = " · ".join(r["message"] for r in results)
        if state!="success":
            message += "。已保留历史结果。"
    finally:
        with store.tx() as c:
            c.execute("""UPDATE reference_run SET ended_at=?,state=?,message=?,count=?,tasks=?
                         WHERE id=? AND state='running'""",
                      (stamp(),state,message,sum(t["count"] for t in results),
                       pack([t["task"] for t in results if t.get("task")]),run))


def start(store, manual=None, *, platform="", send=None, background=True):
    if platform not in ("",*reference_local.PLATFORMS):
        raise ValueError("请选择已接入的平台")
    if manual is not None:
        manual = reference_search.clean(manual)
        if not manual:
            raise ValueError("请填写网页搜集需求")
    run, state = _claim(store, manual, platform)
    if not run:
        return state
    args = store,run,state["last_run"]["query"],platform,send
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
                stale = c.execute("SELECT 1 FROM reference_watch WHERE state IN ('watching','analyzing') AND updated_at<?",
                                  (stamp()-reference_watch.LEASE,)).fetchone()
            if stale:
                with store.tx() as c:
                    reference_watch.recover(c)
            last = status_now["last_run"]
            if (status_now["enabled"] and (status_now["next_at"] or 0) <= stamp()
                    or status_now["running"] and last["started_at"] <= stamp()-LEASE_SECONDS):
                start(store)
        except Exception as exc:
            print("参考视频调度异常",type(exc).__name__,file=sys.stderr,flush=True)
        stop.wait(10)


def overview(c):
    from . import materials
    try:
        local_video = bool(materials.ffmpeg())
    except ValueError:
        local_video = False
    manual_count = c.execute('SELECT count(*) FROM manual_reference_library').fetchone()[0] if c.execute(
        "SELECT 1 FROM sqlite_master WHERE name='manual_reference_library'").fetchone() else 0
    return dict(status(c),browser=reference_local.status(c),providers=reference_watch.providers(c),
                vision=reference_watch.limits(c),manual_count=manual_count,api_budget=reference_api.budget(c),local_video=local_video)


def read(c, path, params):
    from . import reference_boxes
    if path == 'recommend':
        if set(params)-{'content_id','duration_seconds'} or any(len(v)!=1 for v in params.values()):
            raise ValueError('推荐参数重复或不受支持')
        data = {k:v[0] for k,v in params.items()}
        if 'duration_seconds' in data:
            try:
                data['duration_seconds'] = float(data['duration_seconds'])
            except (ValueError,TypeError):
                raise ValueError('目标时长须为有效秒数') from None
        return reference_quant.recommend(c,**data)
    if path in ('manual','resolve'):
        from . import manual_library
        if any(len(v)!=1 for v in params.values()):
            raise ValueError('筛选参数不能重复')
        data={k:v[0] for k,v in params.items()}
        if path=='resolve':
            if set(data)-{'content_id','event_id'}:
                raise ValueError('请提供内容或热点 ID')
            return manual_library.resolve(c,data)
        return manual_library.listing(c,data)
    if any(len(values)!=1 for values in params.values()) or set(params)-({"q","platform","watched","work","sort","complete_metrics"} if path=="search" else set()):
        raise ValueError("搜索条件重复或不受支持")
    if path == "status":
        return overview(c)
    if path == "boxes":
        return reference_boxes.list_boxes(c)
    if path == "search":
        watched=params.get("watched",["0"])[0]
        work=params.get("work",[""])[0]
        complete = params.get('complete_metrics',['0'])[0]
        if complete not in ('0','1'):
            raise ValueError('完整指标筛选无效')
        if watched not in ("0","1") or "work" in params and (not work or len(work)>128):
            raise ValueError("观片记录筛选无效")
        query = params["q"][0] if "q" in params else ("" if watched=="1" or work else status(c)["query"])
        return reference_search.search(c,query,params.get("platform",[""])[0],policy=policy(c),
                                       watched=watched=="1",work=work,sort=params.get('sort',['match'])[0],complete_metrics=complete=='1')
    if path.startswith("analysis/") and path.count("/")==1:
        return reference_watch.analysis(c,path.split("/")[1])
    raise LookupError()


def write(store, path, data, role):
    from . import reference_boxes
    if path in ("browser","next","reply","progress"):
        from . import reference_primary
        return reference_primary.handle(store,path,data,role)
    if role not in ("editor","admin"):
        raise PermissionError("需要内容运营或管理员权限")
    if path in ("manual","collect"):
        progress.declare("reference_collect", "参考归集", ["校验检索词与来源", "采集与核对证据", "清洗去重入库"])
        progress.advance(0, 15)
    if path=='manual':
        from . import manual_library
        if data.get('action')=='register_existing':
            return manual_library.register_existing(store,data,role)
        with store.tx() as c:
            return manual_library.write(c,data,role)
    if path in ("watch","watch-file","credential") and role!="admin":
        raise PermissionError("仅管理员可管理模型密钥和批准单片分析")
    if path == "watch":
        return reference_watch.start(store,data)
    if path == 'api-collect':
        return reference_api.collect(store,data,role)
    if path == 'watch-file':
        from . import reference_file
        return reference_file.start(store,data)
    if path == "sound":
        from . import reference_listen
        return reference_listen.analyze(store, data)
    if path == "open":
        if set(data)!={"platform"}:
            raise ValueError("请仅提交平台名称")
        return reference_local.open_page(store,data["platform"])
    if path == "collect":
        if set(data) not in ({"query"},{"query","platform"}):
            raise ValueError("请提交搜集需求及可选平台")
        progress.advance(1, 58, "建立本机平台采集任务")
        start(store,reference_search.clean(data["query"]),platform=data.get("platform",""),background=progress.current_kind() is None)
        with store.connect() as c:
            return overview(c)
    with store.tx() as c:
        if path == 'quantify':
            return reference_quant.quantify(c,data)
        if path == 'auto-fill':
            return reference_quant.auto_fill(c,data,role)
        if path == "credential":
            reference_local.credential(c,data)
            return overview(c)
        if path == "settings":
            if set(data)!={"enabled","query"}:
                raise ValueError("请提交搜集开关和需求")
            settings(c,data["enabled"],data["query"])
            return overview(c)
        if path == "boxes":
            return reference_boxes.write(c,data,role)
    raise LookupError()
