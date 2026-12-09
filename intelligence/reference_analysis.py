"""Read-only, source-bound reference video analysis. No generation or media retrieval."""
import json
import re
from statistics import fmean

from . import ai_scope, hotspot_video, ops_optics, quality, video_structures as structures
from .store import stamp
from .video_metrics import withheld_fields

VERSION = "reference-evidence-v1"
DIMENSIONS = {
    "motion": ("动效", "逐段标记主体移动、运镜、转场和动画，核对变化前后各一帧。"),
    "lighting": ("光影", "对照最亮与最暗画面，检查脸部受光、阴影方向和背景层次。"),
    "visual": ("画面", "对照主体位置、留白、配色和人物视线，检查字幕是否遮挡关键动作。"),
    "script": ("脚本", "分别核对前三秒提出的问题、中段给出的证据和结尾兑现的结果。"),
    "voice": ("配音", "用有权分析的独立人声逐句标注音色、语速、情绪转折和停顿。"),
    "music": ("爆款音乐", "曲目归属和热度不能证明使用权，需另核实作品、录音和具体授权范围。"),
    "appeal": ("爆款原因", "对照同平台、同题材和相近发布时长的作品，验证留存、转发或收藏差异。"),
}
UNAVAILABLE = {
    "motion": "暂无相邻帧测量或运镜标注。", "lighting": "暂无视频亮度样本或布光标注。",
    "visual": "暂无构图、色彩、场景或人物观察。", "script": "暂无可核实的文案结构线索。",
    "voice": "暂无独立人声测量或配音标注。", "music": "暂无曲名、热度、情绪、适用场景和授权信息。",
    "appeal": "暂无足够的同平台对照数据支持爆款假说。",
}
METRICS = {
    "favorites": ("收藏", "内容可能具有日后回查的价值"),
    "shares": ("转发", "内容可能适合转给有相同需求的人"),
    "comments": ("评论", "话题可能促使观众表达意见或追问"),
    "likes": ("点赞", "选题或表达可能引起认同"),
    "views": ("播放", "选题或标题可能吸引点击"),
}


def _object(value):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    return value if isinstance(value, dict) else {}


def _text(value, limit=100):
    return " ".join(value.split())[:limit] if isinstance(value, str) else ""


def _load(c, cid):
    tables = {r[0] for r in c.execute("""SELECT name FROM sqlite_master WHERE type='table' AND name IN
        ('raw_content','metric_snapshot','source_evidence','collection_status','material_analysis',
         'ops_optics','ops_audio_observation','video_structure_policy')""")}
    if not {"raw_content", "metric_snapshot", "source_evidence", "collection_status"} <= tables:
        raise LookupError("尚无视频采集记录")
    now = stamp()
    record = c.execute("""
        SELECT r.id content_id,r.platform,r.external_id,r.body,s.id snapshot_id,s.at observed_at,
               s.analysis,s.raw,e.id evidence_id,e.source_url,e.sha256
        FROM raw_content r JOIN metric_snapshot s ON s.content=r.id AND s.at=r.last_seen
        JOIN source_evidence e ON e.id=s.evidence AND e.platform=r.platform
        JOIN collection_status cs ON cs.task=e.task AND cs.evidence=e.id AND cs.platform=r.platform
        WHERE r.id=? AND cs.status IN ('success','partial') AND trim(e.source_url)<>''
        AND s.at<=? AND e.collected_at<=?""", (cid, now, now)).fetchone()
    if not record:
        raise LookupError("找不到可核验的视频快照")
    row = dict(record)
    body = row["body"] = _object(row["body"])
    row["analysis"] = _object(row["analysis"])
    row["url"] = ai_scope.social_url(row["platform"], row["external_id"], "video")
    href = hotspot_video.permalink(row["platform"], row["external_id"], body)
    if body.get("content_type") != "video" or not href or body.get("external_id", row["external_id"]) != row["external_id"]:
        raise LookupError("该记录没有可核验的视频链接")
    row["original_url"] = href
    row["url"] = row["url"] or href
    return row, tables


