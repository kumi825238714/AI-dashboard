"""Source-bound creative briefs. No inference calls, uploads or automatic approvals."""
import json
import math
from copy import deepcopy
from datetime import datetime
from urllib.parse import urlsplit
from . import dashboard_production as production, video_structures, reference_boxes, short_script, competitors
from .ops_common import text, paged, number
from .store import digest, pack, stamp, uid, config

SCHEMA="""
CREATE TABLE IF NOT EXISTS ops_brief(
 id TEXT PRIMARY KEY, body TEXT NOT NULL, created_at REAL NOT NULL, applied_version INTEGER
);
CREATE TABLE IF NOT EXISTS ops_original_project(
 id TEXT PRIMARY KEY, title TEXT NOT NULL, status TEXT NOT NULL
 CHECK(status IN ('draft','scripting','review','producing','published','archived')),
 target_platform TEXT NOT NULL, duration_seconds INTEGER NOT NULL CHECK(duration_seconds BETWEEN 5 AND 120),
 event_id TEXT, script_version INTEGER NOT NULL DEFAULT 0, revision INTEGER NOT NULL,
 body TEXT NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS ops_original_project_version(
 project_id TEXT NOT NULL REFERENCES ops_original_project(id), kind TEXT NOT NULL,
 version INTEGER NOT NULL, body TEXT NOT NULL, created_at REAL NOT NULL,
 PRIMARY KEY(project_id,kind,version)
);
CREATE TABLE IF NOT EXISTS ops_original_project_audit(
 project_id TEXT NOT NULL REFERENCES ops_original_project(id), revision INTEGER NOT NULL,
 action TEXT NOT NULL, role TEXT NOT NULL, body TEXT NOT NULL, at REAL NOT NULL,
 PRIMARY KEY(project_id,revision)
);
CREATE TABLE IF NOT EXISTS ops_original_project_request(
 request_id TEXT PRIMARY KEY, input_hash TEXT NOT NULL, result TEXT NOT NULL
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
    projects=[_summary(json.loads(r["body"])) for r in c.execute(
        "SELECT body FROM ops_original_project ORDER BY updated_at DESC,id")]
    project=_detail(c,query["project_id"]) if query.get("project_id") else None
    courses=[dict(r) for r in c.execute("SELECT id,title FROM dashboard_course WHERE active=1 ORDER BY title")] if _table(c,"dashboard_course") else []
    return paged(briefs,query,topics=topics,reports=reports,samples=samples,boxes=reference_boxes.list_boxes(c),
                 projects=projects,project=project,courses=courses,project_statuses=STATUSES)


def write(c,page,data,role):
    if role not in ("admin","editor") or page!="fusion":
        raise PermissionError("仅运营人员可保存融合方案")
    action=data.get("action")
    if action in PROJECT_ACTIONS:
        return _project_write(c,data,role)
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


# Original projects intentionally never call production.apply. Events, reference boxes
# and reports are read-only inputs; every downstream asset belongs to this project.
STATUSES={"draft":"草稿构思","scripting":"脚本打磨","review":"待审核",
          "producing":"排产制作中","published":"已发布复盘","archived":"已归档"}
DELIVERY_MODES={"seedance":"Seedance","jianying":"剪映","live_action":"真人拍摄","all":"全部交付"}
PROJECT_ACTIONS={"create_project","update_project","bind_references","refresh_project_references",
                 "compose_project","save_project_script","review_project_storyboard",
                 "build_project_delivery","record_project_publish","clone_recipe"}
SPEC_FIELDS={"title","target_platform","duration_seconds","target_audience","content_genre",
             "business_goal","delivery_mode","idea","course_id"}
CONTINUITY={"character":"本团队讲师，人物身份与外观保持一致", "wardrobe":"同一套无第三方标识的服装",
            "scene":"自有演示台与录屏环境", "lighting":"固定柔和主光，统一白平衡",
            "motion_direction":"主体运动与镜头方向保持一致"}
SHOT_FIELDS=("role","visual","action","narration","subtitle","sound","transition","material_source")
PROJECT_FIELDS={
    "create_project":SPEC_FIELDS|{"event_id","topic_id","references","report_id","motion_id"},
    "update_project":SPEC_FIELDS|{"continuity","status"},
    "clone_recipe":{"title","idea","event_id","topic_id","references"},
    "bind_references":{"references","report_id","motion_id","clear_references"},
    "refresh_project_references":set(),"compose_project":{"references","report_id","motion_id"},
    "save_project_script":{"shots","base_version"},
    "review_project_storyboard":{"decision","shots","script_version","storyboard_version","note"},
    "build_project_delivery":set(),
    "record_project_publish":{"script_version","platform","url","observed_at","provenance","metrics"},
}


def _table(c,name):
    return bool(c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(name,)).fetchone())


def _project(c,key):
    row=c.execute("SELECT body FROM ops_original_project WHERE id=?",(text(key,"项目 ID"),)).fetchone()
    if not row:
        raise LookupError("原创视频项目不存在")
    return json.loads(row["body"])


def _summary(p):
    return {k:p.get(k) for k in ("id","title","status","target_platform","duration_seconds","event_id",
                                "topic_id","references","script_version","recipe_version","revision","updated_at")}


def _versions(c,p,kind):
    return [json.loads(r["body"]) for r in c.execute("""SELECT body FROM ops_original_project_version
        WHERE project_id=? AND kind=? ORDER BY version DESC""",(p["id"],kind))]


def _latest(c,p,kind):
    row=c.execute("""SELECT body FROM ops_original_project_version WHERE project_id=? AND kind=?
                     ORDER BY version DESC LIMIT 1""",(p["id"],kind)).fetchone()
    return json.loads(row["body"]) if row else None


def _detail(c,key):
    p=_project(c,key)
    p["history"]={kind:_versions(c,p,kind) for kind in ("recipe","brief","script","storyboard","delivery","publish")}
    for kind in ("brief","script","storyboard","delivery"):
        p[kind]=p["history"][kind][0] if p["history"][kind] else None
        if p[kind]:
            p[kind]["current"]=p[kind]["recipe_version"]==p["recipe_version"]
            if kind in ("storyboard","delivery"):
                p[kind]["current"] &= p[kind]["script_version"]==p["script_version"]
            if kind=="delivery":
                p[kind]["current"] &= bool(p["storyboard"] and p["storyboard"]["status"]=="approved" and
                    p[kind]["storyboard_version"]==p["storyboard"]["version"])
    p["audit"]=[dict(r) for r in c.execute("""SELECT revision,action,role,at FROM ops_original_project_audit
                                             WHERE project_id=? ORDER BY revision DESC""",(key,))]
    return p


def _asset(c,p,kind,body):
    row=c.execute("SELECT COALESCE(MAX(version),0)+1 FROM ops_original_project_version WHERE project_id=? AND kind=?",
                  (p["id"],kind)).fetchone()
    result=dict(deepcopy(body),version=row[0],created_at=stamp())
    c.execute("INSERT INTO ops_original_project_version VALUES(?,?,?,?,?)",
              (p["id"],kind,result["version"],pack(result),result["created_at"]))
    return result


def _persist(c,p,action,role):
    p["revision"]+=1
    p["updated_at"]=stamp()
    c.execute("""UPDATE ops_original_project SET title=?,status=?,target_platform=?,duration_seconds=?,
        event_id=?,script_version=?,revision=?,body=?,updated_at=? WHERE id=?""",
        (p["title"],p["status"],p["target_platform"],p["duration_seconds"],p["event_id"],
         p["script_version"],p["revision"],pack(p),p["updated_at"],p["id"]))
    c.execute("INSERT INTO ops_original_project_audit VALUES(?,?,?,?,?,?)",
              (p["id"],p["revision"],action,role,pack(p),p["updated_at"]))
    return _summary(p)


def _course(c,key):
    if key in (None,""):
        return None
    row=c.execute("SELECT * FROM dashboard_course WHERE id=? AND active=1",(text(key,"关联课程"),)).fetchone() if _table(c,"dashboard_course") else None
    if not row:
        raise ValueError("关联课程不存在或已停用")
    return dict(row)|{"keywords":json.loads(row["keywords"])}


def _spec(c,data,base=None):
    p=dict(base or {})
    defaults=dict(target_platform="douyin",duration_seconds=15,target_audience="AI 技能学习者",
                  content_genre="教学口播",business_goal="知识分享",delivery_mode="all",course_id=None)
    for key in SPEC_FIELDS:
        value=data.get(key,p.get(key,defaults.get(key)))
        if key=="duration_seconds":
            value=number(value,"目标时长",5,120)
        elif key=="course_id":
            course=_course(c,value)
            value=course["id"] if course else None
            p["course"]=course
        else:
            value=text(value,key,1000 if key=="idea" else 160)
        p[key]=value
    if p["target_platform"] not in short_script.PLATFORM_LABEL:
        raise ValueError("目标平台无效")
    if p["content_genre"] not in short_script.TYPES:
        raise ValueError("内容体裁无效")
    if p["delivery_mode"] not in DELIVERY_MODES:
        raise ValueError("交付方式无效")
    return p


def _origin(c,data):
    event=data.get("event_id") or None
    topic=data.get("topic_id") or None
    if topic and not event:
        raise ValueError("选题须同时提供所属热点")
    if not event:
        return dict(event_id=None,topic_id=None,origin=None)
    state=production.event_state(c,text(event,"热点"),include_topic_inputs=False)
    selected=next((t for t in state["topics"] if t["id"]==topic),None) if topic else None
    if topic and (not selected or not selected["current"] or selected["state"]=="rejected"):
        raise ValueError("请选择该热点的当前有效选题")
    origin=deepcopy(selected) if selected else production._card(c,event)
    return dict(event_id=event,topic_id=topic,origin=dict(origin,source_hash=digest(origin),frozen_at=stamp()))


def _freeze(c,choices):
    result=reference_boxes.select(c,choices)
    return {key:dict(deepcopy(value),source_hash=digest(value),frozen_at=stamp()) for key,value in result.items()}


def _auxiliary(c,p,data):
    if "report_id" in data:
        previous=p.get("report")
        p["report"]=None
        if data["report_id"]:
            report=video_structures.get_report(c,text(data["report_id"],"结构报告"))
            fingerprint=digest(report)
            p["report"]=previous if previous and previous["source_hash"]==fingerprint else dict(report,source_hash=fingerprint,frozen_at=stamp())
    if "motion_id" in data:
        previous=p.get("motion")
        p["motion"]=None
        if data["motion_id"]:
            row=c.execute("SELECT * FROM ops_optics WHERE id=?",(text(data["motion_id"],"动效样本"),)).fetchone()
            if not row:
                raise ValueError("缺少动效实测依据")
            sample=dict(row)
            fingerprint=digest(sample)
            p["motion"]=previous if previous and previous["source_hash"]==fingerprint else dict(motion_rule(row),sample=sample,source_hash=fingerprint,frozen_at=stamp())


def _continuity(ref):
    settings=deepcopy(CONTINUITY)
    if not ref:
        return settings
    extracted=ref.get("extracted") or {}
    # Explicitly labelled recommendations: observations never become claims about
    # an unseen person/scene. Unknown extraction formats remain in the frozen card.
    mapping={"character":("character","person","人物"),"wardrobe":("wardrobe","clothing","服装"),
             "scene":("scene","setting","场景"),"lighting":("lighting","light","光线"),
             "motion_direction":("motion_direction","movement","运动方向")}
    if isinstance(extracted,dict):
        nested=extracted.get("continuity")
        values=nested if isinstance(nested,dict) and set(nested)&set(CONTINUITY) else extracted
        for field,aliases in mapping.items():
            value=next((_observation_text(values[k]) for k in aliases if _observation_text(values.get(k))),None)
            if value:
                settings[field]="原创改编设定："+value[:500]
        continuity=_observation_text(nested)
        if continuity:
            for field in ("character","wardrobe","scene"):
                settings[field]+="；借鉴连续性观察后用自有素材重设："+continuity[:200]
        layout=_observation_text(extracted.get("frame_layout"))
        if layout:
            settings["scene"]+="；自有构图参考："+layout[:200]
    advice=ref.get("advice") or ref.get("summary")
    if isinstance(advice,str) and advice:
        settings["scene"]+="；构图参考建议："+advice[:300]
    return settings


def _observation_text(value):
    if isinstance(value,str):
        return value.strip()
    if isinstance(value,dict) and value.get("status")=="observed" and isinstance(value.get("value"),str):
        return value["value"].strip()
    return None


def _recipe(c,p):
    body={k:deepcopy(p.get(k)) for k in (*sorted(SPEC_FIELDS),"course","references","report","motion","continuity","origin")}
    latest=_latest(c,p,"recipe")
    fingerprint=digest(body)
    if latest and latest["input_hash"]==fingerprint:
        return False
    saved=_asset(c,p,"recipe",dict(body,input_hash=fingerprint))
    p["recipe_version"]=saved["version"]
    p["status"]="draft"
    return True


def _new(c,data,role,source=None):
    p=_spec(c,data,source)
    p.update(_origin(c,data))
    p.update(id=uid(),status="draft",script_version=0,recipe_version=0,revision=0,
             references={},report=None,motion=None,created_at=stamp(),updated_at=stamp())
    if source:
        p.update(references={k:deepcopy(v) for k,v in source["references"].items() if k!="hotspot"},
                 report=deepcopy(source.get("report")),motion=deepcopy(source.get("motion")),
                 continuity=deepcopy(source["continuity"]),cloned_from=source["id"])
        if set(data.get("references",{}))-{"hotspot"}:
            raise ValueError("复制配方时仅替换热点参考；结构、动效和视觉风格保持冻结")
    p["references"].update(_freeze(c,data.get("references",{})))
    if not source:
        p["continuity"]=_continuity(p["references"].get("style"))
        _auxiliary(c,p,data)
    c.execute("INSERT INTO ops_original_project VALUES(?,?,?,?,?,?,?,?,?,?,?)",
              (p["id"],p["title"],p["status"],p["target_platform"],p["duration_seconds"],p["event_id"],
               0,0,pack(p),p["created_at"],p["updated_at"]))
    _recipe(c,p)
    return _persist(c,p,"clone_recipe" if source else "create_project",role)


def _compose_project(c,p):
    refs=p["references"]
    facts=[]
    if p.get("origin"):
        origin=p["origin"]
        facts.append(dict(title=origin.get("title"),source=origin.get("source") or origin.get("sources"),
                          source_hash=origin["source_hash"],scope="公开来源标题与登记信息，内容主张待核对"))
    if refs.get("hotspot"):
        item=refs["hotspot"]
        facts.append(dict(title=item.get("title"),url=item.get("original_url"),source_hash=item["source_hash"],
                          snapshot_id=item.get("snapshot_id"),summary=item.get("summary"),
                          extracted=item.get("extracted"),evidence=item.get("evidence"),
                          scope="仅保留公开来源与观察依据，不将热度或标题作为已证实结论"))
    borrowed={k:dict(source_hash=v["source_hash"],summary=v.get("summary"),advice=v.get("advice"),
                    extracted=v.get("extracted"),clip_start_sec=v.get("clip_start_sec"),clip_end_sec=v.get("clip_end_sec"),
                    evidence=v.get("evidence"),status=v.get("status")) for k,v in refs.items() if k!="hotspot"}
    outline=["提出自有场景中的问题","自制画面展示操作与对照","核验结果并说明适用条件"]
    report=p.get("report") or {}
    matched=next((t for t in report.get("templates",[]) if t.get("matched") and t.get("key") in video_structures.TEMPLATES),None)
    if matched:
        outline=list(video_structures.TEMPLATES[matched["key"]][2])
    applications={}
    for key in ("structure","motion","style"):
        item=refs.get(key,{})
        extracted=item.get("extracted") if isinstance(item.get("extracted"),dict) else {}
        dims={"structure":("hook_first_3s","narrative_stages","ending_interaction"),
              "motion":("emphasis_timing","camera_composition"),"style":("frame_layout","palette","lighting")}[key]
        observations=[_observation_text(extracted.get(k)) for k in dims]
        applications[key]=dict(adaptation=item.get("advice") or {
            "structure":"借鉴提问、演示与验证的组织关系，用原创台词重新讲述。",
            "motion":"在自有画面的关键操作处单次强调，参考卡点需按新时间轴重定。",
            "style":"用自有人物、服装与场景延续构图和光线规律。"}[key],
            observations=[v for v in observations if v],source_hash=item.get("source_hash"))
    body=dict(recipe_version=p["recipe_version"],generator="local_rules",model=None,
              public_facts=facts,borrowed_techniques=borrowed,report=p.get("report"),motion=p.get("motion"),
              original_design=dict(idea=p["idea"],audience=p["target_audience"],goal=p["business_goal"],
                                   course=p.get("course"),outline=outline,reference_applications=applications),
              continuity=p["continuity"],references=refs,
              brief=f"面向{p['target_audience']}，以「{p['idea']}」制作{p['duration_seconds']}秒{p['content_genre']}；目标：{p['business_goal']}。公开事实、参考手法和原创演示分开核对。",
              limitations=["本地规则初稿，未调用生成模型；需人工完善具体表达与核验来源。"])
    old=_latest(c,p,"brief")
    if old and old["recipe_version"]==p["recipe_version"]:
        return old
    return _asset(c,p,"brief",body)


def _initial_shots(p,brief,policy):
    shots=[]
    spans=short_script.spans(p["duration_seconds"])
    for i,(role,start,end) in enumerate(spans):
        candidates=(["同样输入，结果一样吗？","结果一样吗？","看对照。"] if i==0 else
                    [f"用{p['idea']}，对照操作前后的结果。","固定同一组输入，演示操作后再核对结果。","固定输入再演示。","做一次。"])
        if i==len(spans)-1 and i>0:
            candidates=["对照验收条件，核对结果与适用范围。","对照结果再判断。","核对。"]
        narration=next((line for line in candidates if short_script.estimate(line,policy)["comfortable_ms"]<=end-start-policy["reserve_ms"]),"")
        applications=brief["original_design"].get("reference_applications",{})
        shots.append(dict(shot_id=f"s{i+1}",start_ms=start,end_ms=end,role=role,
            visual=f"自有场景「{p['idea']}」：{brief['original_design']['outline'][min(i,2)]}",
            action="讲师指向当前步骤，展示自制对照卡或自有录屏",narration=narration,
            subtitle="问题" if i==0 else "对照验证",sound="自有口播，音量保持一致",transition="切换自制图卡",
            material_source="自有演示画面，待准备"))
        if p["content_genre"]=="工具演示":
            shots[-1]["visual"]+="；讲师与自有录屏同屏，标出当前操作位置"
        if applications.get("motion"):
            shots[-1]["transition"]=applications["motion"]["adaptation"][:1000]
    return shots


def _shots(raw,duration,policy):
    if not isinstance(raw,list) or not 1<=len(raw)<=120:
        raise ValueError("逐镜脚本须包含 1 至 120 镜")
    shots=[]
    edge=0
    for i,s in enumerate(raw):
        if not isinstance(s,dict) or set(s)-set(SHOT_FIELDS)-{"shot_id","start_ms","end_ms","timing"}:
            raise ValueError("逐镜脚本包含无效字段")
        if any(k in s and not isinstance(s[k],str) for k in SHOT_FIELDS):
            raise ValueError("镜头文字字段须为文本，未知内容请留空")
        shot={k:text(s.get(k),k,3000 if k in ("visual","narration") else 1000) if s.get(k) else "" for k in SHOT_FIELDS}
        if not shot["role"] or not shot["visual"]:
            raise ValueError("每镜须填写角色功能与画面要求")
        shot.update(shot_id=text(s.get("shot_id",f"s{i+1}"),"镜头 ID",80),
                    start_ms=number(s.get("start_ms"),"镜头起点",0,duration*1000),
                    end_ms=number(s.get("end_ms"),"镜头终点",1,duration*1000))
        if shot["start_ms"]!=edge or shot["end_ms"]<=edge:
            raise ValueError("镜头时间须从 0 连续衔接，不得重叠或留空")
        edge=shot["end_ms"]
        budget=edge-shot["start_ms"]-(policy["reserve_ms"] if shot["narration"] else 0)
        timing=short_script.estimate(shot["narration"],policy)
        if timing["fast_ms"]>budget:
            raise ValueError(f"第 {i+1} 镜口播超出镜头预算：最快估算 {timing['fast_ms']} 毫秒，可用 {max(0,budget)} 毫秒")
        shot["timing"]=dict(timing,budget_ms=budget,comfortable=timing["comfortable_ms"]<=budget,
                            method="estimate",measured=False)
        shots.append(shot)
    if edge!=duration*1000 or len({s["shot_id"] for s in shots})!=len(shots):
        raise ValueError("镜头总时长须等于项目时长，镜头 ID 不得重复")
    return shots


def _script(c,p,data):
    brief=_latest(c,p,"brief")
    if not brief or brief["recipe_version"]!=p["recipe_version"]:
        raise ValueError("请先生成当前配方的融合方案")
    if "base_version" in data and number(data["base_version"],"脚本基线版本")!=p["script_version"]:
        raise ValueError("脚本已更新，请刷新后编辑")
    policy=config(c)["script_timing"]
    shots=_shots(data["shots"] if "shots" in data else _initial_shots(p,brief,policy),p["duration_seconds"],policy)
    asset=_asset(c,p,"script",dict(recipe_version=p["recipe_version"],brief_version=brief["version"],
        duration_seconds=p["duration_seconds"],target_platform=p["target_platform"],shots=shots,
        timing_policy=policy,timing_scope="口播规划估算，非录音实测",continuity=p["continuity"]))
    p["script_version"]=asset["version"]
    p["status"]="scripting"


def _current_script(c,p):
    script=_latest(c,p,"script")
    if not script or script["recipe_version"]!=p["recipe_version"]:
        raise ValueError("请保存当前配方的逐镜脚本")
    return script


def _review(c,p,data,role):
    decision=data.get("decision","build")
    if decision not in ("build","save","approve","reject"):
        raise ValueError("分镜操作无效")
    if decision in ("approve","reject") and role!="admin":
        raise PermissionError("仅管理员可审核分镜")
    script=_current_script(c,p)
    if "script_version" in data and number(data["script_version"],"脚本版本",1)!=script["version"]:
        raise ValueError("脚本版本已变化，请刷新分镜")
    board=_latest(c,p,"storyboard")
    if "storyboard_version" in data and number(data["storyboard_version"],"分镜版本",0)!=(board or {}).get("version",0):
        raise ValueError("分镜版本已变化，请重新审核")
    if decision in ("approve","reject"):
        if "shots" in data:
            raise ValueError("请先保存分镜修订，再单独执行审核")
        if not board or board["script_version"]!=script["version"] or board["recipe_version"]!=p["recipe_version"] or board["status"]!="pending":
            raise ValueError("请先建立或修订当前脚本的待审核分镜")
        body={k:v for k,v in board.items() if k not in ("version","created_at")}
        body.update(status="approved" if decision=="approve" else "rejected",reviewer=role,
                    review_note=text(data.get("note"),"审核说明",1000),reviewed_at=stamp())
    else:
        shots=_shots(data.get("shots",script["shots"]),script["duration_seconds"],script["timing_policy"])
        # A board can refine visuals but cannot silently rewrite a frozen script's
        # timing or spoken/subtitle tracks. Script revisions go through save_script.
        keys=("shot_id","start_ms","end_ms","role","narration","subtitle")
        if [{k:s[k] for k in keys} for s in shots]!=[{k:s[k] for k in keys} for s in script["shots"]]:
            raise ValueError("分镜的时间轴、角色、口播与字幕须对应冻结脚本；请先保存脚本新版本")
        body=dict(recipe_version=p["recipe_version"],script_version=script["version"],shots=shots,
                  continuity=p["continuity"],status="pending",reviewer=None,review_note=None)
        if decision=="build" and board and all(board.get(k)==v for k,v in body.items()):
            return
    _asset(c,p,"storyboard",body)
    p["status"]="producing" if decision=="approve" else "scripting" if decision=="reject" else "review"


def _delivery(c,p):
    script=_current_script(c,p)
    board=_latest(c,p,"storyboard")
    if not board or board["status"]!="approved" or board["script_version"]!=script["version"] or board["recipe_version"]!=p["recipe_version"]:
        raise ValueError("须先由管理员审核通过当前脚本的分镜")
    old=_latest(c,p,"delivery")
    if old and old["storyboard_version"]==board["version"]:
        return old
    shots=board["shots"]
    continuity=board["continuity"]
    motion=p["references"].get("motion") or p.get("motion")
    jianying=[dict(shot_id=s["shot_id"],start_ms=s["start_ms"],end_ms=s["end_ms"],visual=s["visual"],
        recording_slot=s["material_source"] or f"自有素材槽位 {s['shot_id']}",
        overlay=dict(text=s["subtitle"],at_ms=s["start_ms"],reference=motion),
        voice=dict(text=s["narration"],track="配音",start_ms=s["start_ms"],end_ms=s["end_ms"]),
        subtitle=dict(text=s["narration"],track="字幕",start_ms=s["start_ms"],end_ms=s["end_ms"]),
        sound=s["sound"],transition=s["transition"]) for s in shots]
    seedance=dict(status="prompt_draft" if p["duration_seconds"]<=30 else "segmentation_required",
        duration_seconds=p["duration_seconds"],continuity=continuity,
        note="导演提示词草案，尚未提交或生成视频。" if p["duration_seconds"]<=30 else "超过 30 秒，需分段核对连续性，或使用剪映 / 真人拍摄。",
        shot_prompts=[dict(shot_id=s["shot_id"],start_ms=s["start_ms"],end_ms=s["end_ms"],
                          prompt=s["visual"]+"；"+s["action"],continuity=continuity) for s in shots],submitted=False)
    style=p["references"].get("style",{}).get("extracted") or {}
    palette=_observation_text(style.get("palette")) if isinstance(style,dict) else None
    live=[dict(shot_id=s["shot_id"],shot_size="中景讲师" if i==0 else "特写演示与中景讲师衔接",
               framing=s["visual"],lighting=continuity["lighting"],tone=palette or "沿用自有场景的统一色调",
               scene=continuity["scene"],action=s["action"],teleprompter=s["narration"],
               props=[s["material_source"] or "自制对照卡 / 自有录屏"],wardrobe=continuity["wardrobe"]) for i,s in enumerate(shots)]
    lines=[f"{p['title']} · 脚本 v{script['version']} · 分镜 v{board['version']}",seedance["note"],
           *[f"{k}：{v}" for k,v in continuity.items()]]
    for s in shots:
        lines.extend([f"{s['shot_id']} {s['start_ms']}–{s['end_ms']} ms | {s['role']}",
                      f"画面：{s['visual']}；动作：{s['action']}",f"口播：{s['narration']}；花字：{s['subtitle']}",
                      f"音效：{s['sound']}；转场：{s['transition']}；素材：{s['material_source']}"])
    return _asset(c,p,"delivery",dict(recipe_version=p["recipe_version"],script_version=script["version"],
        storyboard_version=board["version"],project_id=p["id"],title=p["title"],target_platform=p["target_platform"],
        seedance=seedance,jianying=dict(timeline=jianying),live_action=dict(shots=live),checklist="\n".join(lines),
        references=p["references"],provenance=dict(origin=p.get("origin"),course=p.get("course"))))


def _publish(c,p,data):
    version=number(data.get("script_version"),"发布脚本版本",1)
    script=next((s for s in _versions(c,p,"script") if s["version"]==version),None)
    if not script or not any(b["script_version"]==version and b["status"]=="approved" for b in _versions(c,p,"storyboard")):
        raise ValueError("请选择已有审核通过分镜的脚本版本")
    platform=data.get("platform",script["target_platform"])
    if platform!=script["target_platform"]:
        raise ValueError("发布平台须匹配该脚本版本的目标平台")
    link=text(data.get("url"),"发布链接",2048)
    parts=urlsplit(link)
    path=parts.path.rstrip("/").split("/")
    if platform=="douyin" and (len(path)<3 or path[-2]!="video"):
        raise ValueError("原创视频回执须使用视频作品链接")
    link=competitors._work_url(platform,path[-1],link,path[-2] if len(path)>1 else "")
    observed=data.get("observed_at")
    if isinstance(observed,str):
        try:
            parsed=datetime.fromisoformat(observed.replace("Z","+00:00"))
            if parsed.tzinfo is None:
                raise ValueError()
            observed=parsed.timestamp()
        except (ValueError,OverflowError):
            raise ValueError("观测时间须含时区或使用 Unix 秒时间戳") from None
    if type(observed) not in (int,float) or not math.isfinite(observed) or not 0<observed<=stamp():
        raise ValueError("观测时间无效或晚于当前时间")
    raw=data.get("metrics",{})
    counts=("views","likes","comments","favorites","shares","leads")
    rates=("retention_3s","completion_rate")
    if not isinstance(raw,dict) or set(raw)-set(counts+rates):
        raise ValueError("表现指标字段无效")
    metrics={}
    for k in counts+rates:
        value=raw.get(k)
        if value in (None,""):
            metrics[k]=None
        elif k in counts:
            metrics[k]=number(value,k)
        else:
            if type(value) not in (int,float) or not math.isfinite(value) or not 0<=value<=1:
                raise ValueError("留存率 / 完播率须在 0 至 1 之间，未知留空")
            metrics[k]=value
    body=dict(recipe_version=script["recipe_version"],script_version=version,platform=platform,url=link,
              observed_at=observed,provenance=text(data.get("provenance"),"数据出处",1000),metrics=metrics,
              verification="manual_receipt")
    fingerprint=digest(body)
    if not any(r.get("input_hash")==fingerprint for r in _versions(c,p,"publish")):
        _asset(c,p,"publish",dict(body,input_hash=fingerprint))
    p["status"]="published"


def _project_write(c,data,role):
    action=data["action"]
    if set(data)-PROJECT_FIELDS[action]-{"action","project_id","revision","request_id"}:
        raise ValueError("项目操作包含不支持的字段")
    if action=="review_project_storyboard" and data.get("decision") in ("approve","reject") and role!="admin":
        raise PermissionError("仅管理员可审核分镜")
    rid=data.get("request_id")
    request_hash=digest(data)
    if rid is not None:
        rid=text(rid,"请求 ID",160)
        found=c.execute("SELECT * FROM ops_original_project_request WHERE request_id=?",(rid,)).fetchone()
        if found:
            if found["input_hash"]!=request_hash:
                raise ValueError("请求 ID 已用于不同内容")
            return json.loads(found["result"])
    if action=="create_project":
        result=_new(c,data,role)
    else:
        p=_project(c,data.get("project_id"))
        if "revision" in data and number(data["revision"],"项目版本",1)!=p["revision"]:
            raise ValueError("项目已更新，请刷新后重试")
        if action=="clone_recipe":
            # Clone only production specifications; original identity, script,
            # origin and publish history never cross the sandbox boundary.
            base={k:deepcopy(p.get(k)) for k in SPEC_FIELDS|{"id","references","report","motion","continuity"}}
            result=_new(c,data,role,base)
        else:
            if p["status"]=="archived" and action!="update_project":
                raise ValueError("项目已归档，请先恢复草稿")
            if action=="update_project":
                new=_spec(c,data,p)
                p.update(new)
                if "continuity" in data:
                    value=data["continuity"]
                    if not isinstance(value,dict) or set(value)!=set(CONTINUITY):
                        raise ValueError("须填写人物、服装、场景、光线与运动方向五项连续性设定")
                    p["continuity"]={k:text(v,k,1000) for k,v in value.items()}
                _recipe(c,p)
                if "status" in data:
                    if data["status"] not in ("draft","archived"):
                        raise ValueError("制作、审核和发布状态由对应阶段操作推进")
                    p["status"]=data["status"]
            elif action in ("bind_references","refresh_project_references"):
                choices=data.get("references",{})
                clear=data.get("clear_references",[])
                if not isinstance(clear,list) or any(k not in reference_boxes.BOXES for k in clear):
                    raise ValueError("请按槽位选择要解除的参考")
                for key in clear:
                    p["references"].pop(key,None)
                    if key=="style":
                        p["continuity"]=_continuity(None)
                if action=="refresh_project_references":
                    choices={}
                    current=reference_boxes.list_boxes(c)
                    for k,v in p["references"].items():
                        row=next((r for r in current[k] if r["content_id"]==v["content_id"]),None)
                        if not row:
                            raise ValueError("参考已移除；原冻结快照仍保留，请重新选择后绑定")
                        choices[k]=row["id"]
                refs=_freeze(c,choices)
                for key,value in refs.items():
                    if p["references"].get(key,{}).get("source_hash")!=value["source_hash"]:
                        p["references"][key]=value
                        if key=="style":
                            p["continuity"]=_continuity(value)
                _auxiliary(c,p,data)
                _recipe(c,p)
            elif action=="compose_project":
                if "references" in data:
                    refs=_freeze(c,data["references"])
                    for key,value in refs.items():
                        if p["references"].get(key,{}).get("source_hash")!=value["source_hash"]:
                            p["references"][key]=value
                            if key=="style":
                                p["continuity"]=_continuity(value)
                _auxiliary(c,p,data)
                _recipe(c,p)
                _compose_project(c,p)
            elif action=="save_project_script":
                _script(c,p,data)
            elif action=="review_project_storyboard":
                _review(c,p,data,role)
            elif action=="build_project_delivery":
                _delivery(c,p)
                p["status"]="producing"
            elif action=="record_project_publish":
                _publish(c,p,data)
            result=_persist(c,p,action,role)
    if rid is not None:
        c.execute("INSERT INTO ops_original_project_request VALUES(?,?,?)",(rid,request_hash,pack(result)))
    return result
