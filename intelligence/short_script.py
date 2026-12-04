"""Source-bound short scripts. All timeline arithmetic uses integer milliseconds."""
import hashlib
import math
import re
from copy import deepcopy

from . import catalog, original_topics


VERSION = "short-script-v1"
TYPES = ("AI 知识科普", "工具演示", "教学口播", "行业新闻", "创意短片", "剧情短片", "课程宣传", "品牌宣传", "获客短视频")
TYPE_STAGING = {
    "AI 知识科普": "用概念卡与反例卡作对照", "工具演示": "同屏对照真实操作与结果",
    "教学口播": "讲师面对镜头，用原创板书说明", "行业新闻": "从有出处的原文卡切至解读卡",
    "创意短片": "用两幅原创构图表现同一信息", "剧情短片": "同一角色先遇到困难，再演示解决过程",
    "课程宣传": "用课程资料中可核对的一项练习展示学习目标", "品牌宣传": "用自制教学道具展示教学方式",
    "获客短视频": "展示一项自测练习，观众可自行判断学习需求",
}
# Each row stays within one teaching objective: opening, central instruction, worked example, takeaway.
WRITING = {
    "AI 知识科普": ("懂概念却不会认？", "用反例辨别。", "先写一个定义。", "把不符合定义的例子放到另一边。", "能分清反例，就懂了边界。"),
    "工具教学": ("入口找错了？", "核对入口。", "先对照官方入口。", "把实际页面和原文中的入口逐项核对。", "入口对应上，再开始操作。"),
    "实操教程": ("学完还不会做？", "先定验收条件。", "先写下过关条件。", "用一个输入试一次，对照预期结果。", "对得上条件，这次练习才过关。"),
    "行业新闻解读": ("已经发布了吗？", "核对原文。", "区分发布和预告。", "圈出公告原话，把尚未发布的移到另一栏。", "原文明确的，才算已发布。"),
    "认知反差": ("猜的能验证吗？", "对照结果。", "固定同一条件。", "先写下预测，再揭开同条件下的结果。", "条件一致，差异才有意义。"),
    "职场效率": ("做完还要返工？", "先定复核项。", "输入和复核分开。", "给可复用输入做模板，把复核项另列一行。", "保留人工复核这一环。"),
    "创意展示": ("哪里变了？", "只改一处。", "两稿只改一处。", "并排展示两张自制草图，标出改变的条件。", "只改一处，就能看出差异。"),
    "企业应用案例": ("效果有依据吗？", "找公开环节。", "先定位应用环节。", "将公开材料提到的环节标在流程图上。", "只说明已公开的环节。"),
    "学习避坑": ("照做还出错？", "先查条件。", "先看适用条件。", "对照原文，把不满足的条件单独圈出。", "补齐条件，再试一次。"),
    "课程获客": ("这门课适合你吗？", "先做自测。", "核对课程学习目标。", "把自己的练习目标对照已登记课程方向。", "目标相符，再了解课程。"),
}
TEXT_KEYS = ("visual", "action", "narration", "subtitle", "sound", "transition", "material_source")
EDITABLE = set(TEXT_KEYS) | {"start_ms", "end_ms", "independent_generation", "asset_ids"}
GENESIS = ("format_version", "target_platform", "target_audience", "creative_brief", "script_type", "video_goal",
           "core_point", "target_problem", "source_ids", "risk_notes", "timing_policy")
FILLER = re.compile(r"^(?:大家好|各位好|哈喽|今天[我咱]们(?:来|要)|欢迎(?:来到|收看))")
CTA = re.compile(r"点(?:个)?关注|关注我|点赞|收藏(?:起来|这条|本条)|转发|私信|评论区|扫码|立即报名|点击链接")
PLATFORM_LABEL = {"douyin": "抖音", "xiaohongshu": "小红书", "bilibili": "哔哩哔哩", "weibo": "微博"}


