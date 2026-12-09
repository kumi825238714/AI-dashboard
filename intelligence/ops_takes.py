"""Local, rights-scoped speech/effect takes. Never grant a model access to the originals."""
import base64
import binascii
import json
import struct
from . import speech_timing
from .ops_common import text, number, paged
from .store import stamp, digest

SCHEMA="""
CREATE TABLE IF NOT EXISTS ops_take(
 id TEXT PRIMARY KEY, filename TEXT NOT NULL, kind TEXT NOT NULL, source TEXT NOT NULL,
 duration_ms INTEGER NOT NULL, audio BLOB NOT NULL, created_at REAL NOT NULL, revoked_at REAL
);
CREATE TABLE IF NOT EXISTS ops_take_shot(
 take_id TEXT REFERENCES ops_take(id), script_id TEXT, version INTEGER, shot_id TEXT,
 PRIMARY KEY(take_id,script_id,version,shot_id),
 FOREIGN KEY(script_id,version) REFERENCES production_draft_version(task_id,version)
);
"""


def shots(c):
    for r in c.execute("""SELECT s.id,s.version,d.draft FROM script s JOIN production_draft_version d
                       ON d.task_id=s.id AND d.version=s.version ORDER BY s.saved_at DESC"""):
        draft=json.loads(r["draft"])
        for shot in draft.get("shots") or []:
            if not isinstance(shot,dict) or not shot.get("shot_id"):
                continue
            yield dict(script_id=r["id"],version=r["version"],title=draft.get("display_title") or r["id"],
                       shot_id=shot["shot_id"],duration_ms=shot["end_ms"]-shot["start_ms"])


def read(c,page,query,role):
    staff=role in ("editor","admin")
    if "listen" in query:
        if not staff:
            raise PermissionError("原录音仅供运营人员复核")
        row=c.execute("SELECT audio FROM ops_take WHERE id=? AND revoked_at IS NULL",(query["listen"],)).fetchone()
        if not row:
            raise LookupError()
        return {"wav":base64.b64encode(row[0]).decode()}
    rows=[]
    for r in c.execute("""SELECT id,filename,kind,source,duration_ms,created_at,revoked_at
                          FROM ops_take ORDER BY created_at DESC"""):
        if query.get("q","").casefold() not in r["filename"].casefold() or (query.get("kind") and r["kind"]!=query["kind"]):
            continue
        item=dict(r)
        if not staff:
            del item["source"]
        item["bindings"]=[dict(b) for b in c.execute("SELECT script_id,version,shot_id FROM ops_take_shot WHERE take_id=?",(r["id"],))]
        rows.append(item)
    return paged(rows,query,shots=list(shots(c)) if staff else [])


def write(c,page,data,role):
    if role not in ("admin","editor"):
        raise PermissionError("原录音仅限运营人员管理")
    action=data.get("action")
    if action=="upload":
        name=text(data.get("filename"),"文件名",180)
        source=text(data.get("source"),"授权说明",250)
        kind=data.get("kind")
        if kind not in ("speech","effect") or data.get("authorized") is not True:
            raise ValueError("仅接受已授权本地存储及试听的独立人声或非音乐音效")
        if not name.lower().endswith(".wav") or "/" in name or "\\" in name:
            raise ValueError("请使用 WAV 文件名")
        try:
            raw=base64.b64decode(data.get("wav",""),validate=True)
            duration,info=speech_timing._read_wave(raw)
        except (binascii.Error,struct.error,OverflowError):
            raise ValueError("录音格式错误") from None
        tid=digest([kind,info["audio_sha256"]])
        old=c.execute("SELECT revoked_at FROM ops_take WHERE id=?",(tid,)).fetchone()
        if old and old[0] is not None:
            raise ValueError("本条授权已停用")
        c.execute("INSERT OR IGNORE INTO ops_take VALUES(?,?,?,?,?,?,?,NULL)",(tid,name,kind,source,duration,raw,stamp()))
        return {"id":tid,"inserted":not old}
    tid=text(data.get("id"),"录音")
    take=c.execute("SELECT duration_ms,revoked_at FROM ops_take WHERE id=?",(tid,)).fetchone()
    if not take:
        raise LookupError()
    if action=="revoke":
        if role!="admin":
            raise PermissionError("停用需管理员操作")
        c.execute("UPDATE ops_take SET revoked_at=coalesce(revoked_at,?) WHERE id=?",(stamp(),tid))
    elif action in ("bind","unbind"):
        if take["revoked_at"] is not None:
            raise ValueError("录音已停用")
        key=(text(data.get("script_id"),"脚本"),number(data.get("version"),"版本",1),text(data.get("shot_id"),"镜头"))
        shot=next((s for s in shots(c) if (s["script_id"],s["version"],s["shot_id"])==key),None)
        if not shot or shot["duration_ms"]<take["duration_ms"]:
            raise ValueError("找不到匹配的镜头或录音超时")
        sql="INSERT OR IGNORE INTO ops_take_shot VALUES(?,?,?,?)" if action=="bind" else "DELETE FROM ops_take_shot WHERE take_id=? AND script_id=? AND version=? AND shot_id=?"
        c.execute(sql,(tid,*key))
    else:
        raise ValueError("未知录音操作")
    return {"id":tid}
