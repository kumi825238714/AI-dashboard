"""Local, explainable retrieval over verified video snapshots and their evidence."""
import json
import math
import re
import unicodedata
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from datetime import datetime

from . import hotspot_video, video_ranking, video_scope, reference_sound
from .store import stamp

# These labels are also the terms sent to the platform search page.
TOPICS = {
    "家庭教育": r"家庭教育|亲子|家长|育儿|家庭辅导|父母教育|带娃|养娃",
    "知识科普": r"知识科普|科普|冷知识|涨知识|科学实验|生物鉴定|科学家|科学原理|知识分享|知识讲解|知识类",
    "教培": r"教培|教育培训|教学|培训|教程|公开课|网课|讲课|授课|课程|课堂|老师|零基础|入门|备考|学会|学习方法",
    "动画": r"动画|动漫|动[漫效]短片|二次元|三维短片|定格片|卡通",
    "AI": r"(?<![a-z])ai(?![a-z])|人工智能|大模型|生成式智能",
}
DIMENSIONS = {
    "motion": ("动效", r"动效|镜头运动|运镜|转场|特效|运动镜头|镜头切换|动态效果"),
    "lighting": ("光影", r"光影(?:效果)?|灯光|明暗|布光|光线|打光|氛围感|逆光"),
    "visual": ("画面", r"视觉风格|视觉|配色|场景|画面|画风|构图|色彩|美术|人物造型"),
    "script": ("脚本", r"开头(?:前)?\s*(?:三|3)\s*秒|前\s*(?:三|3)\s*秒|黄金三秒|开头|开场|钩子|脚本|文案|内容逻辑|叙事|结尾|视频结构"),
    "voice": ("配音", r"配音|音色|语速|口播|旁白|停顿|人声"),
    "music": ("爆款音乐", r"爆款音乐|热门音乐|背景音乐|配乐|音乐|bgm"),
    "appeal": ("爆款原因", r"爆款原因|热门|爆款|热度|高赞|高互动|高播放|火爆"),
}
BOXES = {"motion":"motion", "lighting":"style", "visual":"style", "script":"structure",
         "voice":"structure", "appeal":"hotspot"}
RECENT = r"最近|近期|最新|近来|这几天|今天|本周|近\s*\d{1,3}\s*天"
FILLER = (r"请帮我|麻烦你|帮我|给我|我想要|我想|我需要|找一下|搜一下|寻找|搜索|推荐|搜集|查找|"
          r"帮忙|适合|做得|特别|吸引人|抓人|吸睛|优秀|出色|精彩|好看|高质量|优质|不错|相关|"
          r"短视频|视频|参考|素材|内容|风格|效果|比较|非常|一些|关于|有哪些|一下|[的好类找搜请很最]")
DEFAULTS = {"days":30, "limit":20, "evidence":4.0, "similarity":1.5, "heat":1.0,
            "freshness":0.4, "title":0.6, "cue":0.8, "complete":2.0, "education":2.0,
            "signal_min_likes":100, "fav_threshold":0.35, "share_threshold":0.25, "comment_threshold":0.05}
SORTS = ("match", "heat", "likes", "favorites", "shares", "comments", "fav_rate", "share_rate")
INTERACTIONS = ("likes", "comments", "favorites", "shares")


def craft_signals(metrics, title, policy=DEFAULTS):
    labels, boxes = [], []
    likes = metrics.get("likes")
    if likes is not None and likes > 0 and likes >= policy["signal_min_likes"]:
        for key, threshold, label, box in (("favorites", "fav_threshold", "高收藏干货（收藏率", "structure"),
                                           ("shares", "share_threshold", "高转发共鸣（转发率", "hotspot")):
            value = metrics.get(key)
            if value is not None and value / likes >= policy[threshold]:
                labels.append(f"{label} {value/likes:.0%}）")
                boxes.append(box)
        if metrics.get("comments") is not None and metrics["comments"] / likes >= policy["comment_threshold"]:
            labels.append("强评论互动")
    if re.search(r"[？?]|如何|怎么|0基础|零基础|三步|3步|为什么|别再", title or ""):
        labels.append("强钩子标题")
    return labels, boxes


def clean(value):
    if not isinstance(value, str) or len(value) > 200 or re.search(r"[\x00-\x08\x0b-\x1f\x7f]", value):
        raise ValueError("请提供 200 字以内的搜索需求")
    return " ".join(value.split())


def _plain(value):
    return unicodedata.normalize("NFKC", value).casefold()


