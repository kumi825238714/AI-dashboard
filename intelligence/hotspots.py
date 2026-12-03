"""Evidence-backed education decisions over the stable event and observation IDs."""
import hashlib
import json

from . import events, quality, xiaohongshu
from .classifier import RISKS, classifier_settings, classify
from .store import config, keywords, stamp

VERSION = "education-hotspot-card-v1"

# Event clusters are rebuilt in place. A foreign key to hotspot_event with cascade
# would erase valid decisions on every rebuild. The input digest binds the decision.
SCHEMA = """
CREATE TABLE IF NOT EXISTS hotspot_review (
 event_id TEXT NOT NULL, version TEXT NOT NULL, naturalness INTEGER NOT NULL CHECK(naturalness IN (0,1)),
 risk INTEGER NOT NULL CHECK(risk IN (0,1)), note TEXT NOT NULL, reviewed_at REAL NOT NULL,
 PRIMARY KEY(event_id,version));
"""


def _digest(value):
    data = json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def _observed(c, cid, at):
    row = c.execute("""
        select r.platform,r.external_id,r.body,r.first_seen,r.last_seen,s.id snapshot_id,s.at observed_at,
               s.analysis,e.id evidence_id,e.source_url,e.sha256,
               (select count(distinct h.at) from metric_snapshot h
                join source_evidence he on he.id=h.evidence and he.platform=r.platform
                where h.content=r.id and h.at<=? and he.source_url is not null) observation_count
        from raw_content r left join metric_snapshot s on s.id=(
            select id from metric_snapshot where content=r.id and at<=? order by at desc,id desc limit 1)
        left join source_evidence e on e.id=s.evidence and e.platform=r.platform
        where r.id=?""", (at, at, cid)).fetchone()
    if row is None:
        raise LookupError("找不到原始内容")
    body = dict(json.loads(row["body"]), platform=row["platform"])
    analysis = json.loads(row["analysis"] or "{}")
    if row["platform"] == "xiaohongshu":
        signals = [s for s in analysis.get("demand_signals", []) if isinstance(s, dict) and s.get("field") != "comment"]
        comments = xiaohongshu.linked_comments(c, row["external_id"], as_of=at)
        if comments:
            evidence = json.dumps(sorted({s["evidence"] for s in comments}))
            samples = c.execute("""
                select s.evidence,r.external_id,s.id snapshot_id,r.id sample_content_id,e.source_url
                from metric_snapshot s join raw_content r on r.id=s.content
                join source_evidence e on e.id=s.evidence and e.platform=r.platform
                join collection_status cs on cs.task=e.task and cs.status in ('partial','success')
                where s.evidence in (select value from json_each(?)) and r.platform='xiaohongshu'
                  and e.source_url is not null and (r.id=? or json_extract(r.body,'$.parent_external_id')=?)""",
                (evidence, cid, row["external_id"]))
            by_origin = {(s["evidence"], s["external_id"]): dict(s) for s in samples}
            for comment in comments:
                origin = by_origin.get((comment["evidence"], "comment:" + str(comment["id"])))
                origin = origin or by_origin.get((comment["evidence"], row["external_id"]))
                if origin:
                    for signal in comment["demand_signals"]:
                        signals.append(dict(signal, evidence_id=comment["evidence"], observed_at=comment["observed_at"],
                                            sample_content_id=origin["sample_content_id"], snapshot_id=origin["snapshot_id"],
                                            source_url=origin["source_url"]))
        analysis["demand_signals"] = signals
    return body, analysis, dict(row)


def classifier_inputs(c, cid):
    """Use the same visible metadata and observed demand for a frozen blind sample."""
    return _observed(c, cid, stamp())


