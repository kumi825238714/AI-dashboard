"""Offline advertising planning, internal approval, handoff and manual reconciliation only."""
import json
import hashlib
from decimal import Decimal
from . import ad_math, competitors, ops_accounts, ops_costs
from .ops_common import text, number, paged
from .store import stamp, pack, day

SCHEMA="""
CREATE TABLE IF NOT EXISTS ops_ad_case(
 id TEXT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES ops_own_account(id), work_id TEXT NOT NULL,
 project TEXT NOT NULL, version INTEGER NOT NULL, state TEXT NOT NULL, body TEXT NOT NULL, updated_at REAL NOT NULL,
 UNIQUE(account_id,work_id,project)
);
CREATE TABLE IF NOT EXISTS ops_ad_change(
 case_id TEXT NOT NULL REFERENCES ops_ad_case(id), version INTEGER NOT NULL,
 fingerprint TEXT NOT NULL UNIQUE, action TEXT NOT NULL, role TEXT NOT NULL, body TEXT NOT NULL, at REAL NOT NULL,
 PRIMARY KEY(case_id,version)
);
"""
ACTIONS={"adPotential":{"observe"},"adBudget":{"estimate"},"adStrategy":{"draft","submit"},
         "adExecution":{"approve","reject","prepare"},"adReview":{"review","correctReview"}}
TRANSITIONS={"estimate":(("measured","budgeted","draft","rejected"),"budgeted"),
             "draft":(("budgeted","draft","rejected"),"draft"),"submit":(("draft",),"submitted"),
             "approve":(("submitted",),"approved"),"reject":(("submitted",),"rejected"),
             "prepare":(("approved",),"prepared"),"review":(("prepared",),"reviewed"),"correctReview":(("reviewed",),"reviewed")}


def money(value, optional=False):
    if optional and value in (None,""):
        return None
    from re import fullmatch
    if not isinstance(value,str) or not fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,2})?",value):
        raise ValueError("请填写非负金额，最多两位小数")
    return format(Decimal(value),".2f")


def integer(value,label):
    return None if value in (None,"") else number(value,label)


def analyze(c,body):
    history={}
    for r in c.execute("SELECT work_id,body FROM ops_ad_case WHERE account_id=? AND work_id<>? ORDER BY updated_at",
                       (body["account_id"],body["work_id"])):
        b=json.loads(r["body"])
        if b["window"]==body["window"]:
            history[r["work_id"]]=dict(views=b["views"],leads=b["leads"])
    return ad_math.evaluate(body["views"],body["leads"],list(history.values()),
                            body["goal"],body["cap"],body.get("assumption"))


def read(c,page,query,role):
    if role=="viewer":
        return {"private":True}
    cases=[]
    for r in c.execute("SELECT * FROM ops_ad_case ORDER BY updated_at DESC,id"):
        b=json.loads(r["body"])
        if query.get("account") and r["account_id"]!=query["account"]:
            continue
        if query.get("q","").casefold() not in (b["title"]+" "+b["project"]).casefold():
            continue
        if page=="adPotential":
            b["potential"]=analyze(c,b)
        changes=[dict(row) for row in c.execute("SELECT version,action,role,at FROM ops_ad_change WHERE case_id=? ORDER BY version",(r["id"],))]
        cases.append(dict(b,id=r["id"],version=r["version"],state=r["state"],changes=changes))
    return paged(cases,query,accounts=ops_accounts.accounts(c))


def observe(c,data):
    account=next((a for a in ops_accounts.accounts(c) if a["id"]==data.get("account_id")),None)
    if not account or data.get("authorized") is not True:
        raise ValueError("请核对自有账号与作品投放授权")
    work=text(data.get("work_id"),"作品原生 ID",160)
    project=text(data.get("project"),"项目",80)
    href=competitors._work_url(account["platform"],work,data.get("url"),account["external_id"])
    window=number(data.get("window"),"自然数据窗口",1,30)
    if window not in (1,7,30):
        raise ValueError("统一使用发布后 1、7 或 30 天的数据")
    currency=data.get("currency")
    if currency not in ("CNY","USD"):
        raise ValueError("不支持该币种")
    b=dict(account_id=account["id"],name=account["name"],platform=account["platform"],work_id=work,url=href,
           source=text(data.get("source"),"自然数据依据",200),title=text(data.get("title"),"作品标题"),
           views=integer(data.get("views"),"播放量"),leads=integer(data.get("leads"),"自然线索"),
           window=window,project=project,currency=currency,goal=number(data.get("goal"),"目标线索数",1,10**8),
           cap=money(data.get("cap")))
    if Decimal(b["cap"])<=0:
        raise ValueError("预算上限须大于零")
    analyze(c,b)
    return b


