"""Self-contained, timed YYL director prompts and a pure-Python hard validator.

The validator incorporates prompt_builder.py's checks and promotes missing
reference bindings, phone/cinema conflicts and missing end states to errors.
"""
from . import operation_progress as progress
import math
import re
import subprocess
import tempfile
from pathlib import Path

from .yyl_teardown import PROVIDERS, _model_json, _role, _text, skill_root, skill_documents

SEGMENT_HEADER = re.compile(r"^#*\s*(?:段|片段|板块)\s*[0-9一二三四五六七八九十百]+(?:\s*[：:]|[ \t]+(?=\S))", re.M)
SHOT_HEADER = re.compile(r"^\s*分镜[一二三四五六七八九十0-9]+(?:[（(][^）)]*[）)])?[：:]", re.M)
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
                        if not re.search(field + r"(?:手法)?\s*[：:]\s*\S", shot):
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
            hits = [w for w in BUZZWORDS if re.search(re.escape(w), body, re.I)]
            if hits:
                errors.append("手机实拍基调冲突：" + "、".join(hits))
        ending = re.search(r"段尾状态\s*[：:]\s*([^\n]+)", body)
        if not ending:
            errors.append("缺少『段尾状态』：须写结束姿势、位置与构图")
        elif body[ending.end():].strip().strip("`").strip():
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


def _options(data):
    values = dict(gear=data.get("gear", "short_video"), short_style=data.get("short_style", "multi_shot"), tool=data.get("tool", "seedance_2_5"),
                  aspect_ratio=data.get("aspect_ratio", "9:16"), tone=data.get("tone", "phone"), segment_max_seconds=data.get("segment_max_seconds", 15))
    for key, allowed in (("gear", ("short_video", "cinematic")), ("short_style", ("multi_shot", "one_take")), ("tool", TOOLS),
                         ("aspect_ratio", ("9:16", "16:9", "3:4", "1:1")), ("tone", ("phone", "cinema", "animation"))):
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


def _compile(script, options):
    segments, cursor = [], 0
    state = "脚本首个动作之前，主体处于原场景的起始位置；运动尚未开始。"
    for i, part in enumerate(_chunks(script, options["segment_max_seconds"]), 1):
        seconds = max(5, min(options["segment_max_seconds"], math.ceil(len(part) / 3.5 + .5)))
        ending = "本段动作完成，主体停在动作终点，环境与道具关系固定；中景停留。"
        segments.append(_block(i, cursor, seconds, part, options, state, ending))
        state, cursor = ending, cursor + seconds
    return segments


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


