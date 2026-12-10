"""Self-contained, timed YYL director prompts and a pure-Python hard validator.

The validator incorporates prompt_builder.py's checks and promotes missing
reference bindings, phone/cinema conflicts and missing end states to errors.
"""
from . import operation_progress as progress
import json
import math
import re
import subprocess
import tempfile
from pathlib import Path

from .yyl_teardown import PROVIDERS, _model_json, _role, _text, skill_root, skill_documents, model_options, normalize_identity

SEGMENT_HEADER = re.compile(r"^#*\s*(?:段|片段|板块)\s*[0-9一二三四五六七八九十百]+(?:\s*[：:]|[ \t]+(?=\S))", re.M)
SHOT_HEADER = re.compile(r"^\s*(?:[-*]\s*)?(?:\*\*)?分镜[一二三四五六七八九十0-9]+(?:[（(][^）)]*[）)])?(?:\*\*)?[：:](?:\*\*)?", re.M)
TIME = re.compile(r"(\d+(?:\.\d+)?)\s*[-~—–到]\s*(\d+(?:\.\d+)?)\s*[秒s]")
REF = re.compile(r'\{\{\s*Node\s+["\']图片\s*(\d+)["\']\s*\}\}|(?:@?图片|参考图|@图像)\s*(\d+)')
REF_DEF = re.compile(r'^\s*(?:[-*]\s*)?(?:\{\{\s*Node\s+["\']图片\s*(\d+)["\']\s*\}\}|(?:@?图片|参考图|@图像)\s*(\d+))\s*[：:]([^\n]*)', re.M)
CINEMATIC_SECTIONS = ["全文地图", "人物一致性", "场景与空间", "风格与画质", "分镜时间轴", "声音设计", "硬约束", "核心要求"]
MULTI_SHOT_SECTIONS = ["基础设定", "场景", "声音", "氛围与画质", "画面内容"]
CARRY_OVER = ["同上", "沿用上一段", "延续上一段", "与上一段相同", "同段1", "参考上一段", "沿用段"]
PHONE_HINTS = ["手机实拍", "手机拍", "手机随手", "手机横着", "手机竖着", "手持手机", "前置自拍"]
BUZZWORDS = ["电影感", "大片", "4K", "IMAX", "精修", "高清"]
EMOTIONS = ["悲伤", "伤心", "难过", "痛苦", "愤怒", "生气", "恼火", "气愤", "大怒", "高兴", "开心", "快乐", "喜悦", "兴奋", "害怕", "恐惧", "惊恐", "惊慌", "羞愧", "羞耻", "尴尬", "惊讶", "吃惊", "震惊", "厌恶", "讨厌", "反感"]
DIMENSIONS = ["时间段", "人物目的", "情绪变化", "台词触发词", "面部动作与 AU", "目光与身体", "声音、呼吸与停顿", "结束状态与静止反应"]
TOOLS = {"seedance_2_5": "Seedance 2.5", "seedance_2_0": "Seedance 2.0", "libtv": "Seedance 2.5 (LibTV)", "dreamina": "Seedance 2.5 (Dreamina)"}
TOOLS['tt_ai'] = 'Seedance 2.5 (TT AI)'


def _split(text):
    starts = [m.start() for m in SEGMENT_HEADER.finditer(text)]
    if not starts:
        return [("段1", text)]
    return [(body.splitlines()[0].lstrip("#").strip(), body)
            for i, start in enumerate(starts) for body in [text[start:starts[i + 1] if i + 1 < len(starts) else len(text)]]]


def _emotion_patterns(label):
    return [rf"(?:很|非常|特别|十分|有点|有些){label}", rf"{label}(?:地|着)?(?:说|笑|哭|喊|叫)",
            rf"表现(?:得)?(?:很|非常|特别|十分)?{label}", rf"(?:显得|看起来)(?:很|非常|特别|十分)?{label}",
            rf"(?:情绪|表情|状态)[：:]\s*{label}(?=[。；，\n]|$)"]


def validate_prompts(markdown_text: str, *, tone: str = "auto") -> dict:
    if not isinstance(markdown_text, str):
        raise ValueError("提示词须为文本")
    if tone not in ("auto", "phone", "cinema", "animation"):
        raise ValueError("无效基调")
    segments, issues, suggestions = [], [], []
    for title, body in _split(markdown_text):
        errors, hints = [], []
        declaration = re.search(r"档位[：:]\s*(短视频|电影精品)", body)
        mode = declaration.group(1) if declaration else "电影精品" if "全文地图" in body or "核心要求" in body else "短视频" if any(w in body for w in ("基础设定", "画面内容", "一镜到底")) else ""
        if not declaration:
            errors.append("缺少明确『档位：短视频 / 电影精品』声明")
        definitions = {}
        for match in REF_DEF.finditer(body):
            slot = match[1] or match[2]
            if slot in definitions:
                errors.append(f"图片{slot}重复定义；一张图只能有一个任务")
            definitions[slot] = match[3]
            lock = re.search(r"锁定\s*([^；;]*?)(?:[；;]|不使用|$)", match[3])
            exclude = re.search(r"不使用\s*(.+)", match[3])
            if not lock or not re.search(r"[\w\u3400-\u9fff]", lock[1]) or not exclude or not re.search(r"[\w\u3400-\u9fff]", exclude[1]):
                errors.append(f"图片{slot}须写明『锁定…』与『不使用…』")
            lock_text = lock[1] if lock else ""
            tasks = [bool(re.search(pattern, lock_text)) for pattern in (r"脸|面部|服装|衣|人物|身份|角色", r"场景|空间|背景", r"风格|色板|画风")]
            if sum(tasks) > 1 or re.search(r"任务[一二123]|(?:同时|兼顾|以及|并且).*(?:背景|人物|构图|风格|场景)", lock_text):
                errors.append(f"图片{slot}承担多个任务，请拆成独立参考图")
        used = {a or b for a, b in REF.findall(body)}
        for slot in sorted(used - definitions.keys(), key=int):
            errors.append(f"正文引用了图片{slot}，但参考素材列表里未定义")
        generation = re.search(r"生成模式[：:]\s*([^\n]+)", body)
        uses_refs = bool(used) or bool(generation and not generation[1].startswith("纯文生"))
        if uses_refs and not definitions:
            errors.append("参考图生成模式须提供参考素材列表")
        if mode == "电影精品":
            for section in CINEMATIC_SECTIONS + (["参考绑定"] if uses_refs else []):
                if section not in body:
                    errors.append(f"缺少『{section}』块")
        elif mode == "短视频":
            multi = "多分镜" in body or "画面内容" in body or bool(SHOT_HEADER.search(body))
            if multi:
                for section in MULTI_SHOT_SECTIONS:
                    if section not in body:
                        errors.append(f"多分镜写法缺少『{section}』块")
                headers = list(SHOT_HEADER.finditer(body))
                if not headers:
                    errors.append("多分镜写法没有明确的分镜条目")
                for i, header in enumerate(headers):
                    shot = body[header.start():headers[i + 1].start() if i + 1 < len(headers) else len(body)]
                    for field in ("景别", "构图", "运镜"):
                        if not re.search(field + r"(?:手法)?(?:\*\*)?\s*[：:]\s*\S", shot):
                            errors.append(f"分镜 {i + 1} 缺少『{field}』")
                    if not TIME.search(header.group()):
                        hints.append(f"分镜 {i + 1} 建议标秒级时间窗")
                if "约束" not in body:
                    hints.append("多分镜末尾可加【约束——必须严格遵守】")
            else:
                if "约束" not in body:
                    errors.append("一镜到底写法缺少约束")
                if not any(w in body for w in ("音效", "声音", "环境声", "背景音乐")):
                    errors.append("一镜到底写法没写声音")
                if not TIME.search(body):
                    errors.append("一镜到底写法没有秒级时间码")
            if re.search(r"AU\d+", body):
                hints.append("短视频档不用 AU 编码，改成一句人话的表情变化")
        params = re.search(r"模型参数[：:]([^\n]+)", body)
        length = None
        if params:
            seconds = re.findall(r"(?<![\d.])(\d+(?:\.\d+)?)\s*(?:s|秒)", params[1])
            if seconds:
                length = float(seconds[-1])
                cap = 15 if re.search(r"2\.0", params[1]) else 30
                if length <= 0 or length > cap:
                    errors.append(f"单段 {length:g} 秒超过该模型上限 {cap} 秒或时长无效，需要拆段")
            else:
                errors.append("模型参数缺少单段时长")
        else:
            hints.append("没有『模型参数』行，提交时会缺参数")
        for phrase in CARRY_OVER:
            if phrase in body:
                errors.append(f"出现『{phrase}』：生成工具没有跨段记忆，每段要自包含")
                break
        phone = tone == "phone" or tone == "auto" and any(h in body for h in PHONE_HINTS)
        if phone:
            scrubbed = re.sub(r"(?:无|不|不要|杜绝|禁止|拒绝|没有|避免|勿)[^，。；;\n但而]{0,18}", "", body)
            hits = [w for w in BUZZWORDS if re.search(re.escape(w), scrubbed, re.I)]
            if hits:
                errors.append("手机实拍基调冲突：" + "、".join(hits))
        ending = re.search(r"段尾状态(?:\*\*)?\s*[：:]\s*([^\n]+)", body)
        if not ending:
            errors.append("缺少『段尾状态』：须写结束姿势、位置与构图")
        elif re.sub(r"(?m)^\s*(?:`+|-{3,}|\*{3,}|_{3,})\s*$", "", body[ending.end():]).strip():
            errors.append("段尾状态必须位于本段末尾")
        codes = TIME.findall(body)
        if not codes:
            errors.append("未发现明确时间码")
        # Header time ranges are global; prompt body time ranges are local.
        prompt_part = body.split("提示词：", 1)[-1] if "提示词：" in body else "\n".join(body.splitlines()[1:])
        for start, end in TIME.findall(prompt_part):
            if float(end) <= float(start) or length is not None and float(end) > length + 1e-6:
                errors.append("动作时间码无效或超出单段时长")
                break
        for label in EMOTIONS:
            if any(re.search(p, body) for p in _emotion_patterns(label)):
                errors.append(f"发现孤立情绪标签：'{label}'，请改写成可见动作")
        if re.search(r"情绪直接(?:变成|跳到)|(?:直接|突然)(?:变成|跳到)(?:悲伤|愤怒|开心|恐惧|厌恶|羞愧|惊讶)", body):
            errors.append("可能存在情绪跳跃，请增加动作与呼吸过渡")
        if mode == "电影精品" and not re.search(r"AU\d+", body):
            hints.append("关键表情处可补充 AU 编码做辅助校准（必须配人话描述）")
        if all(d in body for d in DIMENSIONS):
            hints.append("八维已齐全；日常镜头可轻量处理")
        segments.append(dict(title=title, segment=title, mode=mode, issues=errors, suggestions=hints))
        issues.extend(f"[{title}] {item}" for item in errors)
        suggestions.extend(f"[{title}] {item}" for item in hints)
    if not markdown_text.strip():
        issues.append("提示词为空")
    return dict(valid=not issues, segment_count=len(segments), segments=segments, issues=issues, suggestions=suggestions,
                **{"pass": not issues}, au_count=len(re.findall(r"AU\d+", markdown_text)), time_code_count=len(TIME.findall(markdown_text)))