def intent(query, policy=DEFAULTS):
    q = _plain(clean(query))
    match = re.search(r"近\s*(\d{1,3})\s*天", q)
    days = max(1, int(match[1])) if match else 1 if "今天" in q else 7 if "本周" in q else policy["days"]
    recent = bool(re.search(RECENT, q))
    remaining = re.sub(RECENT, " ", q)
    topics, keys = [], []
    for label, pattern in TOPICS.items():
        if re.search(pattern, remaining):
            topics.append(label)
            remaining = re.sub(pattern, " ", remaining)
    for key, (_, pattern) in DIMENSIONS.items():
        if re.search(pattern, remaining):
            keys.append(key)
            remaining = re.sub(pattern, " ", remaining)
    words = re.findall(r"[a-z0-9][a-z0-9.+#-]*|[\u3400-\u9fff]+", re.sub(FILLER, " ", remaining))
    words = list(dict.fromkeys(w for w in words if len(w) >= 2 or not topics and not keys))
    return {"topics":topics + words, "keys":keys, "dimensions":[DIMENSIONS[k][0] for k in keys],
            "recent":recent, "days":days if recent else None,
            "opening":bool(re.search(r"(?:开头|前|黄金)\s*(?:3|三)\s*秒", q))}


def keyword(plan):
    # Send just the requested subject and craft, never descriptions from the library.
    terms = plan["topics"] + [("开头三秒" if k == "script" and plan["opening"] else DIMENSIONS[k][0])
                              for k in plan["keys"] if k != "appeal"]
    return " ".join(terms)[:100]


def _timestamp(body):
    try:
        dt = datetime.fromisoformat(body["published_at"].replace("Z", "+00:00"))
        return dt.timestamp() if dt.tzinfo else None
    except (AttributeError, KeyError, ValueError, OverflowError, OSError):
        return None


def _text(body):
    tags = body.get("tags")
    fields = [body.get(k) for k in ("title","description","text","body")]
    return _plain(" ".join(v for v in fields + (tags if isinstance(tags,list) else []) if isinstance(v,str))[:5000])


def matches(body, plan, now):
    published = _timestamp(body)
    if published and published > now:
        return False
    if plan["days"] and (not published or now-published > plan["days"]*86400):
        return False
    text = _text(body)
    for topic in plan["topics"]:
        if topic == "AI":
            if video_scope.classify_video(body) == "all":
                return False
        elif topic == "教培" and "AI" in plan["topics"]:
            if video_scope.classify_video(body) != "education":
                return False
        elif not re.search(TOPICS.get(topic, re.escape(topic)), text):
            return False
    return True


def _cue(key, text, title):
    if re.search(DIMENSIONS[key][1],text):
        return DIMENSIONS[key][0]+"文字线索"
    if key == "script" and re.search(r"[?？!！]|为什么|如何|竟然",title or ""):
        return "标题有提问或强调语气"
    if key == "motion" and re.search(r"动画|动态演示",text):
        return "简介或标题提到动画"
    return None


def _terms(text):
    result = Counter()
    for word in re.findall(r"[a-z0-9]+|[\u3400-\u9fff]+", _plain(text)):
        if word.isascii() or len(word) < 2:
            result[word] += 1
        else:
            result.update(word[i:i+2] for i in range(len(word)-1))
    return result


def _vector(tf, df, size):
    weights = {w:(1+math.log(n))*(1+math.log((1+size)/(1+df[w]))) for w,n in tf.items()}
    norm = math.sqrt(sum(v*v for v in weights.values())) or 1
    return {w:v/norm for w,v in weights.items()}


