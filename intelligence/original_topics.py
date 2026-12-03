"""Original education pitches from observed metadata, with a frozen evidence boundary."""
import hashlib
import json
import re
from urllib.parse import unquote, urlsplit

from . import competitor_insights, competitors
from .public_export import TOKEN


VERSION = "original-topic-v1"
AUDIENCES = ("零基础用户", "职场人士", "创业者", "企业管理者", "希望学习 AI 技能的人群")
PLATFORMS = ("douyin", "xiaohongshu", "bilibili", "weibo")
DURATIONS = (5, 10, 15, 20, 25, 30)
TEXT_FIELDS = ("title", "target_problem", "core_point", "content_angle", "video_goal", "original_expression",
               "seedance_feasibility", "spread_potential", "acquisition_value")
LIST_FIELDS = ("audience", "recommended_platforms", "required_assets", "claims_to_verify", "content_risks", "course_ids")
EDITABLE = (*TEXT_FIELDS, *LIST_FIELDS, "recommended_duration", "difficulty")

# Each brief describes one deliverable the viewer can actually use, not an alleged feature of the source.
DIRECTIONS = {
    "AI 知识科普": ("一句话解释", "这个概念的边界在哪里？", "用一个定义区分概念与实例", "画一张概念卡，正面写定义，背面写反例", 15, "低"),
    "工具教学": ("操作前先看什么", "怎样找到工具的真实入口和当前限制？", "核实操作入口再演示", "用自己的操作录屏标出入口及当前版本", 20, "中"),
    "实操教程": ("做一次最小练习", "如何从看懂走到亲手完成？", "用一个输入和一个验收条件完成练习", "现场制作一份自选测试输入，让观众暂停后动手核对", 30, "中"),
    "行业新闻解读": ("把变化放进时间线", "这条资讯究竟证实了哪件事？", "区分已发布事项与仍待确认的预期", "制作带来源的双栏时间线，将已知和待证分别放置", 20, "低"),
    "认知反差": ("先预测，再核对", "我的直觉能否通过具体情境检验？", "用同一条件检验最初的预判", "先让观众选择预测，再揭开核对依据", 15, "低"),
    "职场效率": ("拆开一项重复工作", "哪些步骤适合交给工具辅助？", "把可复用输入与人工复核分开", "用自制任务清单走一遍输入、处理、复核", 20, "中"),
    "创意展示": ("给同一任务两种表达", "如何得到不同表达又保留同一意思？", "一次只改一个表达条件", "画两张原创草图，标记唯一改变的条件", 15, "中"),
    "企业应用案例": ("定位案例里的一个业务环节", "这项实践具体发生在哪一步？", "区分已公开的应用环节和仍未知的效果", "用原创流程框标出公开应用环节，效果一栏只写已核验材料", 30, "高"),
    "学习避坑": ("先做一项反例检查", "怎样发现自己把适用条件看漏了？", "先检查适用条件再照做", "制作一张条件检查卡，请观众找出遗漏项", 15, "低"),
    "课程获客": ("先用一个问题自测", "这门已登记课程与我的需求相符吗？", "用一个可核验的学习任务对照课程方向", "先演示自测卡，最后附课程资料来源，留给观众判断", 25, "中"),
}
GENERIC = {"ai", "人工智能", "ai课程", "大模型", "视频", "课程", "培训", "公开课", "应用", "学习", "科技", "行业", "工具"}
ORG = re.compile(r"([\u4e00-\u9fffA-Za-z0-9·]{2,25}(?:集团|公司|银行|医院|工厂))")
DEPLOYED = re.compile(r"已上线|上线了|已投入使用|实际部署|落地应用|部署了|已部署|已应用|应用于|投入运行|正式启用")
WORK = re.compile(r"客服|质检|生产线|审批|知识库|合同|排程|运维|文档审核|库存|诊断|病历|营销|工单")
OPINION = re.compile(r"(?:^|[。！？\n])\s*((?:我认为|我们认为|在我看来|我个人认为|我的看法是)[^。！？\n]{2,80})")


def _usable(value):
    return isinstance(value, str) and bool(value.strip()) and not TOKEN.search(unquote(value))


