"""Deterministic education relevance for observed content. No network or model calls."""
import re
from functools import lru_cache

from .xiaohongshu import web_url

ALGORITHM_VERSION = "education-rules-v3"
DEFAULT_CLASSIFIER = {
    "weights": {"education_relevance": 30, "explainability": 15, "skill_transfer": 15,
                "user_demand": 12, "short_form": 10, "brand_acquisition": 8, "natural_fit": 10},
    "min_score": 55, "min_confidence": 0.75,
}


def classifier_settings(raw=None):
    if raw is None:
        raw = {}
    if not isinstance(raw, dict) or not isinstance(raw.get("weights", {}), dict):
        raise ValueError("分类配置和权重须为对象")
    if set(raw) - DEFAULT_CLASSIFIER.keys() or set(raw.get("weights", {})) - DEFAULT_CLASSIFIER["weights"].keys():
        raise ValueError("存在未知的分类配置或维度")
    weights = {**DEFAULT_CLASSIFIER["weights"], **raw.get("weights", {})}
    if any(type(v) is not int or not 0 <= v <= 100 for v in weights.values()) or not any(weights.values()):
        raise ValueError("维度权重须为 0 至 100 的整数且至少一项大于零")
    score = raw.get("min_score", DEFAULT_CLASSIFIER["min_score"])
    confidence = raw.get("min_confidence", DEFAULT_CLASSIFIER["min_confidence"])
    if type(score) is not int or not 0 <= score <= 100 or type(confidence) not in (int, float) or not 0 <= confidence <= 1:
        raise ValueError("分类分数须为 0 至 100 的整数，置信度须在 0 至 1 之间")
    return {"weights": weights, "min_score": score, "min_confidence": confidence}


def rule(pattern):
    # ASCII boundaries also work when an English name abuts Chinese prose.
    return re.compile(pattern, re.I | re.ASCII)


AI = rule(r"人工智能|生成式模型|大语言模型|大模型|机器学习|深度学习|检索增强生成|神经网络|智能体|生成式人工智能|机器翻译|合成语音|"
          r"语言模型|多模态|深度伪造|语音识别|视觉识别|\b(?:AI|LLMs?|GPT(?:[- ]?\d+(?:\.\d+)*)?|ChatGPT|Claude|"
          r"OpenAI|DeepSeek|Qwen|Gemini|artificial intelligence|machine learning|neural networks?|"
          r"language models?|generative models?|deepfakes?|speech recognition|agentic|coding agents?)\b")
TEACH = rule(r"教程|教学|教你|教会|手把手|入门|培训|实战课|训练营|课程|教案|课堂|零基础|学习路径|科普|"
             r"(?<!大)(?<!中)(?<!小)(?<!科)(?<!机器)(?<!深度)学(?:习|会|好)?\s*(?:AI\b|人工智能)|"
             r"(?:掌握|提升|学习|必备|必学|实用)(?:的)?\s*(?:AI|人工智能)\s*技能|"
             r"(?:AI|人工智能)\s*技能(?:训练|清单|练习|学习)|"
             r"(?:[一二三四五六七八九十两1-9]+步(?:法|学会|教你|上手|掌握|指南|指导))|"
             r"怎么用|如何(?:使用|用|学习)|是什么|一分钟学|\b(?:tutorials?|courses?|workshops?|"
             r"teaching|classrooms?|lesson plans?|beginner[s’']* guide|how to|getting started|get started|step.by.step)\b")