def _real_questions(body, analysis, ref):
    """Only visible comment/danmaku excerpts qualify as learner voices."""
    questions = []
    seen = set()
    for signal in analysis.get("demand_signals") or []:
        if not isinstance(signal, dict):
            continue
        for sample in signal.get("sources") or [signal]:
            if not isinstance(sample, dict):
                continue
            field = sample.get("field") or sample.get("kind")
            question = sample.get("question") or sample.get("text")
            if field not in ("comment", "评论", "弹幕") or not isinstance(question, str) or not question.strip():
                continue
            evidence = sample.get("evidence_id") or ref["evidence_id"]
            source = sample.get("source") or body.get("url")
            identity = (evidence, field, sample.get("comment_id"), sample.get("sample_index"), question)
            source_url = sample.get("source_url") or ref["source_url"]
            if not evidence or not source or not source_url or identity in seen or RISKS["隐私风险"].search(question):
                continue
            seen.add(identity)
            questions.append(dict(question=question, category=signal.get("category"), field=field,
                                  comment_id=sample.get("comment_id"), sample_index=sample.get("sample_index"),
                                  url=source, source_url=source_url, content_id=ref["content_id"], platform=ref["platform"],
                                  sample_content_id=sample.get("sample_content_id", ref["content_id"]),
                                  snapshot_id=sample.get("snapshot_id", ref["snapshot_id"]), evidence_id=evidence,
                                  observed_at=sample.get("observed_at", ref["observed_at"])))
    return questions


def _member(c, cid, terms, cfg, at):
    body, analysis, row = _observed(c, cid, at)
    result = classify(body, analysis, terms, cfg)
    q = quality.get(c, cid, as_of=at)
    risks = list(result["risks"])
    verified = bool(body.get("url") and row["source_url"] and row["evidence_id"] and q["last_success_at"] is not None
                    and row["observed_at"] == row["last_seen"])
    if not verified:
        risks.append("原始来源或成功采集证据不可核验")
    ref = {k: row[k] for k in ("platform", "external_id", "first_seen", "evidence_id", "source_url",
                                "snapshot_id", "observed_at", "observation_count")}
    ref.update(content_id=cid, url=body.get("url"), original_url=body.get("original_url") or body.get("url"),
               title=body.get("title"), published_at=body.get("published_at"), source_type=body.get("source_type"),
               credibility=body.get("credibility"), category=result["category"], risks=list(dict.fromkeys(risks)),
               quality=q["status"], quality_issues=q["issues"], quality_confidence=q["confidence"],
               quality_eligible=q["auto_eligible"], classification_evidence=result["evidence"])
    excerpt = None
    field = None
    if verified:
        for name in ("summary", "description", "body", "text", "title"):
            value = body.get(name)
            if isinstance(value, str) and value.strip():
                excerpt, field = value.strip()[:360], name
                break
    return dict(ref=ref, result=result, excerpt=excerpt, field=field, questions=_real_questions(body, analysis, ref),
                fingerprint=_digest([cid, body, analysis, row["sha256"], result, q]))


def _one_event(c, eid):
    row = c.execute("select id,title,algorithm_version,links from hotspot_event where id=?", (eid,)).fetchone()
    if row is None:
        raise LookupError("热点事件不存在")
    members = c.execute("""select r.id from hotspot_event_member m join raw_content r on r.id=m.content
                           where m.event=? order by r.first_seen,r.id""", (eid,))
    return dict(row, links=json.loads(row["links"]), members=[dict(item) for item in members])