def _link(url):
    if not _usable(url):
        return False
    try:
        u = urlsplit(url)
        return u.scheme in ("http", "https") and bool(u.hostname) and not (u.username or u.password)
    except ValueError:
        return False


def _matches(term, text):
    if not _usable(term) or term.strip().casefold() in GENERIC or len(term.strip()) < 2:
        return False
    term = term.strip()
    if term.isascii():
        return bool(re.search(r"(?<![a-zA-Z0-9])" + re.escape(term) + r"(?![a-zA-Z0-9])", text, re.I))
    return term.casefold() in text.casefold()


def _score(c, card):
    row = c.execute("""SELECT r.id,r.policy_id,r.computed_at,i.result FROM value_score_item i
                       JOIN value_score_run r ON r.id=i.run_id JOIN tasks t ON t.id=r.id
                       WHERE i.event_id=? AND json_extract(i.result,'$.card_version')=?
                       AND t.kind='score' AND t.state='success' ORDER BY r.computed_at DESC,r.id DESC LIMIT 1""",
                    (card["event_id"], card["source_version"])).fetchone()
    if not row:
        return None
    result = json.loads(row["result"])
    policy = c.execute("SELECT id FROM value_score_policy ORDER BY version DESC LIMIT 1").fetchone()
    return {k: result[k] for k in ("card_version", "total_score", "pool", "confidence", "auto_eligible", "status")} | {
        "policy_current": bool(policy and row["policy_id"] == policy["id"]),
        "run_id": row["id"], "policy_id": row["policy_id"], "computed_at": row["computed_at"]}


def _courses(c, text):
    if not c.execute("SELECT 1 FROM sqlite_master WHERE name='dashboard_course' AND type='table'").fetchone():
        return []
    matches = []
    for row in c.execute("SELECT id,title,direction,keywords,source_url FROM dashboard_course WHERE active=1 ORDER BY id"):
        try:
            terms = json.loads(row["keywords"])
        except (ValueError, TypeError):
            continue
        if not isinstance(terms, list):
            continue
        matched = [term for term in terms if _matches(term, text)]
        if matched and _link(row["source_url"]):
            matches.append({k: row[k] for k in ("id", "title", "direction", "source_url")} | {"matched_terms": matched})
    return matches


def _peers(c, sources, terms):
    accounts = [a for a in competitors.accounts(c) if a["enabled"]]
    rows = competitor_insights._account_rows(c, accounts)
    identities = {(s["platform"], s["external_id"]) for s in sources}
    found = []
    for a in accounts:
        works = {}
        for item in rows[a["id"]]:
            direct = (a["platform"], item["external_id"]) in identities
            common = [term for term in terms if _matches(term, item["title"] or "")]
            if (direct or common) and _link(item.get("url")):
                proof = item["evidence"]
                works[item["external_id"]] = {"account_id": a["id"], "name": a["name"], "platform": a["platform"],
                    "external_id": item["external_id"], "title": item["title"], "url": item["url"].split("?")[0],
                    "observed_at": item["observed_at"], "evidence_id": proof["id"], "snapshot_id": proof.get("snapshot_id"),
                    "match": "同一作品" if direct else "同一具体知识点", "matched_terms": common,
                    "title_format": item.get("title_format"), "media_type": item.get("media_type")}
        found.extend(works.values())
    return sorted(found, key=lambda w: (w["match"] != "同一作品", -w["observed_at"], w["external_id"]))[:8]


