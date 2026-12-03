"""Versioned education priority scores and policy replay over frozen observations."""
import json
from decimal import Decimal

from .store import pack, stamp, uid

ALGORITHM = "education-value-v1"
BASE_POLICY = {
    "weights": {"relevance": 25, "growth": 20, "conversion": 15, "demand": 15,
                "acquisition": 15, "freshness": 10},
    "required": ["relevance"], "priority_threshold": 85, "observe_threshold": 70,
    "min_confidence": 0.75,
}
FACTORS = tuple(BASE_POLICY["weights"])

# Event clusters can be rebuilt. An archived event retains its title, identifiers,
# evidence, card version and signals even if its current membership later changes.
SCHEMA = """
CREATE TABLE IF NOT EXISTS value_score_policy (
    version INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, created_at REAL NOT NULL, body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS value_score_run (
    id TEXT PRIMARY KEY NOT NULL REFERENCES tasks(id), policy_id TEXT NOT NULL REFERENCES value_score_policy(id),
    computed_at REAL NOT NULL, algorithm_version TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS value_score_run_time ON value_score_run(computed_at DESC);
CREATE TABLE IF NOT EXISTS value_score_item (
    run_id TEXT NOT NULL REFERENCES value_score_run(id), event_id TEXT NOT NULL,
    frozen TEXT NOT NULL, result TEXT NOT NULL, PRIMARY KEY(run_id,event_id)
);
""" + f"""
INSERT OR IGNORE INTO value_score_policy(version,id,created_at,body)
VALUES (1,'education-value-default-v1',strftime('%s','now'),'{pack(BASE_POLICY)}');
"""


def _policy(row):
    return dict(json.loads(row["body"]), id=row["id"], version=row["version"], created_at=row["created_at"])


def get_policy(c):
    return _policy(c.execute("SELECT * FROM value_score_policy ORDER BY version DESC LIMIT 1").fetchone())


def _number(value, maximum, label):
    if type(value) not in (int, float) or not 0 <= value <= maximum:
        raise ValueError(f"{label}必须是 0 至 {maximum} 的有限数值")
    return value


def save_policy(c, data):
    if not isinstance(data, dict) or set(data) - (set(BASE_POLICY) | {"id", "version", "created_at"}):
        raise ValueError("评分配置字段无效")
    current = get_policy(c)
    if "id" in data and data["id"] != current["id"]:
        raise ValueError("评分配置已更新，请重新读取后再保存")
    cfg = {key: data.get(key, current[key]) for key in BASE_POLICY}
    weights = cfg["weights"]
    if not isinstance(weights, dict) or set(weights) != set(FACTORS):
        raise ValueError("请提供完整的六项权重")
    cfg["weights"] = {k: _number(weights[k], 100, k) for k in FACTORS}
    if sum(Decimal(str(w)) for w in weights.values()) != 100:
        raise ValueError("六项权重之和必须为 100")
    required = cfg["required"]
    if (not isinstance(required, list) or any(not isinstance(k, str) or k not in FACTORS for k in required)
            or len(set(required)) != len(required)):
        raise ValueError("必填项须为不重复的评分项目")
    cfg["required"] = [k for k in FACTORS if k in required]
    for k in ("priority_threshold", "observe_threshold"):
        _number(cfg[k], 100, k)
    if cfg["observe_threshold"] >= cfg["priority_threshold"]:
        raise ValueError("观察阈值须小于优先阈值")
    _number(cfg["min_confidence"], 1, "最低置信度")
    if any(cfg[k] != current[k] for k in BASE_POLICY):
        c.execute("INSERT INTO value_score_policy(id,created_at,body) VALUES(?,?,?)", (uid(), stamp(), pack(cfg)))
    return get_policy(c)


def _explain(frozen, policy):
    factors = frozen["factors"]
    if set(factors) != set(FACTORS):
        raise ValueError("冻结输入须包含六项评分")
    missing = []
    details = {}
    weight_sum = Decimal(0)
    weighted = Decimal(0)
    for key in FACTORS:
        signal = factors[key]
        value = signal["value"]
        if not isinstance(signal["reason"], str) or not signal["reason"] or not isinstance(signal["evidence"], list):
            raise ValueError("每个评分项须说明依据或缺失原因")
        weight = policy["weights"][key]
        details[key] = dict(signal, weight=weight, effective_weight=None)
        if value is None:
            missing.append(key)
            continue
        _number(value, 100, key)
        if not signal["evidence"]:
            raise ValueError("有分值的项目必须引用证据")
        weight_sum += Decimal(str(weight))
        weighted += Decimal(str(weight)) * Decimal(str(value))

    absent_required = [k for k in policy["required"] if k in missing]
    total = None
    if not absent_required and weight_sum > 0:
        total = float(weighted / weight_sum)
        for key, item in details.items():
            if item["value"] is not None:
                item["effective_weight"] = float(Decimal(str(item["weight"])) * 100 / weight_sum)
    confidence = _number(frozen["confidence"], 1, "置信度")
    level = "high" if confidence >= 0.8 else "medium" if confidence >= 0.5 else "low"
    reasons = list(frozen["gate_reasons"])
    if not frozen["eligible"] and not reasons:
        reasons.append("原热点卡未通过生产准入")
    if confidence < policy["min_confidence"] or level == "low":
        reasons.append("证据置信度未通过优先生产门槛")
    if total is None:
        reasons.append("缺少必填项" if absent_required else "可用项目的总权重为零")
        pool, status = "unscored", "unscorable"
    else:
        status = "partial" if missing else "complete"
        if total >= policy["priority_threshold"] and frozen["eligible"] and not reasons:
            pool = "priority"
        elif total >= policy["observe_threshold"]:
            pool = "observe"
        else:
            pool = "low"
    return {"event_id": frozen["event_id"], "title": frozen["title"], "card_version": frozen["card_version"],
            "signal_version": frozen["signal_version"], "total_score": total, "factors": details,
            "indicators": frozen["indicators"], "missing": missing, "required_missing": absent_required,
            "confidence": confidence, "confidence_level": level, "status": status, "pool": pool,
            "auto_eligible": pool == "priority", "gate_reasons": list(dict.fromkeys(reasons))}


