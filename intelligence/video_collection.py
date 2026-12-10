"""Dispatch hotspot video jobs without running unrelated or unapproved work."""
from . import operation_progress as progress
import json

from . import jobs, video_scope
from .video_ranking import SORTS


PLATFORMS = {"douyin":"抖音", "xiaohongshu":"小红书", "bilibili":"B 站"}
QUERIES = {"all":"热点", "ai_all":"AI", "education":"AI 教程"}


def _inputs(platform, view, sort):
    data = {"platform":platform, "video_scope":view, "video_sort":sort}
    if platform == "bilibili":
        return dict(data, scope="hot")
    if platform == "douyin" and view == "all":
        return dict(data, scope="hot", board="high_like")
    # Both providers have keyword search. Only Xiaohongshu can ask for
    # comment order upstream. Keep that separate from our local ranking.
    order = "most_comments" if platform == "xiaohongshu" and sort == "comments" else "popular"
    return dict(data, scope="keyword", query=QUERIES[view], sort=order)


def _paid_request(store, data):
    # Compare decoded inputs, since jobs.create may reorder the board/sort
    # defaults. The immediate transaction also protects against double clicks.
    with store.tx() as db:
        pending = db.execute("""
            SELECT id,input,state FROM tasks WHERE kind='collect'
            AND state IN ('approval','queued','running')
            AND json_extract(input,'$.platform')=? AND json_extract(input,'$.video_scope')=?
            ORDER BY created DESC
        """, (data["platform"], data["video_scope"]))
        existing = next((row for row in pending if json.loads(row["input"]) == data), None)
        if existing:
            task, state = existing["id"], existing["state"]
        else:
            task, state = jobs.create(db, "collect", data), "approval"
    source = "高赞视频榜" if data["scope"] == "hot" else f"「{data['query']}」搜索结果"
    if data["platform"] == "xiaohongshu" and data["video_scope"] == "all":
        source += "（仅覆盖关键词样本）"
    progress = {"approval":"待费用审批", "queued":"已排队", "running":"执行中"}[state]
    message = f"{source}，{'沿用已有任务，' if existing else ''}{progress}"
    return {"task":task, "input":data, "state":state, "count":0,
            "message":message, "reused":existing is not None}


def collect(store, view, platform, sort):
    """One independently evidenced or approval-gated request per platform."""
    progress.declare('video_collection', '采集前 20 视频', ['校验采集范围与配额', '按平台采集与核对', '汇总保存结果'])
    progress.advance(0, 15)
    if view not in video_scope.SCOPES or platform not in ("all", *PLATFORMS) or sort not in SORTS:
        raise ValueError("请选择支持的视频分类、平台和排序")
    results = []
    platforms = list(PLATFORMS) if platform == "all" else [platform]
    for index, name in enumerate(platforms):
        progress.advance(1, 25+60*index/len(platforms), "采集 "+PLATFORMS[name], unit_current=index, unit_total=len(platforms), unit_label="个平台")
        data = _inputs(name, view, sort)
        try:
            if jobs.is_paid("collect", data):
                result = _paid_request(store, data)
            else:
                result = jobs.run_free(store, "collect", data)
        except ValueError as error:
            if platform != "all":
                raise
            result = {"task":None, "input":data, "state":"blocked", "count":0, "message":str(error)}
        results.append(dict(result, platform=name))
        progress.advance(1, 25+60*(index+1)/len(platforms), unit_current=index+1, unit_total=len(platforms), unit_label="个平台")
    progress.advance(2, 100)
    summary = "；".join(f"{PLATFORMS[r['platform']]} {r['message']}" for r in results)
    return {"results":results, "message":summary}


def run_approved(store, task):
    """On local dashboards without a worker, claim only the approved video job."""
    with store.tx() as db:
        row = db.execute("SELECT kind,input FROM tasks WHERE id=?", (task,)).fetchone()
        if not row:
            raise LookupError()
        data = json.loads(row["input"])
        if not jobs.is_paid(row["kind"], data) or data.get("video_scope") not in video_scope.SCOPES:
            raise ValueError("只能执行本次选中的付费视频采集任务")
        if not db.execute("SELECT 1 FROM logs WHERE task=? AND state='queued' AND message=?",
                          (task, jobs.APPROVAL_MESSAGE)).fetchone():
            raise PermissionError("该视频采集任务尚未通过费用审批")
        job = jobs.claim_created(db,task)
        if not job:
            raise ValueError("任务正在执行、已结束或尚未就绪，请刷新任务状态")
    jobs.run_claimed(store,job)
    with store.connect() as db:
        row = db.execute("SELECT state,output FROM tasks WHERE id=?", (task,)).fetchone()
        return dict(task=task, state=row["state"], message=json.loads(row["output"] or "{}").get("message"))