def evidence(c, card):
    facts, opinions, cases, texts, refs = [], [], [], [], []
    for src in card["sources"]:
        row = c.execute("SELECT external_id,body FROM raw_content WHERE id=?", (src["content_id"],)).fetchone()
        if row is None:
            continue
        native = json.loads(row["body"])
        ref = {"source_id": src["content_id"], "url": src["url"], "evidence_id": src["evidence_id"],
               "snapshot_id": src["snapshot_id"], "observed_at": src["observed_at"]}
        refs.append(dict(src, external_id=row["external_id"]))
        title = src.get("title") or ""
        facts.append(dict(ref, text=f"已采集到题为《{title}》的公开内容。", field="title"))
        fields = [native.get(k) for k in ("title", "description", "body", "text")]
        text = "\n".join(v for v in fields if _usable(v))
        texts.append(text)
        for org in ORG.finditer(text):
            prefix = text[max(0, org.start()-8):org.end()]
            context = re.split(r"[。！？\n]", text[org.start():org.end()+150], maxsplit=1)[0]
            action, business = DEPLOYED.search(context), WORK.search(context)
            if (action and business and not re.search(r"某|一家|假设|假如|虚构|模拟", prefix)
                    and not re.search(r"假设|假如|如果|计划|拟于|将于|或将|未|是否|可能|据传|传闻|并非", context)):
                cases.append(dict(ref, organization=org[1], process=business[0], text=context[:150]))
                break
        if _usable(native.get("author")) and not re.search(r"转载|转述|引用他人", text):
            match = OPINION.search("\n".join(v for v in fields[1:] if _usable(v)))
            if match:
                opinions.append(dict(ref, author=native["author"], field="作者公开文字", text=match[1]))
    questions = []
    for q in card.get("real_questions") or []:
        proven = c.execute("""SELECT 1 FROM metric_snapshot s JOIN source_evidence e ON s.evidence=e.id
                            JOIN collection_status cs ON cs.task=e.task AND cs.evidence=e.id
                            WHERE s.id=? AND s.content=? AND e.id=? AND cs.status IN ('success','partial')""",
                           (q.get("snapshot_id"), q.get("sample_content_id"), q.get("evidence_id"))).fetchone()
        if _usable(q.get("question")) and _link(q.get("url")) and proven:
            questions.append({k: q.get(k) for k in ("question", "category", "field", "content_id", "sample_content_id",
                             "evidence_id", "snapshot_id", "observed_at")} | {"url": q["url"].split("?")[0]})
    return {"score": _score(c, card), "questions": questions, "courses": _courses(c, "\n".join(texts)),
            "competitors": _peers(c, refs, card["knowledge_points"]), "facts": facts, "author_views": opinions,
            "enterprise_cases": cases}


def available(inputs):
    return [d for d in DIRECTIONS if (d != "企业应用案例" or inputs["enterprise_cases"])
            and (d != "课程获客" or inputs["courses"])]


def _preferences(card, inputs):
    title = card["title"]
    ranked = []
    if inputs["enterprise_cases"]:
        ranked.append("企业应用案例")
    if inputs["questions"]:
        ranked.append("学习避坑")
    if re.search(r"发布|公告|推出|更新|开源", title):
        ranked.append("行业新闻解读")
    if re.search(r"教程|实操|训练|入门|实践", title):
        ranked.append("实操教程")
    if re.search(r"视频制作|绘画|生图|动画", title):
        ranked.append("创意展示")
    if re.search(r"职场|办公|表格|PPT", title, re.I):
        ranked.append("职场效率")
    if re.search(r"工具|模型|RAG|Agent|Codex|DeepSeek|提示词", title, re.I):
        ranked.append("工具教学")
    if inputs["courses"]:
        ranked.append("课程获客")
    return ranked + ["AI 知识科普", "认知反差", "学习避坑", "实操教程", "创意展示"]


def selection(card, inputs, count, preferences):
    if type(count) is not int or not 3 <= count <= 5:
        raise ValueError("每批须生成 3 至 5 个选题")
    if not isinstance(preferences, list) or any(not isinstance(d,str) or d not in DIRECTIONS for d in preferences):
        raise ValueError("创作方向无效")
    if len(set(preferences)) != len(preferences) or len(preferences) > count:
        raise ValueError("方向不可重复或超过本批选题数")
    allowed = available(inputs)
    if any(d not in allowed for d in preferences):
        raise ValueError("所选方向缺少可核验的企业应用案例或真实匹配课程")
    directions = list(dict.fromkeys(preferences + _preferences(card, inputs) + allowed))
    return [d for d in directions if d in allowed][:count]


def _audience(direction):
    if direction in ("企业应用案例", "课程获客"):
        return ["企业管理者", "创业者"] if direction == "企业应用案例" else ["希望学习 AI 技能的人群"]
    if direction in ("职场效率", "工具教学"):
        return ["职场人士", "希望学习 AI 技能的人群"]
    if direction == "行业新闻解读":
        return ["创业者", "希望学习 AI 技能的人群"]
    return ["零基础用户", "希望学习 AI 技能的人群"]