# A school or a general event does not establish a teaching objective. Keep
# the AI subject and the observed form of instruction or teacher research together.
SCHOOL_AI = rule(
    r"(?:\bAI\b|人工智能)\s*(?:通识(?:教育|校本实践)|启蒙教育|(?:智能)?体验课|"
    r"(?:教育|教学)应用(?:交流|观摩)|(?:教育)?实验区(?:专题)?(?:系列)?教研|"
    r"(?:驱动下的|赋能的?|推动的?)?(?:中职|职教|职业|基础|高等)?教育变革研讨)"
)
OWN_MODEL_TITLE = {
    "kimi_research": rule(r"Kimi[ -]+K"),
    "minimax_research": rule(r"MiniMax[ -]+[MH]"),
    "deepseek_news": rule(r"DeepSeek[ -]+[VR]"),
}
MODEL_VARIANT = rule(r"\d+(?:\.\d+)*(?:[ -](?:Pro|Flash|Thinking|Instruct|Code|Preview|Lite|Exp|Vision|\d{4}))*")
RELEASE = rule(r"发布|推出|上线|上新|更新|升级|开源|新版|新功能|开放公测|\b(?:releases?|released|"
               r"launch(?:es|ed)?|introduc(?:e[sd]?|ing)|announc(?:e[sd]?|ing)|roll(?:s|ing)? out|"
               r"now available|new features?|upgrad(?:e[sd]?|ing))\b")
CAPABILITY = rule(r"多模态(?:输入|输出|理解|交互|生成)|文生图|文生视频|图生视频|语音合成|图像生成|"
                  r"\b(?:multimodal (?:input|output|reasoning|understanding|generation|interaction)s?|"
                  r"(?:text|image|speech|audio)[- ]to[- ](?:text|image|speech|video)|"
                  r"(?:image|video|speech) (?:generation|recognition|understanding))\b")
# A first-party introduction must name the thing that is being introduced.
INTRODUCTION = rule(r"^\s*meet\s+(?!(?:the |our )?(?:team|people|researchers?|developers?|founders?|"
                    r"creators?|customers?|students?|teachers?)\b)[^.!?;，。！？\n]{1,85}?"
                    r"\b(?:API|SDK|app|model|plugin|assistant|tool)s?\b")
AVAILABILITY = rule(r"现已支持|现已开放|首次支持|新增支持|"
                    r"\b(?:now supports?|now enables?|adds? support for|newly available)\b")
PRODUCT = rule(r"模型|工具|助手|插件|智能体|软件|平台|新功能|\b(?:models?|tools?|assistants?|plugins?|apps?|APIs?|SDKs?)\b")
CONCEPT = rule(r"推理成本|训练成本|算力|幻觉|上下文(?:窗口)?|评测|评估|准确率|数据集|模型训练|推理|"
               r"分词|检索增强生成|深度伪造|语音识别|自动字幕|图像识别|内容鉴伪|事实核查|机器翻译|合成语音|训练数据|"
               r"融资|投资|合作|定价|监管|版权政策|行业应用|\b(?:inference|training costs?|model training|"
               r"benchmarks?|evaluations?|hallucinations?|context windows?|datasets?|tokens?|tokeniz\w+|"
               r"reasoning|deepfakes?|speech recognition|fact.checking|pricing|funding|investment|"
               r"partnership|regulation|retrieval|distillation|workflows?|automation)\b")
ACTION = rule(r"提示词|编写|配置|搭建|设置|演示|练习|对比|比较|检索|识别|核验|核查|生成|提取|转写|"
              r"制作|自动化|调试|\b(?:prompts?|compar(?:e|ing)|build(?:ing)?|configur(?:e|ing)|"
              r"demo(?:nstrat\w+)?|automat\w+|transcrib\w*|generat\w+|summari[sz]\w+|deploy\w*)\b")
DEMAND = rule(r"求教|学不会|有没有课|怎么办|想学|怎么学|如何学习|\b(?:how (?:can|do) I|"
              r"can someone (?:help|explain)|struggling (?:to|with))\b")
BRAND = rule(r"招生|试听|报名|训练营|企业培训|企业\s*AI\s*培训|公开课|课程咨询|\b(?:"
             r"enroll\w*|course registration|training program|bootcamp)\b")
