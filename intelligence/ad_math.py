"""Local estimates. Organic ranking and explicit paid CPL scenarios stay separate."""
from decimal import Decimal
from fractions import Fraction
import re


def _count(value, label, *, required=False):
    if value is None and not required:
        return
    if type(value) is not int or not int(required) <= value <= 10**12:
        raise ValueError(label + ("须为正整数" if required else "须为非负整数或留空"))


def _cents(value, label, *, positive=False):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,2})?", value):
        raise ValueError(f"{label}请填写非负金额，整数至多 9 位，保留至多两位小数")
    cents = int(Decimal(value) * 100)
    if positive and not cents:
        raise ValueError(label + "须大于零")
    return cents


def _two(cents):
    return f"{cents // 100}.{cents % 100:02d}"


def _nearest(n, d):
    # Round half up without binary float conversion, including edge values at 0.005.
    return (2 * n + d) // (2 * d)


def _pct(rate):
    if rate is None:
        return None
    return _nearest(rate.numerator * 10000, rate.denominator) / 100


def _fraction(part, total, label):
    if part is None or total is None:
        return None
    if part > total:
        raise ValueError(label)
    return Fraction(part, total) if total else None


def _organic(views, leads):
    _count(views, "自然播放量")
    _count(leads, "自然线索数")
    return _fraction(leads, views, "自然线索数不能超过自然播放量")


def evaluate(views, leads, history, goal, cap, assumption=None, min_samples=3):
    """Rank against other comparable posts, then separately model the submitted cap."""
    _count(goal, "目标线索数", required=True)
    _count(min_samples, "最少对照数", required=True)
    limit = _cents(cap, "预算上限", positive=True)
    rate = _organic(views, leads)
    if not isinstance(history, list):
        raise ValueError("对照样本须为列表")
    baseline = []
    for row in history:
        if not isinstance(row, dict):
            raise ValueError("对照作品须包含自然播放与归因线索数据")
        value = _organic(row.get("views"), row.get("leads"))
        if value is not None:
            baseline.append(value)
    n = len(baseline)
    rank = budget = feasible = None
    notes = []
    if rate is None:
        notes.append("当前作品缺少自然线索或有效播放量。")
    if n < min_samples:
        notes.append(f"有效对照作品 {n} 条，至少需要 {min_samples} 条。")
    elif rate is not None:
        points = sum(2 if x < rate else 1 if x == rate else 0 for x in baseline)
        rank = _pct(Fraction(points, 2 * n))
        notes.append("自然转化分位仅用于同账号作品筛选，不能代表投流效果。")
    if assumption is None:
        notes.append("未提供付费单条线索成本假设，暂不估算预算与可获线索。")
    else:
        cpl = _cents(assumption, "假设单条线索成本", positive=True)
        spend = min(limit, goal * cpl)
        budget, feasible = _two(spend), spend // cpl
        notes.append("仅按手填付费成本做情景测算，未扣费。")
        if feasible < goal:
            notes.append("当前上限不足以按假设成本达到目标。")
    return dict(conversion_pct=_pct(rate), percentile=rank, samples=n,
                recommended_budget=budget, feasible_leads=feasible,
                ceiling_cpl=_two(limit // goal), reason="".join(notes),
                method="自然线索除以播放量，按低于本作的比例加一半同率占比计算分位。"
                       "成本上限按预算上限除以目标向下取到分。情景预算取目标成本与预算上限中较小值。")


def review(spend, impressions, clicks, leads, revenue):
    """Paid click-attributed funnel for one currency and reporting period."""
    cost = _cents(spend, "实际花费")
    income = None if revenue is None else _cents(revenue, "归因收入")
    for value, label in ((impressions, "曝光量"), (clicks, "点击量"), (leads, "线索数")):
        _count(value, label)
    ctr = _fraction(clicks, impressions, "点击量不能超过曝光量")
    conversion = _fraction(leads, clicks, "点击归因线索数不能超过点击量")
    if impressions is not None and leads is not None and leads > impressions:
        raise ValueError("点击归因线索数不能超过曝光量")
    cpl = _two(_nearest(cost, leads)) if leads else None
    roas = _two(_nearest(income * 100, cost)) if cost and income is not None else None
    reason = "按本期平台回执计算点击率、点击归因转化率、单条线索成本和收入花费比。"
    if None in (ctr, conversion, cpl, roas):
        reason += "指标缺失或分母为零的项目不计算。"
    return dict(ctr_pct=_pct(ctr), conversion_pct=_pct(conversion), cpl=cpl, roas=roas, reason=reason)
