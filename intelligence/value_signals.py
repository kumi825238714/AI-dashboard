"""Freeze evidence for a value score. Platform counts are only compared within their native scale."""
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
import json
import math

from . import quality
from .store import config

VERSION = "education-value-signals-v1"
NATIVE = {
    "douyin": ("hot_level", "likes", "views"),
    "xiaohongshu": ("heat", "favorites", "likes"),
    "bilibili": ("views", "favorites", "likes"),
}
LABELS = {"hot_level": "热榜值", "heat": "热度", "likes": "点赞", "views": "播放",
          "favorites": "收藏", "shares": "分享"}
BEIJING = timezone(timedelta(hours=8))


def signal(value, reason, evidence=()):
    return {"value": round(value, 2) if value is not None else None, "reason": reason, "evidence": list(evidence)}


def best(candidates, absent):
    if not candidates:
        return signal(None, absent)
    selected = max(candidates, key=lambda item: item["value"])
    if len(candidates) > 1:
        return dict(selected, reason=f"事件内 {len(candidates)} 条有据评分取最高值。" + selected["reason"])
    return selected


def _observation(c, ref, at):
    # Bind the classification to its actual content, snapshot and successful collection.
    row = c.execute("""
        select r.body, r.last_seen, s.metrics, s.analysis, s.at, e.source_url
        from metric_snapshot s join raw_content r on r.id=s.content
        join source_evidence e on e.id=s.evidence and e.platform=r.platform
        join collection_status cs on cs.task=e.task and cs.evidence=e.id
        where s.content=? and s.id=? and e.id=? and r.platform=?
        and s.at<=? and e.collected_at<=? and cs.status in ('success','partial')
        and e.source_url is not null
    """, (ref["content_id"], ref["snapshot_id"], ref["evidence_id"], ref["platform"], at, at)).fetchone()
    if not row or not ref.get("url") or row["at"] != ref.get("observed_at"):
        return None
    # Normalized textual fields are only stored on the latest item. Historical
    # backtests reuse the frozen signals; never read newer text for an old card.
    if row["last_seen"] != row["at"]:
        return None
    proof = {key: ref[key] for key in ("content_id", "platform", "url", "snapshot_id", "evidence_id", "observed_at")}
    proof["source_url"] = row["source_url"]
    return (proof, json.loads(row["body"]), json.loads(row["metrics"]), json.loads(row["analysis"]))


def _native(c, ref, proof, metrics, at, bins):
    platform, cid = ref["platform"], ref["content_id"]
    keys = NATIVE.get(platform)
    if not keys:
        return
    # Governance ranks are computed as of observation time. Do not use a
    # retrospective import that only became available after this calculation.
    backfilled = c.execute("""
        select 1 from metric_snapshot s join source_evidence e on e.id=s.evidence
        where e.platform=? and s.at<=? and e.collected_at>? limit 1
    """, (platform, at, at)).fetchone()
    if not backfilled:
        peers = quality.percentiles(c, cid, as_of=at)
        if peers["observation"] and peers["observation"]["snapshot_id"] == proof["snapshot_id"]:
            for name, preferences in (("platform_heat", keys), ("spread_potential", ("shares",))):
                for key in preferences:
                    rank = peers["metrics"].get(key)
                    if rank and rank["percentile"] is not None:
                        evidence = dict(proof, metric=key, raw_value=rank["value"], sample_size=rank["sample_size"],
                                        content_type=peers["content_type"], cohort_as_of=at, algorithm=peers["version"])
                        reason = f"已采同平台同类型 {rank['sample_size']} 条的{LABELS[key]}中位秩百分位，未达到最高位次的差额为扣分。"
                        bins[name].append(signal(rank["percentile"], reason, [evidence]))
                        break

    for label, window in quality.windows(c, cid, as_of=at).items():
        start, end = window["start"], window["end"]
        if not start or not end or end["snapshot_id"] != proof["snapshot_id"]:
            continue
        available = c.execute("""
            select 1 from source_evidence e join collection_status cs on cs.evidence=e.id and cs.task=e.task
            where e.id=? and e.collected_at<=? and cs.status in ('success','partial')
        """, (start["evidence_id"], at)).fetchone()
        if not available:
            continue
        for key in keys:
            change = window["change"].get(key)
            if change is None or change < 0:
                continue
            base = metrics[key] - change
            if base <= 0:
                continue
            daily = change / base * (86400 / window["actual_seconds"])
            if not math.isfinite(daily):
                continue
            evidence = dict(proof, metric=key, start=start, end=end, window=label,
                            actual_seconds=window["actual_seconds"], baseline=base,
                            current=metrics[key], relative_change_per_day=daily)
            reason = f"{label} 实测{LABELS[key]}相对日增长 {daily:.2%}，得分为 100 × 日增长倍数 ÷（1 + 日增长倍数）。"
            bins["growth"].append(signal(100 * (daily / (1 + daily)), reason, [evidence]))
            return