CLIP = rule(r"(?<!\d)(?:[5-9]|[12]\d|30)\s*(?:秒|seconds?\b)")
EVENT = rule(r"赛事|比赛|决赛|联赛|运动会|马拉松|演唱会|音乐节|电影节|展览|博物馆|图书馆|地铁|列车|"
             r"航班|景区|演出|晚会|颁奖|旅游|选举|洪水|暴雨|地震|演习|奥运|台风|夺冠|开幕|通车|开馆|首映|"
             r"\b(?:concert|festival|marathon|tournament|championship|match|election|museum|railway|flood)\b")
ADOPT = rule(r"使用|采用|运用|利用|借助|通过|启用|接入|部署|已用|用了|"
             r"\b(?:used?|uses|using|deployed?|adopted?|implemented?|powered by)\b")
HYPOTHETICAL = rule(r"未(?:使用|采用|部署)|没有|否认|据传|网传|或许|可能|计划|建议|假如|如果|假设|"
                    r"可以|可尝试|不妨|未能|尚未|与.{0,8}无关|\b(?:could|might|may|if|plans? to|not|never|rumou?red)\b")
AMBIGUOUS = {"token", "tokens", "mcp", "skills", "skill", "agent", "工作流", "workflow", "职场效率", "效率", "学习", "市场", "教育", "数据", "技能", "热点",
             "企业降本增效", "零基础学习", "课程推广", "训练营招生", "同行爆款内容", "模型", "工具", "课程", "培训"}
APPLICATION_METHOD = rule(r"字幕|转写|翻译|海报|合成语音|语音识别|图像识别|无障碍导览|事实核查|"
                          r"预测|检测|修复|生成.{1,12}(?:图片|视频|文案)|"
                          r"\b(?:captions?|subtitles?|transcrib\w*|translat\w*|posters?|detect\w*|"
                          r"predict\w*|speech recognition|fact.check\w*)\b")
DISAMBIGUATE = rule(r"分词|词元|上下文窗口|模型上下文协议|\b(?:tokeniz\w+|context window|model context protocol)\b")
NON_AI_SENSE = rule(r"加密货币|虚拟货币|代币|区块链|通证|游戏道具|身份令牌|访问令牌|"
                    r"\b(?:crypto(?:currency)?|blockchain|access token|authentication token|microsoft certified professional)\b")
RISKS = {
    "隐私风险": rule(r"隐私泄[露漏]|个人隐私|人肉搜索|泄[露漏].{0,8}(?:个人|隐私|住址|身份证|手机号)|(?:曝光|公布).{0,6}(?:住址|手机号)|"
                 r"\b(?:doxx?ing|private address|leaked personal|privacy breach)\b"),
    "传闻待核验": rule(r"传闻|网传|谣言|据传|爆料|小道消息|\b(?:rumou?rs?|rumou?red|hearsay)\b"),
    "版权或授权风险": rule(r"侵权|盗版|盗录|未经授权|搬运|\b(?:pirat(?:e[sd]?|ed copies|ed courses?)|copyright infringement|unauthori[sz]ed)\b"),
    "事实待核验": rule(r"未经证实|未获证实|无法核实|不可核验|来源不明|真假不明|无法核验|\b(?:unverified|unconfirmed|unsubstantiated)\b"),
}
AUDIENCES = (
    ("教师与培训讲师", rule(r"教师|老师|教案|课堂|\b(?:teachers?|educators?|classroom)\b")),
    ("学生", rule(r"学生|在校生|\bstudents?\b")),
    ("开发者", rule(r"开发者|开发人员|编程|\b(?:developers?|programmers?|coding|API|SDK)\b")),
    ("职场学习者", rule(r"办公|职场|员工|报表|\b(?:office|employees?|workplace)\b")),
    ("入门学习者", rule(r"入门|零基础|新手|\bbeginners?\b")),
)


def _url(body):
    for key in ("original_url", "url", "source_url"):
        try:
            url = web_url(body.get(key))
        except ValueError:
            continue
        if url:
            return url
    return None