def search(c, query, platform="", *, policy=DEFAULTS, now=None, watched=False, work="", sort="match", complete_metrics=False):
    policy = {**DEFAULTS, **policy}
    if sort not in SORTS or type(complete_metrics) is not bool:
        raise ValueError("排序或完整指标筛选无效")
    if platform not in ("", "bilibili", "douyin", "xiaohongshu"):
        raise ValueError("请选择已接入的视频平台")
    now = stamp() if now is None else now
    query = clean(query)
    plan = intent(query, policy)
    minimum, threshold = (4, 75)
    if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='video_structure_policy'").fetchone():
        minimum, threshold = c.execute("SELECT min_samples,min_percentile FROM video_structure_policy WHERE id=1").fetchone() or (4,75)
    candidates, pools, df = [], defaultdict(list), Counter()
    tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    manual = {r[0] for r in c.execute("SELECT content_id FROM manual_reference_library")} if "manual_reference_library" in tables else set()
    hits={}
    if "reference_hit" in tables:
        hits={r["content"]:dict(r) for r in c.execute("""SELECT h.content,h.original_url,h.position,p.at
                FROM reference_hit h JOIN reference_page p ON p.run_id=h.run_id AND p.platform=h.platform
                JOIN reference_run r ON r.id=h.run_id WHERE r.query=? AND h.run_id=(
                SELECT MAX(p2.run_id) FROM reference_page p2 JOIN reference_run r2 ON p2.run_id=r2.id
                WHERE p2.platform=h.platform AND r2.query=? AND p2.count>0)""",(query,query))}
    if query and "reference_api_request" in tables:
        latest = c.execute("""SELECT result FROM reference_api_request WHERE json_extract(result,'$.query')=?
            AND state IN ('success','partial') ORDER BY created DESC LIMIT 1""",(query,)).fetchone()
        if latest:
            for result in json.loads(latest[0]).get('results',[]):
                if result.get('state') not in ('success','partial') or not result.get('task'):
                    continue
                for position, row in enumerate(c.execute("""SELECT s.content,s.at FROM metric_snapshot s
                    JOIN source_evidence e ON e.id=s.evidence WHERE e.task=? ORDER BY s.id""",(result['task'],)),1):
                    hits.setdefault(row['content'],dict(at=row['at'],position=position,kind='api'))
    reports={}
    if "reference_watch" in tables:
        reports={r["snapshot_id"]:r for r in c.execute(
            "SELECT snapshot_id,state,report,started_at FROM reference_watch ORDER BY started_at,rowid")}
    rows = c.execute("""SELECT r.id,r.platform,r.external_id,r.body,s.metrics,s.at,s.id snapshot_id
        FROM raw_content r JOIN metric_snapshot s ON s.content=r.id AND s.at=r.last_seen
        JOIN source_evidence e ON e.id=s.evidence AND e.platform=r.platform
        JOIN collection_status cs ON cs.task=e.task AND cs.evidence=e.id AND cs.platform=r.platform
        WHERE cs.status IN ('success','partial') AND e.source_url IS NOT NULL
        AND s.at<=? AND e.collected_at<=? AND (?='' OR r.platform=?)""", (now,now,platform,platform))
    for row in rows:
        if work and row["id"]!=work or watched and row["snapshot_id"] not in reports:
            continue
        body = json.loads(row["body"])
        if body.get("content_type") != "video":
            continue
        metrics = json.loads(row["metrics"])
        if complete_metrics and any(metrics.get(k) is None for k in INTERACTIONS):
            continue
        card = hotspot_video.card(row["id"],row["platform"],row["external_id"],body,metrics)
        if not card["original_url"]:
            continue
        measure = video_ranking.measure("heat",metrics,row["at"])
        heat = measure["value"] if measure else None
        if heat is not None:
            pools[row["platform"]].append(heat)
        hit=hits.get(row["id"])
        if not hit and not matches(body, plan, now):
            continue
        if hit:
            published=_timestamp(body)
            if plan["days"] and published and now-published>plan["days"]*86400:
                continue
            card.update(original_url=hit.get("original_url",card['original_url']),found_at=hit["at"])
        text = _text(body)
        tf = _terms(text)
        df.update(tf.keys())
        card.update(snapshot_id=row["snapshot_id"], observed_at=row["at"])
        candidates.append((card, _timestamp(body), text, tf, heat))
    for pool in pools.values():
        pool.sort()
    # Fit a TF-IDF index to the current matching snapshots, including CJK bigrams.
    vector = _vector(_terms(keyword(plan)),df,len(candidates))
    results = []
    for card, published, text, tf, heat in candidates:
        pool = pools[card["platform"]]
        percentile = (bisect_left(pool,heat)+bisect_right(pool,heat))/(2*len(pool)) if heat is not None else None
        hit=hits.get(card["content_id"])
        watch=reports.get(card["snapshot_id"])
        card["vision_state"]=watch["state"] if watch else "idle"
        evidence={}
        if watch and watch["state"]=="success":
            for dim in reference_sound.dimensions(c,card["content_id"],json.loads(watch["report"])):
                if dim["status"]=="verified" and dim["evidence"]:
                    evidence[dim["key"]]=dim["summary"][:120]
                    if dim["key"]=="script" and any(re.match(r"^[0-2](?:\.\d+)? 秒",e) for e in dim["evidence"]):
                        evidence["script"]="前三秒画面 · "+evidence["script"]
        verified, cues, missing = [], [], []
        has_craft = False
        hot = bool(heat and len(pool)>=minimum and percentile*100 >= threshold)
        for k in plan["keys"]:
            label = DIMENSIONS[k][0]
            if k == "appeal":
                if hot:
                    verified.append("同平台高互动")
                continue
            if evidence.get(k) and (k != "script" or not plan["opening"] or "前三秒" in evidence[k]):
                has_craft = True
                verified.append(evidence[k][:120])
            else:
                cue = _cue(k,text,card["title"])
                if cue:
                    cues.append(cue)
                missing.append("前三秒" if k=="script" and plan["opening"] else label)
        if not hit and not plan["topics"] and missing and not cues and not has_craft:
            continue
        if not hit and "appeal" in plan["keys"] and percentile is None:
            continue
        weights = _vector(tf,df,len(candidates))
        similarity = sum(weights.get(w,0)*v for w,v in vector.items())
        freshness = max(0,1-(now-published)/(86400*(plan["days"] or policy["days"]))) if published else 0
        title = _plain(card["title"] or "")
        title_hits = sum(bool(re.search(TOPICS.get(t, re.escape(t)),title)) for t in plan["topics"])
        score = (policy["evidence"]*len(verified) + policy["cue"]*len(cues) + policy["similarity"]*similarity
                 + policy["title"]*title_hits + policy["heat"]*(percentile or 0) + policy["freshness"]*freshness)
        reasons = (["主题匹配“"+"、".join(plan["topics"])+"”"] if plan["topics"] else []) + verified + cues
        if hit:
            reasons = [f"{'接口实时' if hit.get('kind')=='api' else '平台网页'}搜索第 {hit['position']} 条候选"] + verified + cues
            if plan["recent"] and not published:
                reasons.append("发布时间待核对")
        if percentile is not None:
            reasons.append(f"互动量在本站同平台 {len(pool)} 条样本中处于第 {percentile*100:.1f} 百分位")
        if "appeal" in plan["keys"] and percentile is not None and not hot:
            reasons.append(f"暂未达到高互动标准（至少 {minimum} 条样本且非零互动达到第 {threshold:g} 百分位）")
        if missing:
            reasons.append("需查看原片核实"+"、".join(missing))
        boxes = list(dict.fromkeys(BOXES[k] for k in plan["keys"] if k in BOXES)) or ["hotspot"]
        labels, suggestions = craft_signals(card["metrics"], card["title"], policy)
        boxes = list(dict.fromkeys(boxes + suggestions))
        card.update(craft_signals=labels, in_manual_library=card["content_id"] in manual)
        card.update(reason="。".join(reasons) or "可查看原片和对应的采集记录", matched=plan["topics"]+verified+cues,
                    status="candidate" if missing or not verified or ("appeal" in plan["keys"] and not hot) else "verified", suggested_boxes=boxes)
        heat_first = "appeal" in plan["keys"]
        order = (-int(has_craft),-int(bool(hit)),-int(hot and heat_first),-((percentile or 0) if heat_first else 0),-len(cues),
                 -score,-card["observed_at"],card["content_id"])
        if not query or any(t in plan["topics"] for t in ("AI", "教培")):
            complete = all(card["metrics"].get(k) is not None for k in INTERACTIONS)
            relevant = bool(re.search(TOPICS["AI"]+"|"+TOPICS["教培"], text))
            boost = policy["complete"] * complete + policy["education"] * relevant
            order = (-int(has_craft), -int(bool(hit)), -(score+boost), -card["observed_at"], card["content_id"])
        if sort != "match":
            value = heat if sort == "heat" else card["metrics"].get(sort)
            if sort in ("fav_rate", "share_rate"):
                numerator = card["metrics"].get("favorites" if sort == "fav_rate" else "shares")
                likes = card["metrics"].get("likes")
                value = numerator / likes if numerator is not None and likes and likes > 0 else None
            order = (value is None, -(value or 0), *order)
        if watched:
            order=(-watch["started_at"],card["content_id"])
        results.append((order,card))
    results.sort(key=lambda pair:pair[0])
    note = f"近 {plan['days']} 天，网页候选缺发布时间时单独标注。" if plan["days"] else ""
    note += ("按需求匹配度、可核验证据、同平台互动和时效排序。文字线索需查看原片确认。"
             if results else "当前视频库没有匹配结果，可立即搜集或放宽需求。")
    if watched:
        note="按最近提交顺序排列，展开可查看状态、分段画面和拆解证据。" if results else "还没有观片任务。"
    elif sort != 'match':
        labels=dict(heat='综合热度',likes='点赞量',comments='评论量',favorites='收藏量',shares='转发量',fav_rate='收藏/点赞比',share_rate='转发/点赞比')
        note=f"按{labels[sort]}从高到低排序，缺失值置后；比值在点赞为零或缺失时不计算。互动标签为已采集指标或标题线索，需观片核实创作手法。"
    return {"query":query, "items":[r for _,r in results[:policy["limit"]]], "total":len(results),
            "intent":plan,"notice":note}
