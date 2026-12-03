"""Verify monitored accounts against existing source evidence in a new SQLite backup."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from intelligence import competitor_insights as insights, competitors, jobs
from intelligence.store import Store, uid


TARGETS = {"bilibili": "68963288", "xiaohongshu": "69e0670d00000000330275ab",
           "douyin": "MS4wLjABAAAAUZOrC-cla0VArZEwf01wsg6tj2_bEoQU5OhN36_uxX8"}


def fingerprints(c):
    result = {}
    for table in ("raw_content", "metric_snapshot", "source_evidence"):
        digest = hashlib.sha256()
        count = 0
        for row in c.execute(f"SELECT * FROM {table} ORDER BY id"):
            digest.update(json.dumps(list(row), ensure_ascii=False, separators=(",", ":")).encode())
            digest.update(b"\n")
            count += 1
        result[table] = {"count": count, "sha256": digest.hexdigest()}
    return result


def billing(c):
    return tuple(c.execute("SELECT (SELECT count(*) FROM datax_calls),(SELECT count(*) FROM cost_ledger)").fetchone())


def source_author(c, platform, owner):
    rows = c.execute("""SELECT r.body,r.last_seen,s.at,s.raw FROM raw_content r
                        JOIN metric_snapshot s ON s.content=r.id
                        JOIN source_evidence e ON s.evidence=e.id AND r.platform=e.platform
                        WHERE r.platform=? ORDER BY s.at DESC,s.id DESC""", (platform,))
    for row in rows:
        body = json.loads(row["body"]) if row["at"] == row["last_seen"] else {}
        if owner in insights.author_ids(platform, json.loads(row["raw"]), body):
            display = body.get("author")
            return display if isinstance(display, str) and display.strip() else owner
    raise LookupError(f"{platform} 的原始快照中未找到指定账号 ID")


def network_disabled(*args, **kwargs):
    raise RuntimeError("同行验收只处理已有证据")


def execute_task(store, task_id):
    with store.tx() as c:
        claimed = jobs.claim_created(c, task_id)
    if not claimed:
        raise RuntimeError("验收任务未进入可领取状态")
    jobs.run_claimed(store, claimed, fetch=network_disabled, generate=network_disabled)
    with store.connect() as c:
        row = c.execute("SELECT state,output FROM tasks WHERE id=?", (task_id,)).fetchone()
        if row["state"] != "success":
            raise RuntimeError(f"任务 {task_id} {row['state']}：{row['output']}")


def history_check(c, acct, detail):
    works = []
    for item in detail["items"]:
        history = []
        for version in item["history"]:
            proof = version["evidence"]
            if proof["kind"] == "collector":
                row = c.execute("""SELECT s.raw,s.at,r.body,r.last_seen FROM metric_snapshot s
                                   JOIN raw_content r ON r.id=s.content WHERE s.id=? AND s.content=?
                                   AND s.evidence=? AND r.platform=? AND r.external_id=?""",
                                (proof["snapshot_id"], proof["content_id"], proof["id"], acct["platform"], item["external_id"])).fetchone()
                if not row:
                    raise ValueError("快照、来源或作品 ID 不匹配")
                body = json.loads(row["body"]) if row["at"] == row["last_seen"] else {}
                assert acct["external_id"] in insights.author_ids(acct["platform"], json.loads(row["raw"]), body)
            else:
                row = c.execute("SELECT body FROM competitor_observation WHERE id=? AND account_id=? AND external_id=?",
                                (proof["id"], acct["id"], item["external_id"])).fetchone()
                assert row and json.loads(row["body"])["author_id"] == acct["external_id"]
            history.append({"observed_at": version["observed_at"], "evidence_id": proof["id"],
                            "snapshot_id": proof.get("snapshot_id"), "metrics": version["metrics"]})
        assert history
        # Guest-safe links omit tracking parameters from the acquisition evidence.
        href = urlsplit(item["url"])._replace(query="", fragment="").geturl()
        works.append({"external_id": item["external_id"], "title": item["title"], "url": href,
                      "published_at": item["published_at"], "history": history})
    return works


def run(source, dest, weibo=None):
    if not source.is_file():
        raise ValueError("请选择真实采集库作为 --source")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as original:
        with dest.open("xb"):
            pass
        with closing(sqlite3.connect(dest)) as copy:
            original.backup(copy)
    db = Store(dest)
    results = []
    with db.tx() as c:
        before = fingerprints(c)
        initial_fees = billing(c)
        group = competitors.add_group(c, {"name": "真实历史核对 " + uid()[:8]})
        targets = [{"platform": p, "external_id": owner, "name": source_author(c, p, owner)}
                   for p, owner in TARGETS.items()]
        obs = None
        if weibo:
            document = json.loads(weibo.read_text(encoding="utf-8"))
            obs = document.get("observation", document)
            wb = document.get("account") or {"external_id": obs["author_id"], "name": str(obs["author_id"])}
            targets.append(dict(platform="weibo", name=wb["name"], external_id=wb["external_id"]))
        registered = [competitors.add_account(c, dict(a, group_id=group["id"])) for a in targets]
        assert len(competitors.accounts(c, group["id"])) == len(registered)
        if obs:
            stored = competitors.add_observation(c, registered[-1]["id"], obs)
            duplicate = competitors.add_observation(c, registered[-1]["id"], obs)
            assert stored["id"] == duplicate["id"] and not duplicate["inserted"]

    for acct in registered:
        with db.tx() as c:
            tid = jobs.create(c, "competitor_scan", {"account_id": acct["id"]})
        execute_task(db, tid)
        with db.connect() as c:
            detail = insights.detail(c, acct["id"])
            works = history_check(c, acct, detail)
            assert works
            children = [r[0] for r in c.execute("""SELECT t.id FROM tasks t JOIN deps d ON d.task=t.id
                        WHERE t.kind='competitor_research' AND d.parent=?""", (tid,))]
        for child in children:
            execute_task(db, child)
        results.append({"platform": acct["platform"], "native_author_id": acct["external_id"], "name": acct["name"],
                        "account_id": acct["id"], "profile_url": acct["profile_url"], "scan_task": tid,
                        "scan_state": "success", "works": works, "work_count": len(works),
                        "snapshots": sum(len(w["history"]) for w in works),
                        "follower_history": [{k: r[k] for k in ("at", "followers", "change")} for r in detail["follower_history"]],
                        "frequency": detail["frequency"], "anomaly_count": len(detail["anomalies"]),
                        "completed_research_tasks": children})
    with db.tx() as c:
        competitors.update_group(c, group["id"], {"name": "历史核对完成 " + group["id"][:8]})
        competitors.delete_group(c, group["id"])
        assert all(competitors.account(c, a["id"])["group_id"] is None for a in registered)
        removed = registered[-1]
        competitors.delete_account(c, removed["id"])
        assert removed["id"] not in {a["id"] for a in competitors.accounts(c)}
        after = fingerprints(c)
        fees = billing(c)
    assert before == after and initial_fees == fees
    return {"source": str(source), "accounts": results, "archived_id": removed["id"],
            "source_tables_unchanged": after, "datax_calls_added": fees[0]-initial_fees[0],
            "model_calls_added": fees[1]-initial_fees[1]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--out", "--db", dest="out", type=Path, required=True)
    parser.add_argument("--weibo-observation", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    print(json.dumps(run(args.source, args.out, args.weibo_observation), ensure_ascii=False, indent=2))
