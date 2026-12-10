"""Authenticated dashboard reads, team preferences and evidence-linked editorial actions."""
from . import operation_progress as progress
import json
from . import dashboard14, dashboard_production, events
from .store import config, pack, stamp, uid

SCHEMA = """
CREATE TABLE IF NOT EXISTS dashboard_event_meta(
 event_id TEXT PRIMARY KEY, favorite INTEGER NOT NULL DEFAULT 0, note TEXT NOT NULL DEFAULT '',
 verified_at REAL, verified_content_id TEXT, verified_snapshot_id INTEGER, verified_evidence_id TEXT);
CREATE TABLE IF NOT EXISTS dashboard_filter_preset(
 id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE, filters TEXT NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS dashboard_action_failure(
 id INTEGER PRIMARY KEY, event_id TEXT NOT NULL, action TEXT NOT NULL, message TEXT NOT NULL, at REAL NOT NULL, target_id TEXT);
CREATE INDEX IF NOT EXISTS dashboard_failure_event ON dashboard_action_failure(event_id,id);
"""
FILTERS = {"view","window","platform","content_type","q","category","lifecycle","min_score","quality","sort","page","search_batch"}


def initialize(c):
    from . import seedance_prompts
    c.executescript(SCHEMA + dashboard_production.SCHEMA)
    seedance_prompts.initialize(c)
    if not any(r["name"]=="target_id" for r in c.execute("PRAGMA table_info(dashboard_action_failure)")):
        c.execute("ALTER TABLE dashboard_action_failure ADD COLUMN target_id TEXT")


def _filters(query):
    if query.keys() - FILTERS or any(len(v) != 1 for v in query.values()):
        raise ValueError("筛选条件重复或不受支持")
    return {key: values[0] for key, values in query.items()}


def _meta(c, event):
    row = c.execute("SELECT * FROM dashboard_event_meta WHERE event_id=?", (event,)).fetchone()
    return dict(row) | {"favorite": bool(row["favorite"])} if row else {
        "favorite": False, "note": "", "verified_at": None, "verified_snapshot_id": None,
        "verified_content_id": None, "verified_evidence_id": None}


def _state(c, event, state=None):
    if state is None:
        state = dashboard_production.event_state(c,event)
    from . import prompt_workflow
    for prompt in state["prompts"]:
        if not prompt.get("package"):
            continue
        try:
            if not prompt["current"]:
                raise ValueError("上游版本或审核状态已变，请重新审核并生成提示词")
            prompt["package"] = prompt_workflow.current_package(c, state, prompt)
        except ValueError as err:
            prompt["package"] = dict(prompt["package"], ready=False)
            prompt["package"]["checks"] = [*prompt["package"].get("checks", []),
                {"field":"version", "ok":False, "message":str(err), "fix":"请核对当前分镜、模型与素材版本后重新生成。"}]
    state["failures"] = [dict(row) for row in c.execute(
        "SELECT action,message,at,target_id FROM dashboard_action_failure WHERE event_id=? ORDER BY id DESC LIMIT 10",(event,))]
    return state


def _queue(c):
    result = dashboard_production.queue(c)
    active = {k:[r for r in result[k] if r["current"]] for k in ("topics","scripts","storyboards","prompts","items")}
    scripted = {r["topic_id"] for r in active["scripts"]}
    prompted = {r["script_id"] for r in active["prompts"]}
    result["pending_topics"] = [r for r in active["topics"] if r["state"] == "pending"]
    result["pending_scripts"] = [r for r in active["topics"] if r["state"] == "accepted" and r["id"] not in scripted]
    result["pending_reviews"] = [r for r in active["scripts"] if r["state"] == "review"]
    result["pending_prompts"] = [r for r in active["scripts"] if r["state"] == "approved" and r["id"] not in prompted]
    result["generated_prompts"] = len(active["prompts"])
    return result


def _decorate(rows, queue):
    lookup = {}
    for kind in ("topics","scripts","storyboards","prompts","items"):
        for r in sorted(queue[kind],key=lambda row:row.get("saved_at",0)):
            if r["current"]:
                status = {"topics":{"pending":"待确认选题","accepted":"已采纳选题","rejected":"已驳回选题"},
                          "scripts":{"draft":"脚本草稿","review":"待审核脚本","approved":"脚本已通过","rejected":"脚本已驳回"}
                         }.get(kind,{}).get(r["state"],{"storyboards":"分镜已保存","prompts":"提示词已保存","items":"已排期"}.get(kind))
                lookup[r["event_id"]] = (status,r.get("owner"))
    for row in rows:
        row["production_state"],row["owner"] = lookup.get(row["id"],("待选题",None))