def _fields(body, analysis):
    fields = {}
    for key in ("title", "description", "body", "text", "summary", "tags", "topics"):
        value = body.get(key)
        if isinstance(value, list):
            value = " ".join(v for v in value if isinstance(v, str))
        if isinstance(value, str) and value.strip() and value not in fields.values():
            fields[key] = value.strip()
    # Only a project release is about its named project by construction.
    if body.get("source_type") == "official_release" and isinstance(body.get("publisher_context"), str):
        fields["publisher_context"] = body["publisher_context"]
    for i, row in enumerate(analysis.get("segments") or []):
        if isinstance(row, dict) and isinstance(row.get("evidence_text"), str):
            fields[f"segments[{i}]"] = row["evidence_text"]
    return fields


@lru_cache(maxsize=4096)
def _phrase(value):
    pattern = re.escape(value).replace(r"\ ", r"\s*")
    start = r"(?<![a-z0-9])" if value[0].isascii() and value[0].isalnum() else ""
    end = r"(?![a-z0-9])" if value[-1].isascii() and value[-1].isalnum() else ""
    return rule(start + pattern + end)


def _hit(fields, pattern):
    for key, text in fields.items():
        found = pattern.search(text)
        if found:
            return {"field": key, "quote": found.group()}
    return None


def _official_model_title(body, title):
    """An exact, versioned product title from its developer's own article directory."""
    source_id = body.get("source_id")
    prefix = OWN_MODEL_TITLE.get(source_id)
    if not prefix or body.get("source_type") != "official_news" or body.get("credibility") != "first_party":
        return None
    name = prefix.match(title)
    if not name or not MODEL_VARIANT.fullmatch(title[name.end():]):
        return None
    from .china_models import MODEL_SOURCES
    from .webintel import valid_article_url
    directory = MODEL_SOURCES[source_id]
    if (body.get("publisher_id") != directory["publisher_id"] or body.get("feed_url") != directory["url"]
            or not valid_article_url(source_id, _url(body))):
        return None
    return {"field": "title", "quote": title}


def _vocabulary(fields, terms):
    """Honor current aliases, combinations, disabled entries and exclusions."""
    active, suppressed = [], []
    joined = "\n".join(fields.values())
    for term in terms:
        word = term.get("term")
        if not isinstance(word, str) or not word.strip():
            continue
        names = [word, *(term.get("synonyms") or []), *(term.get("combinations") or [])]
        patterns = [_phrase(name.strip()) for name in names if isinstance(name, str) and name.strip()]
        if term.get("enabled", True) and not any(_phrase(x).search(joined) for x in term.get("excludes", []) if x):
            active.append((term, patterns))
        else:
            suppressed.extend(patterns)
    for pattern in suppressed:
        fields = {key: pattern.sub(lambda m: " " * len(m.group()), val) for key, val in fields.items()}
    matches = []
    for term, patterns in active:
        for pattern in patterns:
            ref = _hit(fields, pattern)
            if ref:
                matches.append((term, ref))
                break
    return fields, matches


def _capability_release(fields, first_party):
    """Keep the release action and its concrete capability in one source clause."""
    for key, text in fields.items():
        for clause in re.split(r"[\n。！？!?；;，,]|(?<=\.)\s+", text):
            if not CAPABILITY.search(clause) or HYPOTHETICAL.search(clause):
                continue
            release = RELEASE.search(clause) or (first_party and AVAILABILITY.search(clause))
            if release:
                return {"field": key, "quote": release.group()}
    return None


def _application(fields, url, title):
    # D requires an observed use in the same statement as its method.
    if not url or not EVENT.search(title):
        return None
    for key, text in fields.items():
        if key in ("tags", "topics", "publisher_context"):
            continue
        for sentence in re.split(r"[。！？!?；;\n]|(?<=\.)\s+", text):
            for verb in ADOPT.finditer(sentence):
                excerpt = sentence[max(0, verb.start()-36):verb.end()+90].strip()
                after = sentence[verb.end():verb.end()+70]
                uses_ai = AI.search(after) or re.search("自动字幕|机器翻译|合成语音|图像识别", after)
                if uses_ai and APPLICATION_METHOD.search(after) and not HYPOTHETICAL.search(excerpt):
                    return {"field": key, "quote": excerpt}
    return None