def _optics(c, row, add):
    record = c.execute("""SELECT id,motion,lighting FROM ops_optics
        WHERE content_id=? AND snapshot_id=? AND version=? AND trim(source)<>''
        ORDER BY created_at DESC,rowid DESC LIMIT 1""",
        (row["content_id"], row["snapshot_id"], ops_optics.VERSION)).fetchone()
    if not record:
        return
    src = "授权画面取样 " + record["id"][:12]
    for key in ("motion", "lighting"):
        report = _object(record[key])
        samples = report.get("timeline")
        if not isinstance(samples, list) or not samples or not all(
            isinstance(s, dict) and quality._number(s.get("value")) and s["value"] <= 255
            and quality._number(s.get("ms")) for s in samples
        ):
            continue
        peak = max(samples, key=lambda s: s["value"])
        values = [s["value"] for s in samples]
        if key == "motion":
            add(key, f"采样平均帧差 {fmean(values):.1f}，最大帧差 {max(values):g}，对应 {peak['ms']/1000:g} 秒。",
                src, "帧差也受亮度和取样间隔影响，不能据此认定切镜、特效或运镜方式。")
        else:
            metrics = report.get("metrics")
            contrast = next((m.get("value") for m in metrics if isinstance(m, dict)
                             and m.get("label") == "平均帧内对比度"), None) if isinstance(metrics, list) else None
            detail = f"平均帧内对比度 {contrast:g}。" if quality._number(contrast) else ""
            add(key, f"采样亮度 {min(values):g}～{max(values):g}，最亮样本在 {peak['ms']/1000:g} 秒。" + detail,
                src, "亮度按 0～255 灰阶计算，光线方向、色温和氛围待核实。")


def _footage(row, materials, add):
    # Use the existing full-file and timecode checks without starting a structure job.
    if any(m["kind"] == "full_video_structure" for m in materials):
        data = structures._decompose(dict(row, body=dict(row["body"], title=_text(row["body"].get("title")))),
                                     materials, [], [])
        for dim in data["dimensions"]:
            if not dim["value"] or dim["key"] not in ("visual_frequency", "visual_contrast"):
                continue
            measured = dim["value"].split("人工观察：")[0].strip()
            if measured:
                key = "motion" if dim["key"] == "visual_frequency" else "lighting"
                add(key, measured, "全片取样 " + dim["evidence_ids"][0], _text(dim["reason"].split("人工观察")[0]))
        for note in data["evidence"]:
            if note["kind"] != "reviewed_segment":
                continue
            text = note["observation"]
            key = note["dimension"]
            source = f"授权素材 {note['material_id']} · 人工核验"
            summary = f"{note['start']:g}～{note['end']:g} 秒，{_text(text, 65).rstrip('。')}。"
            if key in ("opening", "narrative", "ending"):
                add("script", {"opening":"前三秒", "narrative":"叙事", "ending":"结尾"}[key] + " " + summary, source)
            if key in ("visual_contrast", "people") or re.search(r"构图|配色|色调|画风|场景|人物|景别|特写|远景", text):
                add("visual", summary, source)
            for dest, pattern in (("motion", r"运镜|镜头|转场|动画|特效|推近|拉远|摇摄|切换"),
                                  ("lighting", r"光线|布光|主光|逆光|侧光|顺光|阴影|明暗|光源"),
                                  ("voice", r"配音|语速|音色|语调|口播|声音|语气|停顿|旁白")):
                if re.search(pattern, text):
                    add(dest, summary, source)
    for m in materials:
        result, kind = m["result"], m["kind"]
        src = f"授权素材 {m['id']}"
        if kind == "cover_design" and m["version"] == "cover-gray-v1" and row["platform"] == "xiaohongshu":
            values = result.get("quadrant_mean_luma_0_255")
            if isinstance(values, list) and len(values) == 4 and all(quality._number(v) and v <= 255 for v in values):
                add("visual", "封面左上、右上、左下、右下灰阶均值依次为 " + "、".join(map(str, values)) + "。",
                    src, "仅反映封面明暗布局，无法确认成片配色或人物位置。")
        opening_kind = {"douyin":"first_three_seconds", "xiaohongshu":"shot_analysis"}.get(row["platform"])
        if kind != opening_kind or m["version"] != "opening-gray-2fps-v1":
            continue
        samples = result.get("samples")
        if not isinstance(samples, list):
            continue
        valid = [s for s in samples if isinstance(s, dict) and quality._number(s.get("sample_second"))
                 and s["sample_second"] < 3 and quality._number(s.get("mean_luma_0_255")) and s["mean_luma_0_255"] <= 255]
        if valid:
            shades = [s["mean_luma_0_255"] for s in valid]
            add("lighting", f"前三秒内 {len(valid)} 帧的平均亮度范围为 {min(shades):g}～{max(shades):g}。", src)
        changes = [s["mean_abs_change_0_255"] for s in valid[1:] if quality._number(s.get("mean_abs_change_0_255"))
                   and s["mean_abs_change_0_255"] <= 255]
        if changes:
            add("motion", f"前三秒内 {len(changes)} 对采样帧的平均帧差为 {fmean(changes):.1f}。",
                src, "帧差不能区分主体移动、剪辑或光照变化。")