def read(c,path,query):
    c.execute("BEGIN")
    if path=='/api/dashboard/collect-douyin-three-way':
        from . import douyin_three_way
        if set(query)-{'id'} or any(len(v)!=1 for v in query.values()):
            raise ValueError('无效的批次查询')
        if query.get('id'):
            return douyin_three_way.describe(c,query['id'][0])
        return {'items':[douyin_three_way.describe(c,r[0]) for r in c.execute('SELECT id FROM douyin_search_batch ORDER BY created_at DESC LIMIT 20')]}
    if path in ("/api/dashboard","/api/dashboard/export"):
        result = dashboard14.list_view(c,_filters(query),export=path.endswith("/export"))
        queue = _queue(c)
        _decorate(result["items"],queue)
        result["kpis"].update({k:len(queue[k]) for k in ("pending_scripts","pending_reviews")})
        result["kpis"]["generated_prompts"] = queue["generated_prompts"]
        return result
    if path == "/api/dashboard/presets":
        return {"items":[dict(r) | {"filters":json.loads(r["filters"])} for r in c.execute(
            "SELECT * FROM dashboard_filter_preset ORDER BY created_at DESC,id")]}
    if path == "/api/dashboard/production":
        return _queue(c)
    bits = path.strip("/").split("/")
    if (len(bits)==7 and bits[:3]==["api","dashboard","events"] and bits[4]=="prompts" and bits[6]=="export"):
        from . import prompt_workflow
        if set(query)!={"version"} or len(query["version"])!=1 or not query["version"][0].isdigit():
            raise ValueError("请指定一个有效的提示词版本")
        return prompt_workflow.export(c,bits[3],bits[5],int(query["version"][0]))
    if bits[:3] == ["api","dashboard","events"] and len(bits) in (4,5):
        event = bits[3]
        if len(bits)==4:
            if set(query) - {"view","window","platform","listing_window","video_id"} or any(len(v)!=1 for v in query.values()):
                raise ValueError("详情筛选条件重复或不受支持")
            filters = {k:v[0] for k,v in query.items()}
            result = dashboard14.detail(c,event,**filters)
            _decorate([result["card"]],_queue(c))
            return dict(result,meta=_meta(c,event),production=_state(c,event))
        if bits[4]=="production":
            return _state(c,event)
    raise LookupError()


def _verify(c,event,data):
    row = c.execute("""SELECT r.id AS content_id, s.id AS snapshot_id, e.id AS evidence_id
        FROM hotspot_event_member m JOIN raw_content r ON r.id=m.content
        JOIN metric_snapshot s ON s.content=r.id AND s.at=r.last_seen
        JOIN source_evidence e ON e.id=s.evidence
        JOIN collection_status cs ON cs.task=e.task AND cs.evidence=e.id AND cs.status IN ('success','partial')
        WHERE m.event=? AND r.id=? AND s.id=? AND e.id=?""",
        (event,data.get("content_id"), data.get("snapshot_id"), data.get("evidence_id"))).fetchone()
    if not row:
        raise ValueError("证据与此热点的当前来源快照不匹配，请刷新后核实")
    c.execute("""UPDATE dashboard_event_meta SET verified_at=?,verified_content_id=?,
                 verified_snapshot_id=?,verified_evidence_id=? WHERE event_id=?""",(stamp(),*row,event))


def _merge(c,event,other):
    if not isinstance(other,str) or other == event:
        raise ValueError("请选择另一条热点")
    anchors = dict(c.execute("SELECT id,anchor FROM hotspot_event WHERE id IN (?,?)",(event,other)))
    if len(anchors)!=2:
        raise LookupError()
    previous = [_meta(c,key) for key in (event,other)]
    events.decision(c,"merge",anchors[event],anchors[other])
    events.rebuild(c,config(c))
    target = c.execute("SELECT event FROM hotspot_event_member WHERE content=?",(anchors[event],)).fetchone()[0]
    if c.execute("SELECT event FROM hotspot_event_member WHERE content=?",(anchors[other],)).fetchone()[0] != target:
        raise ValueError("已有拆分决定阻止此次合并")
    notes = "\n".join(dict.fromkeys(m["note"] for m in previous if m["note"]))
    c.execute("DELETE FROM dashboard_event_meta WHERE event_id IN (?,?)",(event,other))
    c.execute("INSERT INTO dashboard_event_meta(event_id,favorite,note) VALUES(?,?,?)",
              (target,any(m["favorite"] for m in previous),notes))
    return {"event_id":target,"merged":True}


