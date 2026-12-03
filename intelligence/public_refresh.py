"""Run one public AI refresh without advancing unrelated or paid tasks."""
import json

from . import jobs
from .public_release import write_release
from .webintel import SOURCES


def _execute(store, kind, inputs, parents=(), fetch=None):
    # Only claim the ID just created. A normal worker may have approved paid jobs
    # or overdue snapshots in its queue.
    with store.tx() as db:
        task_id = jobs.create(db, kind, inputs, parents)
        job = jobs.claim_created(db, task_id)
        if job is None:
            raise ValueError("免费任务无法领取，请检查状态与依赖")
    jobs.run_claimed(store, job, fetch=fetch)
    with store.connect() as db:
        row = db.execute("select state, output from tasks where id=?", (task_id,)).fetchone()
    output = json.loads(row["output"] or "{}")
    return {"task": task_id, "input": inputs, "state": row["state"],
            "count": output.get("snapshots_added", output.get("count", 0)),
            "message": output.get("message")}


def run(store, archive, query, *, fetch=None, baseline=None):
    if not query.strip() or len(query) > 256:
        raise ValueError("请填写 1 至 256 字的 B 站 AI 搜索词")
    feeds = [key for key, info in SOURCES.items() if info.get("public_ai")]
    if not feeds:
        raise ValueError("未配置公开看板的官方来源")
    inputs = [{"platform": "webintel", "scope": "feed", "source": key} for key in feeds]
    inputs.append({"platform": "bilibili", "scope": "keyword", "query": query,
                   "order": "pubdate", "public_ai_only": True})
    result = {"collections": [_execute(store, "collect", job, fetch=fetch) for job in inputs],
              "classification": None, "scoring": None, "archive": None}
    # The public technology ranking is a separate listing from keyword search.
    # Its own response and status are preserved under a separate task ID.
    if result["collections"][-1]["count"] == 0:
        ranking = {"platform": "bilibili", "scope": "hot", "public_ai_only": True}
        result["collections"].append(_execute(store, "collect", ranking, fetch=fetch))
    observed = [job["task"] for job in result["collections"]
                if job["state"] in ("success", "partial") and job["count"]]
    if observed:
        classification = _execute(store, "classify", {"scope": "public_ai"}, observed)
        result["classification"] = classification
        if classification["state"] == "success":
            scoring = _execute(store, "score", {"scope": "public_ai"}, [classification["task"]])
            result["scoring"] = scoring
            if scoring["state"] == "success":
                write_release(store.path, archive, classification_id=classification["task"],
                              scoring_id=scoring["task"], baseline=baseline)
                result["archive"] = str(archive)
    return result