def signature(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def options(topic, body, clean, timing_policy):
    direction = topic.get("direction", "AI 知识科普")
    kind = body.get("script_type", {"工具教学": "工具演示", "实操教程": "教学口播", "行业新闻解读": "行业新闻",
                                    "课程获客": "课程宣传", "创意展示": "创意短片"}.get(direction, "AI 知识科普"))
    if kind not in TYPES:
        raise ValueError("脚本类型无效")
    if kind == "课程宣传" and not topic.get("course_ids"):
        raise ValueError("课程宣传须先在选题中匹配可核验的课程")
    platform = body.get("target_platform", (topic.get("recommended_platforms") or ["douyin"])[0])
    if not isinstance(platform, str) or platform not in PLATFORM_LABEL:
        raise ValueError("目标平台无效")
    audience = topic.get("audience") or ["希望学习 AI 技能的人群"]
    default_audience = "、".join(audience) if isinstance(audience, list) else audience
    creative = body.get("creative_brief") or topic.get("original_expression") or topic.get("exercise") or "制作原创对照卡"
    return dict(format_version=VERSION, target_platform=platform,
                target_audience=clean(body.get("target_audience", default_audience), "目标受众", 160),
                creative_brief=clean(creative, "创意", 500), script_type=kind,
                video_goal=topic.get("video_goal") or "能独立完成这项练习",
                core_point=topic.get("core_point") or topic.get("exercise") or topic["title"],
                target_problem=topic.get("target_problem") or topic["title"],
                source_ids=topic.get("source_ids") or [topic["source"]["content_id"]],
                risk_notes=topic.get("content_risks", []) + topic.get("claims_to_verify", []),
                timing_policy=timing_policy)


def roles(duration):
    if duration < 9:
        return ["钩子与核心点"]
    if duration < 13:
        return ["开场", "核心信息", "简短结尾"]
    if duration < 18:
        return ["钩子", "知识讲解或演示", "价值结尾"]
    if duration < 23:
        return ["痛点", "核心知识", "案例", "结尾"]
    if duration < 28:
        return ["开场", "简短铺垫", "核心教学", "演示", "结尾"]
    return ["开场", "场景铺垫", "讲解", "演示", "总结与引导"]


def spans(seconds):
    names = roles(seconds)
    if len(names) == 1:
        return [(names[0], 0, seconds * 1000)]
    # The hook is visible immediately. Give the central worked example more room than the close.
    weights = {3: [0.63, 0.37], 4: [0.34, 0.43, 0.23], 5: [0.17, 0.27, 0.38, 0.18]}[len(names)]
    edges = [0, 3]
    for i in range(1, len(weights)):
        edges.append(3 + round((seconds - 3) * sum(weights[:i])))
    edges.append(seconds)
    return [(name, start * 1000, end * 1000) for name, start, end in zip(names, edges, edges[1:])]


def estimate(text, policy):
    """Return a planning estimate, not a measured reading. Separately account for technical notation."""
    formulas = re.findall(r"(?:\b[A-Za-z0-9.]+\s*[=+*/×÷^]\s*)+[A-Za-z0-9.]+", text)
    spoken = re.sub(r"(?:\b[A-Za-z0-9.]+\s*[=+*/×÷^]\s*)+[A-Za-z0-9.]+", "", text)
    english = re.findall(r"[A-Za-z]+", spoken)
    digits = re.findall(r"\d+(?:\.\d+)?", spoken)
    han = len(re.findall(r"[\u3400-\u9fff]", spoken))
    punctuation_ms = 70 * len(re.findall(r"[，。！？、：；,!.?]", text))
    english_ms = sum(max(300, len(w) * (260 if w.isupper() else 115)) for w in english)
    numeric_ms = sum(max(350, len(w) * 260) for w in digits)
    formula_ms = sum(max(900, len(f.replace(" ", "")) * 330) for f in formulas)
    extra = english_ms + numeric_ms + formula_ms + punctuation_ms
    return {"han_characters": han, "english_ms": english_ms, "number_ms": numeric_ms, "formula_ms": formula_ms,
            "fast_ms": math.ceil(han * 1000 / policy["fast_cps"]) + extra,
            "comfortable_ms": math.ceil(han * 1000 / policy["comfortable_cps"]) + extra}


def _lesson(topic, direction):
    subject = re.sub(r"\s+", "", topic.get("subject", "")).lower()
    # These are self-authored classroom exercises, never quotes or claims about the source video's scenes.
    if direction in ("AI 知识科普", "认知反差", "学习避坑"):
        if any(t in subject for t in ("视频", "seedance", "sora")):
            return ("持杯就是举杯？", "看杯子的位置。", "举杯要看到从低到高。", "一组图里杯子从低到高；另一组只是握杯不动。", "握着杯子，不能证明举杯。")
        if any(t in subject for t in ("rag", "检索", "问答")):
            return ("答得像就对吗？", "对照原文。", "检索后，核对答案的依据。", "假设文档写周三开会，回答周五，就和依据冲突。", "查到原文，还要核对答案。")
        if any(t in subject for t in ("提示词", "prompt")):
            return ("写得长就准吗？", "写清要求。", "明确希望得到什么输出。", "把“总结一下”改成“列三条要点”，输出要求更清楚。", "长短不能代替具体要求。")
    if direction == "实操教程":
        if any(t in subject for t in ("视频", "seedance", "sora")):
            return ("动作做对了吗？", "先定动作。", "先写一个验收动作。", "比如要求举杯，就看杯子是否真的被举起。", "动作对得上，才算过关。")
        if any(t in subject for t in ("rag", "检索", "问答")):
            return ("答案有出处吗？", "找一句原文。", "把答案对回原文。", "给一段文档，问一个能在段中找到答案的问题。", "答案有原文可查，才过关。")
        if any(t in subject for t in ("提示词", "prompt")):
            return ("改完更准确吗？", "固定输入。", "用同一输入测试两版。", "先写出要保留的信息，再对照两次输出。", "看哪版符合标准。")
    return WRITING.get(direction, WRITING["AI 知识科普"])


def compose(topic, script, duration, variant=0):
    direction = topic.get("direction", "AI 知识科普")
    hook, short, teach, example, end = _lesson(topic, direction)
    subject = topic.get("subject") or topic["title"]
    core = script["core_point"]
    policy = script["timing_policy"]
    original_point = original_topics.DIRECTIONS.get(direction, (None, None, ""))[2]
    custom = (topic.get("topic_agent_version") and topic.get("version", 1) > 1 and
              original_point and original_point not in core and direction not in ("企业应用案例", "课程获客"))
    if custom:
        hook, short, teach, example, end = ("哪一步最容易漏？", "核对标记处。", core,
                                           script["creative_brief"], "回到这项条件核对。")
    if variant % 2:
        if hook.endswith("？"):
            hook = hook[:-1] + "吗？" if not any(t in hook for t in ("吗", "哪", "不", "怎么", "就", "错")) else "试试看：" + hook
        example = "举个例子，" + example
        end = "记住：" + end
    methods = TYPE_STAGING[script["script_type"]]
    names = spans(duration)
    shots = []
    for i, (role, start, stop) in enumerate(names):
        one = len(names) == 1
        demo = role in ("案例", "演示", "知识讲解或演示", "核心信息", "核心教学", "讲解", "核心知识")
        recording = script["script_type"] == "工具演示" and demo
        if i == 0:
            line = hook
            visual = f"以「{subject}」为题，同框呈现问题「{hook}」与演示对象"
            movement = f"指向涉及「{script['target_problem']}」的卡片，第一帧呈现问题"
            if one:
                # Keep one deliverable, with the answer also visible when the spoken line is very short.
                line = hook + short
                if custom and estimate(core, policy)["fast_ms"] < stop - 250:
                    line = core
                visual += f"；翻开答案卡「{teach}」，用自制示例说明：{example}"
            elif duration <= 12:
                visual += f"；首屏问题下显示答案线索「{teach}」"
        elif role in ("场景铺垫", "简短铺垫"):
            line, visual, movement = "先看这一项。", f"把「{subject}」放进观众熟悉的桌面练习场景", "把镜头推近到本次练习所需的一个输入"
        elif i == len(names) - 1:
            line, visual, movement = end, f"展示「{core}」的核对结果，停留供观众检查", "把最终结果与同一知识点的判断条件并排"
        elif role in ("演示", "案例"):
            line, visual, movement = example, f"用本团队自制样例演示「{core}」", script["creative_brief"]
        else:
            line, visual, movement = teach, f"将「{core}」排成一张知识卡，结合「{subject}」演示", script["creative_brief"]
            # Respect short, author-edited wording. Longer points remain intact in the visual plan.
            spoken = re.sub(r"^围绕[^，]+，", "", core)
            if (custom or not core.startswith("围绕")) and estimate(spoken, policy)["comfortable_ms"] < stop - start - 250:
                line = spoken
            if len(names) == 3:
                visual += f"；自制练习展示：{example}"
                if not custom and core.startswith("围绕") and estimate(example, policy)["fast_ms"] <= stop - start - 250:
                    line = example
        if variant and i == 0:
            closeups = {"开场": "先让观众看到结果，再露出判断条件", "痛点": "先示范失误，再指出卡住的地方"}
            movement += "；" + closeups.get(role, "先翻出对照卡，再指向核验线索")
        if variant % 2:
            visual += "；用近景从结果回看对应条件"
            movement += "；手指沿依据回到结果"
        if variant % 3 == 2:
            visual += "，改用上下构图呈现对照"
        if i == 0:
            visual += f"。面向{script['target_audience']}，按{PLATFORM_LABEL[script['target_platform']]}观看场景编排；{methods}。创意：{script['creative_brief']}"
        budget = stop - start - script["timing_policy"]["reserve_ms"]
        if i == 0 and variant and estimate(line, policy)["fast_ms"] > budget:
            line = _lesson(topic, direction)[0] if not one else short
        if i and estimate(line, script["timing_policy"])["fast_ms"] > budget:
            line = short if estimate(short, script["timing_policy"])["fast_ms"] <= budget else ""
        shot = dict(shot_id=f"shot-{i + 1}", role=role, start_ms=start, end_ms=stop, visual=visual,
                    action=movement, narration=line, subtitle=line or short,
                    sound="轻微翻卡声，避开旁白" if i == 0 else "保留干净环境底噪",
                    transition="结束定格" if i == len(names) - 1 else "动作匹配硬切",
                    material_source="计划自行录制真实屏幕，登记授权后使用；参数文字和标注后期添加" if recording else "原创人物与场景示意；知识卡及字幕后期合成",
                    independent_generation=not recording, asset_ids=[], source_ids=list(script["source_ids"]), core_point=core)
        shots.append(shot)
    return shots


def edit(shots, body, clean, asset_exists):
    shots = deepcopy(shots)
    if sum(key in body for key in ("shots", "patch", "text")) != 1 or ("shot_index" in body) != ("patch" in body):
        raise ValueError("请选择一种修改方式；局部修改须指定镜头")
    if "shots" in body:
        incoming = body["shots"]
        if not isinstance(incoming, list) or len(incoming) != len(shots):
            raise ValueError("镜头列表须逐镜对应原稿；调整结构请使用时长改编")
        changes = []
        for old, row in zip(shots, incoming):
            if not isinstance(row, dict) or row.get("shot_id") != old["shot_id"]:
                raise ValueError("镜头 ID 与原稿不一致")
            if any(key not in EDITABLE and (key not in old or row[key] != old[key]) for key in row):
                raise ValueError("原始来源、核心点和实测字段不可改写")
            changes.append({k: row[k] for k in EDITABLE.intersection(row)})
    elif "patch" in body:
        index = catalog.integer(body.get("shot_index"), 0, len(shots) - 1)
        patch = body["patch"]
        if not isinstance(patch, dict) or not patch or patch.keys() - EDITABLE:
            raise ValueError("镜头修改项无效")
        changes = [patch if i == index else {} for i in range(len(shots))]
    elif "text" in body:
        parts = clean(body["text"], "脚本", 2000).splitlines()
        if len(parts) > len(shots):
            raise ValueError("旁白行数超过镜头数，请逐镜编辑")
        changes = [{"narration": parts[i] if i < len(parts) else "", "subtitle": parts[i] if i < len(parts) else ""}
                   for i in range(len(shots))]
    else:
        raise ValueError("请选择镜头并填写要修改的字段")
    for shot, patch in zip(shots, changes):
        for key, value in patch.items():
            if key in TEXT_KEYS:
                limit = 600 if key == "narration" else 1200
                shot[key] = "" if value == "" and key in ("narration", "subtitle") else clean(value, key, limit)
            elif key in ("start_ms", "end_ms"):
                # Non-positive/gapped/out-of-range layouts may be saved as drafts, never produced.
                shot[key] = catalog.integer(value, -60000, 120000)
            elif key == "independent_generation":
                shot[key] = catalog.flag(value)
            else:
                ids = catalog.strings(value)
                if len(ids) > 20 or any(not asset_exists(asset_id) for asset_id in ids):
                    raise ValueError("素材 ID 未登记或已失去授权")
                shot[key] = ids
    return shots


def valid_observation(row, shot):
    """A read references this spoken line and the actual sample count of the measured recording."""
    line = shot.get("narration")
    if not isinstance(row, dict) or not isinstance(line, str):
        return False
    if (row.get("shot_id") != shot.get("shot_id") or row.get("narration_sha256") != signature(line)
            or row.get("method") not in ("local_tts", "human_recording")):
        return False
    evidence = row.get("evidence")
    if not isinstance(evidence, dict) or not isinstance(evidence.get("audio_sha256"), str):
        return False
    if not re.fullmatch(r"[0-9a-f]{64}", evidence["audio_sha256"]):
        return False
    frames, rate, duration = evidence.get("frames"), evidence.get("sample_rate"), row.get("duration_ms")
    return (type(frames) is int and type(rate) is int and 8000 <= rate <= 192000
            and 0 < frames <= 60 * rate and type(duration) is int
            and duration == (frames * 1000 + rate - 1) // rate)


def evaluate(script, shots, timings):
    policy = script["timing_policy"]
    issues = []
    warnings = []

    def issue(field, message):
        issues.append({"field": field, "message": message})

    previous = 0
    total = 0
    timeline_ok = True
    measured_ok = True
    timings_by_id = {}
    for row in timings:
        sid = row.get("shot_id") if isinstance(row, dict) else None
        if not isinstance(sid, str) or sid in timings_by_id:
            issue("timings", "口播实测记录缺少镜头标识或出现重复记录，请重新试读")
            measured_ok = False
            continue
        timings_by_id[sid] = row
    for i, shot in enumerate(shots):
        field = f"shots[{i}]"
        start, end = shot["start_ms"], shot["end_ms"]
        duration = end - start
        if start != previous or duration <= 0:
            issue(field + ".start_ms", f"第 {i + 1} 镜须从 {previous} 毫秒开始，结束时间须晚于开始时间")
            timeline_ok = False
        total += duration
        previous = end
        narration = shot["narration"]
        shot["narration_sha256"] = signature(narration)
        planning = estimate(narration, policy)
        shot["speech_estimate"] = planning
        if narration and planning["fast_ms"] > duration - policy["reserve_ms"]:
            warnings.append({"field": field + ".narration", "message": f"第 {i + 1} 镜按初稿语速可能超时，请缩短或实测试读"})
        if shot["independent_generation"] and re.search(r"真实屏幕|真实录屏", shot["material_source"]):
            issue(field + ".independent_generation", "真实软件操作需要录屏，请设置为后期合成")
        if not narration:
            continue
        row = timings_by_id.get(shot["shot_id"], {})
        if not valid_observation(row, shot):
            issue(field + ".narration", f"第 {i + 1} 镜需要本版台词的真实试读记录、音频指纹与采样帧数")
            measured_ok = False
        elif row["duration_ms"] + policy["reserve_ms"] > duration:
            issue(field + ".narration", f"第 {i + 1} 镜实测 {row['duration_ms']} 毫秒，加 {policy['reserve_ms']} 毫秒停顿超出镜头")
            measured_ok = False
    if total != script["duration_seconds"] * 1000 or previous != script["duration_seconds"] * 1000:
        issue("duration_seconds", "镜头累计时长及末镜结束时间均须等于目标时长")
        timeline_ok = False
    first = shots[0]
    hook = first["narration"] or first["subtitle"]
    concrete = re.search(r"[？?]|不|难|错|漏|卡住|先|只|验证|核对|检查|对照|得到|完成|结果|省下|减少|提高|找到|变成|多了|少了|从.+到|第.步", hook)
    if not hook or not concrete or FILLER.search(hook.strip()) or first["start_ms"] != 0:
        issue("opening_hook", "首帧须有具体问题、结果或反差，请改写无信息开场")
    spoken = "".join(shot["narration"] for shot in shots)
    captions = "".join(shot["subtitle"] for shot in shots)
    calls = CTA.findall(spoken)
    if max(len(calls), len(CTA.findall(captions))) > 1:
        issue("cta", "一条视频最多保留一个简短行动引导")
    return {"timeline_ok": timeline_ok, "measured_ok": measured_ok, "can_submit": not issues, "issues": issues,
            "warnings": warnings, "total_ms": total, "target_ms": script["duration_seconds"] * 1000}


def derived(script, shots, available_timings):
    # Reuse measurements only for the same spoken line on the same shot. Timing is checked anew.
    shots = deepcopy(shots)
    text_by_id = {s["shot_id"]: signature(s["narration"]) for s in shots}
    timings = [r for r in available_timings if text_by_id.get(r["shot_id"]) == r["narration_sha256"]]
    validation = evaluate(script, shots, timings)
    first = shots[0]
    text = "\n".join(s["narration"] for s in shots)
    calls = [s["narration"] or s["subtitle"] for s in shots if CTA.search(s["narration"] or s["subtitle"])]
    return dict(shots=shots, timings=timings, validation=validation, opening_hook=first["narration"] or first["subtitle"],
                text=text if text.strip() else "（全片无旁白）", cta=calls[0] if calls else None,
                asset_ids=list(dict.fromkeys(a for shot in shots for a in shot["asset_ids"])))


def require_ready(script):
    if script.get("format_version") != VERSION:
        raise ValueError("历史脚本没有逐镜实测记录，请从已采纳选题生成新版脚本")
    result = evaluate(script, deepcopy(script["shots"]), script["timings"])
    if not result["can_submit"]:
        raise ValueError("；".join(row["message"] for row in result["issues"]))


def board_shot(shot):
    seconds = (shot["end_ms"] - shot["start_ms"]) / 1000
    return {key: value for key, value in shot.items() if key not in ("speech_estimate", "narration_sha256")} | {
        "duration_seconds": int(seconds) if seconds.is_integer() else seconds}


def validate_board(c, saved, shots, clean):
    """The board may redirect visuals, never detach speech or timing from the approved script."""
    if len(shots) != len(saved["shots"]):
        raise ValueError("分镜镜头数须与已审核脚本一致，请先修改脚本")
    normalized = []
    editable = {"visual", "action", "sound", "transition", "material_source", "independent_generation", "asset_ids"}
    for original, patch in zip(saved["shots"], shots):
        baseline = board_shot(original)
        if not isinstance(patch, dict) or patch.keys() - baseline.keys():
            raise ValueError("分镜字段无效")
        if any(value != baseline[key] for key, value in patch.items() if key not in editable):
            raise ValueError("分镜的台词、字幕、核心点和时间轴须与已审核脚本一致，请先修改脚本并复核")
        updated = dict(baseline)
        for key in editable.intersection(patch):
            value = patch[key]
            if key == "asset_ids":
                ids = catalog.strings(value)
                if ids:
                    from . import seedance_prompts
                    if any(not seedance_prompts.asset_exists(c, asset_id) for asset_id in ids):
                        raise ValueError("分镜引用的素材未登记或授权已失效")
                updated[key] = ids
            elif key == "independent_generation":
                updated[key] = catalog.flag(value)
            else:
                updated[key] = clean(value, key, 1200)
        normalized.append(updated)
    return normalized
