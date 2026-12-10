"""Editable monitoring vocabulary and schedule configuration."""
import re

PLATFORMS = ("douyin", "xiaohongshu", "bilibili")
GROUPS = {
    "AI 基础教育": {"入门与概念": "AI 入门|大语言模型|LLM|提示词|Token|多模态", "系统与开发": "MCP|Skills|Agent|RAG|工作流"},
    "AI 模型与产品": {"模型与助手": "ChatGPT|Claude|Gemini|DeepSeek|Kimi|豆包|千问|文心"},
    "AI 应用技能": {"开发与办公": "AI 编程|Codex|AI 办公|AI PPT|AI 自动化", "创意制作": "AI 绘画|AI 视频|Seedance|Sora|AI 数字人"},
    "AI 教培市场": {"课程与认证": "AI 培训|AI 课程|AI 实战训练营|AI 职业教育|零基础学习|企业 AI 培训|AI 技能认证"},
    "用户需求": {"学习与使用": "如何学习 AI|AI 能做什么|普通人怎么使用 AI", "就业与经营": "AI 副业|AI 创业|职场效率|企业降本增效"},
    "同行与竞品": {"机构与创作者": "AI 培训机构|AI 博主|AI 知识付费", "推广与招生": "课程推广|训练营招生|同行爆款内容"},
}
ALIASES = {"AI 入门": ["人工智能入门"], "提示词": ["Prompt"], "大语言模型": ["大型语言模型"], "Agent": ["智能体"], "RAG": ["检索增强生成"], "千问": ["通义千问", "Qwen"], "AI 编程": ["AI编程"], "Codex": ["OpenAI Codex"]}
DEFAULT_SETTINGS = {
    "platforms": {p: {"enabled": False, "hot_minutes": 30 if p == "douyin" else 60,
                       "keyword_minutes": 60, "account_minutes": 120, "accounts": []} for p in PLATFORMS},
    "script_timing": {"comfortable_cps": 2.4, "fast_cps": 3.3, "reserve_ms": 180},
    "snapshot_hours": [1, 6, 24], "daily_requests": 240, "daily_model_calls": 120,
    "daily_hour": 9, "track_min_favorites": 100, "track_min_likes": 1000,
    "governance": {"event_window_hours":72, "event_candidate_threshold":0.52, "event_auto_threshold":0.88,
                   "window_tolerance_ratio":0.10, "stale_hours":48, "min_confidence":0.75,
                   "event_weights":{"title":30,"semantic":45,"entities":10,"keywords":10,"time":5}},
    "web_monitor": {"sources": [], "minutes": 360, "limit": 30},
    "douyin_growth": {"min_window_minutes": 60, "min_interactions_per_hour": 100},
    "low_follower_limit": 10000, "priority_weight": 1, "growth_weight": 1, "demand_weight": 1,
    "datax_daily_usd":0.30,"datax_max_call_usd":0.02,"daily_model_usd": 1.0, "input_usd_per_million": 2.0, "output_usd_per_million": 10.0,
}

def seed_terms():
    for group, children in GROUPS.items():
        for sub, words in children.items():
            for term in words.split("|"):
                yield keyword({"term": term, "category": group, "subcategory": sub,
                               "synonyms": ALIASES.get(term, []), "brand": group == "AI 模型与产品" or term in ("Codex","Seedance","Sora"),
                               "priority": 9 if term in ("AI 入门","AI 编程","Codex") else 5})

def integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"整数应在 {low} 到 {high} 之间")
    return value

def strings(values):
    if not isinstance(values, list) or len(values) > 100 or any(not isinstance(v,str) or not v.strip() or len(v)>256 for v in values):
        raise ValueError("请提供非空文本组成的数组（最多 100 项）")
    return list(dict.fromkeys(v.strip() for v in values))

def flag(value):
    if type(value) is not bool:
        raise ValueError("开关值必须为布尔值")
    return value

def keyword(obj):
    out = {}
    for k in ("term","category","subcategory"):
        v = obj.get(k)
        if not isinstance(v,str) or not v.strip() or len(v)>120:
            raise ValueError("请填写有效的关键词、一级分类和二级分类")
        out[k] = v.strip()
    for k in ("synonyms","excludes","combinations"):
        out[k] = strings(obj.get(k, []))
    out.update(priority=integer(obj.get("priority",5),1,10), enabled=flag(obj.get("enabled",True)),
               brand=flag(obj.get("brand",False)), minutes=integer(obj.get("minutes",60),1,43200))
    return out