def _age(body, at):
    value = body.get("published_at")
    try:
        if isinstance(value, str):
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if parsed.tzinfo is not None:
                value = parsed.timestamp()
        if type(value) in (float, int) and math.isfinite(value) and 0 < value <= at:
            return (at - value) / 86400, body["published_at"], "timestamp"
        # For date-only official releases compare calendar days without inventing a clock time.
        day = date.fromisoformat(body.get("published_date") or str(body.get("published_at")))
        days = (datetime.fromtimestamp(at, BEIJING).date() - day).days
        if days >= 0:
            return days, day.isoformat(), "date"
    except (ValueError, TypeError, OverflowError, OSError):
        pass
    return None


def _text_signals(ref, proof, analysis, bins):
    marks = {m["kind"]: dict(proof, field=m["field"], quote=m["quote"]) for m in ref["classification_evidence"]
             if m.get("field") and m.get("quote")}
    if "category" not in marks:
        return
    demonstrated = "skill" in marks or "concept" in marks
    score = 95 if "short_form" in marks else 70 if demonstrated else 40
    evidence = [marks[k] for k in ("category", "skill", "concept", "short_form") if k in marks]
    bins["conversion"].append(signal(score, "有教学切口取 40 分，另有操作或概念证据取 70 分，原文明确提及 5～30 秒形式取 95 分。", evidence))
    strong = ref["category"] == "A" or "concept" in marks
    bins["knowledge_value"].append(signal(85 if strong else 65,
        "有解释切口取 65 分，明确的概念或教学证据取 85 分。", evidence))
    if "acquisition" in marks:
        bins["acquisition"].append(signal(85, "原文明确提到课程推广或报名线索，取 85 分；实际线索转化量未知。", [marks["acquisition"]]))
    segments = analysis.get("segments") or []
    timed = sum(isinstance(s, dict) and bool(s.get("evidence_text")) for s in segments)
    if demonstrated or "short_form" in marks or timed:
        score = 100 * (int(demonstrated) + int("short_form" in marks) + int(bool(timed))) / 3
        bins["video_feasibility"].append(signal(score,
            "可解释的动作或概念、短时表达线索、有证据的时间码文本各占三分之一，衡量脚本素材准备度。",
            [*evidence, dict(proof, timestamped_text_segments=timed)]))