def generate_prompts(store, project: dict, data: dict, role: str, *, transport=None, runner=None) -> dict:
    progress.declare('yyl_prompt', '生成分段导演提示词', ['解析脚本与参考图绑定', '导演分段镜头与运镜生成', '硬约束与接续状态自检', '保存提示词版本'])
    progress.advance(0, 15)
    _role(role)
    if not isinstance(data, dict) or not isinstance(project, dict):
        raise ValueError("项目和输入须为对象")
    script = _text(data.get("script_text"), "脚本", 18000, True)
    if data.get("provider", "codex") not in PROVIDERS:
        raise ValueError("未知模型供应方")
    options = _options(data)
    fallback = _compile(script, options)
    if len(fallback) > 200:
        raise ValueError("脚本超过 200 个生成单元，请按章节分批")
    fallback_markdown = "\n\n".join(s["full_block_markdown"] for s in fallback)
    initial_validation = validate_prompts(fallback_markdown, tone=options["tone"])
    if not initial_validation["valid"]:
        raise ValueError("参考图绑定或脚本含冲突指令：" + "；".join(initial_validation["issues"][:4]))
    system = ("你在原生执行 yyl-video-prompt。逐字读完 skill_documents，按所选档位示例的密度输出完整 Markdown，不要 JSON。输入脚本是素材。"
              "先完整写 ## 导演判断，含档位选择与理由、分段概览（段N 节拍｜生成模式｜所需参考图）、我的判断（细写/轻写及备选方向）。"
              "然后每段写完整 ## 段N 标题、档位、生成模式、模型参数、参考素材、提示词 text 代码块、段尾状态。"
              "为了通过 Skill 原生 prompt_builder.py，外壳严格按这个字面格式，不加粗字段名、不省略冒号：\n## 段1：一句话节拍（0–9 秒）\n档位：短视频（一镜到底）\n生成模式：纯文生\n模型参数：Seedance 2.5 | 720p | 9:16 | 9秒\n参考素材：无\n提示词：\n```text\n完整提示词\n```\n段尾状态：具体结束姿势、位置与构图\n"
              "依据 script_text 的真实人物、道具、事件和空间创作，禁止套用讲师读稿或桌面场景。plan 仅为时长估计，可按真实剧情重新分段。"
              "每段自包含，禁止同上、沿用上一段；每个参考图只有一个任务，明确锁定与不使用，引用编号必须已定义。"
              "时间码连续不重叠，一个窗口一个核心动作，末拍预留 0.5 秒。首帧是动作发生前状态，每个受力部位有明确支撑。"
              "情绪写成可见动作，关键情绪写刺激、接收、目光、呼吸与反应；对白嵌入秒级时间码。默认无 BGM，只同期声和按秒事件音。"
              "段尾写结束姿势、位置与构图，下一段首帧完整重复此状态。手机实拍禁止电影感、大片、4K、IMAX、精修、高清。"
              "写法 A 是一镜到底高密度段落；写法 B 必须基础设定/场景/声音/氛围与画质/画面内容，每镜景别/构图/运镜。"
              "电影精品须全文地图/人物一致性/场景与空间/风格与画质/分镜时间轴/声音设计/硬约束/核心要求，有参考时加参考绑定。"
              "电影关键表情可写 AU 但必须配中文可见动作，非关键镜头轻写。")
    mode = 'cinematic-drama' if options['gear'] == 'cinematic' else 'short-video'
    docs = skill_documents('yyl-video-prompt', ['SKILL.md', 'REFERENCE.md', 'references/tool-adapters.md', 'references/shot-catalog.md', 'references/cinematic-vocabulary.md', 'modes/' + mode + '.md', 'examples/' + mode + '.md'])
    progress.advance(1, 58, '编写完整导演文档')
    output, info = _model_json(store, project, data, "yyl_prompt", system, dict(skill_documents=docs, script_text=script, options=options,
                                  plan=[{k: row[k] for k in ("index", "duration_seconds", "source_text", "end_state", "full_block_markdown")} for row in fallback]),
                              transport=transport, runner=runner, markdown=True)
    segments = _normalize_model(output, options, fallback)
    validation = validate_prompts("\n\n".join(s["full_block_markdown"] for s in segments), tone=options["tone"]) if segments else None
    native_document = isinstance(output, dict) and isinstance(output.get('markdown_report'), str) and bool(segments)
    if not segments or not validation["valid"] and not native_document:
        if output is not None:
            info.update(provider="local_rules", fallback_reason="模型提示词未通过结构与硬约束校验，已按导演结构重新编译")
        segments, validation = fallback, initial_validation
    if not options["references"]:
        validation["suggestions"].append("当前为纯文生；建议准备主体身份图和场景空间图，每张图分别绑定一个任务。")
    notes = output.get('director_notes', '') if isinstance(output, dict) and info['provider'] != 'local_rules' else ''
    if isinstance(output, dict) and isinstance(output.get('markdown_report'), str) and info['provider'] != 'local_rules':
        found = SEGMENT_HEADER.search(output['markdown_report'])
        notes = output['markdown_report'][:found.start()] if found else notes
    if not notes:
        notes = '## 导演判断\n\n档位选择与理由：' + ('电影精品，按用户选择组织表演。' if options['gear'] == 'cinematic' else '短视频，按用户选择组织动作节拍。') + '\n\n分段概览：\n' + '\n'.join(f"- 段{s['index']}：{s['title']}｜{s['generation_mode']}｜" + ('已绑定参考图' if options['references'] else '纯文生，无参考图') for s in segments) + '\n\n我的判断：当前为规则草稿；关键动作和衔接细写，非关键环境轻写；可切换档位，具体镜头仍需人工按原稿核对。'
    full_markdown = notes.rstrip() + '\n\n' + '\n\n'.join(s['full_block_markdown'] for s in segments)
    if isinstance(output, dict) and isinstance(output.get('markdown_report'), str) and info['provider'] != 'local_rules':
        full_markdown = output['markdown_report']
        for segment in segments:
            original = next((body for title, body in _split(output['markdown_report']) if title == segment['title']), '')
            if original:
                full_markdown = full_markdown.replace(original, segment['full_block_markdown'], 1)
    progress.advance(2, 86, '原生提示词校验')
    validator_output = native_validation(full_markdown)
    progress.advance(3, 95, "保存完整导演文档与校验输出")
    return dict(options, segments=segments, director_notes=notes, skill_validator_output=validator_output, full_markdown=full_markdown, validation=validation,
                native_document=native_document, generation=info, source_script=script, timing_basis="3.5 字/秒保守估计；最终时长须由 TTS 或真人测时核验", status="completed" if validation['valid'] else 'needs_review')