def subject(card):
    title = card["title"]
    terms = [k.strip() for k in card["knowledge_points"] if _usable(k) and len(k.strip()) <= 18
             and _matches(k, title)]
    terms.extend(re.findall(r"DeepSeek|Seedance|RAG|Agent|Codex|PPT|文心|千问|豆包|大模型|人工智能", title, re.I))
    terms.extend(re.findall(r"检索问答|文档检索|提示词|数字人|图像辨识|工作流|多模态|本地部署|实战训练|职业教育|课堂教学|AI编程|AI视频", title, re.I))
    chosen = []
    for term in terms:
        if not any(term.casefold() in kept.casefold() or kept.casefold() in term.casefold() for kept in chosen):
            chosen.append(term)
    return "与".join(chosen[:2]) if chosen else "这项 AI 学习任务"


TITLES = {
    "AI 知识科普": "用一个反例讲清{}", "工具教学": "上手{}之前，先核对哪个入口？",
    "实操教程": "把{}做成一道能验收的小练习", "行业新闻解读": "{}发生了什么变化？做一张依据卡",
    "认知反差": "你对{}的第一反应，经得起对照吗？", "职场效率": "{}可以辅助工作中的哪一步？",
    "创意展示": "用两张原创草图表达{}", "企业应用案例": "{}在业务流程里落在哪一步？",
    "学习避坑": "学{}之前，先检查一个容易漏掉的条件", "课程获客": "用一道{}自测题判断课程是否适合你",
}


def brief(card, subject, direction, inputs):
    label, question, point, arrangement, seconds, difficulty = DIRECTIONS[direction]
    concept = next((k for k in card["knowledge_points"] if k and len(k) <= 18 and k.casefold() in subject.casefold()), subject[:20])
    core = f"围绕{concept}，{point}。"
    angle = f"从「{label}」切入，{arrangement}。"
    courses = inputs["courses"][:1] if direction == "课程获客" else []
    case = inputs["enterprise_cases"][0] if direction == "企业应用案例" else None
    if case:
        core = f"把{case['organization']}公开材料中的{case['process']}环节定位到流程图。"
    if courses:
        core = f"用{concept}自测题核对《{courses[0]['title']}》登记的学习方向。"
    if direction == "学习避坑" and inputs["questions"]:
        need = inputs["questions"][0].get("category") or "学习路径"
        question = f"围绕已观察到的「{need}」提问，学习者先检查哪个条件？"
    if inputs["competitors"]:
        peer = inputs["competitors"][0]
        if peer.get("title_format"):
            angle += f" 同行参照只取「{peer['title_format']}」这一表达结构，本稿自制示例。"
        else:
            angle += " 用自制练习替换同行作品中的素材，给观众留下可独立完成的任务。"
    claims = ["如展示产品功能、价格、发布日期或政策条款，须对照原始资料逐项核实。"]
    if case:
        claims.append("核对原始企业名称、已实施环节及日期，不推算收益。")
    if courses:
        claims.append("核对课程当前资料及适用对象，不承诺报名效果。")
    risks = ["转述时可能把作者判断当事实", "素材、录屏与配图须确认使用权"]
    score = inputs["score"]
    if not score or score["total_score"] is None or score["status"] != "complete":
        risks.append("此热点没有完整的同版价值评分，传播和获客潜力仅供编排判断")
    return {"topic_agent_version": VERSION, "direction": direction, "angle": direction,
        "title": TITLES[direction].format(subject), "target_problem": question, "core_point": core,
        "content_angle": angle, "video_goal": f"观众能独立完成「{label}」这项练习。",
        "audience": _audience(direction), "recommended_duration": seconds, "difficulty": difficulty,
        "recommended_platforms": ["bilibili", "xiaohongshu"] if seconds >= 20 else ["douyin", "xiaohongshu"],
        "spread_potential": f"预计可围绕「{label}」组织讨论；尚无此原创选题的发布数据。",
        "acquisition_value": ("可承接已匹配课程的自测需求，转化效果待验证。" if courses
                              else "以学习价值为目标，当前没有课程转化依据。"),
        "content_risks": risks,
        "source_ids": [s["content_id"] for s in card["sources"]], "course_ids": [r["id"] for r in courses],
        "required_assets": ["原文出处卡", "自制演示或板书", "字幕与录音稿"],
        "claims_to_verify": claims, "seedance_feasibility": "适合生成原创示意画面。精确操作界面、数据和引文需另行核实并制作。",
        "hotspot_facts": inputs["facts"], "author_views": inputs["author_views"],
        "original_expression": arrangement + "。", "exercise": arrangement,
        "input_evidence": {k: inputs[k] for k in ("score", "questions", "competitors", "courses", "enterprise_cases")},
        "favorite": False, "high_value": bool(score and score["policy_current"] and score["auto_eligible"]
                                               and score["pool"] == "priority")}