def _reference(slot, tool):
    number = re.search(r"\d+", slot).group()
    return '{{Node "图片' + number + '"}}' if tool == "libtv" else "参考图" + number if tool == "dreamina" else '@图像' + number if tool == 'tt_ai' else "@图片" + number


def _valid_jpeg(path):
    try:
        p = Path(path)
        if not p.is_file() or p.is_symlink() or p.suffix.lower() not in (".jpg", ".jpeg"):
            return False
        if not 4 <= p.stat().st_size <= 20 * 1024 * 1024:
            return False
        with p.open("rb") as fh:
            return fh.read(3) == b"\xff\xd8\xff"
    except OSError:
        return False


def extract_breakdown_context(step1, *, project_dir=None):
    """Extract structured formulas, 6-column timeline, quant metrics and contact sheets from Step 1."""
    if not isinstance(step1, dict):
        return None
    has_content = step1.get("status") in ("completed", "ready") or bool(step1.get("timeline_alignment") or step1.get("formula"))
    if not has_content:
        return None
    formula = step1.get("formula") if isinstance(step1.get("formula"), dict) else {}
    timeline = [
        {k: str(row.get(k) or "").strip() for k in ("segment", "time_range", "visual", "spoken", "synergy", "why_effective")}
        for row in (step1.get("timeline_alignment") or [])
        if isinstance(row, dict) and any(str(row.get(k) or "").strip() for k in ("segment", "visual", "spoken"))
    ]
    metrics = step1.get("metrics_summary") if isinstance(step1.get("metrics_summary"), dict) else {}
    persona = step1.get("persona") if isinstance(step1.get("persona"), dict) else {}
    candidates = []
    for key in ("contact_sheet_paths",):
        for item in step1.get(key) or []:
            if isinstance(item, str):
                candidates.append(Path(item))
    for key in ("contact_sheet_path", "contact_sheet"):
        if isinstance(step1.get(key), str):
            candidates.append(Path(step1[key]))
    if project_dir is not None and Path(project_dir).is_dir():
        for jpg in sorted(Path(project_dir).glob("contact-sheet*.jpg")):
            candidates.append(jpg)
    images, seen = [], set()
    for p in candidates:
        if _valid_jpeg(p):
            resolved = str(p.resolve())
            if resolved not in seen:
                seen.add(resolved)
                images.append(Path(resolved))
    return dict(
        title=str(step1.get("title") or "已拆解参考作品").strip()[:200],
        platform=str(step1.get("platform") or "web"),
        author=step1.get("author"),
        url=step1.get("url"),
        archive_path=step1.get("archive_path"),
        archive_relpath=step1.get("archive_relpath"),
        source_kind=step1.get("source_kind") or ("archive" if step1.get("archive_relpath") else "step1"),
        formula={k: formula.get(k) for k in ("topic_formula", "structure_formula", "title_cover_formula", "visual_hook_formula", "pacing_formula", "adaptation_example") if k in formula},
        timeline_alignment=timeline[:60],
        metrics_summary={k: metrics.get(k) for k in ("duration_seconds", "cut_count", "avg_shot_sec", "palette_hex", "lighting_key") if metrics.get(k) is not None},
        visual_memory=persona.get("visual_memory"),
        audio_memory=persona.get("audio_memory"),
        top_3_takeaways=(step1.get("top_3_takeaways") or [])[:3],
        full_transcript=str(step1.get("full_transcript") or "").strip()[:18000],
        adapted_script=str(step1.get("adapted_script") or (formula.get("adaptation_example") or {}).get("spoken_script") or "").strip()[:18000],
        contact_sheet_images=images[:4],
    )


def infer_director_profile(breakdown, script_text=""):
    """Deterministically infer gear, short_style and tone from Step 1 breakdown metrics & visuals."""
    metrics = (breakdown or {}).get("metrics_summary") or {}
    formula = (breakdown or {}).get("formula") or {}
    timeline = (breakdown or {}).get("timeline_alignment") or []
    cuts = metrics.get("cut_count")
    avg_shot = metrics.get("avg_shot_sec")
    visual_blob = " ".join([
        str(formula.get("visual_hook_formula") or ""),
        str(formula.get("pacing_formula") or ""),
        str((breakdown or {}).get("visual_memory") or ""),
        *[str(r.get("visual") or "") for r in timeline[:10]],
    ])
    combined = visual_blob + " " + str(script_text or "")
    if re.search(r"动画|手绘|2D|二次元|卡通|平涂", combined):
        tone = "animation"
    elif re.search(r"电影摄影|ARRI|Alexa|胶片颗粒|文艺短片|电影感镜头", visual_blob) and not re.search(r"手机|真机|俯拍|自拍", visual_blob):
        tone = "cinema"
    else:
        tone = "phone"
    if (tone == "cinema" or (isinstance(avg_shot, (int, float)) and avg_shot >= 8.5)) and re.search(r"对手戏|微表情|沉默|对峙|电影剧情", combined) and not re.search(r"教程|实操|抖音|小红书|豆包|剪映|口播", combined):
        gear = "cinematic"
    else:
        gear = "short_video"
    if cuts == 0 or (re.search(r"一镜到底|全程不切|单镜到底", str(formula.get("pacing_formula") or "") + " " + visual_blob) and cuts in (None, 0, 1) and len(timeline) <= 2):
        short_style = "one_take"
    else:
        short_style = "multi_shot"
    tone_label = {"phone": "手机实拍", "cinema": "电影摄影", "animation": "动画基调"}[tone]
    gear_label = "电影精品档" if gear == "cinematic" else ("短视频档 · 一镜到底" if short_style == "one_take" else "短视频档 · 多分镜")
    if breakdown:
        clue = (f"原片 {cuts} 处切镜 / 平均 {avg_shot}s 一切" if cuts is not None and avg_shot else
                f"原片 {len(timeline)} 段音画时间轴" if timeline else f"拆解《{breakdown['title'][:20]}》")
        reason = f"已按{clue}自动匹配：{gear_label} · {tone_label}"
    else:
        reason = f"已按脚本节拍密度自动匹配：{gear_label} · {tone_label}"
    return dict(gear=gear, short_style=short_style, tone=tone, reason=reason)


