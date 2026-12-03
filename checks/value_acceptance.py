"""Exercise scoring on an isolated copy of an existing evidence database."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from intelligence import jobs, value_scoring
from intelligence.store import Store


def run(source, dest):
    if dest.exists():
        raise ValueError("验收库路径须为新文件")
    with sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True) as original:
        with sqlite3.connect(dest) as copy:
            original.backup(copy)
    store = Store(dest)

    def score():
        with store.tx() as db:
            task = jobs.create(db, "score", {})
            claimed = jobs.claim_created(db, task)
        jobs.run_claimed(store, claimed)
        with store.connect() as db:
            assert db.execute("SELECT state FROM tasks WHERE id=?", (task,)).fetchone()[0] == "success"
            return value_scoring.listing(db, task)

    def fees(db):
        return tuple(db.execute("SELECT (SELECT count(*) FROM cost_ledger), (SELECT count(*) FROM datax_calls)").fetchone())

    with store.connect() as db:
        previous_fees = fees(db)
    first = score()
    with store.tx() as db:
        config = first["policy"]
        amended = value_scoring.save_policy(db, dict(config, weights={
            key: 100 if key == "relevance" else 0 for key in config["weights"]}))
    second = score()
    with store.connect() as db:
        replay = value_scoring.backtest(db, first["run_id"], amended["id"])
        assert value_scoring.listing(db, first["run_id"]) == first
        assert fees(db) == previous_fees
    changed = [v for v in replay["items"] if v["score_delta"] is not None and abs(v["score_delta"]) > 0.001]
    assert changed and len(first["items"]) == len(replay["items"])
    example = max(changed, key=lambda v: abs(v["score_delta"]))
    return {"original_run": first["run_id"], "new_run": second["run_id"], "first_policy": config["id"],
            "second_policy": amended["id"], "count": first["count"], "changed_in_replay": len(changed),
            "partial": sum(v["status"] == "partial" for v in first["items"]),
            "unscorable": sum(v["total_score"] is None for v in first["items"]),
            "priority": sum(v["auto_eligible"] for v in first["items"]),
            "example": {k: example[k] for k in ("title","event_id","original_total_score","total_score","pool")},
            "model_calls": 0, "datax_calls": 0}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.source, args.out), ensure_ascii=False, indent=2))