def write(store,method,path,data,role):
    progress.declare('dashboard', '看板数据处理', ['校验任务与数据版本', '采集与计算', '汇总入库'])
    progress.advance(0, 15)
    bits = path.strip("/").split("/")
    if role not in ("editor","admin"):
        raise PermissionError("此操作需要内容运营权限")
    if method=='POST' and path=='/api/dashboard/collect-douyin-three-way':
        from . import douyin_three_way
        if data.get('action','create')=='create':
            return douyin_three_way.create(store,data)
        if data.get('action')=='approve_run' and set(data)=={'action','id'}:
            return douyin_three_way.run(store,data['id'],role)
        raise ValueError('请选择创建批次或批准执行')
    if method=="POST" and len(bits)==5 and bits[2]=="video-tasks" and bits[4]=="run":
        from . import video_collection
        if role!="admin":
            raise PermissionError("仅管理员可以执行已审批的视频采集任务")
        if data:
            raise ValueError("执行时不能修改已审批的采集参数")
        return video_collection.run_approved(store,bits[3])
    if method == "POST" and path == "/api/dashboard/collect-videos":
        from . import jobs, video_collection, video_scope
        if set(data) - {"view","platform","sort"} or data.get("view") not in video_scope.SCOPES:
            raise ValueError("请选择视频采集范围")
        progress.advance(1, 55, "采集哔哩哔哩前 20 视频")
        if set(data) == {"view"}:  # Existing clients request only the free Bilibili feed.
            return jobs.run_free(store, "collect", {"platform":"bilibili","scope":"hot","video_scope":data["view"]})
        return video_collection.collect(store,data["view"],data.get("platform","bilibili"),data.get("sort","heat"))
    try:
        with store.tx() as c:
            if bits[2:3] == ["presets"]:
                if len(bits)==4 and method=="DELETE":
                    if not c.execute("DELETE FROM dashboard_filter_preset WHERE id=?",(bits[3],)).rowcount:
                        raise LookupError()
                    return {"deleted":True}
                if len(bits)!=3 or method!="POST":
                    raise LookupError()
                name,filters = data.get("name"),data.get("filters")
                if not isinstance(name,str) or not 1 <= len(name.strip()) <= 60:
                    raise ValueError("方案名称须为 1 至 60 字")
                if not isinstance(filters,dict) or filters.keys()-FILTERS or any(not isinstance(v,(str,int,float)) for v in filters.values()):
                    raise ValueError("无效的筛选方案")
                dashboard14.list_view(c,filters)
                key=uid()
                c.execute("INSERT INTO dashboard_filter_preset VALUES(?,?,?,?)",(key,name.strip(),pack(filters),stamp()))
                return {"id":key,"name":name.strip(),"filters":filters}
            if len(bits)!=5 or bits[2]!="events" or method!="POST":
                raise LookupError()
            event,action = bits[3:]
            if action=="production":
                return _state(c,event,dashboard_production.apply(c,event,data,role))
            if not c.execute("SELECT 1 FROM hotspot_event WHERE id=?",(event,)).fetchone():
                raise LookupError()
            if action=="merge":
                if role!="admin":
                    raise PermissionError("合并热点需要管理员权限")
                return _merge(c,event,data.get("other_event_id"))
            c.execute("INSERT OR IGNORE INTO dashboard_event_meta(event_id) VALUES(?)",(event,))
            if action=="favorite" and type(data.get("enabled")) is bool:
                c.execute("UPDATE dashboard_event_meta SET favorite=? WHERE event_id=?",(data["enabled"],event))
            elif action=="note" and isinstance(data.get("note"),str) and len(data["note"])<=4000:
                c.execute("UPDATE dashboard_event_meta SET note=? WHERE event_id=?",(data["note"],event))
            elif action=="verify":
                _verify(c,event,data)
            else:
                raise ValueError("无效的热点操作或参数")
            return _meta(c,event)
    except ValueError as err:
        if (len(bits)==5 and bits[2]=="events" and bits[4]=="production"
                and isinstance(data.get("action"),str) and data["action"] in dashboard_production.FIELDS):
            with store.tx() as c:
                if c.execute("SELECT 1 FROM hotspot_event WHERE id=?", (bits[3],)).fetchone():
                    ids=[data[k] for k in ("topic_id","script_id","storyboard_id","prompt_id") if k in data]
                    target=ids[0] if ids and isinstance(ids[0],str) and len(ids[0])<=128 else None
                    c.execute("INSERT INTO dashboard_action_failure(event_id,action,message,at,target_id) VALUES(?,?,?,?,?)",
                              (bits[3],data["action"],str(err)[:200],stamp(),target))
        raise