def _card(c, event, terms, cfg, at):
    members = [_member(c, m["id"], terms, cfg, at) for m in event["members"]]
    refs = [m["ref"] for m in members]
    # Joining a blocked or unreviewed source to a tutorial cannot promote it to production.
    category = max(ref["category"] for ref in refs)
    lead = max((m for m in members if m["ref"]["category"] == category), key=lambda m: m["result"]["score"])
    decision = lead["result"]
    source = next((m for m in (lead, *members) if m["excerpt"]), None)
    summary_source = None
    if source:
        summary_source = {k: source["ref"][k] for k in ("content_id", "platform", "url", "evidence_id", "snapshot_id")}
        summary_source["field"] = source["field"]
    risks = list(dict.fromkeys(r for ref in refs for r in ref["risks"]))
    confidence = min(min(m["result"]["confidence"], m["ref"]["quality_confidence"]) for m in members)
    first_seen = refs[0]["first_seen"]
    if not any(ref["observation_count"] for ref in refs):
        lifecycle = "暂无可核验观测"
    elif all(ref["quality"] in ("failed", "stale") for ref in refs):
        lifecycle = "待更新"
    elif any(ref["observation_count"] > 1 for ref in refs):
        lifecycle = "持续观测"
    else:
        lifecycle = "首次观测"
    version = _digest([VERSION, event["id"], event["title"], event["algorithm_version"], event["links"],
                       [m["fingerprint"] for m in members], cfg.get("classifier"), cfg.get("governance"), terms])
    stored = c.execute("select * from hotspot_review where event_id=? and version=?", (event["id"], version)).fetchone()
    review_data = dict(stored, naturalness=bool(stored["naturalness"]), risk=bool(stored["risk"])) if stored else None
    double_pass = bool(review_data and review_data["naturalness"] and review_data["risk"])
    angles = all(m["result"].get("teaching_angle") for m in members if m["ref"]["category"] == "C")
    allowed = not risks and category != "E" and angles and (category != "D" or double_pass)
    thresholds = classifier_settings(cfg.get("classifier"))
    auto = (allowed and all(ref["quality_eligible"] for ref in refs)
            and confidence >= cfg["governance"]["min_confidence"]
            and all(m["result"]["score"] >= thresholds["min_score"] and
                    m["result"]["confidence"] >= thresholds["min_confidence"] for m in members))
    if category == "E":
        action = "仅监控"
    elif risks:
        action = "核验风险来源"
    elif category == "D" and not double_pass:
        action = "人工审核关联自然度与风险"
    elif not angles:
        action = "补充教学切口"
    elif not auto:
        action = "进入候选池，人工选题"
    else:
        action = "进入候选池"
    return dict(id=event["id"], version=version, algorithm_version=decision["algorithm_version"],
                title=event["title"], summary=source["excerpt"] if source else None, summary_source=summary_source,
                sources=refs, platforms=sorted({r["platform"] for r in refs}), first_seen=first_seen,
                first_platforms=sorted({r["platform"] for r in refs if r["first_seen"] == first_seen}),
                category=category, reason=decision["reason"], audience=decision["audience"],
                knowledge_points=decision["knowledge_points"], teaching_angle=decision.get("teaching_angle"),
                natural_connection=decision.get("natural_connection"),
                real_questions=[q for m in members for q in m["questions"]], lifecycle=lifecycle,
                score=decision["score"], dimensions=decision["dimensions"], confidence=round(confidence, 3),
                risks=risks, action=action, allow_script=allowed, auto_eligible=auto, review=review_data)


def cards(c, *, public_ai=False, at=None):
    terms, cfg = keywords(c), config(c)
    at = stamp() if at is None else at
    candidates = events.listing(c)["events"]
    if public_ai:
        from .ai_scope import eligible_body
        eligible = {row["id"] for row in c.execute("select id,platform,body from raw_content")
                    if eligible_body(row["platform"], json.loads(row["body"]))}
        candidates = [event for event in candidates if event["members"]
                      and all(member["id"] in eligible for member in event["members"])]
    return [_card(c, event, terms, cfg, at) for event in candidates]


def for_content(c, cid):
    row = c.execute("select event from hotspot_event_member where content=?", (cid,)).fetchone()
    if row is None:
        raise ValueError("内容尚未归入可核验的热点事件")
    return _card(c, _one_event(c, row["event"]), keywords(c), config(c), stamp())


def review(c, event_id, data):
    """Store an admin's explicit D review within the caller's write transaction."""
    event = _one_event(c, event_id)
    terms, cfg, at = keywords(c), config(c), stamp()
    card = _card(c, event, terms, cfg, at)
    if not isinstance(data, dict) or data.get("version") != card["version"]:
        raise ValueError("热点卡版本已变更，请重新核验当前证据")
    if card["category"] != "D":
        raise ValueError("仅 D 类热点需要关联自然度与风险双项审核")
    if type(data.get("naturalness")) is not bool or type(data.get("risk")) is not bool:
        raise ValueError("请分别提交关联自然度、风险审核的布尔结果")
    note = data.get("note")
    if not isinstance(note, str) or not note.strip() or len(note.strip()) > 2000:
        raise ValueError("请填写 1 至 2000 字的审核依据")
    c.execute("""insert into hotspot_review(event_id,version,naturalness,risk,note,reviewed_at) values(?,?,?,?,?,?)
                 on conflict(event_id,version) do update set naturalness=excluded.naturalness,risk=excluded.risk,
                   note=excluded.note,reviewed_at=excluded.reviewed_at
                 where naturalness!=excluded.naturalness or risk!=excluded.risk or note!=excluded.note""",
              (event_id, card["version"], data["naturalness"], data["risk"], note.strip(), at))
    return _card(c, event, terms, cfg, at)
