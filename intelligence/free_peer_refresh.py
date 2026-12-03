"""Process due, free competitor work in the hourly exporter's private database."""
from collections import Counter

from . import competitor_jobs, jobs
from .store import stamp


MAX_TASKS = 64
NEXT_TASK = """
    SELECT t.id,t.kind,a.id AS account_id
    FROM tasks t JOIN competitor_account a ON a.id=CASE WHEN t.kind='collect'
         THEN json_extract(t.input,'$.competitor_id') ELSE json_extract(t.input,'$.account_id') END
    WHERE a.enabled=1 AND a.archived_at IS NULL AND t.state='queued' AND t.due<=?
      AND (t.kind IN ('competitor_scan','competitor_research')
           OR (t.kind='collect' AND a.platform='bilibili' AND json_extract(t.input,'$.platform')='bilibili'
               AND json_extract(t.input,'$.scope')='account' AND json_extract(t.input,'$.target')=a.external_id))
      AND NOT EXISTS (SELECT 1 FROM deps d JOIN tasks p ON p.id=d.parent WHERE d.task=t.id
                      AND p.state NOT IN ('success','partial','failed','blocked','rejected','cancelled'))
    ORDER BY t.due,t.created,t.id LIMIT 1
"""


def run(store, fetch=None):
    with store.tx() as c:
        competitor_jobs.schedule(c, stamp())
    tasks = []
    for _ in range(MAX_TASKS):
        with store.tx() as c:
            row = c.execute(NEXT_TASK, (stamp(),)).fetchone()
            if row is None:
                break
            # Match registration, timing and scope under the same write lock as claiming.
            # claim_created also blocks this individual task if an upstream dependency failed.
            job = jobs.claim_created(c, row["id"])
        if job:
            jobs.run_claimed(store, job, fetch=fetch)
        with store.connect() as c:
            state = c.execute("SELECT state FROM tasks WHERE id=?", (row["id"],)).fetchone()["state"]
        tasks.append({"task": row["id"], "kind": row["kind"], "account_id": row["account_id"], "state": state})
    limit_reached = False
    if len(tasks) == MAX_TASKS:
        with store.connect() as c:
            limit_reached = c.execute(NEXT_TASK, (stamp(),)).fetchone() is not None
    return {"tasks": tasks, "counts": dict(Counter(t["state"] for t in tasks)), "limit_reached": limit_reached}