def _event_focus(title, specific):
    event = EVENT.search(title)
    if not event:
        return False
    topics = [ref["quote"] for _, ref in specific if ref["field"] == "title"]
    topics.extend(m.group() for m in AI.finditer(title))
    return not topics or event.start() < min(title.lower().find(topic.lower()) for topic in topics)


def _demand_samples(analysis):
    for i, row in enumerate(analysis.get("demand_signals") or []):
        if not isinstance(row, dict):
            continue
        for example in [row, *(row.get("sources") or [])]:
            if not isinstance(example, dict):
                continue
            sample = example.get("question") or example.get("text")
            if isinstance(sample, str) and sample.strip() and (example.get("source") or row.get("source")):
                yield {"field": f"demand_signals[{i}]", "quote": sample.strip(),
                        "source": example.get("source") or row["source"]}


def classify(body, analysis, terms, cfg=None):
    """Classify one observed source. Aggregate quality and manual review are applied by callers."""
    settings = classifier_settings((cfg or {}).get("classifier"))
    analysis = analysis or {}
    original = _fields(body, analysis)
    fields, matched = _vocabulary(original, terms or [])
    title = fields.get("title", "")
    source = _url(body)
    anchor = _hit(fields, AI)
    disambiguated = anchor or _hit(fields, DISAMBIGUATE)
    specific = []
    for term, ref in matched:
        if term["term"].casefold() in AMBIGUOUS:
            if not disambiguated or NON_AI_SENSE.search(fields[ref["field"]]):
                continue
        # The monitoring vocabulary also contains non-AI business and market terms.
        if not (disambiguated or term.get("brand") or "AI" in str(term.get("category", "")).upper()):
            continue
        specific.append((term, ref))
    capability = _hit(fields, CAPABILITY)
    model_title = _official_model_title(body, title)
    ai = anchor or capability or model_title or (specific[0][1] if specific else None)
    teach, release = _hit(fields, TEACH), _hit(fields, RELEASE)
    school_activity = _hit({k: v for k, v in fields.items() if k in ("title", "body", "description", "text")}, SCHOOL_AI)
    teach = teach or school_activity
    first_party = body.get("source_type") in ("official_release", "official_news") and body.get("credibility") == "first_party"
    introduction = _hit(fields, INTRODUCTION) if first_party else None
    if introduction:
        release = release or introduction
    capability_release = _capability_release(fields, first_party) if capability else None
    release = release or capability_release
    concept, action = _hit(fields, CONCEPT), _hit(fields, ACTION)
    samples = list(_demand_samples(analysis))
    demand = samples[0] if samples else _hit(fields, DEMAND)
    brand = _hit(fields, BRAND)
    natural = _application(fields, source, title)
    risk_fields = {**original, **{f"sample[{i}]": row["quote"] for i, row in enumerate(samples)}}
    risks = [name for name, pattern in RISKS.items() if _hit(risk_fields, pattern)]
    if not source or body.get("credibility") in ("待核验", "unverified", "unknown"):
        if "事实待核验" not in risks:
            risks.append("事实待核验")
    official_release = body.get("source_type") == "official_release" and body.get("content_type") == "release"
    product = _hit(fields, PRODUCT) or next((ref for term, ref in specific if term.get("brand")), None)
    named_model = _hit(fields, rule(r"\b(?:GPT[- ]?\d+[\w.-]*|ChatGPT|Claude|DeepSeek|Qwen|Gemini)\b"))
    if _event_focus(title, specific):
        category, basis = ("D", natural) if natural and "事实待核验" not in risks and "传闻待核验" not in risks else ("E", None)
    elif ai and (official_release or introduction and not TEACH.search(title)):
        category, basis = "B", release or ai
    elif ai and teach:
        category, basis = "A", teach
    elif model_title:
        category, basis = "B", model_title
    elif ai and (capability_release or release and (product or named_model)):
        category, basis = "B", capability_release or release
    elif ai and (concept or action):
        category, basis = "C", concept or action
    else:
        category, basis = "E", None

    points = []
    if category != "E":
        if basis is model_title and model_title:
            points.append(model_title["quote"])
        if basis is school_activity and school_activity:
            points.append(school_activity["quote"])
        points.extend(t["term"] for t, _ in specific)
        for ref in (capability, concept, action, ai):
            if ref and ref["quote"].casefold() not in {"ai", "人工智能"}:
                points.append(ref["quote"])
        if not points and teach:
            points.append(teach["quote"])
    points = list(dict.fromkeys(points))[:7]
    subject = (points or [ai["quote"] if ai else None])[0]
    angles = {
        "A": f"用原文中的「{subject}」设计一项可复现练习",
        "B": f"对照发布说明演示「{subject}」的用法与适用条件",
        "C": f"结合原文解释「{basis['quote'] if basis else ''}」如何影响「{subject}」的使用或判断",
        "D": f"根据原文记述演示「{subject}」在该事件中的具体用途",
    }
    reason = {"A": "原文提供教学或学习线索", "B": "原文记录模型或工具发布变更",
              "C": "原文给出可解释的行业或技术切口", "D": "事件原文记述了具体应用，须人工核查自然度与风险",
              "E": "现有原文不足以确定可讲解的教培关联，保留监控"}[category]
    if model_title and basis is model_title:
        reason = "开发者官网以具体型号为题收录了这款模型"
        angles["B"] = f"对照官方原文辨认「{title}」的型号和版本"
    if school_activity and basis is school_activity:
        reason = "原文明确列出 AI 学习或教研活动"
        angles["A"] = f"结合原文讨论「{school_activity['quote']}」面向的学习或教学目标"
    if basis:
        reason += f"（{basis['field']}「{basis['quote']}」）"
    audience = [name for name, pattern in AUDIENCES if _hit(fields, pattern)] if category != "E" else []
    if category != "E" and not audience:
        audience = ["AI 应用学习者"]
    clip = _hit(fields, CLIP)
    # Scores measure suitability. Observed demand and acquisition are never inferred from views.
    dimensions = {
        "education_relevance": {"A":100, "B":75, "C":55, "D":35, "E":0}[category],
        "explainability": 0 if not basis else 85 if concept or teach else 65,
        "skill_transfer": 0 if not basis else 90 if action else 60 if teach or release else 35,
        "user_demand": 90 if demand and basis else 0,
        "short_form": 0 if not basis else 95 if clip else 70 if action or concept else 40,
        "brand_acquisition": 85 if brand and basis else 45 if category == "A" else 0,
        "natural_fit": {"A":95, "B":85, "C":70, "D":65, "E":0}[category],
    }
    weights = settings["weights"]
    score = round(sum(v * weights[k] for k, v in dimensions.items()) / sum(weights.values()))
    confidence = round(0.45 + 0.18*bool(ai) + 0.18*bool(basis) + 0.10*bool(source)
                       + 0.05*bool(specific) - 0.20*bool(risks), 2)
    evidence = []
    for kind, ref in [("topic", ai), *(("keyword", dict(ref, term=t["term"])) for t, ref in specific),
                      ("category", basis), ("capability", capability), ("concept", concept), ("skill", action), ("demand", demand),
                      ("short_form", clip), ("acquisition", brand)]:
        if ref:
            quote = ref["quote"]
            if RISKS["隐私风险"].search(quote):
                quote = "含个人隐私，引用已隐藏"
            evidence.append({"kind": kind, "source": source, **ref, "quote": quote[:180]})
    return {"category": category, "score": score, "dimensions": dimensions, "audience": audience,
            "knowledge_points": points, "reason": reason, "risks": risks, "teaching_angle": angles.get(category),
            "natural_connection": natural["quote"] if category == "D" else None,
            "confidence": confidence, "algorithm_version": ALGORITHM_VERSION, "evidence": evidence,
            "auto_eligible": category in ("A", "B", "C") and not risks and score >= settings["min_score"]
                             and confidence >= settings["min_confidence"]}
