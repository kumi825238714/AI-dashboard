"""Saved video references. Preserve provenance, with no media or rights transfer."""
from . import operation_progress as progress
import json
import math
import re

from .ai_scope import social_url
from .hotspot_video import card
from .ops_common import number, text, url
from .store import config, digest, keywords, pack, stamp

BOXES = {"hotspot": "热点", "motion": "动效", "structure": "视频结构", "style": "视觉风格"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS reference_box_item(
    box TEXT NOT NULL CHECK(box IN ('hotspot','motion','structure','style')),
    content_id TEXT NOT NULL REFERENCES raw_content(id),
    snapshot_id INTEGER NOT NULL REFERENCES metric_snapshot(id),
    id TEXT NOT NULL UNIQUE, saved_at REAL NOT NULL, body TEXT NOT NULL,
    PRIMARY KEY(box,content_id)
);
"""


def _item(row):
    return {"carrier_type":"video", "clip_start_sec":None, "clip_end_sec":None, "extracted":{},
            **json.loads(row["body"]), **{k:row[k] for k in
            ("id", "box", "content_id", "snapshot_id", "saved_at")}}


def list_boxes(c):
    boxes = {key: [] for key in BOXES}
    for row in c.execute("SELECT * FROM reference_box_item ORDER BY saved_at DESC,id"):
        boxes[row["box"]].append(_item(row))
    return boxes


def select(c, choices):
    """Freeze selected entries into the brief, independent of later box changes."""
    if not isinstance(choices, dict) or set(choices) - BOXES.keys():
        raise ValueError("请按参考框选择已保存的视频")
    result = {}
    for box, label in BOXES.items():
        if box not in choices:
            continue
        rid = text(choices[box], label + "参考 ID")
        row = c.execute("SELECT * FROM reference_box_item WHERE box=? AND id=?", (box, rid)).fetchone()
        if not row:
            raise ValueError(label + "参考已移除或更新，请重新选择")
        result[box] = _item(row)
    return result


def _video(c, cid, sid):
    # Use the latest *successful evidenced* observation, including after a failed refresh.
    now = stamp()
    row = c.execute("""
        SELECT r.platform,r.external_id,r.body,r.last_seen,s.raw,s.id snapshot_id,s.at observed_at,s.metrics,s.analysis,
               e.id evidence_id,e.sha256,e.collected_at,e.source_url
        FROM raw_content r JOIN metric_snapshot s ON s.content=r.id
        JOIN source_evidence e ON e.id=s.evidence AND e.platform=r.platform
        JOIN collection_status cs ON cs.task=e.task AND cs.evidence=e.id AND cs.platform=r.platform
        WHERE r.id=? AND cs.status IN ('success','partial') AND cs.count>0
          AND e.source_url IS NOT NULL AND s.at<=? AND e.collected_at<=?
        ORDER BY s.at DESC,s.id DESC
    """, (cid, now, now))
    row = next((r for r in row if re.fullmatch("[a-f0-9]{64}", r["sha256"] or "")), None)
    if not row or (sid is not None and row["snapshot_id"] != sid and row["observed_at"] == row["last_seen"]):
        raise ValueError("没有匹配的有效内容快照，请刷新后重试")
    body = json.loads(row["body"])
    if row["observed_at"] != row["last_seen"]:
        body = json.loads(row["analysis"]).get("source_content")
        if not body:
            from . import douyin, xiaohongshu, bilibili
            raw = json.loads(row["raw"])
            try:
                module = {"douyin":douyin,"xiaohongshu":xiaohongshu,"bilibili":bilibili}[row["platform"]]
                body = module._datax_row(raw, False, ()) if row["platform"] == "douyin" and raw.get("id") else module.normalize_record(raw)
            except (ValueError, TypeError, KeyError, AttributeError):
                body = {"external_id":row["external_id"],"content_type":None}
    platform, ext = row["platform"], row["external_id"]
    carrier = body.get("content_type") or "article"
    if (body.get("external_id") != ext or not re.fullmatch("[a-f0-9]{64}", row["sha256"] or "")):
        raise ValueError("仅支持来源可追溯的内容")
    video = card(cid, platform, ext, body, json.loads(row["metrics"]))
    if carrier == "video":
        if not social_url(platform, ext, "video"):
            raise ValueError("仅支持来源可追溯且可访问原始链接的视频")
    else:
        original = body.get("url") or body.get("original_url") or video['original_url']
        if platform == "webintel":
            from .articles import canonical
            video["original_url"] = canonical(original)
        else:
            video["original_url"] = url(original)
    return {**video, "carrier_type":carrier, "duration_seconds":body.get("duration_seconds"),
            **{k:row[k] for k in ("snapshot_id", "observed_at", "evidence_id", "collected_at", "sha256", "source_url")}}


def _analysis(c, cid):
    from .reference_watch import analysis
    return analysis(c, cid)


def _facts(c, box, video, analysis=None):
    dimensions = {"hotspot":("appeal",), "motion":("motion",),
                  "structure":("script","voice"), "style":("visual","lighting")}[box]
    if analysis is None:
        try:
            analysis = _analysis(c, video["content_id"]) if video["carrier_type"] == "video" else {}
        except LookupError:
            analysis = None
    if not analysis or any(analysis.get(k) != video[k] for k in ("content_id", "snapshot_id")):
        analysis = {}
    records = {d["key"]: d for d in analysis.get("dimensions", [])}
    options = [records[k] for k in dimensions if k in records]
    detail = max(options, key=lambda d:(d.get("status")=="verified" and bool(d.get("evidence")),
                                        d.get("status")=="inferred"), default={})
    status = detail.get("status", "missing")
    evidence = detail.get("evidence", [])
    observed = status == "verified" and bool(evidence)
    if status == "verified" and not observed:
        status = "missing"
    return {
        "status":"observed" if observed else "pending", "analysis_status":status,
        "summary":detail.get("summary"), "evidence":evidence, "analysis_version":analysis.get("version"),
        "advice":detail.get("advice"), "vision_state":analysis.get("vision",{}).get("state","idle"),
    }


def _exists(c, name):
    return bool(c.execute("SELECT 1 FROM sqlite_master WHERE name=?", (name,)).fetchone())


def _report(c, cid, sid, report_id=None):
    if not _exists(c, "video_structure_report"):
        return None
    row = c.execute("SELECT * FROM video_structure_report WHERE id=?", (report_id,)).fetchone() if report_id else c.execute(
        """SELECT * FROM video_structure_report WHERE content_id=? AND json_extract(payload,'$.snapshot_id')=?
           ORDER BY version DESC LIMIT 1""", (cid, sid)).fetchone()
    return {**json.loads(row["payload"]), "id":row["id"], "content_id":row["content_id"],
            "version":row["version"]} if row else None


def _template(c, data):
    """Template identity and text come only from persisted versions, never caller text."""
    if data.get("report_id"):
        rid = text(data["report_id"], "结构报告 ID")
        report = _report(c, None, None, rid)
        if not report:
            raise ValueError("结构拆解报告不存在，请先保存报告")
        cid, sid = report["content_id"], report.get("snapshot_id")
        template = {"carrier_type":"report", "report_id":rid, "report_version":report["version"],
                    "source_template":report}
    else:
        script_id = text(data.get("script_id"), "脚本 ID")
        version = number(data.get("script_version"), "脚本版本", 1)
        row = c.execute("SELECT * FROM script WHERE id=? AND version=?", (script_id, version)).fetchone()
        if not row:
            raise ValueError("没有对应的已保存脚本版本")
        draft = json.loads(c.execute("SELECT draft FROM production_draft_version WHERE task_id=? AND version=?",
                                    (script_id, version)).fetchone()[0])
        source = draft.get("source") or {}
        cid = row["content_id"] or ((source.get("source_ids") or [None])[0])
        sid = source.get("snapshot_id")
        template = {"carrier_type":"script", "script_id":script_id, "script_version":version,
                    "source_template":dict(row), "script_plan":draft}
    if not cid or data.get("content_id") not in (None, cid):
        raise ValueError("母版必须关联其真实源内容，不可替换来源")
    frozen = template["source_template"]
    if sid is None:
        # Older plain-text scripts predate explicit source pointers. Bind the last
        # observation available when that immutable version was actually saved.
        row=c.execute("SELECT id FROM metric_snapshot WHERE content=? AND at<=? ORDER BY at DESC,id DESC LIMIT 1",
                      (cid,frozen.get("saved_at") or frozen.get("created_at") or stamp())).fetchone()
        sid=row[0] if row else None
    historic=c.execute("""SELECT r.platform,r.external_id,s.id snapshot_id,s.at observed_at,s.metrics,e.id evidence_id,
        e.sha256,e.source_url,e.collected_at FROM metric_snapshot s JOIN raw_content r ON r.id=s.content
        JOIN source_evidence e ON e.id=s.evidence AND e.platform=r.platform
        JOIN collection_status cs ON cs.evidence=e.id AND cs.task=e.task AND cs.platform=r.platform
        WHERE s.id=? AND s.content=? AND s.at<=? AND e.collected_at<=?
        AND cs.status IN ('success','partial') AND cs.count>0""",(sid,cid,stamp(),stamp())).fetchone()
    if not historic or not re.fullmatch(r"[a-f0-9]{64}",historic["sha256"] or ""):
        raise ValueError("母版原始快照已不可核验")
    source={**card(cid,historic["platform"],historic["external_id"],{},json.loads(historic["metrics"])),
            **{key:historic[key] for key in ("snapshot_id","observed_at","evidence_id","sha256","source_url","collected_at")}}
    requested_sid=number(data["snapshot_id"],"快照 ID",1) if data.get("snapshot_id") is not None else None
    if requested_sid not in (None, source["snapshot_id"]):
        raise ValueError("母版与指定快照不匹配")
    source.update(title=frozen.get("title") or (frozen.get("text") or "脚本母版")[:80],
                  original_url=url(frozen.get("url") or frozen.get("source_url") or source["original_url"]),
                  duration_seconds=frozen.get("duration_seconds"), **template)
    if template["carrier_type"]=="report" and source["duration_seconds"] is None:
        duration=next((d for d in frozen.get("dimensions",[]) if d.get("key")=="duration" and d.get("evidence_ids")),{})
        match=re.fullmatch(r"([0-9]+(?:\.[0-9]+)?) 秒",str(duration.get("value")))
        if match:
            source["duration_seconds"]=float(match[1])
    return source


def _cover(c, video):
    if not _exists(c, "material_analysis"):
        return None
    row = c.execute("""SELECT * FROM material_analysis WHERE content=? AND observed_at=?
        AND kind='cover_design' AND version='cover-gray-v1' AND trim(provenance)<>''
        ORDER BY created DESC,id DESC LIMIT 1""", (video["content_id"],video["observed_at"])).fetchone()
    if not row:
        return None
    if not re.fullmatch(r"[a-f0-9]{64}", row["sha256"] or "") or row["created"]>stamp():
        return None
    try:
        if url(row["source_url"]).rstrip("/") != url(video["original_url"]).rstrip("/"):
            return None
    except ValueError:
        return None
    result = json.loads(row["result"])
    shades = result.get("quadrant_mean_luma_0_255")
    if not isinstance(shades,list) or len(shades)!=4 or any(type(n) not in (int,float) or not math.isfinite(n) or not 0<=n<=255 for n in shades):
        return None
    return {"material_id":row["id"], "sha256":row["sha256"], "source_version":row["version"],
            "observed_at":row["observed_at"], "quadrant_mean_luma_0_255":shades,
            "scope":"授权封面灰阶实测，仅描述明暗布局；不证明成片构图、配色或人物连续性。"}


def _observation(value=None, evidence=None, scope=None):
    valid = value not in (None, "", []) and bool(evidence)
    return {"status":"observed" if valid else "pending", "value":value if valid else None,
            "evidence":evidence if valid else [], "scope":scope}


def _beat_sheet(video, analysis, report):
    """Map only evidenced intervals; absent timing stays null, never a made-up grid."""
    risks = ["仅复用时间占比与递进关系，严禁照搬原片具体案例与口头禅",
             "钩子须由自有演示兑现，避免夸大承诺、伪造反转与空洞金句",
             "采样段落不等于真实切镜；12 节拍是检查清单，不强行补造缺失节拍"]
    vision = analysis.get('vision') or {}
    duration = video.get('duration_seconds') or vision.get('duration')
    source, intervals = None, []
    if video.get('carrier_type')=='script':
        source = 'script_plan'
        plan = video.get('script_plan') or {}
        duration = plan.get('duration_seconds') or duration
        for shot in plan.get('shots') or []:
            start,end = shot.get('start_ms'),shot.get('end_ms')
            if type(start) in (int,float) and type(end) in (int,float):
                intervals.append((start/1000,end/1000,shot.get('role') or shot.get('narration')))
    elif vision.get('state')=='success' and vision.get('id'):
        source = 'reference_watch'
        intervals = [(s.get('start'),s.get('end'),s.get('summary')) for s in vision.get('segments') or []]
    if not intervals and report:
        source = 'video_structure_report'
        evidence = {e.get('id'):e for e in report.get('evidence') or []}
        for d in report.get('dimensions') or []:
            if d.get('key') not in ('opening','narrative','knowledge','ending','interaction','acquisition') or not d.get('value'):
                continue
            for eid in d.get('evidence_ids') or []:
                if eid in evidence:
                    e = evidence[eid]
                    intervals.append((e.get('start',e.get('start_sec')),e.get('end',e.get('end_sec')),
                                      {'opening':'开场钩子','ending':'结尾互动','interaction':'互动召唤','acquisition':'结尾互动'}.get(d['key'],'')+str(d['value'])))
    beats = []
    for start,end,purpose in intervals:
        if not purpose:
            continue
        valid = all(type(t) in (int,float) and math.isfinite(t) for t in (start,end)) and 0<=start<end
        if valid and type(duration) in (int,float) and duration>0 and end>duration:
            continue
        purpose = str(purpose)
        if re.search(r'结尾|互动|召唤|关注|领取|评论|收尾',purpose):
            stage = '结尾互动召唤'
        elif re.search(r'结果|验证|反转|输出|效果',purpose):
            stage = '结果验证/反转'
        elif re.search(r'开场|开头|钩子',purpose) or valid and start<3:
            stage = '黄金3秒钩子'
        elif re.search(r'痛点|问题|好奇|困惑|为什么',purpose):
            stage = '痛点/好奇缺口'
        else:
            stage = '核心演示推进'
        beat = dict(stage=stage,start_sec=start if valid else None,end_sec=end if valid else None,
                    ratio=round((end-start)/duration,4) if valid and type(duration) in (int,float) and duration>0 else None,
                    purpose=purpose[:500])
        if beat not in beats:
            beats.append(beat)
    return dict(status='observed' if beats else 'pending',beats=beats,anti_slop_risks=risks,source_kind=source,
                scope='已保存脚本计划，未经成片测量。' if source=='script_plan' else
                '按已核验段落或报告证据归纳；占比只对应证据区间，缺失时间码保留 null，可能存在重叠。')


def _extract(c, box, video, analysis, report):
    """Every extracted observation retains its scope; missing measurements stay null."""
    records = {d["key"]:d for d in analysis.get("dimensions", [])}
    dims = {d["key"]:d for d in (report or {}).get("dimensions", [])}
    refs = {r["id"]:r for r in (report or {}).get("evidence", [])}
    def watch(key):
        d = records.get(key, {})
        return _observation(d.get("summary") if d.get("status")=="verified" else None, d.get("evidence"),
                            "全片拆解中的对应维度；仅使用已核验观察。")
    def reported(key):
        d = dims.get(key, {})
        return _observation(d.get("value"), [refs[i] for i in d.get("evidence_ids", []) if i in refs], d.get("reason"))
    def matching(key, pattern):
        d=watch(key)
        if d["value"] and not re.search(pattern, str(d["value"])):
            return _observation()
        return d
    def prefer(a,b):
        return a if a["status"]=="observed" else b
    compliance = {
        "hotspot":"只引用有来源的公开事实与真实用户问题；来源摘要仍需核查，不照搬原作者主观结论。",
        "structure":"借鉴叙事组织；脚本母版是创作计划，不等于成片或口播实测，不复制原文。",
        "motion":"只引用实测或全片观片证据；采样帧差不等于切镜频率，不凭标题推断画面。",
        "style":"只参考有证据的视觉规律；灰阶封面不证明主色调，自备有权使用的人物与场景素材。",
    }
    out = {"version":"reference-elements-v1", "compliance":compliance[box],
           "note_scope":"借鉴备注为人工输入，不充当客观观测证据。"}
    if box == "hotspot":
        from . import hotspots
        member = hotspots._member(c, video["content_id"], keywords(c), config(c), video['observed_at'])
        # Never attach failed-refresh text or evidence to a successful fallback snapshot.
        if member['ref']['snapshot_id'] != video['snapshot_id'] or member['ref'].get('title') != video['title']:
            member = dict(member, excerpt=None, questions=[], result={})
            member['ref'] = {k:video.get(k) for k in ('content_id','snapshot_id','evidence_id','source_url','original_url','observed_at','title')}
        proof = [member["ref"]]
        verified_questions=[]
        for q in member["questions"]:
            if c.execute("""SELECT 1 FROM metric_snapshot s JOIN source_evidence e ON e.id=s.evidence
                JOIN collection_status cs ON cs.evidence=e.id AND cs.task=e.task
                WHERE s.id=? AND s.content=? AND e.id=? AND cs.status IN ('success','partial') AND cs.count>0""",
                         (q["snapshot_id"],q["sample_content_id"],q["evidence_id"])).fetchone():
                verified_questions.append(q)
        result = member["result"]
        out.update(core_facts=_observation(member["excerpt"],proof,"来源记录摘要，未经独立事实核查；不代表认可作者结论。"),
                   controversy_or_contrast=prefer(matching("appeal",r"反差|争议|对比|矛盾"),
                       _observation(member["excerpt"] if re.search(r"反差|争议|对比|矛盾",member["excerpt"] or "") else None,
                                    proof,"仅为来源中的争议或对比线索；不采纳原作者结论。")),
                   learner_questions=verified_questions or None,
                   target_audience=_observation(result.get("audience"),proof,"规则分类提示，需人工确认目标受众。"),
                   course_direction=_observation(result.get("teaching_angle"),proof,"教培分类提示，不代表已有课程或课程承诺。"))
        out['buyer_modeling'] = dict(status='observed',verified_fact=member['excerpt'] or video.get('title'),
            buyer_pain='；'.join(q['question'] for q in verified_questions[:3]) or result.get('teaching_angle') or None,
            target_audience=result.get('audience'),
            contrast_angle=out['controversy_or_contrast']['value'] or '创作建议：从公开说法切入，以自有案例核验适用条件与实际限制。',
            compliance_redlines=['仅引用有来源与日期的公开事实，区分作者观点、学员原话和规则推断',
                                 '政策与补贴须核对官方原文、地区、日期与适用资格，不虚构金额，不承诺包过或必得补贴',
                                 '不夸大就业、收益或学习效果，不捏造学员焦虑、提问与成功案例'],
            evidence=proof,verified_questions=verified_questions,
            scope='verified_fact 为可追溯公开来源摘要，未经独立事实核查；买方痛点优先真实提问，分类方向与反差建议需人工确认。')
    elif box == "structure":
        out.update(hook_first_3s=prefer(reported("opening"),matching("script",r"开场|开头|钩子|前三秒")),
                   narrative_stages=prefer(reported("narrative"),watch("script")),
                   spoken_pacing=watch("voice"), ending_interaction=prefer(reported("ending"),matching("script",r"结尾|收尾|互动")),
                   lead_capture=reported("acquisition"), segment_timing=_observation())
        if video["carrier_type"] == "script":
            plan = video["script_plan"]
            shots = plan.get("shots") or []
            source=[{"script_id":video["script_id"],"script_version":video["script_version"],"snapshot_id":video["snapshot_id"]}]
            timing=[]
            duration=plan.get("duration_seconds")
            for shot in shots:
                start,end=shot.get("start_ms"),shot.get("end_ms")
                if type(start) in (int,float) and type(end) in (int,float) and 0<=start<end:
                    timing.append({"start_sec":start/1000,"end_sec":end/1000,"stage":shot.get("role"),
                                   "ratio":round((end-start)/1000/duration,4) if duration else None})
            scope="已保存脚本计划，未经成片或实际口播测量。"
            out["segment_timing"]=_observation(timing,source,scope)
            out["narrative_stages"]=_observation([s.get("role") for s in shots if s.get("role")],source,scope)
            for key,shot in (("hook_first_3s",shots[0] if shots else {}),("ending_interaction",shots[-1] if shots else {})):
                out[key]=_observation(shot.get("narration") or shot.get("role"),source,scope)
            out["spoken_pacing"]=_observation(plan.get("timing"),source,scope)
            if not shots and video["source_template"].get("text"):
                out["narrative_stages"]=_observation(video["source_template"]["text"].splitlines(),source,
                    "已保存纯文本母版的段落顺序；没有时间码，不能确定前三秒钩子或成片时长配比。")
        else:
            segments=analysis.get("vision",{}).get("segments") or []
            timing=[]
            duration=analysis.get("vision",{}).get("duration")
            for s in segments:
                if type(s.get("start")) in (int,float) and type(s.get("end")) in (int,float) and s["end"]>s["start"]:
                    timing.append({"start_sec":s["start"],"end_sec":s["end"],"summary":s.get("summary"),
                                   "ratio":round((s["end"]-s["start"])/duration,4) if duration else None})
            out["segment_timing"]=_observation(timing,[{"watch_id":analysis.get("vision",{}).get("id")}],
                "观片分段时长占比，不等于剪辑切点或叙事段落边界。")
    elif box == "motion":
        out.update(cut_frequency=prefer(reported("visual_frequency"),matching("motion",r"切点|频率|切镜|切换")), camera_composition=watch("motion"),
                   emphasis_timing=matching("motion",r"花字|高亮|强化|字幕"), optical_measurement=None)
        if _exists(c,"ops_optics"):
            from .ops_optics import VERSION
            row=c.execute("""SELECT * FROM ops_optics WHERE content_id=? AND snapshot_id=? AND version=? AND trim(source)<>''
                ORDER BY created_at DESC,rowid DESC LIMIT 1""",(video["content_id"],video["snapshot_id"],VERSION)).fetchone()
            if row:
                out["optical_measurement"]={"id":row["id"],"snapshot_id":row["snapshot_id"],"version":row["version"],
                                             **json.loads(row["motion"])}
    else:
        cover=_cover(c,video)
        out.update(frame_layout=prefer(matching("visual",r"构图|画幅|分屏|布局|竖屏|横屏|排版"),
                                      _observation(cover,[cover] if cover else [])),
                   palette=matching("visual",r"色调|配色|色彩|颜色"), lighting=watch("lighting"),
                   continuity=matching("visual",r"人物|场景|主体|服装"))
        out["director_parameters"]={"status":"suggestion", "purpose":"供 Seedance 一致性参数或真人拍摄、剪映规范映射",
            "character_reference":None,"scene_reference":None,
            "guidance":"用自有素材固定人物外观、服装、场景、画幅与灯光，生成或拍摄后逐镜核对；原片身份与场景不可直接照搬。"}
    if box in ('motion','style'):
        from . import reference_quant
        out['quant_'+box] = reference_quant.extraction(c,box,video)
    elif box=='structure':
        out['beat_sheet'] = _beat_sheet(video,analysis,report)
    return out


def directions(references, available):
    """Use only local analysis guidance. Keep source pointers if the topic is long."""
    defaults = {
        "hotspot":"用自己的案例检验受众问题。",
        "motion":"在关键操作处试做原创动效。",
        "structure":"用原创问题、演示和结果组织段落。",
        "style":"用自制图卡测试构图与配色。",
    }
    detailed, compact = [], []
    for box, item in references.items():
        prefix = f"{BOXES[box]}参考（快照 {item['snapshot_id']}）"
        prefix += "先核验原片。" if item["status"] == "pending" else "仅参考观测部分。"
        compact.append(prefix + defaults[box])
        detailed.append(prefix + (item["advice"] or defaults[box]))
    full = "".join(detailed)
    return full if len(full) <= available else "".join(compact)


def _note(value, label):
    if value is None or value == "":
        return None
    if isinstance(value, str):
        if len(value)>1000:
            raise ValueError(label + "最多 1000 字符")
        value = " ".join(value.split())
    return text(value, label, 1000)


def _clip(data, duration, carrier):
    start,end=data.get("clip_start_sec"),data.get("clip_end_sec")
    if start is None and end is None:
        return None,None
    if carrier not in ("video","script","report"):
        raise ValueError("图文资讯没有视频时间段，请清空重点时间段")
    if any(type(v) not in (int,float) or not math.isfinite(v) or v<0 for v in (start,end)) or start>=end:
        raise ValueError("重点时间段须同时填写非负数值，且开始秒小于结束秒（0 ≤ 开始 < 结束）")
    if type(duration) in (int,float) and math.isfinite(duration) and duration>0 and end>duration:
        raise ValueError("重点时间段超出原片或脚本已知时长")
    return start,end


def _prepare(c, data, box):
    template=bool(data.get("script_id") or data.get("report_id"))
    if template:
        if box!="structure":
            raise ValueError("脚本母版与结构拆解报告仅可存入视频结构参考，不能存入动效或视觉风格参考")
        video=_template(c,data)
    else:
        video=_video(c,text(data.get("content_id"),"内容 ID"),
                     number(data["snapshot_id"],"快照 ID",1) if data.get("snapshot_id") is not None else None)
    carrier=video["carrier_type"]
    if data.get("carrier_type") not in (None,carrier):
        raise ValueError("载体类型与已保存来源不一致，请刷新后重试")
    if carrier not in ("video","script","report"):
        if box not in ("hotspot","style"):
            raise ValueError("图文或行业资讯不能存入动效、视频结构参考；请存入热点参考")
        if box=="style" and not _cover(c,video):
            raise ValueError("图文视觉风格参考需要已授权的封面实测证据，仅有封面链接不足")
    analysis={}
    if carrier=="video":
        try:
            analysis=_analysis(c,video["content_id"])
        except LookupError:
            pass
        if not analysis or any(analysis.get(k)!=video[k] for k in ("content_id","snapshot_id")):
            analysis={}
    report=video.get("source_template") if carrier=="report" else _report(c,video["content_id"],video["snapshot_id"])
    facts=_facts(c,box,video,analysis)
    duration=video.get("duration_seconds") or analysis.get("vision",{}).get("duration")
    if carrier=="report" and duration is None:
        duration_row=c.execute("SELECT json_extract(body,'$.duration_seconds') FROM raw_content WHERE id=? AND last_seen=?",
                               (video["content_id"],video["observed_at"])).fetchone()
        duration=duration_row[0] if duration_row else None
    start,end=_clip(data,duration,carrier)
    extracted=_extract(c,box,video,analysis,report)
    if facts["status"]=="pending" and (any(isinstance(v,dict) and v.get("status")=="observed" for v in extracted.values())
                                     or extracted.get("optical_measurement")):
        facts["status"]="observed"
    return {**video,**facts,"duration_seconds":duration,"extracted":extracted,
            "clip_start_sec":start,"clip_end_sec":end,
            "query":_note(data.get("query"),"搜索需求"),"reason":_note(data.get("reason"),"借鉴要点备注")}


def write(c, data, role):
    own_progress = progress.current_kind() not in ('auto_fill', 'yyl_sync')
    if own_progress:
        progress.declare('references', '保存四维参考', ['解析来源与快照', '核对结构与量化证据', '匹配参考框并落库'])
        progress.advance(0, 20)
    if role not in ("admin", "editor"):
        raise PermissionError("仅运营人员可修改参考框")
    allowed={"action","box","boxes","content_id","snapshot_id","query","reason","carrier_type",
             "clip_start_sec","clip_end_sec","script_id","script_version","report_id"}
    if not isinstance(data, dict) or set(data)-allowed:
        raise ValueError("请仅提交参考框、来源标识、重点时间段和备注")
    action=data.get("action")
    if action not in ("save","sync","remove"):
        raise ValueError("无效的参考框操作")
    if data.get("report_id") and (data.get("script_id") or data.get("script_version") is not None):
        raise ValueError("请选择一种母版来源")
    if data.get("script_version") is not None and not data.get("script_id"):
        raise ValueError("脚本版本须同时提交脚本 ID")
    if "box" in data and "boxes" in data:
        raise ValueError("单框与多框参数不能同时提交")
    choices=data.get("boxes",[data["box"]] if "box" in data else None)
    if action=="sync" and choices is None:
        cid=text(data.get("content_id"),"内容 ID")
        choices=[r[0] for r in c.execute("SELECT box FROM reference_box_item WHERE content_id=?",(cid,))]
        if not choices:
            raise ValueError("此内容尚未存入参考框")
    if not isinstance(choices,list) or not 1<=len(choices)<=4 or any(not isinstance(b,str) or b not in BOXES for b in choices) or len(set(choices))!=len(choices):
        raise ValueError("请选择 1 至 4 个不重复的有效参考框")
    if data.get("action") == "remove":
        if len(choices)!=1:
            raise ValueError("每次仅可移除一个参考框条目")
        box=choices[0]
        cid=text(data.get("content_id"),"内容 ID")
        sid=number(data["snapshot_id"],"快照 ID",1) if data.get("snapshot_id") is not None else None
        removed = c.execute("""DELETE FROM reference_box_item
            WHERE box=? AND content_id=? AND (? IS NULL OR snapshot_id=?)""", (box, cid, sid, sid)).rowcount
        return {"box":box, "content_id":cid, "removed":bool(removed)}
    # A savepoint also guarantees atomicity for direct callers using autocommit connections.
    c.execute("SAVEPOINT reference_boxes_write")
    try:
        items={}
        for box in choices:
            fields=dict(data)
            if action=="sync":
                row=c.execute("SELECT * FROM reference_box_item WHERE box=? AND content_id=?",(box,data.get("content_id"))).fetchone()
                if not row:
                    raise ValueError("所选参考条目不存在，请先保存")
                previous=_item(row)
                for key in ("query","reason","clip_start_sec","clip_end_sec","script_id","script_version","report_id"):
                    if key not in fields and key in previous:
                        fields[key]=previous[key]
            if own_progress:
                progress.advance(1, 65, "核对四维结构与已保存量化证据")
            body=_prepare(c,fields,box)
            cid,sid=body["content_id"],body["snapshot_id"]
            rid=digest([box,cid,sid,body])
            c.execute("""INSERT INTO reference_box_item(box,content_id,snapshot_id,id,saved_at,body)
                VALUES(?,?,?,?,?,?) ON CONFLICT(box,content_id) DO UPDATE SET
                snapshot_id=excluded.snapshot_id,id=excluded.id,saved_at=excluded.saved_at,body=excluded.body
                WHERE reference_box_item.id!=excluded.id""",(box,cid,sid,rid,stamp(),pack(body)))
            items[box]=select(c,{box:rid})[box]
        if own_progress:
            progress.advance(2, 100, "参考框已保存")
        c.execute("RELEASE reference_boxes_write")
    except BaseException:
        c.execute("ROLLBACK TO reference_boxes_write")
        c.execute("RELEASE reference_boxes_write")
        raise
    result={"saved":True,"items":items}
    if "box" in data:
        item=items[choices[0]]
        result.update(box=item["box"],content_id=item["content_id"],snapshot_id=item["snapshot_id"],item=item)
    if action=="sync":
        result["synced"]=True
    return result
