"""Schedule account observations and research using frozen, evidence-backed findings."""
import json

from . import competitors
from .store import digest, log, stamp


def active(c, account_id):
    account = competitors.account(c, account_id)
    if not account["enabled"]:
        raise ValueError("此同行账号已暂停监控")
    return account


def collect_account(c, account_id, *, due=None):
    from . import jobs
    from . import operation_progress as progress
    progress.declare('competitor_enqueue', '登记同行采集任务', ['核验账号与来源权限', '核对费用审批与已有任务', '保存采集任务'])
    progress.advance(0, 20)
    a = active(c, account_id)
    if a["platform"] == "weibo":
        raise ValueError("微博账号可导入有来源的授权作品观测，当前未配置联网采集权限")
    progress.advance(1, 60)
    pending = c.execute("""SELECT id,state FROM tasks WHERE kind='collect'
        AND json_extract(input,'$.competitor_id')=? AND state IN ('approval','queued','running')
        ORDER BY created DESC LIMIT 1""", (a["id"],)).fetchone()
    if pending:
        progress.advance(2, 100, '已找到现有采集任务')
        return dict(pending)
    args = {"platform":a["platform"], "scope":"account", "target":a["external_id"], "competitor_id":a["id"]}
    tid = jobs.create(c, "collect", args, due=due)
    progress.advance(2, 100, '采集任务已登记，执行状态见任务记录')
    return {"id":tid, "state":"approval" if jobs.is_paid("collect", args) else "queued"}


def schedule(c, at):
    from . import jobs
    for account in competitors.accounts(c):
        if not account["enabled"]:
            continue
        key = "competitor:" + account["id"]
        last = c.execute("SELECT last FROM schedules WHERE key=?", (key,)).fetchone()
        if last and at - last[0] < account["interval_minutes"] * 60:
            continue
        if account["platform"] == "bilibili":
            collect_account(c, account["id"], due=at)
        jobs.create(c, "competitor_scan", {"account_id":account["id"]}, dedup=f"{key}:{at}", due=at)
        c.execute("INSERT OR REPLACE INTO schedules(key,last) VALUES(?,?)", (key,at))


def finding(c, args, parents):
    if len(parents) != 1:
        raise ValueError("研究任务需要一条已完成的同行分析作为依赖")
    row = c.execute("""SELECT output FROM tasks WHERE id=? AND kind='competitor_scan'
        AND state='success' AND json_extract(input,'$.account_id')=?""", (parents[0], args["account_id"])).fetchone()
    if row:
        for anomaly in json.loads(row[0])["anomalies"]:
            if anomaly["external_id"] == args["external_id"]:
                return anomaly
    raise ValueError("依赖中没有该作品的可核验异常")


def validate_task(c, kind, args, parents):
    a = active(c, args.get("account_id"))
    if kind == "competitor_scan" and set(args) == {"account_id"}:
        return None
    if kind == "competitor_research" and set(args) == {"account_id","external_id"}:
        result = finding(c, args, parents)
        return "competitor-research:" + digest([a["platform"],a["external_id"],result["external_id"]])
    raise ValueError("同行任务输入字段无效")


def scan(c, account_id):
    from . import competitor_insights
    active(c, account_id)
    result = competitor_insights.detail(c, account_id)
    return {"account_id":account_id, "count":len(result["items"]), "anomalies":result["anomalies"],
            "summary":result["summary"], "computed_at":stamp()}


def enqueue_findings(c, task, report):
    from . import jobs
    for anomaly in report["anomalies"]:
        child = jobs.create(c, "competitor_research",
                            {"account_id":report["account_id"], "external_id":anomaly["external_id"]}, [task])
        # Resuming a paused account can rediscover its cancelled research task.
        # Retain its original ID and frozen evidence dependency.
        restored = c.execute("""UPDATE tasks SET state='queued',ended=NULL,due=?
                                WHERE id=? AND state='cancelled'""", (stamp(), child))
        if restored.rowcount:
            log(c, child, "queued", "恢复监控后再次检出此作品，继续处理已有研究任务")


def research(c, task_id, args):
    parents = [r[0] for r in c.execute("SELECT parent FROM deps WHERE task=?", (task_id,))]
    evidence = finding(c, args, parents)
    return {"account_id":args["account_id"], "external_id":args["external_id"], "source_scan":parents[0],
            "finding":evidence, "conclusion":evidence["reason"],
            "review_questions":["核对该作品与基线作品的选题和形式差异", "核对公开提问是否支持进一步研究具体学习需求"],
            "method":"同账号、同口径历史作品比较", "computed_at":stamp()}


def task_history(c, account_id):
    rows = c.execute("""SELECT id,kind,state,input,created,ended FROM tasks WHERE
        ((kind IN ('competitor_scan','competitor_research') AND json_extract(input,'$.account_id')=?)
         OR (kind='collect' AND json_extract(input,'$.competitor_id')=?)) ORDER BY created DESC""", (account_id,account_id))
    return [dict(r, input=json.loads(r["input"])) for r in rows]


def stop_pending(c, account_id):
    from . import jobs
    rows = c.execute("""SELECT id FROM tasks WHERE state IN ('approval','queued') AND
        ((kind IN ('competitor_scan','competitor_research') AND json_extract(input,'$.account_id')=?)
         OR (kind='collect' AND json_extract(input,'$.competitor_id')=?))""", (account_id, account_id)).fetchall()
    for row in rows:
        jobs.change(c, row["id"], "cancelled", "同行账号已暂停或移除")