def _policy_by_id(c, policy_id):
    if not isinstance(policy_id, str):
        raise ValueError("请选择评分配置版本")
    row = c.execute("SELECT * FROM value_score_policy WHERE id=?", (policy_id,)).fetchone()
    if row is None:
        raise LookupError("评分配置版本不存在")
    return _policy(row)


def calculate(c, task_id, cards, at):
    """Freeze and insert one run inside the caller's write transaction."""
    if c.execute("SELECT 1 FROM value_score_run WHERE id=?", (task_id,)).fetchone():
        return listing(c, task_id)
    from .value_signals import freeze
    policy = get_policy(c)
    c.execute("INSERT INTO value_score_run VALUES(?,?,?,?)", (task_id, policy["id"], at, ALGORITHM))
    for card in cards:
        frozen = dict(freeze(c, card, at), event_id=card["id"], title=card["title"], card_version=card["version"])
        result = dict(_explain(frozen, policy), computed_at=at, policy_id=policy["id"], algorithm_version=ALGORITHM)
        c.execute("INSERT INTO value_score_item VALUES(?,?,?,?)", (task_id, card["id"], pack(frozen), pack(result)))
    return listing(c, task_id)


def _get_run(c, run_id):
    if not isinstance(run_id, str) or not run_id:
        raise ValueError("请选择评分批次")
    row = c.execute("SELECT * FROM value_score_run WHERE id=?", (run_id,)).fetchone()
    if row is None:
        raise LookupError("评分批次不存在")
    return row


def _sorted(items):
    return sorted(items, key=lambda r: (r["total_score"] is None, -(r["total_score"] or 0), r["event_id"]))


def _view(run, policy, items):
    return {"run_id": run["id"] if run else None, "computed_at": run["computed_at"] if run else None,
            "algorithm_version": run["algorithm_version"] if run else ALGORITHM, "policy": policy,
            "count": len(items), "items": _sorted(items)}


def listing(c, run_id=None):
    if run_id is None:
        run = c.execute("SELECT * FROM value_score_run ORDER BY computed_at DESC,rowid DESC LIMIT 1").fetchone()
        if run is None:
            return _view(None, get_policy(c), [])
    else:
        run = _get_run(c, run_id)
    items = [json.loads(r[0]) for r in c.execute("SELECT result FROM value_score_item WHERE run_id=?", (run["id"],))]
    return _view(run, _policy_by_id(c, run["policy_id"]), items)


def history(c):
    runs = c.execute("""SELECT r.*,(SELECT count(*) FROM value_score_item i WHERE i.run_id=r.id) AS count
                          FROM value_score_run r ORDER BY r.computed_at DESC,r.rowid DESC""")
    return {"runs": [dict(r) for r in runs],
            "policies": [_policy(r) for r in c.execute("SELECT * FROM value_score_policy ORDER BY version DESC")]}


def backtest(c, run_id, policy_id):
    """Replay policy only. Do not consult current raw records, gates or taxonomy."""
    run = _get_run(c, run_id)
    if run["algorithm_version"] != ALGORITHM:
        raise ValueError("当前实现无法回放此版本的评分公式")
    policy = _policy_by_id(c, policy_id)
    items = []
    for row in c.execute("SELECT frozen,result FROM value_score_item WHERE run_id=?", (run_id,)):
        original = json.loads(row["result"])
        item = _explain(json.loads(row["frozen"]), policy)
        before, after = original["total_score"], item["total_score"]
        item.update(computed_at=run["computed_at"], policy_id=policy_id, algorithm_version=ALGORITHM,
                    original_total_score=before, original_pool=original["pool"],
                    score_delta=after - before if before is not None and after is not None else None)
        items.append(item)
    return dict(_view(run, policy, items), original_policy_id=run["policy_id"], backtested_at=stamp())