def _script(row, materials, add, has_script):
    body, native = row["body"], row["analysis"]
    pages = _object(row["raw"]).get("pages")
    pages = pages if isinstance(pages, list) else []
    limits = {p["page"]: p["duration"] for p in pages if isinstance(p, dict)
              and type(p.get("page")) is int and quality._number(p.get("duration"))}
    duration = body.get("duration_seconds") if quality._number(body.get("duration_seconds")) else None
    snapshot = f"平台快照 {row['snapshot_id']}"
    tracks = []
    if row["platform"] == "bilibili":
        for m in reversed(materials):
            r = m["result"]
            part = r.get("part")
            if (m["kind"] == "timestamped_subtitles" and m["version"].startswith("cues-v1-p")
                    and r.get("evidence_level") == "timestamped_text" and type(part) is int
                    and (part in limits or not pages and part == 1)):
                tracks.append((part, r.get("segments"), f"授权字幕 {m['id']} · 第 {part} 分段"))
        if native.get("evidence_level") == "timestamped_text" and len(pages) <= 1:
            tracks.append((1, native.get("segments"), snapshot))
    elif row["platform"] == "douyin":
        tracks.append((1, _object(native.get("first_three_seconds")).get("captions"), snapshot))
    used = set()
    for part, segments, source in tracks:
        if part in used or not isinstance(segments, list):
            continue
        limit = limits.get(part, duration)
        window = min(3, limit) if row["platform"] == "douyin" and limit is not None else limit
        if row["platform"] == "douyin" and window is None:
            window = 3
        cues = []
        for s in segments:
            if not isinstance(s, dict):
                continue
            a, b = s.get("start"), s.get("end")
            text = _text(s.get("evidence_text") or s.get("text"), 500)
            if text and quality._number(a) and quality._number(b) and a < b and (window is None or b <= window):
                cues.append((a, b, text))
        if not cues:
            continue
        used.add(part)
        cues.sort()
        opening = [q for q in cues if part == 1 and q[1] <= 3]
        if opening:
            question = any(re.search(r"[?？]|怎么|如何|为什么", t) for _, _, t in opening)
            add("script", "前三秒字幕" + ("出现提问。" if question else "有可定位的开场文字。"),
                source, f"开场字幕覆盖 {opening[0][0]:g}～{max(q[1] for q in opening):g} 秒，留存效果未知。")
            has_script = True
        stages = []
        for a, b, text in cues:
            label = next((name for name, pattern in structures.STAGES if pattern.search(text)), None)
            if label and (not stages or stages[-1][0] != label and stages[-1][2] <= a):
                stages.append((label, a, b))
        if len(stages) >= 2:
            add("script", "字幕线索依次为" + " → ".join(s[0] for s in stages[:5]) + "。", source,
                "、".join(f"{s[1]:g} 秒{s[0]}" for s in stages[:5]))
            has_script = True
        a, b, text = cues[-1]
        if quality._number(limit) and part == (max(limits) if limits else 1) and a >= limit-5 and b >= limit-1:
            ending = "关注引导" if structures.FOLLOW.search(text) else "课程咨询引导" if structures.ACQUISITION.search(text) else "可定位的文字"
            add("script", f"结尾字幕有{ending}。", source, f"末段字幕 {a:g}～{b:g} 秒。")
            has_script = True
    if has_script:
        return
    chapters = native.get("description_chapters")
    if isinstance(chapters, list):
        entries = [p for p in chapters if isinstance(p, dict) and quality._number(p.get("start"))
                   and (duration is None or p["start"] < duration) and _text(p.get("label"))]
        if len(entries) >= 2 and all(a["start"] < b["start"] for a, b in zip(entries, entries[1:])):
            picks = entries if len(entries) <= 4 else [entries[0],entries[1],entries[len(entries)//2],entries[-1]]
            outline = " → ".join(f"{p['start']:g} 秒 {_text(p['label'], 24)}" for p in picks)
            add("script", f"简介列出 {len(entries)} 个章节。{outline}。",
                snapshot, "依据为简介章节时间码，尚不能确认逐字台词或观众留存。")
            return
    for field, name in (("title", "标题"), ("description", "简介"), ("summary", "摘要")):
        text = _text(body.get(field), 800)
        if not text:
            continue
        form = ("提问" if re.search(r"[?？]|如何|怎么|为什么", text) else
                "数字清单" if re.search(r"[一二三四五六七八九十0-9]+\s*(步|招|种|个技巧)", text) else
                next((v[0] for v in structures.TEMPLATES.values() if re.search(v[1], text, re.I)), None))
        if form:
            add("script", f"{name}有{form}线索，开场和结尾仍待核实。", snapshot, f"依据为平台{name}。", inferred=True)
            return


def _audio(c, row, tables, add):
    # Source notes can contain sensitive operator details. Expose only the record ID.
    observations = {}
    if "ops_audio_observation" in tables:
        for kind in ("voiceAnalysis", "musicAnalysis"):
            record = c.execute("""SELECT id,result FROM ops_audio_observation
                WHERE kind=? AND content_id=? AND trim(source)<>''
                ORDER BY created_at DESC,rowid DESC LIMIT 1""", (kind, row["content_id"])).fetchone()
            if record:
                observations[kind] = (_object(record["result"]), f"作品登记 {record['id'][:12]}")
    if "voiceAnalysis" in observations:
        voice, src = observations["voiceAnalysis"]
        duration, quiet = voice.get("duration"), voice.get("quiet_pct")
        if voice.get("mode") == "manual":
            from .ops_audio import _annotation
            try:
                marked = _annotation(voice)
            except (ValueError, TypeError):
                marked = None
            if marked:
                rate, pauses = marked["characters_per_minute"], marked["pause_seconds"]
                points = marked["pause_intervals"] or []
                parts = [f"人工核对片段 {marked['duration']:g} 秒",
                         "音色" + (_text(marked["timbre"]) or "暂无数据"),
                         f"语速 {rate:g} 字/分" if rate is not None else "语速暂无数据",
                         "情绪" + (_text(marked["mood"]) or "暂无数据"),
                         f"停顿共 {pauses:g} 秒" if pauses is not None else "停顿暂无数据"]
                evidence = [f"片段内 {p['start_sec']:g}–{p['end_sec']:g} 秒 · 人工标记停顿。" for p in points[:6]]
                add("voice", "，".join(parts)+"。", src, *evidence, basis="人工核验")
        elif quality._number(duration) and duration and quality._number(quiet) and quiet <= 100:
            add("voice", f"独立人声样本 {duration:g} 秒，低音量区间占 {quiet:g}%。", src,
                "按 0.1 秒分窗测得。低音量时段不能直接认定为口播停顿，也不能判断音色与情绪。", basis="独立人声")
    if "musicAnalysis" in observations:
        music, src = observations["musicAnalysis"]
    else:
        raw = _object(row["raw"])
        try:
            omitted = withheld_fields(raw)
        except ValueError:
            return
        if any(v == "music" or v.startswith("music.") for v in omitted):
            return
        music = _object(raw.get("music"))
        src = f"平台快照 {row['snapshot_id']} · 曲目字段"
    track = _text(music.get("track") or music.get("title"))
    artist = _text(music.get("artist") or music.get("author"))
    if not track:
        return
    credit = f"《{track}》" + (f"（{artist}）" if artist else "")
    usage, heat = music.get("user_count"), music.get("hotness")
    popularity = f"平台热度 {heat:g}" if quality._number(heat) else "热度暂无数据"
    if quality._number(usage):
        popularity += f"，平台使用量 {usage:g}"
    mood = _text(music.get("mood"))
    scenes = music.get("applicable_scenes")
    if isinstance(scenes, list):
        scenes = "、".join(_text(v, 25) for v in scenes[:4] if _text(v))
    details = [("情绪", mood), ("适用场景", _text(scenes)), ("授权范围", _text(music.get("license_scope")))]
    labels = "，".join(name + ("为" + value if value else "暂无数据") for name, value in details)
    evidence = [src]
    if "musicAnalysis" in observations and artist:
        count = 0
        for rec in c.execute("""SELECT result FROM (
            SELECT result, row_number() OVER (PARTITION BY content_id ORDER BY created_at DESC,rowid DESC) AS n
            FROM ops_audio_observation WHERE kind='musicAnalysis' AND trim(source)<>''
        ) WHERE n=1"""):
            other = _object(rec[0])
            if (_text(other.get("track")).casefold(), _text(other.get("artist")).casefold()) == (track.casefold(),artist.casefold()):
                count += 1
        evidence.append(f"本地样本中有 {count} 条视频登记了相同曲名和署名。样本数量不能证明平台热度。")
    add("music", f"{credit}，{popularity}。{labels}。", *evidence, basis="曲目资料")


def _appeal(c, row, tables, add):
    policy = None
    if "video_structure_policy" in tables:
        policy = c.execute("SELECT min_samples,min_percentile FROM video_structure_policy WHERE id=1").fetchone()
    minimum, threshold = policy or (4, 75)
    ranks = quality.percentiles(c, row["content_id"])["metrics"]
    choices = [(ranks[k]["percentile"], k) for k in METRICS if k in ranks and ranks[k]["sample_size"] >= minimum
               and ranks[k]["value"] and ranks[k]["percentile"] is not None]
    if not choices:
        return
    pct, key = max(choices, key=lambda v: v[0])
    label, idea = METRICS[key]
    m = ranks[key]
    evidence = f"同平台 {m['sample_size']} 条视频的最新有效{label}数据，按中位秩计算，候选阈值为第 {threshold:g} 百分位。"
    if pct < threshold:
        return
    add("appeal", f"{label} {m['value']:,}，位于同平台样本第 {pct:g} 百分位。待验证的假说是{idea}。",
        f"平台快照 {row['snapshot_id']}", evidence, "未控制发布时间、账号粉丝量和投放，无法确定因果。", inferred=True)


def _advice(key, summary, default):
    # Only fixed editorial guidance goes to the original-content workspace.
    if key == "script":
        if "提问" in summary:
            return "用目标观众自己的疑问开场，紧接一个可验证的结果，结尾用新案例回答开场问题。"
        if "步骤" in summary or "教程" in summary or "清单" in summary:
            return "先展示你自己的完成效果，再拆成可复现的步骤，每一步只保留一个关键动作。"
        if "章节" in summary:
            return "按章节标出每段解决的具体问题，把结论提前，检查相邻两段是否重复。"
        if "对比" in summary:
            return "用同一输入演示两种做法，在相同条件下展示结果差异。"
    if key == "motion" and "帧差" in summary:
        return "对照帧差峰值前后的主体位置和背景，区分运镜、转场与光照变化，再用自己的素材试做一次。"
    if key == "visual" and "封面" in summary:
        return "把自制封面缩到信息流尺寸，检查明暗分区是否突出主体，文字和主体是否互相遮挡。"
    if key == "voice" and "低音量" in summary:
        return "对照讲解中的分句位置与低音量区间，试录两个停顿版本，让听众复述关键信息。"
    if key == "appeal":
        if summary.startswith("收藏"):
            return "把自己的关键步骤整理成一张可回查的清单，比较相近曝光下的收藏率变化。"
        if summary.startswith("转发"):
            return "向同一类观众展示两种原创案例，比较其转发率，并核查评论中是否有人提到具体使用对象。"
        if summary.startswith("评论"):
            return "区分评论中的追问、反驳和经验分享，再挑一个真实问题做原创验证。"
    return default


def _inspect(c, cid, *, ranking=False):
    row, tables = _load(c, cid)
    dims = {key: dict(key=key, label=label, status="missing", summary=UNAVAILABLE[key], evidence=[], advice=advice)
            for key, (label, advice) in DIMENSIONS.items()}

    def add(key, summary, *sources, inferred=False, basis=None):
        d = dims[key]
        if basis:
            d["basis"] = basis
        if d["status"] == "missing":
            d.update(summary="", status="inferred" if inferred else "verified")
        if summary not in d["summary"] and len(d["summary"]) < 175:
            d["summary"] += summary
            d["evidence"] = list(dict.fromkeys([*d["evidence"], *(v for v in sources if v)]))

    materials = structures._material(c, row) if "material_analysis" in tables else []
    materials = [m for m in materials if isinstance(m["result"], dict) and
                 m["result"].get("snapshot_id", row["snapshot_id"]) == row["snapshot_id"] and
                 m["result"].get("evidence_id", row["evidence_id"]) == row["evidence_id"]]
    if materials:
        _footage(row, materials, add)
    if "ops_optics" in tables:
        _optics(c, row, add)
    _script(row, materials, add, dims["script"]["status"] != "missing")
    _audio(c, row, tables, add)
    if not ranking:
        _appeal(c, row, tables, add)
        for key, dim in dims.items():
            if dim["status"] != "missing":
                dim["advice"] = _advice(key, dim["summary"], dim["advice"])
    return {k: row[k] for k in ("content_id", "snapshot_id", "original_url", "observed_at")}, dims


def analyze(c, content_id):
    """Build all seven dimensions from current, verifiable storage without writing a task."""
    item, dims = _inspect(c, content_id)
    return dict(item, version=VERSION, dimensions=list(dims.values()))


def signals(c, content_id):
    """Short positive evidence only. Avoid rescanning platform cohorts for every search candidate."""
    try:
        _, dims = _inspect(c, content_id, ranking=True)
    except LookupError:
        return {}
    return {key: d["summary"][:80] for key, d in dims.items() if d["status"] == "verified"}