def freeze(c, card, at):
    """Use only verified observations available at this run. All non-null values carry their evidence."""
    bins = defaultdict(list)
    sources, ages, authors = [], [], defaultdict(dict)
    classified_text = set()
    terms = []
    verified = set()
    for ref in card["sources"]:
        observed = _observation(c, ref, at)
        if not observed:
            continue
        proof, body, metrics, analysis = observed
        sources.append(dict(proof, category=ref["category"], quality=ref["quality"]))
        verified.add(ref["content_id"])
        if any(isinstance(body.get(k), str) and body[k].strip() for k in ("title", "body", "summary", "description", "text")):
            classified_text.add(ref["content_id"])
        _native(c, ref, proof, metrics, at, bins)
        _text_signals(ref, proof, analysis, bins)
        age = _age(body, at)
        if age:
            days, publication, precision = age
            ages.append((days, dict(proof, publication=publication, precision=precision)))
        if ref["platform"] in NATIVE and body.get("author_id"):
            authors[ref["platform"]][str(body["author_id"])] = dict(proof, author_id=str(body["author_id"]))
        if ref["category"] == card["category"]:
            terms.extend(dict(proof, field=m["field"], quote=m["quote"]) for m in ref["classification_evidence"]
                         if m.get("kind") == "category")

    complete = bool(sources) and len(sources) == len(card["sources"])
    rel = card["dimensions"].get("education_relevance") if complete and verified == classified_text else None
    relevance = signal(rel, f"教培分类 {card['category']} 的相关度分项，按热点分类规则映射。"
                       if rel is not None else "分类所需的原文或观测证据不完整。", terms or sources)
    gov = config(c)["governance"]
    freshness = signal(None, "原始来源未提供可用的发布日期。")
    if ages:
        age, proof = max(ages, key=lambda pair: pair[0])
        window = gov["event_window_hours"] / 24
        freshness = signal(100 / (1 + age / window),
            f"按事件中最早可核验的发布日期，已过 {age:.2f} 天；新鲜度为 100 ÷ (1 + 年龄/窗口)，窗口为 {window:g} 天。",
            [dict(proof, age_days=age, scale_days=window)])

    questions = {}
    for q in card["real_questions"]:
        if q["content_id"] not in verified or not q.get("question"):
            continue
        # Comments may be separate observations; verify their availability independently.
        sample = c.execute("""
            select 1 from metric_snapshot s join source_evidence e on e.id=s.evidence
            where s.id=? and s.evidence=? and s.content=? and s.at<=? and e.collected_at<=?
        """, (q["snapshot_id"], q["evidence_id"], q["sample_content_id"], at, at)).fetchone()
        if sample:
            identity = (q["platform"], q.get("comment_id") or (q["sample_content_id"], q["question"]))
            questions[identity] = {k:q[k] for k in ("platform", "url", "source_url", "snapshot_id", "evidence_id",
                                                     "content_id", "question", "observed_at")}
    count = len(questions)
    demand = signal(100 * count / (count + 1) if count else None,
        f"{count} 条去重的真实学习提问。样本强度为 100 × 条数 ÷（1 + 条数），单条仅代表个体。"
        if count else "缺少有证据的评论或弹幕学习提问。", questions.values())
    for platform, accounts in authors.items():
        n = len(accounts)
        if n >= 2:
            bins["competition"].append(signal(100 * (n - 1) / n,
                f"同一事件在 {platform} 的已采作品中有 {n} 个不同作者 ID。样本内同题竞争分为 100 × (n−1)/n。",
                accounts.values()))
    acquisition = best(bins["acquisition"], "未取得原文中的课程推广或报名线索。")
    factors = {"relevance": relevance, "growth": best(bins["growth"], "缺少可比的双快照、正基数或有效窗口。"),
               "conversion": best(bins["conversion"], "缺少可从原文讲解的教学切口。"), "demand": demand,
               "acquisition": acquisition, "freshness": freshness}
    conf = card["confidence"] if complete else 0.0
    indicators = {"education_relevance": relevance, "acquisition_value": acquisition,
                  "platform_heat": best(bins["platform_heat"], "没有可对照的同平台原生热度指标与同类样本。"),
                  "spread_potential": best(bins["spread_potential"], "缺少真实分享数或同平台同类型可比样本。"),
                  "knowledge_value": best(bins["knowledge_value"], "缺少可引用的概念或教学证据。"),
                  "competition": best(bins["competition"], "同平台同事件的可辨识独立作者样本不足。"),
                  "video_feasibility": best(bins["video_feasibility"], "没有证实可使用的操作、短时表达或时间码文本。"),
                  "data_credibility": signal(100 * conf if complete else None,
                      "采用热点卡中分类置信度与各来源质量置信度的最低值。" if complete else "来源证据不完整。", sources)}
    reasons = list(card["risks"])
    if not complete:
        reasons.append("成员观测缺失或晚于计算截止时间")
    if not card["auto_eligible"]:
        reasons.append(card["action"])
    return {"factors": factors, "indicators": indicators, "confidence": conf,
            "eligible": complete and card["auto_eligible"], "gate_reasons": list(dict.fromkeys(reasons)),
            "signal_version": VERSION}
