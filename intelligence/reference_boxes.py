"""Saved video references. Preserve provenance, with no media or rights transfer."""
import json
import re

from .ai_scope import social_url
from .hotspot_video import card
from .ops_common import number, text
from .store import digest, pack, stamp

BOXES = {"hotspot": "热点", "motion": "动效", "structure": "视频结构", "style": "视觉风格"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS reference_box_item(
    box TEXT NOT NULL CHECK(box IN ('hotspot','motion','structure','style')),
    content_id TEXT NOT NULL REFERENCES raw_content(id),
    snapshot_id INTEGER NOT NULL REFERENCES metric_snapshot(id),
    id TEXT NOT NULL UNIQUE, saved_at REAL NOT NULL, body TEXT NOT NULL,
    PRIMARY KEY(box,content_id)
);
"""


def _item(row):
    return {**json.loads(row["body"]), **{k:row[k] for k in
            ("id", "box", "content_id", "snapshot_id", "saved_at")}}


def list_boxes(c):
    boxes = {key: [] for key in BOXES}
    for row in c.execute("SELECT * FROM reference_box_item ORDER BY saved_at DESC,id"):
        boxes[row["box"]].append(_item(row))
    return boxes


def select(c, choices):
    """Freeze selected entries into the brief, independent of later box changes."""
    if not isinstance(choices, dict) or set(choices) - BOXES.keys():
        raise ValueError("请按参考框选择已保存的视频")
    result = {}
    for box, label in BOXES.items():
        if box not in choices:
            continue
        rid = text(choices[box], label + "参考 ID")
        row = c.execute("SELECT * FROM reference_box_item WHERE box=? AND id=?", (box, rid)).fetchone()
        if not row:
            raise ValueError(label + "参考已移除或更新，请重新选择")
        result[box] = _item(row)
    return result


def _video(c, cid, sid):
    # raw_content.body is the latest observation only. Reject stale selections
    # instead of attaching a new title or URL to a historical snapshot.
    now = stamp()
    row = c.execute("""
        SELECT r.platform,r.external_id,r.body,s.id snapshot_id,s.at observed_at,s.metrics,
               e.id evidence_id,e.sha256,e.collected_at
        FROM raw_content r JOIN metric_snapshot s ON s.content=r.id AND s.at=r.last_seen
        JOIN source_evidence e ON e.id=s.evidence AND e.platform=r.platform
        JOIN collection_status cs ON cs.task=e.task AND cs.evidence=e.id AND cs.platform=r.platform
        WHERE r.id=? AND cs.status IN ('success','partial') AND cs.count>0
          AND e.source_url IS NOT NULL AND s.at<=? AND e.collected_at<=?
    """, (cid, now, now)).fetchone()
    if not row or (sid is not None and row["snapshot_id"] != sid):
        raise ValueError("没有匹配的有效视频快照，请刷新后重试")
    body = json.loads(row["body"])
    platform, ext = row["platform"], row["external_id"]
    if (body.get("content_type") != "video" or body.get("external_id") != ext
            or not social_url(platform, ext, "video") or not re.fullmatch("[a-f0-9]{64}", row["sha256"] or "")):
        raise ValueError("仅支持来源可追溯且可访问原始链接的视频")
    video = card(cid, platform, ext, body, json.loads(row["metrics"]))
    return {**video, **{k:row[k] for k in ("snapshot_id", "observed_at", "evidence_id", "collected_at", "sha256")}}


def _analysis(c, cid):
    from .reference_watch import analysis
    return analysis(c, cid)


def _facts(c, box, video):
    dimensions = {"hotspot":("appeal",), "motion":("motion",),
                  "structure":("script","voice"), "style":("visual","lighting")}[box]
    try:
        analysis = _analysis(c, video["content_id"])
    except LookupError:
        analysis = None
    if not analysis or any(analysis.get(k) != video[k] for k in ("content_id", "snapshot_id")):
        analysis = {}
    records = {d["key"]: d for d in analysis.get("dimensions", [])}
    options = [records[k] for k in dimensions if k in records]
    detail = max(options, key=lambda d:(d.get("status")=="verified" and bool(d.get("evidence")),
                                        d.get("status")=="inferred"), default={})
    status = detail.get("status", "missing")
    evidence = detail.get("evidence", [])
    observed = status == "verified" and bool(evidence)
    if status == "verified" and not observed:
        status = "missing"
    return {
        "status":"observed" if observed else "pending", "analysis_status":status,
        "summary":detail.get("summary"), "evidence":evidence, "analysis_version":analysis.get("version"),
        "advice":detail.get("advice"), "vision_state":analysis.get("vision",{}).get("state","idle"),
    }


def directions(references, available):
    """Use only local analysis guidance. Keep source pointers if the topic is long."""
    defaults = {
        "hotspot":"用自己的案例检验受众问题。",
        "motion":"在关键操作处试做原创动效。",
        "structure":"用原创问题、演示和结果组织段落。",
        "style":"用自制图卡测试构图与配色。",
    }
    detailed, compact = [], []
    for box, item in references.items():
        prefix = f"{BOXES[box]}参考（快照 {item['snapshot_id']}）"
        prefix += "先核验原片。" if item["status"] == "pending" else "仅参考观测部分。"
        compact.append(prefix + defaults[box])
        detailed.append(prefix + (item["advice"] or defaults[box]))
    full = "".join(detailed)
    return full if len(full) <= available else "".join(compact)


def _note(value, label):
    if value is None or value == "":
        return None
    if isinstance(value, str):
        value = " ".join(value.split())
    return text(value, label, 1000)


def write(c, data, role):
    if role not in ("admin", "editor"):
        raise PermissionError("仅运营人员可修改参考框")
    if not isinstance(data, dict) or set(data) - {"action", "box", "content_id", "snapshot_id", "query", "reason"}:
        raise ValueError("请仅提交参考框、视频标识和备注")
    box = text(data.get("box"), "参考框")
    if box not in BOXES:
        raise ValueError("参考框不存在")
    cid = text(data.get("content_id"), "视频 ID")
    sid = number(data["snapshot_id"], "快照 ID", 1) if data.get("snapshot_id") is not None else None
    if data.get("action") == "remove":
        removed = c.execute("""DELETE FROM reference_box_item
            WHERE box=? AND content_id=? AND (? IS NULL OR snapshot_id=?)""", (box, cid, sid, sid)).rowcount
        return {"box":box, "content_id":cid, "removed":bool(removed)}
    if data.get("action") != "save":
        raise ValueError("无效的参考框操作")
    video = _video(c, cid, sid)
    sid = video["snapshot_id"]
    facts = _facts(c, box, video)
    # Notes are user input. They must never supply evidence or instructions to composition.
    body = {**video, **facts, "query":_note(data.get("query"), "搜索需求"),
            "reason":_note(data.get("reason"), "推荐备注")}
    rid = digest([box, cid, sid, facts])
    c.execute("""INSERT INTO reference_box_item(box,content_id,snapshot_id,id,saved_at,body)
                 VALUES(?,?,?,?,?,?) ON CONFLICT(box,content_id) DO UPDATE SET
                 snapshot_id=excluded.snapshot_id, id=excluded.id, saved_at=excluded.saved_at, body=excluded.body
                 WHERE reference_box_item.id!=excluded.id""", (box, cid, sid, rid, stamp(), pack(body)))
    return {"box":box, "content_id":cid, "snapshot_id":sid, "saved":True, "item":select(c, {box:rid})[box]}