def settings(obj):
    from .classifier import classifier_settings
    result = {"classifier":classifier_settings(obj.get("classifier", {}))}
    timing = obj.get("script_timing", DEFAULT_SETTINGS["script_timing"])
    if not isinstance(timing, dict) or timing.keys() != DEFAULT_SETTINGS["script_timing"].keys():
        raise ValueError("请填写完整的脚本语速与停顿配置")
    slow, fast = timing["comfortable_cps"], timing["fast_cps"]
    if any(type(v) not in (float, int) for v in (slow, fast)) or not 1 <= slow <= fast <= 5:
        raise ValueError("初稿每秒字数须在 1 至 5 之间，舒适语速不得高于最快语速")
    result["script_timing"] = dict(comfortable_cps=slow, fast_cps=fast,
                                   reserve_ms=integer(timing["reserve_ms"], 50, 1000))
    gov = {**DEFAULT_SETTINGS["governance"], **obj.get("governance", {})}
    result["governance"] = {key:integer(gov[key],1,8760) for key in ("stale_hours","event_window_hours")}
    for key in ("window_tolerance_ratio","min_confidence","event_candidate_threshold","event_auto_threshold"):
        value = gov[key]
        if type(value) not in (int,float) or not 0 <= value <= (0.5 if key=="window_tolerance_ratio" else 1):
            raise ValueError("数据治理阈值超出范围")
        result["governance"][key] = value
    if not isinstance(gov["event_weights"], dict):
        raise ValueError("事件权重需要键值配置")
    weights = {k:integer(gov["event_weights"].get(k, v),0,100) for k,v in DEFAULT_SETTINGS["governance"]["event_weights"].items()}
    if not any(weights.values()):
        raise ValueError("事件特征至少需要一个正权重")
    result["governance"]["event_weights"] = weights
    if gov["event_candidate_threshold"] >= gov["event_auto_threshold"]:
        raise ValueError("待审核阈值应小于自动合并阈值")
    from .webintel import SOURCES
    web = obj.get("web_monitor", DEFAULT_SETTINGS["web_monitor"])
    sources = strings(web["sources"])
    if any(key not in SOURCES for key in sources):
        raise ValueError("未知行业资讯源")
    result["web_monitor"] = {"sources": sources, "minutes": integer(web["minutes"], 1, 43200),
                             "limit": integer(web.get("limit",30),1,200)}
    growth = obj.get("douyin_growth", DEFAULT_SETTINGS["douyin_growth"])
    result["douyin_growth"] = {
        "min_window_minutes": integer(growth["min_window_minutes"], 1, 43200),
        "min_interactions_per_hour": integer(growth["min_interactions_per_hour"], 1, 10000000),
    }
    for k in ("daily_requests","daily_model_calls","track_min_favorites","track_min_likes","low_follower_limit"):
        result[k] = integer(obj[k],0,10000000)
    for k in ("priority_weight","growth_weight","demand_weight"):
        result[k] = integer(obj[k],0,100)
    for k in ("datax_daily_usd","datax_max_call_usd","daily_model_usd","input_usd_per_million","output_usd_per_million"):
        v=obj[k]
        if type(v) not in (int,float) or not 0<=v<=1000000:
            raise ValueError("模型预算和单价必须为非负有限数")
        if k.startswith("datax_") and round(v,6)!=v:
            raise ValueError("DataXAPI 预算最多保留六位小数")
        result[k]=v
    result["daily_hour"] = integer(obj["daily_hour"],0,23)
    hours = obj["snapshot_hours"]
    if not isinstance(hours,list) or len(hours)>12:
        raise ValueError("快照窗口最多 12 个")
    result["snapshot_hours"] = sorted(set(integer(h,1,720) for h in hours))
    result["platforms"] = {}
    for p in PLATFORMS:
        s = obj["platforms"][p]
        result["platforms"][p] = {"enabled":flag(s["enabled"]), "accounts":strings(s["accounts"])}
        for k in ("hot_minutes","keyword_minutes","account_minutes"):
            result["platforms"][p][k] = integer(s[k],1,43200)
    return result

def match(text, keywords):
    def contains(term):
        pattern = re.escape(term).replace(r"\ ",r"\s*")
        if term.isascii() and term.isalnum():
            pattern = r"(?<![a-z0-9])" + pattern + r"(?![a-z0-9])"
        return bool(re.search(pattern,text,re.I))
    return [k for k in keywords if k["enabled"] and not any(contains(x) for x in k["excludes"])
            and any(contains(x) for x in [k["term"], *k["synonyms"], *k["combinations"]])]