def _parse_outline_or_script(raw_script, breakdown, reuse_mode):
    """Separate adaptation outline meta-bullets from actual spoken narration."""
    raw = (raw_script or "").strip()
    if reuse_mode == "recreate" and breakdown:
        spoken_rows = [r["spoken"] for r in breakdown.get("timeline_alignment") or [] if r.get("spoken") and not r["spoken"].startswith(("未对齐", "*（", "（"))]
        base = breakdown.get("full_transcript") or "\n".join(spoken_rows) or raw
        note = raw if raw and raw not in (breakdown.get("adapted_script"), breakdown.get("full_transcript")) else ""
        return (base or "还原原片镜头与动作节拍。").strip(), {"mode": "recreate", "director_note": note}
    outline_markers = re.findall(r"^\s*[-*•]?\s*(?:\*\*)?(选题|结构|画面想法|画面方案|标题|钩子)(?:\*\*)?\s*[：:]\s*(.+)$", raw, re.M)
    if not outline_markers:
        return raw, {"mode": "adapt", "is_outline": False}
    meta = {k: v.strip() for k, v in outline_markers}
    topic = re.sub(r"[《》\"“”]", "", meta.get("选题") or meta.get("标题") or (breakdown or {}).get("title") or "AI 实操方法").strip()
    structure_raw = meta.get("结构") or ""
    steps = [re.sub(r"^\s*\d+(?:\.\d+)?\s*[-~—–]\s*\d+(?:\.\d+)?\s*[sS秒]\s*", "", part).strip(" ：:*")
             for part in re.split(r"\s*[→➔➡\n]+\s*", structure_raw) if part.strip()]
    spoken_lines = []
    if topic:
        spoken_lines.append(f"刷到{topic[:46]}，其实不用复杂设备，今天手把手带你复刻出来。")
    for step_text in steps[:6]:
        cleaned = re.sub(r"\*\*|__|`|\[|\]", "", step_text).strip()
        if cleaned:
            spoken_lines.append(cleaned + ("。" if not cleaned.endswith(("。", "！", "？")) else ""))
    if not spoken_lines:
        spoken_lines.append(f"今天用最简单的方法完成{topic[:40]}，照着步骤做就能直接交作业。")
    return "\n".join(spoken_lines), {"mode": "adapt", "is_outline": True, "topic": topic, "structure_steps": steps, "visual_idea": meta.get("画面想法") or meta.get("画面方案") or ""}


def _options(data, breakdown=None, script=""):
    inferred = infer_director_profile(breakdown, script)
    raw_gear = data.get("gear", "short_video")
    raw_style = data.get("short_style", "multi_shot")
    raw_tone = data.get("tone", "phone")
    reuse_mode = data.get("reuse_mode", "adapt")
    if reuse_mode not in ("adapt", "recreate"):
        raise ValueError("无效生成参数：reuse_mode")
    if raw_gear not in ("auto", "short_video", "cinematic"):
        raise ValueError("无效生成参数：gear")
    if raw_style not in ("auto", "multi_shot", "one_take"):
        raise ValueError("无效生成参数：short_style")
    if raw_tone not in ("auto", "phone", "cinema", "animation"):
        raise ValueError("无效生成参数：tone")
    auto_flags = {k: v == "auto" for k, v in (("gear", raw_gear), ("short_style", raw_style), ("tone", raw_tone))}
    values = dict(
        gear=inferred["gear"] if raw_gear == "auto" else raw_gear,
        short_style=inferred["short_style"] if raw_style == "auto" else raw_style,
        tool=data.get("tool", "seedance_2_5"),
        aspect_ratio=data.get("aspect_ratio", "9:16"),
        tone=inferred["tone"] if raw_tone == "auto" else raw_tone,
        segment_max_seconds=data.get("segment_max_seconds", 15),
        reuse_mode=reuse_mode,
        use_breakdown=data.get("use_breakdown", True) is not False,
        auto_matched=dict(inferred, flags=auto_flags, active=any(auto_flags.values())),
    )
    for key, allowed in (("tool", TOOLS), ("aspect_ratio", ("9:16", "16:9", "3:4", "1:1"))):
        if values[key] not in allowed:
            raise ValueError("无效生成参数：" + key)
    if type(values["segment_max_seconds"]) is not int or not 5 <= values["segment_max_seconds"] <= 30:
        raise ValueError("单段上限须为 5–30 整秒")
    if values["tool"] == "seedance_2_0":
        values["segment_max_seconds"] = min(15, values["segment_max_seconds"])
    incoming = data.get("references", [])
    if not isinstance(incoming, list) or len(incoming) > 12:
        raise ValueError("参考图须为不超过 12 项的列表")
    refs = []
    for row in incoming:
        if not isinstance(row, dict) or not re.fullmatch(r"图片[1-9]\d{0,2}", str(row.get("slot", ""))) or row["slot"] in [r["slot"] for r in refs]:
            raise ValueError("参考图编号无效或重复")
        lock = _text(row.get("lock"), "参考图锁定任务", 240, True)
        exclude = _text(row.get("exclude"), "参考图排除项", 240, True)
        if any("\n" in s or any(word in s for word in CARRY_OVER) for s in (lock, exclude)):
            raise ValueError("参考绑定须为独立的单行说明")
        refs.append(dict(slot=row["slot"], lock=lock if lock.startswith("锁定") else "锁定" + lock,
                         exclude=exclude if exclude.startswith("不使用") else "不使用" + exclude))
    values["references"] = refs
    return values


def _clean(text, tone):
    # Applied to generated directions, never to the stored source_script.
    text = text.replace("```", "")
    for phrase in CARRY_OVER:
        text = text.replace(phrase, "本段独立描述")
    if tone == "phone":
        for word in BUZZWORDS:
            text = re.sub(re.escape(word), "自然实拍", text, flags=re.I)
    for label in EMOTIONS:
        for pattern in _emotion_patterns(label):
            text = re.sub(pattern, "嘴唇抿紧，目光停在对方脸上，缓慢呼气", text)
    text = re.sub(r"情绪直接(?:变成|跳到)|(?:直接|突然)(?:变成|跳到)(?:悲伤|愤怒|开心|恐惧|厌恶|羞愧|惊讶)", "先停顿半拍，再收紧手指并缓缓抬眼", text)
    return text


def _chunks(script, maximum):
    # Conservative planning rate: 3.5 visible characters/sec, final .5 sec reserved.
    capacity = max(8, int((maximum - .5) * 3.5))
    units = re.findall(r"[^。！？；\n]+[。！？；\n]*|[。！？；\n]+", script)
    parts, pending = [], ""
    for unit in units:
        while len(unit) > capacity:
            if pending:
                parts.append(pending.strip()); pending = ""
            split = max(unit.rfind(mark, 0, capacity + 1) + 1 for mark in ("，", ",", " ", "、", "："))
            split = split if split >= capacity // 2 else capacity
            parts.append(unit[:split].strip()); unit = unit[split:]
        if len(pending) + len(unit) > capacity:
            parts.append(pending.strip()); pending = ""
        pending += unit
    if pending.strip():
        parts.append(pending.strip())
    return parts or [script]


