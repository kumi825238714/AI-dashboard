"""Install the verified public competitor history once into a private dashboard store."""
import json
from pathlib import Path

from . import competitor_insights, competitors
from .store import stamp


SEED_ID = "competitor-history-20261204-v1"
EXPECTED = {"bilibili": (2, 4), "xiaohongshu": (2, 3), "douyin": (1, 1), "weibo": (1, 1)}


def _read(path):
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(document, dict) or document.get("version") != 1 or not isinstance(document.get("accounts"), list):
        raise ValueError("同行历史初始数据文件版本或格式无效")
    platforms = set()
    for entry in document["accounts"]:
        if not isinstance(entry, dict) or set(entry) != {"platform", "external_id", "name", "works"}:
            raise ValueError("同行历史账号格式无效")
        platform = entry["platform"]
        if platform not in EXPECTED or platform in platforms or not isinstance(entry["works"], list):
            raise ValueError("同行历史平台缺失或重复")
        platforms.add(platform)
        works = set()
        observations = 0
        for work in entry["works"]:
            required = {"external_id", "title", "url", "published_at", "provenance", "history"}
            if (not isinstance(work, dict) or not required <= work.keys() <= required | {"media_type", "category"}
                    or not isinstance(work["history"], list) or not work["history"] or work["external_id"] in works):
                raise ValueError("同行历史作品无效或重复")
            works.add(work["external_id"])
            dates = set()
            for record in work["history"]:
                if not isinstance(record, dict) or set(record) != {"observed_at", "metrics"}:
                    raise ValueError("同行历史观测格式无效")
                at = competitors._time(record["observed_at"])
                if at in dates:
                    raise ValueError("同行历史作品含重复观测时间")
                dates.add(at)
            observations += len(dates)
        if (len(works), observations) != EXPECTED[platform]:
            raise ValueError("同行历史作品数或观测数与验收记录不符")
    if platforms != EXPECTED.keys():
        raise ValueError("同行历史平台不完整")
    return document["accounts"]


def seed_if_needed(store, path):
    """A receipt counts changes in this invocation. Never mutate native history or account settings."""
    receipt = {"accounts_added": 0, "accounts_existing": 0, "accounts_archived": 0,
               "observations_added": 0, "observations_existing": 0}
    with store.tx() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS competitor_seed_migration(
                     id TEXT PRIMARY KEY NOT NULL, applied_at REAL NOT NULL)""")
        previous = c.execute("SELECT applied_at FROM competitor_seed_migration WHERE id=?", (SEED_ID,)).fetchone()
        if previous:
            return dict(receipt, state="already_applied", applied_at=previous["applied_at"])
        for entry in _read(path):
            identity = (entry["platform"], entry["external_id"])
            account = c.execute("SELECT id,archived_at FROM competitor_account WHERE platform=? AND external_id=?",
                                identity).fetchone()
            if account is None:
                account = competitors.add_account(c, {k: entry[k] for k in ("platform", "external_id", "name")})
                receipt["accounts_added"] += 1
            elif account["archived_at"] is not None:
                receipt["accounts_archived"] += 1
                continue
            else:
                receipt["accounts_existing"] += 1
            items = competitor_insights.detail(c, account["id"])["items"]
            existing = {(item["external_id"], row["observed_at"]) for item in items for row in item["history"]}
            for work in entry["works"]:
                fields = {k: v for k, v in work.items() if k != "history"}
                for row in work["history"]:
                    key = (work["external_id"], competitors._time(row["observed_at"]))
                    if key in existing:
                        receipt["observations_existing"] += 1
                        continue
                    # A native row with unresolved attribution must be reviewed before importing this instant.
                    if c.execute("""SELECT 1 FROM raw_content r JOIN metric_snapshot s ON r.id=s.content
                                    WHERE r.platform=? AND r.external_id=? AND s.at=?""",
                                 (entry["platform"], *key)).fetchone():
                        raise ValueError("既有原生快照的来源或作者尚未核实")
                    competitors.add_observation(c, account["id"], dict(fields, **row, author_id=entry["external_id"]))
                    receipt["observations_added"] += 1
        applied = stamp()
        c.execute("INSERT INTO competitor_seed_migration(id,applied_at) VALUES(?,?)", (SEED_ID, applied))
        return dict(receipt, state="applied", applied_at=applied)
