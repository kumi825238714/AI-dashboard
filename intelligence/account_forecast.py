"""Offline per-account trend estimates for end-of-day followers or daily views."""
from datetime import date, timedelta

from .ops_common import number


def _project(points, horizon):
    """Fit y = a + bx on actual day offsets. Integer sums avoid rounding large baselines."""
    n = len(points)
    origin = points[-1][0]
    sx = sy = sxx = sxy = 0
    for day, value in points:
        x = day - origin
        sx += x
        sy += value
        sxx += x * x
        sxy += x * value
    denominator = n * sxx - sx * sx
    numerator = n * sxy - sx * sy
    # At origin + horizon, the estimate is mean(y) + b * (horizon - mean(x)).
    projected = sy * denominator + numerator * (n * horizon - sx)
    scale = n * denominator
    return numerator / denominator, max(0, (2 * projected + scale) // (2 * scale))


def forecast(rows, metric, horizon=1, window=30, min_samples=3):
    """Use one account's latest recorded date as the clock. Never interpolate absent days."""
    if metric not in ("followers", "views"):
        raise ValueError("仅支持粉丝数与单日播放量")
    horizon = number(horizon, "预测天数", 1, 30)
    window = number(window, "观察天数", 3, 365)
    min_samples = number(min_samples, "最少样本天数", 3, window)
    series = {}
    for row in rows:
        raw = row["date"]
        try:
            day = date.fromisoformat(raw)
        except (TypeError, ValueError):
            raise ValueError("快照日期须为有效的 YYYY-MM-DD") from None
        if day.isoformat() != raw or day in series:
            raise ValueError("快照日期格式不正确或同一天存在重复记录")
        value = row[metric]
        if value is not None and (type(value) is not int or not 0 <= value <= 10**12):
            raise ValueError("账号指标须为非负整数或空值")
        series[day] = value

    latest = max(series, default=None)
    points = sorted((d.toordinal(), v) for d, v in series.items()
                    if v is not None and (latest - d).days < window)
    result = dict(status="insufficient", samples=len(points), as_of=latest.isoformat() if latest else None,
                  target_date=None, last=series.get(latest), daily_change=None, prediction=None,
                  backtest_mae=None, backtest_n=0,
                  method=f"按近 {window} 日实际日期做最小二乘直线外推，预测 {horizon} 天后，负值截为零。"
                         "回测仅使用窗口内截至当日的数据和对应目标日的实测值。")
    if latest and series[latest] is None:
        return dict(result, reason="最新快照缺少该指标，请补充同日数据后再预测。")
    if len(points) < min_samples:
        return dict(result, reason=f"观察期内至少需要 {min_samples} 个有效日期。")
    try:
        target = latest + timedelta(days=horizon)
    except OverflowError:
        raise ValueError("预测日期超出范围") from None
    slope, prediction = _project(points, horizon)
    actual = dict(points)
    errors = []
    for count in range(min_samples, len(points)):
        day = points[count - 1][0] + horizon
        if day in actual:
            _, estimate = _project(points[:count], horizon)
            errors.append(abs(estimate - actual[day]))
    return dict(result, status="ready", reason="仅为历史趋势外推，不能保证未来表现。",
                daily_change=round(slope, 4), target_date=target.isoformat(), prediction=prediction,
                backtest_n=len(errors), backtest_mae=round(sum(errors) / len(errors), 2) if errors else None)