def _block(index, start, seconds, script, options, first_state, end_state):
    gear, style, tool, tone = (options[k] for k in ("gear", "short_style", "tool", "tone"))
    refs = options["references"]
    generation = "多图参考" if len(refs) > 1 else "首帧图生" if refs else "纯文生"
    params = f"{TOOLS[tool]} | 1080p | {options['aspect_ratio']} | {seconds}s"
    mode = "电影精品" if gear == "cinematic" else "短视频（" + ("一镜到底" if style == "one_take" else "多分镜") + "）"
    script = _clean(script, tone)
    # Reference-like strings in user dialogue are literal dialogue, not invented asset bindings.
    script = REF.sub(lambda m: "图号" + (m[1] or m[2]), script)
    title = f"段{index}：{script.splitlines()[0][:22]}（{start}–{start + seconds} 秒）"
    bindings = "\n".join(r["slot"] + "：" + r["lock"] + "；" + r["exclude"] for r in refs) or "无；建议准备：主体身份图（面部与服装）、场景空间图，每图独立一个任务。"
    bound = "；".join(_reference(r["slot"], tool) + " " + r["lock"] + "，" + r["exclude"] for r in refs)
    identity = bound or "脚本中的主体与角色；身份、服装和道具按原稿保持一致。"
    setup = "依脚本明确的场景与人物安排空间；未指定的身份、服装、道具不作事实补全。主体保持动作所需的自然支撑。"
    look = {"phone": "手机实拍，等效 26mm 主摄，轻微手持呼吸感，窗侧自然散射光，保留皮肤纹理，中性白平衡",
            "cinema": "ARRI Alexa 35，50mm 定焦，柔和侧光，低饱和暖肤色与冷灰背景，轻微胶片颗粒",
            "animation": "二维手绘动画，清晰轮廓与低饱和平涂，人物比例固定，窗侧柔和光影"}[tone]
    constraints = "【硬约束——必须严格遵守】每段独立完整；首帧为动作发生前状态；主体占画面高度约 55%，左右关系固定；动作先有刺激再响应，受力支撑点保持接触；最后 0.5 秒不安排新动作；无 BGM，仅同期声；无人物身份漂移。"
    reserve_start = seconds - .5
    count = max(1, math.ceil(reserve_start / (8 if gear == "cinematic" else 2 if style == "one_take" else 4)))
    ends = [round(reserve_start * i / count, 2) for i in range(count + 1)]
    # Each utterance is emitted exactly once and is inside its action window.
    utterances = [script[round(len(script) * i / count):round(len(script) * (i + 1) / count)].replace("\n", " ") for i in range(count)]
    actions = ["目光从原稿道具移向镜头，嘴角轻微收紧", "右手食指从桌面抬起，指向原稿道具上的一个条件", "把原稿道具推向画面中心，手掌继续由动作所在接触面支撑", "视线停在原稿道具，再缓慢抬眼回到镜头"]
    events = []
    for i in range(count):
        action = actions[i % len(actions)]
        event = f"{ends[i]:g}–{ends[i + 1]:g}秒：{action}；对白「{utterances[i]}」；声音保持自然，句末短促呼气。"
        events.append(event)
    sound = "无 BGM，仅保留室内环境底噪和清楚同期对白；0 秒轻微吸气，" + f"{min(2, reserve_start):g} 秒衣袖摩擦轻响，末拍安静停留。"
    if gear == "cinematic":
        prompt = f"【全文地图】{seconds} 秒，{options['aspect_ratio']}，以一次回应推动情节；时间段、人物目的、台词触发词随下面对白。\n"
        if refs:
            prompt += "【参考绑定】" + bound + "\n"
        prompt += "【人物一致性】" + identity + " 遵守 180 度轴线，视线落点固定。\n【场景与空间】" + setup + " 首帧：" + first_state + "\n【风格与画质】" + look + "\n【分镜时间轴】\n"
        for i, event in enumerate(events):
            prompt += (f"【镜头{i + 1}｜{ends[i]:g}–{ends[i + 1]:g}秒】\n景别：近景，肩部以上；构图：人物右侧，原稿道具左前景；运镜：50mm 固定机位。\n" + event +
                       "\n表演：接收到对白中的关键词后，先停住手指，再缓慢呼气，AU4 眉毛轻微下压（B），目光回到镜头；身体持续由原场景接触面支撑。\n")
        prompt += f"{reserve_start:g}–{seconds}秒：保持结束姿势，只有自然呼吸。\n【声音设计】{sound}\n{constraints}\n【核心要求】让观众看清对白触发的目光、手指和呼吸变化；用具体动作完成回应。"
    elif style == "multi_shot":
        prompt = "【基础设定】" + identity + "\n【道具】只使用原稿指定的道具，不额外引入原稿道具或讲师。\n【场景】" + setup + " 首帧：" + first_state + "\n【声音】" + sound + "\n【氛围与画质】" + look + "\n【画面内容】\n"
        for i, event in enumerate(events):
            prompt += f"分镜{i + 1}（{ends[i]:g}–{ends[i + 1]:g}秒）：\n景别：" + ("中景，腰部以上" if i % 2 == 0 else "特写，手指与原稿道具") + "；构图：人物右侧，原稿道具左前景，墙面在后；运镜：平视固定机位。\n画面内容：" + event + "\n"
        prompt += f"{reserve_start:g}–{seconds}秒：保持结束姿势与构图，自然呼吸。\n" + constraints
    else:
        prompt = (f"{seconds} 秒一镜到底，{options['aspect_ratio']}，{look}。【人物】{identity}【场景空间结构】{setup}首帧：{first_state}。" +
                  "".join("【" + event + "】" for event in events) + f"【{reserve_start:g}–{seconds}秒】保持结束姿势，自然呼吸。" +
                  "【运镜】机位离主体约 1.5 米，眼平高度，固定朝向，主体约占画面高度 55%，不切镜。【声音设计】" + sound + constraints)
    prompt += "\n结束姿势：" + end_state
    markdown = f"## {title}\n\n档位：{mode}\n生成模式：{generation}\n模型参数：{params}\n参考素材：\n{bindings}\n\n提示词：\n```text\n{prompt}\n```\n\n段尾状态：{end_state}"
    return dict(index=index, title=title, duration_seconds=seconds, generation_mode=generation, model_params=params,
                prompt_text=prompt, end_state=end_state, full_block_markdown=markdown, source_text=script)


def _sanitize_snippet(value, tone, limit=180):
    text = re.sub(r"[*_`<>]+|<br\s*/?>", " ", str(value or ""))
    text = re.sub(r"\s+", " ", text).strip(" ：:;；|")
    text = _clean(text, tone)
    text = REF.sub(lambda m: "要素" + (m[1] or m[2]), text)
    text = TIME.sub(lambda m: f"{m[1]}至{m[2]}拍", text)
    return text[:limit].strip()


def _parse_time_span(raw):
    m = re.search(r"(\d+(?:\.\d+)?)\s*[-~—–到]\s*(\d+(?:\.\d+)?)", str(raw or ""))
    if not m:
        return None
    start, end = float(m[1]), float(m[2])
    return round(end - start, 2) if end > start else None


def _extract_framing_cue(visual_text):
    vis = str(visual_text or "")
    framing = ("特写，核心细节与动作接触区" if "特写" in vis else
               "近景，主体上半身与焦点道具" if "近景" in vis else
               "全景，完整空间关系与主体动线" if "全景" in vis else
               "中景，主体半身与核心交互区")
    camera = ("俯拍微推稳镜" if "俯拍" in vis else
              "缓慢推镜聚焦" if ("推" in vis or "放大" in vis) else
              "轻幅跟拍稳镜" if ("跟" in vis or "移" in vis) else
              "平视固定稳镜")
    return framing, camera