def receipt(c,b,data,cid,version):
    spend=money(data.get("spend"))
    revenue=money(data.get("revenue"),True)
    source=text(data.get("receipt"),"外部回执编号",160)
    metrics={k:integer(data.get(k),k) for k in ("impressions","clicks","leads")}
    result=ad_math.review(spend,**metrics,revenue=revenue)
    date=text(data.get("date"),"回执日期",10)
    if c.execute("""SELECT 1 FROM ops_ad_case WHERE json_extract(body,'$.result.receipt')=?
                    AND account_id=? AND id<>?""",(source,b["account_id"],cid)).fetchone():
        raise ValueError("同一账号的回执已登记")
    if c.execute("""SELECT 1 FROM ops_receipt WHERE project=? AND source=? AND kind IN ('ad','revenue')
                    AND voided_at IS NULL""",(b["project"],source)).fetchone():
        raise ValueError("相同凭据已手工记账，请先核对原台账以免重复")
    reason=None
    if "result" in b:
        reason=text(data.get("reason"),"更正原因",150)
        for prior in b["result"]["ledger"].values():
            ops_costs.write(c,"roi",dict(action="void",id=prior,reason=reason),"admin",linked=True)
    # One posting per account, case and version. All replacements commit with the review.
    key=hashlib.sha256(pack([b["account_id"],cid,version,source]).encode()).hexdigest()[:32]
    ids={}
    for kind,amount in (("ad",spend),("revenue",revenue)):
        if amount is None:
            continue
        entry=dict(action="add",kind=kind,project=b["project"],date=date,currency=b["currency"],
                   amount=amount,source="AD#"+key+" "+source)
        ids[kind]=ops_costs.write(c,"roi",entry,"admin",linked=True)["id"]
    b["result"]=dict(result,**metrics,spend=spend,revenue=revenue,receipt=source,date=date,ledger=ids,correction=reason,
                     over_cap=Decimal(spend)>Decimal(b["cap"]))


def write(c,page,data,role):
    action=data.get("action")
    if action not in ACTIONS[page]:
        raise ValueError("操作与当前页面不匹配")
    if role not in ("editor","admin") or (action in ("approve","reject","prepare","review","correctReview") and role!="admin"):
        raise PermissionError("请由管理员复核并登记")
    fingerprint=hashlib.sha256(json.dumps(data,sort_keys=True,allow_nan=False).encode()).hexdigest()
    old=c.execute("SELECT case_id,version FROM ops_ad_change WHERE fingerprint=?",(fingerprint,)).fetchone()
    if old:
        return dict(id=old["case_id"],version=old["version"],inserted=False)
    now=stamp()
    if action=="observe":
        b=observe(c,data)
        cid=hashlib.sha256(pack([b["account_id"],b["work_id"],b["project"]]).encode()).hexdigest()
        if c.execute("SELECT 1 FROM ops_ad_case WHERE id=?",(cid,)).fetchone():
            raise ValueError("此项目已记录该作品，请核对历史版本")
        version,state=1,"measured"
        c.execute("INSERT INTO ops_ad_case VALUES(?,?,?,?,?,?,?,?)",
                  (cid,b["account_id"],b["work_id"],b["project"],version,state,pack(b),now))
    else:
        cid=text(data.get("id"),"方案")
        row=c.execute("SELECT * FROM ops_ad_case WHERE id=?",(cid,)).fetchone()
        if not row or number(data.get("version"),"版本",1)!=row["version"]:
            raise ValueError("方案已变更，请刷新核对")
        allowed,state=TRANSITIONS[action]
        if row["state"] not in allowed:
            raise ValueError("请按顺序完成测算、策略与人工审核")
        b=json.loads(row["body"])
        version=row["version"]+1
        if action=="estimate":
            b["assumption"]=money(data.get("assumption"))
            b["assumption_source"]=text(data.get("basis"),"单条成本假设依据",180)
            b["budget"]=analyze(c,b)
            b.pop("strategy",None)
        elif action=="draft":
            m=b["budget"]
            if not m["feasible_leads"]:
                raise ValueError("预算不足以覆盖一条假设线索，请先重新测算")
            audience=text(data.get("audience"),"目标受众",90)
            days=number(data.get("days"),"测试天数",1,30)
            budget=m["recommended_budget"]
            daily=(Decimal(budget)/days).quantize(Decimal("0.01"),rounding="ROUND_DOWN")
            if daily<=0:
                raise ValueError("每日预算不足一分")
            basis="仅建议小规模验证素材" if m["percentile"] is None else f"同账号自然转化分位 {m['percentile']}%，先验证付费人群表现"
            coverage=(f"当前上限只能覆盖约 {m['feasible_leads']} 条，少于目标 {b['goal']} 条，须人工调整目标或缩小测试范围。"
                      if m["feasible_leads"]<b["goal"] else f"按假设最多覆盖目标 {b['goal']} 条。")
            b["strategy"]=f"向{audience}展示「{b['title']}」。{basis}。{coverage}分 {days} 天验证，每天最多 {daily} {b['currency']}，合计不超过 {budget} {b['currency']}。每天核对归因线索，单条成本超过测试假设 {b['assumption']} 或达到总预算时暂停复核，不自动追加预算。"
            b.pop("decision",None)
        elif action in ("approve","reject"):
            b["decision"]=text(data.get("note"),"审批意见",200)
        elif action=="prepare":
            b["sheet"]=f"内部执行单 {cid[:12]} · {day()}\n{b['project']} · {b['platform']} · {b['name']}\n{b['url']}\n{b['strategy']}\n审批意见 {b['decision']}\n仅供人工核对。实际投放需另行授权，未发送至广告平台。"
        elif action in ("review","correctReview"):
            receipt(c,b,data,cid,version)
        c.execute("UPDATE ops_ad_case SET version=?,state=?,body=?,updated_at=? WHERE id=?",(version,state,pack(b),now,cid))
    c.execute("INSERT INTO ops_ad_change VALUES(?,?,?,?,?,?,?)",(cid,version,fingerprint,action,role,pack(b),now))
    return dict(id=cid,version=version,inserted=True)
