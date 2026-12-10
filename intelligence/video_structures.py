"""Evidence-bound structural observations of high-performing AI education videos."""
from . import operation_progress as progress
from bisect import bisect_left, bisect_right
from collections import defaultdict
import hashlib
import json
import math
import re
from urllib.parse import urlsplit

from . import ai_scope, catalog, classifier, competitors, hotspots
from .public_competitors import _label
from .store import config, keywords, log, pack, stamp, uid


VERSION = "education-video-structure-v2"
METRICS = {"douyin":"likes", "xiaohongshu":"favorites", "bilibili":"views"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS video_structure_policy (
    id INTEGER PRIMARY KEY CHECK(id=1), min_samples INTEGER NOT NULL CHECK(min_samples>=2),
    min_percentile REAL NOT NULL CHECK(min_percentile>0 AND min_percentile<=100));
INSERT OR IGNORE INTO video_structure_policy VALUES(1,4,75);
CREATE TABLE IF NOT EXISTS video_structure_report (
    id TEXT PRIMARY KEY, content_id TEXT NOT NULL REFERENCES raw_content(id), version INTEGER NOT NULL,
    task_id TEXT NOT NULL UNIQUE REFERENCES tasks(id), input_hash TEXT NOT NULL, created_at REAL NOT NULL,
    payload TEXT NOT NULL, UNIQUE(content_id,version), UNIQUE(content_id,input_hash));
CREATE INDEX IF NOT EXISTS video_structure_created ON video_structure_report(created_at DESC);
"""

DIMENSIONS = {"opening":"前 1～3 秒开场", "title":"标题结构", "cover":"封面结构", "duration":"视频时长",
              "visual_frequency":"画面变化频率", "knowledge":"核心知识点", "narrative":"叙事结构",
              "people":"人物表现", "emotion":"情绪变化", "visual_contrast":"视觉反差", "interaction":"用户互动动机",
              "ending":"结尾设计", "acquisition":"获客引导", "follow":"关注引导"}
# Label, observed textual marker, original adaptation outline. Marker matches never imply actual footage.
TEMPLATES = {
    "science":("知识科普型",r"科普|什么是|原理|概念|为什么|如何理解",
               ("选择一个学习者容易混淆的术语。","设计一个原创反例帮助区分边界。","请学习者用自己的例子验证概念。")),
    "contrarian":("反常识型",r"反常识|误区|误解|并非|不是.{1,12}而是|常见错误",
                  ("提出一个待检验的常见假设。","用自建测试材料说明假设何时失效。","给出适用条件，邀请复测。")),
    "comparison":("前后对比型",r"前后对比|对比|改进前|优化前|改进后|优化后|before\s*[/&]\s*after",
                  ("选定同一输入与评价条件。","分别录制自己的两种处理方式。","并排展示差异，说明局限。")),
    "drama":("剧情型",r"剧情|情景剧|短剧|小剧场|角色扮演",
             ("为原创人物设定一个具体学习难题。","让人物尝试两种解决办法。","通过人物的选择说明所学知识。")),
    "tutorial":("教程演示型",r"教程|手把手|演示|实操|保姆级|操作步骤",
                ("自备一份可公开的练习输入。","用自己的设备录制一个关键操作。","展示可核对的输出并留一道变式练习。")),
    "news":("行业资讯型",r"发布|上线|开源|官方公告|更新日志|版本更新",
            ("核查原始公告的版本和日期。","选一个已确认变化搭建独立演示。","解释变化对具体学习任务的影响。")),
    "brand":("品牌宣传型",r"品牌宣传|品牌介绍|课程报名|课程招生|招募学员|训练营招生|课程推广",
             ("选取本方有权展示的教学案例。","呈现一项可以核验的课程产出。","说明适用人群和公开咨询入口。")),
}
ACQUISITION = re.compile(r"(?:立即|欢迎|扫码|点击|联系.{0,4})报名|报名(?:链接|入口|通道)|招生简章|预约试听|领取课程|私信.{0,8}(?:课|教材|资料)|课程咨询(?:入口|方式)")
FOLLOW = re.compile(r"(?:点个|点击|欢迎|记得|可以|请|别忘了)关注|关注我|关注账号|关注频道|一键三连")
STAGES = (("提出问题",re.compile(r"为什么|怎么|如何|问题|疑问")),("演示步骤",re.compile(r"第一步|第二步|接下来|打开|点击|输入|运行")),
          ("展示结果",re.compile(r"结果|输出|效果|得到")),("总结",re.compile(r"总结|回顾|小结|归纳")))
STATE_REASON = "现有证据不能判断"


def _hash(obj):
    return hashlib.sha256(json.dumps(obj,ensure_ascii=False,sort_keys=True,allow_nan=False,separators=(",",":")).encode()).hexdigest()


def _count(value):
    return type(value) in (int,float) and 0 <= value <= 2**63-1 and math.isfinite(value)


def _page(filters, rows):
    filters = filters or {}
    if set(filters) - {"platform","q","page"}:
        raise ValueError("未知的视频结构筛选项")
    platform, q = filters.get("platform"), filters.get("q") or ""
    if platform not in (None,"","all",*METRICS) or not isinstance(q,str) or len(q)>200:
        raise ValueError("平台或关键词筛选无效")
    try:
        page = int(filters.get("page",1))
    except (TypeError,ValueError,OverflowError) as exc:
        raise ValueError("页码须为正整数") from exc
    if page < 1 or str(page)!=str(filters.get("page",1)):
        raise ValueError("页码须为正整数")
    items = [r for r in rows if (platform in (None,"","all") or r["platform"]==platform) and q.casefold() in r["title"].casefold()]
    pages=max(1,(len(items)+24)//25)
    page=min(page,pages)
    return {"items":items[(page-1)*25:page*25],"total":len(items),"page":page,"pages":pages}


def _pool(c):
    """One latest, supported, attributable native measurement per distinct work."""
    cfg, vocab = config(c), keywords(c)
    policy=dict(c.execute("SELECT min_samples,min_percentile FROM video_structure_policy WHERE id=1").fetchone())
    now=stamp()
    rows=c.execute("""
        SELECT r.id content_id,r.platform,r.external_id,r.body,s.id snapshot_id,s.at observed_at,
               s.metrics,s.analysis,s.raw,e.id evidence_id,e.task,e.sha256,e.source_url,e.collected_at
        FROM raw_content r JOIN metric_snapshot s ON s.content=r.id AND s.at=r.last_seen
        JOIN source_evidence e ON e.id=s.evidence AND e.platform=r.platform
        JOIN collection_status cs ON cs.task=e.task AND cs.evidence=e.id AND cs.platform=r.platform
        WHERE r.platform IN ('douyin','bilibili','xiaohongshu') AND json_extract(r.body,'$.content_type')='video'
          AND e.source_url IS NOT NULL AND cs.status IN ('partial','success') AND cs.count>0
          AND s.at<=? AND e.collected_at<=? ORDER BY r.id
    """,(now,now))
    groups=defaultdict(list)
    for dbrow in rows:
        row=dict(dbrow)
        body=json.loads(row["body"])
        platform,ext=row["platform"],row["external_id"]
        try:
            url=competitors._work_url(platform,ext,body.get("url"),"")
        except ValueError:
            continue
        if body.get("external_id")!=ext or not re.fullmatch(r"[a-f0-9]{64}",row["sha256"] or ""):
            continue
        metric=METRICS[platform]
        value=json.loads(row["metrics"]).get(metric)
        if not _count(value):
            continue
        row.update(body=body,analysis=json.loads(row["analysis"]),url=url,value=value)
        groups[platform].append(row)
    selected={}
    for platform, cohort in groups.items():
        n=len(cohort)
        if n < policy["min_samples"]:
            continue
        values=sorted(r["value"] for r in cohort)
        comparison=[{k:r[k] for k in ("content_id","url","snapshot_id","evidence_id","task","observed_at","value")} for r in cohort]
        for row in cohort:
            value=row["value"]
            pct=100*(bisect_left(values,value)+bisect_right(values,value)-1)/(2*(n-1))
            if value==0 or pct<policy["min_percentile"]:
                continue
            body=row["body"]
            title=_label(body.get("title"),600)
            if not title or not ai_scope.is_ai_content(body):
                continue
            classified=classifier.classify(body,row["analysis"],vocab,cfg)
            if classified["category"] not in ("A","B","C") or not classified.get("teaching_angle") or classified["risks"]:
                continue
            row["performance"]={"method":"同平台视频最新可核验原生指标的中位秩百分位","metric":METRICS[platform],
                                "value":value,"percentile":round(pct,2),"sample_size":n,**policy,
                                "cohort_first_at":min(r["observed_at"] for r in cohort),
                                "cohort_last_at":max(r["observed_at"] for r in cohort)}
            row.update(title=title,classification=classified,cohort=comparison)
            selected[row["content_id"]]=row
    return selected


def _summary(row):
    return {k:row[k] for k in ("content_id","title","url","platform","external_id","snapshot_id","observed_at","performance")}


def candidates(c,filters=None):
    latest={r["content_id"]:r for r in c.execute("SELECT id,content_id,version FROM video_structure_report ORDER BY version")}
    items=[]
    for cid,row in _pool(c).items():
        last=latest.get(cid)
        items.append(dict(_summary(row),report_id=last["id"] if last else None,version=last["version"] if last else None))
    items.sort(key=lambda r:(-r["performance"]["percentile"],-r["observed_at"],r["content_id"]))
    return _page(filters,items)


def reports(c,filters=None):
    rows=[]
    for r in c.execute("""
        SELECT id,content_id,version,created_at,json_extract(payload,'$.title') title,
               json_extract(payload,'$.url') url,json_extract(payload,'$.platform') platform,
               json_extract(payload,'$.external_id') external_id,json_extract(payload,'$.snapshot_id') snapshot_id,
               json_extract(payload,'$.observed_at') observed_at,json_extract(payload,'$.performance') performance
        FROM video_structure_report ORDER BY created_at DESC,id
    """):
        rows.append(dict(r,report_id=r["id"],performance=json.loads(r["performance"])))
    return _page(filters,rows)


def get_report(c,report_id):
    row=c.execute("SELECT payload FROM video_structure_report WHERE id=?",(report_id,)).fetchone()
    if row is None:
        raise LookupError("拆解报告不存在")
    return json.loads(row[0])


def _material(c,row):
    # Materials are bound to the exact observation. Never attribute another revision's file to this cut.
    allowed=[]
    for r in c.execute("SELECT * FROM material_analysis WHERE content=? AND observed_at=? AND created<=? ORDER BY id",
                       (row["content_id"],row["observed_at"],stamp())):
        try:
            href=competitors._work_url(row["platform"],row["external_id"],r["source_url"],"")
        except ValueError:
            continue
        if href==row["url"] and re.fullmatch(r"[a-f0-9]{64}",r["sha256"] or "") and r["provenance"]:
            allowed.append(dict(r,result=json.loads(r["result"])))
    return allowed


def _questions(c,row):
    body,analysis,ref=hotspots.classifier_inputs(c,row["content_id"])
    samples=hotspots._real_questions(body,analysis,dict(ref,content_id=row["content_id"]))
    return [q for q in samples if c.execute("""
        SELECT 1 FROM metric_snapshot s JOIN raw_content r ON r.id=s.content
        JOIN source_evidence e ON e.id=s.evidence AND e.platform=r.platform
        JOIN collection_status cs ON cs.evidence=e.id AND cs.task=e.task AND cs.status IN ('success','partial')
        WHERE s.id=? AND s.content=? AND e.id=? AND e.source_url IS NOT NULL
    """,(q["snapshot_id"],q["sample_content_id"],q["evidence_id"])).fetchone()]


def _reviewed_segments(row, material):
    """Only the active, complete, source-bound file can supply a reviewed observation."""
    result=material["result"]
    annotations=result.get("observations")
    if not isinstance(annotations,list):
        return []
    limit=min(result["expected_seconds"],result["measured_seconds"])
    allowed={"people","emotion","narrative","opening","ending","visual_contrast"}
    found={}
    for entry in annotations:
        if not isinstance(entry,dict):
            continue
        key=entry.get("dimension")
        start,end=entry.get("start"),entry.get("end")
        if not isinstance(key,str) or key not in allowed or not (_count(start) and _count(end) and start<end<=limit):
            continue
        if (key=="opening" and end>3) or (key=="ending" and start<max(0,limit-5)):
            continue
        text=_label(entry.get("observation"),300)
        if not text:
            continue
        if key in ("people","emotion") and re.search(r"内心|真实动机|动机是|心理诊断|患有|inner thoughts|true motive|diagnos",text,re.I):
            continue
        if key=="emotion" and not re.search(r"外显|表情|面部|脸|眼|眉|嘴|笑|哭|泪|手|肩|姿态|动作|神态|音量|语速|语调|语气|声音|停顿|叹|哽咽|"
                                            r"expression|smil|frown|tear|gestur|voice|pace|tone|pause|trembl|clench",text,re.I):
            continue
        digest=_hash([key,start,end,text])
        eid=f"material:{material['id']}:review:{digest[:24]}"
        found[eid]={"id":eid,"kind":"reviewed_segment","dimension":key,
                    "label":f"人工逐时码核验 · {DIMENSIONS[key]} · {start:g}～{end:g} 秒",
                    "start":start,"end":end,"observation":text,"observation_hash":digest,
                    "material_id":material["id"],"sha256":material["sha256"],"source_version":material["version"],
                    "parent_id":"material:"+str(material["id"]),"content_id":row["content_id"],"snapshot_id":row["snapshot_id"],
                    "url":row["url"],"observed_at":material["observed_at"]}
    return sorted(found.values(),key=lambda e:(e["start"],e["end"],e["id"]))


def _decompose(row,materials,questions,vocab):
    body, native, url=row["body"],row["analysis"],row["url"]
    source="snapshot:"+str(row["snapshot_id"])
    evidence=[{"id":source,"kind":"metadata","label":"平台原始记录及指标快照","url":url,
               "source_url":urlsplit(row["source_url"])._replace(query="",fragment="").geturl(),
               **{k:row[k] for k in ("content_id","snapshot_id","evidence_id","observed_at","sha256")}}]
    dims={key:{"key":key,"label":label,"value":None,"reason":STATE_REASON,"evidence_ids":[]} for key,label in DIMENSIONS.items()}
    def set_dim(key,value,reason,ids=()):
        dims[key].update(value=value,reason=reason,evidence_ids=list(dict.fromkeys(ids)))
    texts=[(value,source,label) for key,label in (("title","标题"),("description","简介"),("summary","摘要"),("body","正文摘要"))
           if isinstance(value:=body.get(key),str) and value.strip()]
    levels=list(dict.fromkeys(label for _,_,label in texts))+["平台互动快照"]
    duration=body.get("duration_seconds")
    if not _count(duration) or duration<=0:
        duration=None
    def full_record(m):
        r=m["result"]
        return (m["kind"]=="full_video_structure" and m["version"].startswith("full-gray-2fps-v1") and
                r.get("complete") is True and duration and r.get("expected_seconds")==duration and
                _count(r.get("measured_seconds")) and r["measured_seconds"]>0 and
                abs(r["measured_seconds"]-duration)<=min(1,duration/10) and r.get("sample_fps")==2 and
                type(r.get("sample_count")) is int and r["sample_count"]==r["measured_seconds"]*2 and
                r.get("comparisons")==r["sample_count"]-1)
    full=next((m for m in reversed(materials) if full_record(m)),None)
    full_id="material:"+str(full["id"]) if full else None
    set_dim("duration",f"{duration:g} 秒" if duration else None,"来自平台时长字段" if duration else "平台未提供有效时长",[source] if duration else [])
    title=body["title"]
    form=("提问式" if re.search(r"[?？]|如何|为什么|怎么",title) else "数字清单" if re.search(r"[一二三四五六七八九十0-9]+\s*(?:步|招|种|个技巧)",title)
          else "教程式" if re.search(TEMPLATES["tutorial"][1],title) else "陈述式")
    set_dim("title",form,"按实收标题中的提问、数字清单和教程标记判断；不用于推断开场。",[source])
    set_dim("cover",None,"只有封面链接，未取得授权封面分析" if body.get("cover") else "没有授权封面分析")
    set_dim("opening",None,"缺少 0～3 秒内的授权画面取样或有时间码的字幕")
    set_dim("visual_frequency",None,"没有带采样时间的相邻授权画面")
    set_dim("people",None,"缺少可核验的人物动作或表演标注")
    set_dim("emotion",None,"没有覆盖情绪变化的可核验视听证据")
    set_dim("visual_contrast",None,"灰阶均值或封面链接不足以确认成片中的视觉对照")
    set_dim("narrative",None,"缺少同一分段内显示先后顺序的字幕或章节依据")
    set_dim("ending",None,"缺少能对齐片长或分 P 时长的结尾字幕或画面")
    cues=[]
    seen_cues=set()
    opening_ids=[]
    def add_cues(segments,eid,part,limit):
        for s in segments:
            if not isinstance(s,dict):
                continue
            start,end=s.get("start"),s.get("end")
            text=s.get("evidence_text") or s.get("text")
            if not (_count(start) and _count(end) and end>start and isinstance(text,str) and text.strip()
                    and (limit is None or end<=limit)):
                continue
            ref=f"{eid}:p{part}:{start:g}-{end:g}:{_hash(text)[:10]}"
            if ref in seen_cues:
                continue
            seen_cues.add(ref)
            cues.append({"id":ref,"start":start,"end":end,"part":part,"text":text,"duration":limit,"track":eid})
            evidence.append({"id":ref,"kind":"timed_text","label":"带时间码的字幕样本","url":url,"part":part,
                             "start":start,"end":end,"parent_id":eid,"observed_at":row["observed_at"]})
            if full:
                texts.append((text,ref,"已取得字幕"))
            if full and start<3 and end<=3 and part==1:
                opening_ids.append(ref)
    raw=json.loads(row["raw"] or "{}")
    pages=raw.get("pages",[]) if isinstance(raw,dict) else []
    pages = pages if isinstance(pages,list) else []
    part_durations={p["page"]:p["duration"] for p in pages if isinstance(p,dict) and type(p.get("page")) is int and _count(p.get("duration"))}
    if row["platform"]=="bilibili" and native.get("evidence_level")=="timestamped_text" and len(pages)<=1:
        add_cues(native.get("segments",[]),source,1,part_durations.get(1,duration))
    opening=native.get("first_three_seconds") or {}
    if row["platform"]=="douyin" and isinstance(opening,dict):
        add_cues(opening.get("captions",[]),source,1,duration)
    for material in materials:
        eid="material:"+str(material["id"]);result=material["result"];kind=material["kind"]
        evidence.append({"id":eid,"kind":kind,"label":"授权素材分析","url":url,"material_id":material["id"],
                         "sha256":material["sha256"],"source_version":material["version"],"observed_at":material["observed_at"]})
        if kind=="timestamped_subtitles" and row["platform"]=="bilibili" and material["version"].startswith("cues-v1-p") and result.get("evidence_level")=="timestamped_text":
            part=result.get("part")
            if type(part) is int and part>=1 and (not pages and part==1 or part in part_durations):
                add_cues(result.get("segments",[]),eid,part,part_durations.get(part,duration if part==1 else None))
        if kind=="cover_design" and material["version"]=="cover-gray-v1" and row["platform"]=="xiaohongshu":
            shades=result.get("quadrant_mean_luma_0_255");contrast=result.get("rms_contrast_0_255")
            if isinstance(shades,list) and len(shades)==4 and all(_count(n) and n<=255 for n in shades) and _count(contrast) and contrast<=255:
                levels.append("授权封面灰阶采样")
                set_dim("cover","四象限灰阶均值 "+"、".join(str(n) for n in shades)+f"，灰阶标准差 {contrast:g}。",
                        "仅描述授权封面明暗分布；未做构图主体或文字识别。",[eid])
        if material is full:
            levels.append("授权完整视频逐帧流解码；全片 2 fps 灰阶取样")
            for attr,label in (("opening","开场"),("ending","结尾")):
                sample=result.get(attr) or []
                measured=result["measured_seconds"]
                if attr=="opening":
                    valid=[p for p in sample if isinstance(p,dict) and _count(p.get("second")) and p["second"]<3]
                else:
                    valid=[p for p in sample if isinstance(p,dict) and _count(p.get("second")) and max(0,measured-3.01)<=p["second"]<=measured]
                observed=[p for p in valid if _count(p.get("luma")) and p["luma"]<=255]
                if observed:
                    levels.append(label+"画面样本")
                    set_dim(attr,f"{label} {min(p['second'] for p in observed):g}～{max(p['second'] for p in observed):g} 秒有 {len(observed)} 个实际画面采样。",
                            "完整视频以每秒两帧采样；灰阶数据不能判定口播、人物或场景含义。",[eid])
            n,changes,threshold=result.get("comparisons"),result.get("change_count"),result.get("change_threshold")
            if type(n) is int and n>0 and type(changes) is int and 0<=changes<=n and _count(threshold):
                set_dim("visual_frequency",f"全片每秒取 2 帧，{n} 个相邻采样对中有 {changes} 个达到灰阶变化阈值 {threshold:g}（{100*changes/n:.1f}%）。",
                        "计数单位为相邻采样帧；变化可能来自移动、光照或剪辑。",[eid])
            lo,hi=result.get("min_luma"),result.get("max_luma")
            if _count(lo) and _count(hi) and lo<=hi<=255:
                set_dim("visual_contrast",f"全片采样帧的平均亮度在 {lo:g} 至 {hi:g} 之间，明暗跨度 {hi-lo:g}（0～255）。",
                        "实测反映平均亮度跨度；不足以判断对比的主体或创作意图。",[eid])
        if full and material["sha256"]==full["sha256"] and kind in ("shot_analysis","first_three_seconds"):
            samples=result.get("samples") or []
            valid=[s for s in samples if isinstance(s,dict) and _count(s.get("sample_second")) and s["sample_second"]<3 and _count(s.get("mean_luma_0_255"))]
            if valid:
                levels.append("开场灰阶帧取样");opening_ids.append(eid)
                changes=[s["mean_abs_change_0_255"] for s in valid if _count(s.get("mean_abs_change_0_255"))]
                if changes and not dims["visual_frequency"]["value"]:
                    set_dim("visual_frequency",f"开场材料中 {len(changes)} 个相邻采样间隔有 {sum(v>0 for v in changes)} 个非零灰阶差。",
                            "采样间隔来自素材分析；帧差不等于剪辑切点，不能外推全片节奏。",[eid])
    if opening_ids:
        set_dim("opening",(dims["opening"]["value"] or "")+"开场窗口有"+("提问式字幕" if any(re.search(r"[?？]|怎么|如何|为什么",cue["text"]) for cue in cues if cue["id"] in opening_ids)
                              else "可定位的字幕或画面样本")+"。","只描述已取得的前三秒片段；留存率及吸引效果未知。",[full_id,*opening_ids])
    if cues:
        levels.append("有时间码的字幕样本" if full else "已登记字幕片段；未用于判断成片结构")
    for track in sorted({(q["track"],q["part"]) for q in cues if full}):
        ordered=sorted((q for q in cues if (q["track"],q["part"])==track),key=lambda s:(s["start"],s["end"]))
        signals=[]
        for cue in ordered:
            label=next((label for label,regex in STAGES if regex.search(cue["text"])),None)
            if label and (not signals or signals[-1][0]!=label and signals[-1][1]["end"]<=cue["start"]):
                signals.append((label,cue))
        if len(signals)>=2:
            set_dim("narrative"," → ".join(s for s,_ in signals[:5]),"来自同一分 P 同一轨道、按时间码排列的字幕线索，覆盖范围仅限所列样本。",
                    [full_id,*[q["id"] for _,q in signals[:5]]])
        last=ordered[-1]
        if last["duration"] and last["part"]==(max(part_durations) if part_durations else 1) and last["start"]>=max(0,last["duration"]-5) and last["end"]>=last["duration"]-1:
            desc="关注引导" if FOLLOW.search(last["text"]) else "课程咨询引导" if ACQUISITION.search(last["text"]) else "可定位字幕"
            set_dim("ending",(dims["ending"]["value"] or "")+f"末段字幕出现{desc}。","已对齐最后一分 P 的时长和末五秒，不推断画面设计。",[full_id,last["id"]])
    concepts={}
    for text,eid,_ in texts:
        for term in catalog.match(text,vocab):
            concepts.setdefault(term["term"],eid)
    set_dim("knowledge","、".join(list(concepts)[:8]) or None,"可见文字中匹配当前行业词库；不能据此确认全片教学步骤。" if concepts else "可见文字没有匹配到具体行业知识点。",
            list(concepts.values())[:8])
    for key,pattern in (("acquisition",ACQUISITION),("follow",FOLLOW)):
        labels=[(eid,area) for text,eid,area in texts if pattern.search(text)]
        set_dim(key,"、".join(dict.fromkeys(area for _,area in labels))+"出现明确邀请。" if labels else None,
                "依据实际取得的文字，未观测转化或关注效果。" if labels else "实收文字中没有可验证的明确引导。",
                [eid for eid,_ in labels])
    qids=[]
    for q in questions:
        if not q.get("evidence_id") or not q.get("snapshot_id"):
            continue
        eid="question:"+_hash([q["evidence_id"],q.get("comment_id"),q.get("sample_index"),q["question"]])[:24]
        if eid not in qids:
            qids.append(eid)
            evidence.append({"id":eid,"kind":"learner_question","label":"已获真实学习提问","url":url,
                             "observed_at":q["observed_at"],"snapshot_id":q["snapshot_id"],"evidence_id":q["evidence_id"]})
    if qids:
        levels.append("已获学习提问" if full else "已登记提问样本；未用于判断观众动机")
    supported=bool(full and qids)
    set_dim("interaction",f"{len(qids)} 条已取得的提问表达了学习需求。" if supported else None,
            "只归因于这些提问；其他观众的动机及互动成因未知。" if supported else "缺少完整视频与可核验提问的联合证据，互动数不能推断动机。",[full_id,*qids] if supported else [])
    if full:
        reviewed=defaultdict(list)
        for note in _reviewed_segments(row,full):
            evidence.append(note)
            reviewed[note["dimension"]].append(note)
        for key,notes in reviewed.items():
            previous=dims[key]
            text="；".join(f"{n['start']:g}～{n['end']:g} 秒：{n['observation']}" for n in notes)
            scope="人工记录的外显表情、动作或声音变化；不推断心理状态或动机。" if key=="emotion" else "来自绑定完整文件和时间码的人工观察，仅适用于标注片段。"
            set_dim(key,(previous["value"]+" " if previous["value"] else "")+"人工观察："+text,
                    (previous["reason"]+" " if previous["value"] else "")+scope,
                    [*previous["evidence_ids"],*(n["id"] for n in notes)])
        if reviewed:
            levels.append("完整视频的人工逐时码观察")
    templates=[];adaptation=[]
    for key,(label,regex,steps) in TEMPLATES.items():
        hits=[(eid,area) for text,eid,area in texts if re.search(regex,text,re.I)]
        ids=list(dict.fromkeys(eid for eid,_ in hits))
        observed=[f"{area}中有{label}的文字标记。" for area in dict.fromkeys(area for _,area in hits)]
        if hits and dims["narrative"]["value"]:
            observed.append("带时间码的叙事观察："+dims["narrative"]["value"])
            ids=list(dict.fromkeys([*ids,*dims["narrative"]["evidence_ids"]]))
        templates.append({"key":key,"label":label,"matched":True if hits else None,"evidence_ids":ids,
                          "reason":"、".join(dict.fromkeys(area for _,area in hits))+"中出现类型线索，未验证全片归类。" if hits else "当前材料不足以判断此类型。",
                          "structure":observed})
        if hits:
            subject=next(iter(concepts),None)
            guidance=([f"将练习聚焦到已取得材料涉及的「{subject}」。"] if subject else [])+list(steps)
            adaptation.append({"template":key,"steps":guidance,"evidence_ids":list(dict.fromkeys(ids+([concepts[subject]] if subject else [])))})
    if not adaptation:
        adaptation.append({"template":None,"steps":["围绕原始标题中的主题，自建一个小练习。","用自己的输入和画面演示，并实际核对输出。"],"evidence_ids":[source]})
    if not full:
        for key in ("opening","ending","narrative","visual_frequency","visual_contrast","people","emotion","interaction"):
            set_dim(key,None,"缺少与此作品及观测绑定的完整视频解码凭证；不能由局部素材、字幕、评论或互动数推断该维度。")
    missing=[d["label"]+"："+d["reason"] for d in dims.values() if d["value"] is None]
    if not full:
        missing.insert(0,"未取得完整视频解码凭证，结构判断仅限实收标题、封面或摘要；时长与互动值为平台元数据。")
    return {"scope":{"levels":list(dict.fromkeys(levels)),"missing":missing,"complete_video":bool(full)},"dimensions":list(dims.values()),
            "templates":templates,"adaptation":adaptation,"evidence":evidence}


def analyze(c,content_id):
    progress.declare('structure', '视频结构拆解', ['读取高表现快照与观片证据', '七维结构拆解与模板匹配', '生成原创改编方案并保存报告'])
    progress.advance(0, 20)
    row=_pool(c).get(content_id)
    if row is None:
        raise ValueError("作品未满足有来源的 AI 教培视频及同平台高表现条件")
    material_rows=_material(c,row)
    questions=_questions(c,row)
    vocab=keywords(c)
    inputs={"content_id":content_id,"snapshot_id":row["snapshot_id"],"evidence_id":row["evidence_id"],"url":row["url"],
            "source_sha256":row["sha256"],"metadata_hash":_hash(row["body"]),"analysis_hash":_hash(row["analysis"]),
            "algorithm_version":VERSION,"classification_version":row["classification"]["algorithm_version"],
            "category":row["classification"]["category"],"keyword_version":_hash(vocab),
            "performance":row["performance"],"comparison_hash":_hash(row["cohort"]),
            "comparison_snapshot_ids":[p["snapshot_id"] for p in row["cohort"]],
            "materials":[{"id":m["id"],"kind":m["kind"],"version":m["version"],"sha256":m["sha256"],"analysis_hash":_hash(m["result"])} for m in material_rows],
            "questions_hash":_hash(questions),"question_evidence_ids":sorted({q["evidence_id"] for q in questions})}
    fingerprint=_hash(inputs)
    inputs["input_hash"]=fingerprint
    existing=c.execute("SELECT payload FROM video_structure_report WHERE content_id=? AND input_hash=?",
                       (content_id,fingerprint)).fetchone()
    if existing:
        return json.loads(existing[0])
    tid,report_id=uid(),uid()
    version=c.execute("SELECT coalesce(max(version),0)+1 FROM video_structure_report WHERE content_id=?",(content_id,)).fetchone()[0]
    started=stamp()
    c.execute("INSERT INTO tasks(id,kind,state,input,created,due,started,dedup) VALUES(?,'video_structure','running',?,?,?,?,?)",
              (tid,pack(inputs),started,started,started,"video_structure:"+fingerprint))
    parents={p["task"] for p in row["cohort"]}
    parents.update(p[0] for p in c.execute("SELECT task FROM source_evidence WHERE id IN (SELECT value FROM json_each(?))",
                                          (pack(inputs["question_evidence_ids"]),)))
    c.executemany("INSERT INTO deps(task,parent) VALUES(?,?)",((tid,parent) for parent in sorted(parents)))
    log(c,tid,"running","已绑定来源、同平台比较快照与素材，执行可复算的结构分析。")
    progress.advance(1, 62)
    analysis=_decompose(row,material_rows,questions,vocab)
    base=dict(_summary(row),**analysis,comparison=row["cohort"],category=inputs["category"],algorithm_version=VERSION)
    end=stamp()
    report=dict(base,id=report_id,task_id=tid,version=version,created_at=end,input_hash=fingerprint)
    progress.advance(2, 92)
    c.execute("INSERT INTO video_structure_report VALUES(?,?,?,?,?,?,?)",(report_id,content_id,version,tid,fingerprint,end,pack(report)))
    c.execute("UPDATE tasks SET state='success',ended=?,output=? WHERE id=?",(end,pack({"report_id":report_id,"version":version,"input_hash":fingerprint}),tid))
    log(c,tid,"success","已保存结构维度、覆盖范围和有出处的原创改编建议。")
    progress.advance(2, 100)
    return report