def _block_from_beats(index, start, seconds, beats, spoken_chunk, options, first_state, end_state, breakdown, *, visual_idea=""):
    gear, style, tool, tone = (options[k] for k in ("gear", "short_style", "tool", "tone"))
    is_recreate = options.get("reuse_mode") == "recreate"
    refs = options["references"]
    generation = "多图参考" if len(refs) > 1 else "首帧图生" if refs else "纯文生"
    params = f"{TOOLS[tool]} | 1080p | {options['aspect_ratio']} | {seconds}s"
    mode = "电影精品" if gear == "cinematic" else "短视频（" + ("一镜到底" if style == "one_take" else "多分镜") + "）"
    bindings = "\n".join(r["slot"] + "：" + r["lock"] + "；" + r["exclude"] for r in refs) or "无；建议准备：主体身份图（面部与服装）、场景空间图，每图独立一个任务。"
    bound = "；".join(_reference(r["slot"], tool) + " " + r["lock"] + "，" + r["exclude"] for r in refs)
    visual_mem = _sanitize_snippet((breakdown or {}).get("visual_memory") or "", tone, 90) if is_recreate else _sanitize_snippet(visual_idea, tone, 90)
    hook_hint = _sanitize_snippet(((breakdown or {}).get("formula") or {}).get("visual_hook_formula") or "", tone, 90) if is_recreate else ""
    identity = bound or (
        f"还原拆解原片核心主体设定（{visual_mem}）；身份、服装与道具全程一致。" if (is_recreate and visual_mem) else
        f"按新题画面设定组织出镜主体（{visual_mem}）；身份、服装与道具保持前后一致。" if visual_mem else
        "脚本中的核心出镜主体；延续原片景别比例与切镜节奏，身份、服装和道具保持一致。"
    )
    setup = (
        f"复刻拆解原片视觉空间结构（{hook_hint}）；主体动作接触面稳固支撑。" if (is_recreate and hook_hint) else
        "依当前脚本明确的场景与道具布置空间，复用原片景别层次与构图留白；主体保持动作所需的自然支撑。"
    )
    palette = ((breakdown or {}).get("metrics_summary") or {}).get("palette_hex")
    palette_note = f"，主色板参考 {'/'.join(palette[:3])}" if isinstance(palette, list) and palette else ""
    look = {
        "phone": "手机实拍，等效 26mm 主摄，轻微手持呼吸感，自然室内散射光，保留真实材质纹理" + palette_note,
        "cinema": "ARRI Alexa 35，50mm 定焦，柔和侧逆光，低饱和层次与细腻胶片质感" + palette_note,
        "animation": "二维手绘动画，清晰轮廓与统一色板，角色比例稳定，柔和体积光" + palette_note,
    }[tone]
    constraints = "【硬约束——必须严格遵守】每段独立完整；首帧为动作发生前状态；主体占画面高度约 55%，左右关系固定；动作先有刺激再响应，受力支撑点保持接触；最后 0.5 秒不安排新动作；无 BGM，仅同期声；无人物身份漂移。"
    reserve_start = round(seconds - .5, 2)
    count = max(1, min(len(beats), max(1, int(reserve_start // 2))))
    ends = [round(reserve_start * i / count, 2) for i in range(count + 1)]
    clean_spoken = _sanitize_snippet(spoken_chunk, tone, 360)
    utterances = [clean_spoken[round(len(clean_spoken) * i / count):round(len(clean_spoken) * (i + 1) / count)].strip() for i in range(count)]
    raw_label = (beats[0].get("segment") if is_recreate else spoken_chunk.splitlines()[0]) or beats[0].get("segment")
    beat_label = _sanitize_snippet(raw_label, tone, 22) or f"节拍{index}"
    title = f"段{index}：{beat_label}（{start}–{start + seconds} 秒）"
    adapt_actions = [
        "主体进入起始动作并聚焦核心道具，接触面稳固支撑",
        "围绕关键细节完成一次清晰展示或推进动作，视线与手部同步落点",
        "承接上一拍反馈完成结果呈现，构图重心保持稳定",
        "动作平稳收束并回看核心焦点，留出清晰画面锚点",
    ]
    events, shot_blocks = [], []
    for i in range(count):
        beat = beats[min(i, len(beats) - 1)]
        framing, cam = _extract_framing_cue(beat.get("visual"))
        if is_recreate:
            vis = _sanitize_snippet(beat.get("visual"), tone, 130) or "主体面向镜头完成核心演示动作，手部与道具保持稳定接触"
        else:
            idea_prefix = (visual_mem[:46] + "，") if (visual_mem and i == 0) else ""
            vis = idea_prefix + adapt_actions[i % len(adapt_actions)]
        syn = _sanitize_snippet(beat.get("synergy"), tone, 50)
        line_part = f"；同期台词/原声「{utterances[i]}」" if utterances[i] else "；保留现场动作同期原声与呼吸停顿"
        syn_part = f"（协同节奏：{syn}）" if syn and syn != "待核验" else ""
        ev = f"{ends[i]:g}–{ends[i + 1]:g}秒：{vis}{syn_part}{line_part}。"
        events.append(ev)
        shot_blocks.append((i + 1, ends[i], ends[i + 1], framing, cam, ev))
    sound = "无 BGM，仅保留真实环境底噪与清晰同期人声/动作原声；0 秒轻微起拍呼吸，" + f"{min(2, reserve_start):g} 秒主体触碰接触面轻响，末拍安静停留。"
    if gear == "cinematic":
        prompt = f"【全文地图】{seconds} 秒，{options['aspect_ratio']}，按拆解叙事节拍推进；时间段、人物目的、台词触发词随分镜展开。\n"
        if refs:
            prompt += "【参考绑定】" + bound + "\n"
        prompt += "【人物一致性】" + identity + " 遵守 180 度轴线，视线落点稳定。\n【场景与空间】" + setup + " 首帧：" + first_state + "\n【风格与画质】" + look + "\n【分镜时间轴】\n"
        for num, s0, s1, framing, _cam, ev in shot_blocks:
            prompt += (f"【镜头{num}｜{s0:g}–{s1:g}秒】\n景别：{framing}；构图：主体居右三分线，焦点物居左前景；运镜：50mm 稳镜缓慢推进。\n{ev}\n"
                       "表演：接收到当前拍刺激后动作微停，AU4 眉头轻收并缓慢呼气，目光落向焦点物再抬眼回看；身体由原场景接触面持续支撑。\n")
        prompt += f"{reserve_start:g}–{seconds}秒：保持结束姿势，只有自然呼吸。\n【声音设计】{sound}\n{constraints}\n【核心要求】对齐原片节拍密度，让动作、视线与声音触发点严丝合缝。"
    elif style == "multi_shot":
        prompt = "【基础设定】" + identity + "\n【场景】" + setup + " 首帧：" + first_state + "\n【声音】" + sound + "\n【氛围与画质】" + look + "\n【画面内容】\n"
        for num, s0, s1, framing, cam, ev in shot_blocks:
            prompt += f"分镜{num}（{s0:g}–{s1:g}秒）：\n景别：{framing}；构图：核心主体区居中偏上，底部预留三分之一安全字幕区；运镜：{cam}。\n画面内容：{ev}\n"
        prompt += f"{reserve_start:g}–{seconds}秒：保持结束姿势与构图，自然呼吸。\n" + constraints
    else:
        prompt = (f"{seconds} 秒一镜到底，{options['aspect_ratio']}，{look}。【人物】{identity}【场景空间结构】{setup}首帧：{first_state}。"
                  + "".join("【" + ev + "】" for ev in events) + f"【{reserve_start:g}–{seconds}秒】保持结束姿势，自然呼吸。"
                  + "【运镜】机位距主体约 1.2 米，眼平稳镜跟随动作微移，主体约占画面高度 55%，全程不切镜。【声音设计】" + sound + constraints)
    prompt += "\n结束姿势：" + end_state
    markdown = f"## {title}\n\n档位：{mode}\n生成模式：{generation}\n模型参数：{params}\n参考素材：\n{bindings}\n\n提示词：\n```text\n{prompt}\n```\n\n段尾状态：{end_state}"
    return dict(index=index, title=title, duration_seconds=seconds, generation_mode=generation, model_params=params,
                prompt_text=prompt, end_state=end_state, full_block_markdown=markdown, source_text=spoken_chunk)


def _compile(script, options, breakdown=None, outline_meta=None):
    timeline = (breakdown or {}).get("timeline_alignment") if options.get("use_breakdown", True) else None
    if timeline:
        cap = options["segment_max_seconds"]
        if options.get("reuse_mode") == "recreate":
            groups, current, acc = [], [], 0.0
            for row in timeline:
                dur = _parse_time_span(row.get("time_range")) or 5.0
                dur = max(3.0, min(float(cap), dur))
                if current and (acc + dur > cap or len(current) >= 3):
                    groups.append((current, max(5, min(cap, round(acc)))))
                    current, acc = [], 0.0
                current.append(row)
                acc += dur
            if current:
                groups.append((current, max(5, min(cap, round(acc or 6)))))
            groups = groups[:60]
            segments, cursor = [], 0
            state = "首镜动作开始前，出镜主体与场景道具处于原片起始静止位，视线落向核心焦点。"
            for idx, (beats, est_sec) in enumerate(groups, 1):
                beat_spoken = " ".join(
                    r["spoken"] for r in beats
                    if r.get("spoken") and not str(r["spoken"]).strip().startswith(("未对齐", "*（", "（"))
                ).strip() or (script if idx == 1 else "")
                seconds = max(5, min(cap, max(est_sec, math.ceil(len(beat_spoken) / 4.2 + 1) if beat_spoken else est_sec)))
                last_vis = _sanitize_snippet(beats[-1].get("visual") or beats[-1].get("segment"), options["tone"], 46)
                ending = f"本段动作收束于「{last_vis or '核心展示定格'}」，主体与道具空间关系固定，停留半拍供下段衔接。"
                segments.append(_block_from_beats(idx, cursor, seconds, beats, beat_spoken, options, state, ending, breakdown))
                state, cursor = ending, cursor + seconds
            if segments:
                return segments
        else:
            visual_idea = str((outline_meta or {}).get("visual_idea") or "")
            if (outline_meta or {}).get("is_outline") and [ln.strip() for ln in script.splitlines() if ln.strip()]:
                raw_lines = [ln.strip() for ln in script.splitlines() if ln.strip()]
                spoken_parts = []
                for ln in raw_lines:
                    spoken_parts.extend(_chunks(ln, cap))
            else:
                spoken_parts = _chunks(script, cap)
            n_parts = max(1, len(spoken_parts))
            segments, cursor = [], 0
            state = "首镜动作开始前，脚本主体处于当前场景起始静止位，运动尚未开始。"
            for idx, part in enumerate(spoken_parts, 1):
                lo = (idx - 1) * len(timeline) // n_parts
                hi = max(lo + 1, idx * len(timeline) // n_parts)
                ref_beats = (timeline[lo:hi] or [timeline[min(idx - 1, len(timeline) - 1)]])[:3]
                seconds = max(5, min(cap, math.ceil(len(part) / 3.5 + .5)))
                end_cue = _sanitize_snippet(part, options["tone"], 32)
                ending = f"本段「{end_cue or '核心节拍'}」动作收束，主体与场景道具空间关系固定，停留半拍供下段衔接。"
                segments.append(_block_from_beats(idx, cursor, seconds, ref_beats, part, options, state, ending, breakdown, visual_idea=visual_idea))
                state, cursor = ending, cursor + seconds
            if segments:
                return segments
    segments, cursor = [], 0
    state = "脚本首个动作之前，主体处于原场景的起始位置；运动尚未开始。"
    for i, part in enumerate(_chunks(script, options["segment_max_seconds"]), 1):
        seconds = max(5, min(options["segment_max_seconds"], math.ceil(len(part) / 3.5 + .5)))
        ending = "本段动作完成，主体停在动作终点，环境与道具关系固定；中景停留。"
        segments.append(_block(i, cursor, seconds, part, options, state, ending))
        state, cursor = ending, cursor + seconds
    return segments


def _attach_continuity(segments, options):
    tool_ref = _reference("图片1", options["tool"])
    for idx, seg in enumerate(segments):
        if idx == 0:
            seg["continuity_tip"] = (
                f"首段起幅：按上方清单垫入参考图（{tool_ref}），生成完成后保留成片，供下一段截取尾帧。"
                if options.get("references") else
                "首段起幅：可直接纯文生或先垫入上方建议的主体定妆图；生成后保留成片用于截取尾帧。"
            )
        else:
            prev_end = str(segments[idx - 1].get("end_state") or "上段结束画面").strip()[:56]
            seg["continuity_tip"] = f"跨段无缝续接：截取『段{idx}』生成成片的最后一帧作为本段首帧/底图（{tool_ref}），承接尾态：{prev_end}"
    return segments


def _build_reference_prep(segments, options, breakdown):
    tool_ref = lambda n: _reference(f"图片{n}", options["tool"])
    items = []
    if options.get("references"):
        for i, ref in enumerate(options["references"], 1):
            items.append(dict(
                slot=ref["slot"],
                syntax=_reference(ref["slot"], options["tool"]),
                role="已绑定自定义参考图",
                lock=ref["lock"],
                exclude=ref["exclude"],
                image_prompt=f"{ref['lock']}，干净单一主体构图，{ref['exclude']}",
            ))
    else:
        vis_mem = str((breakdown or {}).get("visual_memory") or "").strip()
        hook_vis = str(((breakdown or {}).get("formula") or {}).get("visual_hook_formula") or "").strip()
        palette = ((breakdown or {}).get("metrics_summary") or {}).get("palette_hex") or []
        palette_str = "、".join(palette[:3]) if isinstance(palette, list) and palette else "自然中性色板"
        subject_desc = (vis_mem[:90] if vis_mem and vis_mem != "未核验稳定视觉符号" else
                        "出镜主角正面半身定妆照，服装与发型特征鲜明，自然平视眼神")
        scene_desc = (hook_vis[:90] if hook_vis else "主拍摄空间空镜底图，桌面与背景道具陈设干净，光线方向统一")
        items.append(dict(
            slot="图片1",
            syntax=tool_ref(1),
            role="核心主体 / 角色定妆图（建议准备）",
            lock="锁定人物/主角面部特征、发型与标志服装",
            exclude="不使用杂乱背景文字与多余路人",
            image_prompt=f"{subject_desc}，{options['aspect_ratio']} 画幅，光线干净，无字幕水印",
        ))
        items.append(dict(
            slot="图片2",
            syntax=tool_ref(2),
            role="主场景 / 空间环境底图（可选准备）",
            lock=f"锁定空间布局、机位透视与主色调（{palette_str}）",
            exclude="不使用图中原有临时人物与悬浮贴纸",
            image_prompt=f"{scene_desc}，色调参考 {palette_str}，{options['aspect_ratio']} 画幅，无人物空镜",
        ))
    if len(segments) > 1:
        items.append(dict(
            slot="尾帧续接图",
            syntax=tool_ref(1),
            role=f"跨段连续性锚点（共 {len(segments)} 段必用）",
            lock="锁定上一段最后一帧的人物姿态、道具位置与环境光影",
            exclude="避免跨段重新随机抽卡导致换脸或场景跳变",
            image_prompt="操作方法：第 1 段视频生成满意后，暂停在最后一帧截图保存，作为第 2 段的首帧/参考图1投喂（后续段依此类推）。",
        ))
    return items


def _normalize_model(value, options, fallback):
    if isinstance(value, dict) and isinstance(value.get('markdown_report'), str):
        text = value['markdown_report']
        if not SEGMENT_HEADER.search(text):
            return None
        segments = []
        for i, (title, block) in enumerate(_split(text), 1):
            prompt = re.search(r'```(?:text)?\n([\s\S]*?)\n```', block)
            field = lambda label: re.search(r'(?:\*\*)?' + label + r'(?:\*\*)?[：:\s]+([^\n]+)', block)
            ending, params, generation = (field(label) for label in ('段尾状态', '模型参数', '生成模式'))
            if not all((prompt, ending, params, generation)):
                return None
            seconds = re.findall(r'(\d+(?:\.\d+)?)\s*(?:s|秒)', params[1])
            if not seconds:
                return None
            converted = REF.sub(lambda m: _reference('图片' + (m[1] or m[2]), options['tool']), prompt[1])
            block = block[:prompt.start(1)] + converted + block[prompt.end(1):]
            segments.append(dict(index=i, title=title, prompt_text=converted, full_block_markdown=block,
                                 end_state=ending[1], model_params=params[1], generation_mode=generation[1], duration_seconds=float(seconds[-1])))
        return segments
    if isinstance(value, dict) and isinstance(value.get('segments'), list) and value['segments'] and all(isinstance(r, dict) and isinstance(r.get('full_block_markdown'), str) for r in value['segments']):
        return _normalize_model({'markdown_report': '\n\n'.join(r['full_block_markdown'] for r in value['segments'])}, options, fallback)
    if not isinstance(value, dict) or not isinstance(value.get("segments"), list) or len(value["segments"]) != len(fallback):
        return None
    segments = []
    for i, (row, base) in enumerate(zip(value["segments"], fallback), 1):
        if not isinstance(row, dict) or not isinstance(row.get("prompt_text"), str) or not row["prompt_text"].strip() or len(row["prompt_text"]) > 20000:
            return None
        if row.get("duration_seconds", base["duration_seconds"]) != base["duration_seconds"]:
            return None
        prompt = _clean(row["prompt_text"], options["tone"])
        prompt = REF.sub(lambda m: _reference("图片" + (m[1] or m[2]), options["tool"]), prompt)
        ending = _clean(str(row.get("end_state") or base["end_state"]), options["tone"]).strip()
        if not ending or "\n" in ending:
            ending = base["end_state"]
        # Use the deterministic production shell; the model owns scene direction only.
        shell = base["full_block_markdown"].split("提示词：", 1)[0]
        block = shell + "提示词：\n```text\n" + prompt + "\n```\n\n段尾状态：" + ending
        segments.append(dict(base, prompt_text=prompt, end_state=ending, full_block_markdown=block))
    return segments


def native_validation(markdown):
    validator = skill_root('yyl-video-prompt') / 'scripts/prompt_builder.py'
    if not validator.is_file():
        return '原生 prompt_builder.py 未安装；仅执行内置结构校验。'
    with tempfile.TemporaryDirectory(prefix='yyl-validate-', dir='/tmp') as tmp:
        path = Path(tmp) / 'prompts.md'
        path.write_text(markdown, encoding='utf-8')
        result = subprocess.run(['/usr/bin/python3', str(validator), '--validate', str(path)], capture_output=True, text=True, timeout=30)
        return result.stdout + result.stderr


def _breakdown_summary(breakdown):
    if not breakdown:
        return None
    metrics = breakdown.get("metrics_summary") or {}
    formula = breakdown.get("formula") or {}
    return dict(
        title=breakdown.get("title"),
        platform=breakdown.get("platform"),
        author=breakdown.get("author"),
        url=breakdown.get("url"),
        source_kind=breakdown.get("source_kind"),
        timeline_count=len(breakdown.get("timeline_alignment") or []),
        contact_sheet_count=len(breakdown.get("contact_sheet_images") or []),
        duration_seconds=metrics.get("duration_seconds"),
        cut_count=metrics.get("cut_count"),
        avg_shot_sec=metrics.get("avg_shot_sec"),
        palette_hex=metrics.get("palette_hex"),
        structure_formula=formula.get("structure_formula"),
        visual_hook_formula=formula.get("visual_hook_formula"),
        pacing_formula=formula.get("pacing_formula"),
    )


def generate_prompts(store, project: dict, data: dict, role: str, *, transport=None, runner=None) -> dict:
    progress.declare('yyl_prompt', '生成分段导演提示词', ['解析拆解结构与参考图方案', '多模态导演分段运镜生成', '硬约束与跨段续接自检', '保存提示词与投喂卡片'])
    progress.advance(0, 15)
    _role(role)
    if not isinstance(data, dict) or not isinstance(project, dict):
        raise ValueError("项目和输入须为对象")
    model_options(data)
    use_breakdown = data.get("use_breakdown", True) is not False
    breakdown = extract_breakdown_context(data.get("breakdown") or project.get("step1"), project_dir=data.get("project_dir")) if use_breakdown else None
    reuse_mode = data.get("reuse_mode", "adapt")
    if reuse_mode not in ("adapt", "recreate"):
        raise ValueError("无效生成参数：reuse_mode")
    raw_script = _text(data.get("script_text"), "脚本", 18000, required=not (reuse_mode == "recreate" and breakdown))
    script, outline_meta = _parse_outline_or_script(raw_script, breakdown, reuse_mode)
    if not script:
        raise ValueError("脚本须为长度有效的非空文本")
    options = _options(data, breakdown=breakdown, script=script)
    fallback = _compile(script, options, breakdown=breakdown, outline_meta=outline_meta)
    if len(fallback) > 200:
        raise ValueError("脚本超过 200 个生成单元，请按章节分批")
    fallback_markdown = "\n\n".join(s["full_block_markdown"] for s in fallback)
    initial_validation = validate_prompts(fallback_markdown, tone=options["tone"])
    if not initial_validation["valid"]:
        raise ValueError("参考图绑定或脚本含冲突指令：" + "；".join(initial_validation["issues"][:4]))
    reuse_instruction = ""
    if breakdown:
        if reuse_mode == "recreate":
            reuse_instruction = (
                "【核心任务：原片镜头级还原】当前提供了爆款视频拆解证据 breakdown_context（含五大爆款公式、六列音画时间轴 timeline_alignment、切镜密度及抽帧接触表图像）。"
                "请严格按原片的时间轴分段、景别切换、视觉钩子、角色关系与同期台词，1:1 还原出可直接投喂视频生成工具的分段导演提示词；若附带 director_note 则按其微调。"
            )
        else:
            reuse_instruction = (
                "【核心任务：同结构换题改编】当前提供了爆款视频拆解证据 breakdown_context（含五大爆款公式、六列音画时间轴 timeline_alignment、切镜节奏 ASD 及抽帧接触表图像）。"
                "请直接复用原片的视觉钩子结构、切镜频率、景别切换节奏与音画协同手法，将 script_text（或 outline_meta 中的新选题与画面想法）改编为可拍的分段导演提示词。"
                "注意：若输入含选题/结构/画面想法大纲，必须先转化为自然的人物动作与同期台词，严禁把『选题：』『结构：』等大纲标签写进人物对白！"
            )
    system = ("你在原生执行 yyl-video-prompt。逐字读完 skill_documents，按所选档位示例的密度输出完整 Markdown，不要 JSON。输入脚本与拆解报告是素材。"
              + reuse_instruction +
              "先完整写 ## 导演判断，含档位选择与理由、参考图准备建议与尾帧续接法、分段概览（段N 节拍｜生成模式｜所需参考图）、我的判断（细写/轻写及备选方向）。"
              "然后每段写完整 ## 段N 标题、档位、生成模式、模型参数、参考素材、提示词 text 代码块、段尾状态。"
              "为了通过 Skill 原生 prompt_builder.py，外壳严格按这个字面格式，不加粗字段名、不省略冒号，且所有说明必须写在 ## 段1 之前，最后一段的『段尾状态：...』之后严禁再附加任何总结文字：\n## 段1：一句话节拍（0–9 秒）\n档位：短视频（一镜到底）\n生成模式：纯文生\n模型参数：Seedance 2.5 | 720p | 9:16 | 9秒\n参考素材：无\n提示词：\n```text\n完整提示词\n```\n段尾状态：具体结束姿势、位置与构图\n"
              "依据真实人物、道具、事件和空间创作，禁止套用空洞的讲师读稿模板。plan 仅为时长估计，可按拆解节拍与真实剧情重新分段。"
              "每段自包含，禁止同上、沿用上一段；当 options.references 为空时，各段统一写『生成模式：纯文生』与『参考素材：无』（参考图准备与尾帧续接法写在 ## 导演判断 中，段内不写未定义的图片1）；当有参考图定义时，每行必须写『图片N：锁定单一要素；不使用排除要素』且一张图只锁定单一维度（人物或场景二选一，不可混写）。"
              "极重要：每段提示词代码块内的所有时间码必须从 0 秒重新起算（即 0 至本段模型参数秒数，例如第2段时长10秒，段内分镜只能写 0–4秒、4–9.5秒、9.5–10秒，绝对禁止在提示词正文里写 10–20秒 这类全局累计时间码）；时间码连续不重叠，一个窗口一个核心动作，末拍预留 0.5 秒。首帧是动作发生前状态，每个受力部位有明确支撑。"
              "情绪写成可见动作，关键情绪写刺激、接收、目光、呼吸与反应；对白嵌入秒级时间码。默认无 BGM，只同期声和按秒事件音。"
              "段尾写结束姿势、位置与构图，下一段首帧完整重复此状态。手机实拍禁止电影感、大片、4K、IMAX、精修、高清。"
              "写法 A 是一镜到底高密度段落；写法 B 必须基础设定/场景/声音/氛围与画质/画面内容，每镜景别/构图/运镜。"
              "电影精品须全文地图/人物一致性/场景与空间/风格与画质/分镜时间轴/声音设计/硬约束/核心要求，有参考时加参考绑定。"
              "电影关键表情可写 AU 但必须配中文可见动作，非关键镜头轻写。")
    mode = 'cinematic-drama' if options['gear'] == 'cinematic' else 'short-video'
    docs = skill_documents('yyl-video-prompt', ['SKILL.md', 'REFERENCE.md', 'references/tool-adapters.md', 'references/shot-catalog.md', 'references/cinematic-vocabulary.md', 'modes/' + mode + '.md', 'examples/' + mode + '.md'])
    progress.advance(1, 58, '结合拆解结构与接触表编写导演提示词' if breakdown else '编写完整导演文档')
    evidence_payload = dict(
        skill_documents=docs,
        script_text=script,
        raw_input_text=raw_script,
        outline_meta=outline_meta,
        options={k: v for k, v in options.items() if k != "auto_matched"},
        plan=[{k: row[k] for k in ("index", "duration_seconds", "source_text", "end_state", "full_block_markdown")} for row in fallback],
    )
    images = ()
    if breakdown:
        evidence_payload["breakdown_context"] = {k: v for k, v in breakdown.items() if k != "contact_sheet_images"}
        images = tuple(breakdown.get("contact_sheet_images") or ())
    output, info = _model_json(store, project, data, "yyl_prompt", system, evidence_payload,
                              transport=transport, runner=runner, images=images, markdown=True)
    segments = _normalize_model(output, options, fallback)
    validation = validate_prompts("\n\n".join(s["full_block_markdown"] for s in segments), tone=options["tone"]) if segments else None
    native_document = isinstance(output, dict) and isinstance(output.get('markdown_report'), str) and bool(segments)
    if not segments or not validation["valid"] and not native_document:
        if output is not None:
            info.update(provider="local_rules", fallback_reason="模型提示词未通过结构与硬约束校验，已按导演结构重新编译")
        segments, validation = fallback, initial_validation
    segments = _attach_continuity(segments, options)
    reference_prep = _build_reference_prep(segments, options, breakdown)
    if not options["references"]:
        validation["suggestions"].append("当前为纯文生；可按上方『开拍前参考图准备清单』先生成定妆/场景图，跨段使用尾帧截图续接。")
    notes = output.get('director_notes', '') if isinstance(output, dict) and info['provider'] != 'local_rules' else ''
    if isinstance(output, dict) and isinstance(output.get('markdown_report'), str) and info['provider'] != 'local_rules':
        found = SEGMENT_HEADER.search(output['markdown_report'])
        notes = output['markdown_report'][:found.start()] if found else notes
    if not notes:
        mode_desc = ("原片镜头级还原" if reuse_mode == "recreate" else "同结构换题改编") if breakdown else "独立脚本导演分镜"
        reason_line = options["auto_matched"]["reason"] if options["auto_matched"]["active"] else ("电影精品，按用户选择组织表演。" if options["gear"] == "cinematic" else "短视频，按用户选择组织动作节拍。")
        notes = (
            f"## 导演判断\n\n- **创作模式**：{mode_desc}"
            + (f"（复用拆解：《{breakdown['title']}》）" if breakdown else "")
            + f"\n- **档位与基调**：{reason_line}\n\n### 分段概览\n"
            + "\n".join(f"- 段{s['index']}：{s['title']}｜{s['generation_mode']}｜{s['continuity_tip']}" for s in segments)
        )
    full_markdown = notes.rstrip() + '\n\n' + '\n\n'.join(s['full_block_markdown'] for s in segments)
    if isinstance(output, dict) and isinstance(output.get('markdown_report'), str) and info['provider'] != 'local_rules':
        full_markdown = output['markdown_report']
        for segment in segments:
            original = next((body for title, body in _split(output['markdown_report']) if title == segment['title']), '')
            if original:
                full_markdown = full_markdown.replace(original, segment['full_block_markdown'], 1)
    progress.advance(2, 86, '原生提示词校验')
    validator_output = native_validation(full_markdown)
    progress.advance(3, 95, "保存完整导演文档与投喂卡片")
    return dict(
        options,
        segments=segments,
        reference_prep=reference_prep,
        breakdown_summary=_breakdown_summary(breakdown),
        director_notes=notes,
        skill_validator_output=validator_output,
        full_markdown=full_markdown,
        validation=validation,
        native_document=native_document,
        generation=info,
        source_script=raw_script or script,
        resolved_script=script,
        timing_basis="结合原片时间轴节拍与 3.5 字/秒口播预算估计；最终时长以生成成片与配音为准" if breakdown else "3.5 字/秒保守估计；最终时长须由 TTS 或真人测时核验",
        status="completed" if validation['valid'] else 'needs_review',
    )


def rewrite_segment(store, project: dict, data: dict, role: str, *, transport=None, runner=None) -> dict:
    """Rewrite a single director prompt segment in place while keeping cross-segment continuity."""
    progress.declare('yyl_prompt_rewrite', '局部重写单段提示词', ['读取当前段落与上下文衔接状态', '按修改意见重写本段镜头', '硬约束与跨段接续复检', '更新整篇提示词版本'])
    progress.advance(0, 18)
    _role(role)
    step2 = project.get("step2") if isinstance(project, dict) else None
    if not isinstance(step2, dict) or not isinstance(step2.get("segments"), list) or not step2["segments"]:
        raise ValueError("请先生成完整的分段导演提示词，再执行单段重写")
    idx = data.get("segment_index")
    if type(idx) is not int or not 0 <= idx < len(step2["segments"]):
        raise ValueError("待重写的段落编号无效")
    instruction = _text(data.get("instruction"), "单段修改意见", 1000, True)
    model_options(data)
    options = _options({**{k: step2[k] for k in ("gear", "short_style", "tool", "aspect_ratio", "tone", "segment_max_seconds", "references") if k in step2},
                        "reuse_mode": step2.get("reuse_mode", "adapt"), "use_breakdown": step2.get("use_breakdown", True)})
    segments = [dict(s) for s in step2["segments"]]
    target = segments[idx]
    prev_end = segments[idx - 1]["end_state"] if idx > 0 else "首段起始静止画面，动作发生前状态"
    next_title = segments[idx + 1]["title"] if idx + 1 < len(segments) else None
    breakdown = extract_breakdown_context(project.get("step1"), project_dir=data.get("project_dir")) if step2.get("use_breakdown", True) else None
    system = (
        f"你在原生执行 yyl-video-prompt 的单段精修。只重写『段{idx + 1}』这一段，输出完整的单个 ## 段{idx + 1}：... Markdown 块，不要输出其他段落或多余解释。"
        "严格保留字面外壳字段（档位、生成模式、模型参数、参考素材、提示词 ```text 代码块、段尾状态），最后一行必须是『段尾状态：...』。"
        "必须满足用户的修改意见 instruction，同时首帧严格承接 prev_end_state，每段自包含（禁止同上/沿用上一段），提示词代码块内时间码必须从 0 秒重新起算且不得超过本段模型参数时长（禁止写跨段累计秒数），末拍预留 0.5 秒，手机实拍禁用电影感/4K/大片/高清。"
    )
    progress.advance(1, 55, f"正在按修改意见重写段{idx + 1}")
    evidence = dict(
        segment_number=idx + 1,
        instruction=instruction,
        current_segment=target,
        prev_end_state=prev_end,
        next_segment_title=next_title,
        options={k: v for k, v in options.items() if k != "auto_matched"},
        breakdown_summary=_breakdown_summary(breakdown),
    )
    images = tuple(breakdown.get("contact_sheet_images") or ()) if breakdown else ()
    output, info = _model_json(store, project, {**data, "rewrite_nonce": f"{idx}:{instruction}:{target.get('prompt_text', '')[:120]}"},
                              "yyl_prompt_rewrite", system, evidence, transport=transport, runner=runner, images=images, markdown=True)
    replaced = None
    parsed = _normalize_model(output, options, [target]) if output else None
    if parsed:
        cand = parsed[0]
        header = re.sub(r"^段\d+", f"段{idx + 1}", cand["title"])
        block_md = re.sub(r"^#*\s*段\d+", f"## 段{idx + 1}", cand["full_block_markdown"].strip(), count=1)
        cand.update(index=idx + 1, title=header, full_block_markdown=block_md, source_text=target.get("source_text", ""))
        check = validate_prompts(cand["full_block_markdown"], tone=options["tone"])
        if check["valid"]:
            replaced = cand
    if replaced is None:
        clean_note = _sanitize_snippet(instruction, options["tone"], 140)
        dur = int(round(float(target.get("duration_seconds") or 8)))
        start_sec = sum(int(round(float(s.get("duration_seconds") or 8))) for s in segments[:idx])
        beat = dict(segment=target.get("title", f"段{idx + 1}").split("：", 1)[-1].split("（", 1)[0],
                    visual=clean_note, spoken=target.get("source_text") or "", synergy="导演局部精修")
        end_state = f"完成「{clean_note[:32]}」动作后稳定停驻，主体与空间构图锁定。"
        replaced = _block_from_beats(idx + 1, start_sec, max(5, min(options["segment_max_seconds"], dur)),
                                     [beat], target.get("source_text") or clean_note,
                                     dict(options, reuse_mode="recreate"), prev_end, end_state, breakdown)
        if output is not None:
            info.update(provider="local_rules", fallback_reason="单段模型输出未过硬约束，已按精修规则安全编译")
    replaced["last_rewrite_instruction"] = instruction
    segments[idx] = replaced
    segments = _attach_continuity(segments, options)
    notes = (step2.get("director_notes") or "## 导演判断").rstrip()
    full_markdown = notes + "\n\n" + "\n\n".join(s["full_block_markdown"] for s in segments)
    progress.advance(2, 85, "复检整篇硬约束与跨段衔接")
    validation = validate_prompts("\n\n".join(s["full_block_markdown"] for s in segments), tone=options["tone"])
    validator_output = native_validation(full_markdown)
    progress.advance(3, 96, "保存更新后的分段提示词")
    updated = dict(
        step2,
        segments=segments,
        reference_prep=_build_reference_prep(segments, options, breakdown),
        full_markdown=full_markdown,
        validation=validation,
        validated=validation.get("valid") is True,
        skill_validator_output=validator_output,
        last_rewrite=dict(segment_index=idx, instruction=instruction, generation=info),
        status="completed" if validation["valid"] else "needs_review",
    )
    return updated
