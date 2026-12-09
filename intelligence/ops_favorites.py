"""Workspace favorites point to a frozen script version, never the mutable latest draft."""
from .ops_common import text, number, paged
from .store import stamp

SCHEMA="""
CREATE TABLE IF NOT EXISTS ops_script_favorite(
 script_id TEXT NOT NULL, version INTEGER NOT NULL, saved_at REAL NOT NULL,
 PRIMARY KEY(script_id,version),
 FOREIGN KEY(script_id,version) REFERENCES production_draft_version(task_id,version)
);
"""


def read(c,page,query,role):
    if query.get("scope","starred") not in ("starred","all"):
        raise ValueError("无效的收藏范围")
    q=query.get("q","").strip().casefold()
    rows=[]
    for r in c.execute("""SELECT s.id,s.version,s.text,s.source_url,s.duration_seconds,s.saved_at,
                          f.saved_at AS starred_at FROM script s LEFT JOIN ops_script_favorite f
                          ON s.id=f.script_id AND s.version=f.version
                          ORDER BY f.saved_at DESC,s.saved_at DESC,s.id,s.version DESC"""):
        if query.get("scope")!="all" and r["starred_at"] is None:
            continue
        if q in (r["text"] or "").casefold():
            rows.append(dict(r))
    return paged(rows,query)


def write(c,page,data,role):
    if role not in ("editor","admin"):
        raise PermissionError("仅运营人员可修改收藏")
    sid=text(data.get("id"),"脚本 ID")
    version=number(data.get("version"),"版本",1)
    if not c.execute("SELECT 1 FROM script WHERE id=? AND version=?",(sid,version)).fetchone():
        raise ValueError("无对应的脚本版本")
    if data.get("action")=="star":
        c.execute("INSERT OR IGNORE INTO ops_script_favorite VALUES(?,?,?)",(sid,version,stamp()))
    elif data.get("action")=="unstar":
        c.execute("DELETE FROM ops_script_favorite WHERE script_id=? AND version=?",(sid,version))
    else:
        raise ValueError("无效的收藏操作")
    return {"id":sid,"version":version,"starred":data["action"]=="star"}