def key(card, inputs, directions):
    payload = json.dumps([VERSION, card["source_version"], inputs, directions], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


def dependencies(c, card, inputs):
    evidence_ids = {r["evidence_id"] for r in (*card["sources"], *inputs["questions"], *inputs["competitors"])}
    parents = [r[0] for r in c.execute("""SELECT DISTINCT t.id FROM source_evidence e JOIN tasks t ON t.id=e.task
              JOIN collection_status cs ON cs.evidence=e.id AND cs.task=e.task
              WHERE e.id IN (SELECT value FROM json_each(?)) AND t.kind IN ('collect','import')
                AND t.state IN ('success','partial') AND cs.status IN ('success','partial') ORDER BY t.id""",
              (json.dumps(sorted(evidence_ids)),))]
    score_id = inputs["score"]["run_id"] if inputs["score"] else None
    if score_id:
        parents.append(score_id)
    return parents, score_id


def edits(topic, body, text):
    updates = {}
    for k in TEXT_FIELDS:
        if k in body:
            updates[k] = text(body[k], k, 300 if k == "title" else 800)
    if "core_point" in updates and ("\n" in updates["core_point"] or re.search(r"[；;]|[。！？][^\s]", updates["core_point"])):
        raise ValueError("核心知识点只写一项，其他要点请单独创建选题")
    for k in LIST_FIELDS:
        if k not in body:
            continue
        values = body[k]
        if not isinstance(values, list) or len(values) > 32 or any(not _usable(v) or len(v) > 300 for v in values):
            raise ValueError(f"{k}须为有效字符串列表")
        updates[k] = list(dict.fromkeys(v.strip() for v in values))
        if k in ("audience", "recommended_platforms") and not updates[k]:
            raise ValueError("受众和推荐平台不能为空")
    if "recommended_platforms" in updates and any(p not in PLATFORMS for p in updates["recommended_platforms"]):
        raise ValueError("推荐平台无效")
    if "audience" in updates and any(a not in AUDIENCES for a in updates["audience"]):
        raise ValueError("目标受众请选择已登记的学习者类型")
    if "course_ids" in updates:
        allowed = {r["id"] for r in topic.get("input_evidence", {}).get("courses", [])}
        if set(updates["course_ids"]) - allowed or (topic.get("direction") == "课程获客" and not updates["course_ids"]):
            raise ValueError("课程必须是本次输入中已核验的匹配课程")
    if "recommended_duration" in body:
        val = body["recommended_duration"]
        if type(val) is not int or val not in DURATIONS:
            raise ValueError("推荐时长无效")
        updates["recommended_duration"] = val
    if "difficulty" in body:
        if body["difficulty"] not in ("低", "中", "高"):
            raise ValueError("制作难度无效")
        updates["difficulty"] = body["difficulty"]
    if not updates:
        raise ValueError("请至少提交一个选题编辑字段")
    return {k: v for k, v in updates.items() if topic.get(k) != v}


def script(topic, subject, duration):
    """Editable editorial decisions supply the narration; quotations never supply script lines."""
    label = DIRECTIONS[topic["direction"]][0]
    first = f"{subject}，{label}。"
    core = topic["core_point"].split("，", 1)[-1] if topic["core_point"].startswith("围绕") else topic["core_point"]
    if duration == 5:
        return f"{subject[:10]}，{core[:15].rstrip('，。？！')}。"
    parts = [first, core, topic["original_expression"], topic["content_angle"], topic["target_problem"], topic["video_goal"]]
    return "".join(p if len(p) <= 30 else p[:29].rstrip("，。！？") + "。" for p in parts[:duration // 5])
