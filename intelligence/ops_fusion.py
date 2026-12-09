"""Source-bound creative briefs. No inference calls, uploads or automatic approvals."""
import json
from . import dashboard_production as production, video_structures, reference_boxes
from .ops_common import text, paged, number
from .store import digest, pack, stamp

SCHEMA="""
CREATE TABLE IF NOT EXISTS ops_brief(
 id TEXT PRIMARY KEY, body TEXT NOT NULL, created_at REAL NOT NULL, applied_version INTEGER
);
""" + reference_boxes.SCHEMA


def motion_rule(row):
    data=json.loads(row["motion"])
    peak=max(data["timeline"],key=lambda x:x["value"])
    tip=("用原创图卡的单次切换突出结论，演示时保持背景稳定。" if peak["value"]>0 else
         "使用固定构图，靠逐层标注引导视线。")
    return dict(id=row["id"],title=row["title"],url=row["url"],value=peak["value"],
                ms=peak["ms"] if peak["value"] else None,tip=tip,scope=data["insights"][0])


def read(c,page,query,role):
    samples=[motion_rule(r) for r in c.execute("SELECT * FROM ops_optics ORDER BY created_at DESC")]
    if page=="motionRef":
        return paged([s for s in samples if query.get("q","").casefold() in s["title"].casefold()],query)
    topics=[{k:r.get(k) for k in ("id","version","event_id","title","core_point")}
            for r in production.queue(c)["topics"] if r["current"] and r["state"]!="rejected"]
    reports=[dict(r) for r in c.execute("""SELECT id,json_extract(payload,'$.title') title
                FROM video_structure_report ORDER BY created_at DESC""")]
    briefs=[dict(json.loads(r["body"]),id=r["id"],created_at=r["created_at"],applied_version=r["applied_version"])
            for r in c.execute("SELECT * FROM ops_brief ORDER BY created_at DESC")]
    return paged(briefs,query,topics=topics,reports=reports,samples=samples,boxes=reference_boxes.list_boxes(c))


def write(c,page,data,role):
    if role not in ("admin","editor") or page!="fusion":
        raise PermissionError("仅运营人员可保存融合方案")
    action=data.get("action")
    if action=="apply_script_template":
        from . import ops_script_library
        return ops_script_library.write(c,'scriptLibrary',dict(data,action='apply'),role)
    if action=="apply":
        bid=text(data.get("id"),"方案")
        row=c.execute("SELECT * FROM ops_brief WHERE id=?",(bid,)).fetchone()
        if not row:
            raise LookupError()
        body=json.loads(row["body"])
        if row["applied_version"] is not None:
            return {"id":bid,"version":row["applied_version"]}
        state=production.event_state(c,body["event_id"],include_topic_inputs=False)
        current=next((t for t in state["topics"] if t["id"]==body["topic_id"]),None)
        if not current or current["version"]!=body["version"] or current["state"]=="rejected":
            raise ValueError("选题已变更，请重新融合")
        result=production.apply(c,body["event_id"],dict(action="edit_topic",topic_id=body["topic_id"],
             revision=state["revision"],original_expression=body["brief"],request_id=bid),role)
        version=next(t["version"] for t in result["topics"] if t["id"]==body["topic_id"])
        c.execute("UPDATE ops_brief SET applied_version=? WHERE id=?",(version,bid))
        return {"id":bid,"version":version}
    if action!="compose":
        raise ValueError("不支持的操作")
    event=text(data.get("event_id"),"热点")
    state=production.event_state(c,event,include_topic_inputs=False)
    topic=next((r for r in state["topics"] if r["id"]==data.get("topic_id")),None)
    if not topic or not topic["current"] or topic["state"]=="rejected" or topic["version"]!=number(data.get("version"),"选题版本",1):
        raise ValueError("请选择当前有效的选题版本")
    point=text(topic.get("core_point") or topic.get("title"),"选题核心",300)
    idea=text(data.get("idea"),"原创场景",130)
    report=None
    motion=None
    outline="先给出具体问题，再用自制画面演示一个操作，最后请观众核对结果。"
    if data.get("report_id"):
        r=video_structures.get_report(c,text(data["report_id"],"结构参考"))
        match=next((t for t in r["templates"] if t.get("matched") and t.get("key") in video_structures.TEMPLATES),None)
        if match:
            outline="".join(video_structures.TEMPLATES[match["key"]][2])
        report=dict(id=r["id"],url=r["url"],title=r["title"],basis=match["label"] if match else "证据有限，使用通用教学结构")
    if data.get("motion_id"):
        r=c.execute("SELECT * FROM ops_optics WHERE id=?",(text(data["motion_id"],"动效参考"),)).fetchone()
        if not r:
            raise ValueError("缺少动效实测依据")
        motion=motion_rule(r)
    brief=f"围绕「{point}」，用自有场景「{idea}」演示。"+outline+(motion["tip"] if motion else "")
    references=reference_boxes.select(c,data.get("references",{}))
    brief+=reference_boxes.directions(references,800-len(brief))
    body=dict(event_id=event,topic_id=topic["id"],version=topic["version"],title=topic["title"],
              url=topic["source"]["url"],idea=idea,report=report,motion=motion,brief=text(brief,"创作方案",800))
    if references:
        body["references"]=references
    bid=digest(body)
    c.execute("INSERT OR IGNORE INTO ops_brief(id,body,created_at) VALUES(?,?,?)",(bid,pack(body),stamp()))
    return {"id":bid}
