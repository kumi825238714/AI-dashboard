"""Local handoff documents for reviewed and measured production scripts."""
from . import dashboard_production, short_script
from .ops_common import number, paged, text, url
from .store import digest, stamp

SCHEMA = """
CREATE TABLE IF NOT EXISTS ops_production_plan (
 id TEXT PRIMARY KEY NOT NULL, kind TEXT NOT NULL, script_id TEXT NOT NULL,
 version INTEGER NOT NULL, title TEXT NOT NULL, created_at REAL NOT NULL,
 document TEXT NOT NULL, source_url TEXT NOT NULL,
 UNIQUE(kind,script_id,version),
 FOREIGN KEY(script_id,version) REFERENCES production_draft_version(task_id,version)
);
"""
PAGES = {"editPlan":"剪映手工制作清单", "shootPlan":"真人拍摄通告单"}


def _eligible(c):
    valid = {}
    for script in dashboard_production.queue(c)["scripts"]:
        if not script["current"] or script["state"] != "approved":
            continue
        key = (script["id"], script["version"])
        row = c.execute("""SELECT json_extract(draft,'$.source_url') AS url,
                            json_extract(draft,'$.evidence_id') AS evidence
                            FROM production_draft_version WHERE task_id=? AND version=?""", key).fetchone()
        if not row or not row["evidence"] or not script.get("shots"):
            continue
        try:
            short_script.require_ready(script)
            href = url(row["url"])
        except (ValueError, TypeError, KeyError, IndexError):
            continue
        valid[key] = dict(script, title=script.get("display_title") or script["event_title"],
                          source_url=href, evidence=row["evidence"])
    return valid


def _time(ms):
    return f"{ms//60000:02d}:{ms//1000%60:02d}.{ms%1000:03d}"


def _document(kind, script):
    edit = kind == "editPlan"
    lines = [PAGES[kind]+" · "+script["title"],
             f"脚本 {script['id']} · 第 {script['version']} 版 · 共 {script['duration_seconds']} 秒",
             "原始来源 "+script["source_url"], "证据编号 "+script["evidence"],
             "唯一知识点 "+script["core_point"],
             ("在剪映中新建项目，按镜号整理原始画面、录屏和人声。将素材导入媒体库，按下列时间码裁剪主轨。"
              if edit else "开机前确认出镜与场地授权，清理演示账号隐私，锁定曝光和白平衡，试录人声并检查收音。"),
             "时间码为成片位置。"]
    for n, shot in enumerate(script["shots"],1):
        title = f"第 {n} 镜 · {shot['role']} · {_time(shot['start_ms'])} 至 {_time(shot['end_ms'])}"
        assets = "、".join(shot["asset_ids"])
        lines.extend(["", title, "画面 "+shot["visual"], "动作 "+shot["action"],
                      "素材 "+shot["material_source"]+(" · 素材编号 "+assets if assets else "")])
        if edit:
            lines.append("剪辑 在镜头边界分割主轨，按动作落点对齐。转场采用"+shot["transition"]+"，保持片长不变。")
        elif "录屏" in shot["material_source"]:
            lines.append("拍摄 单独录制演示画面，另拍讲解者手部和视线衔接镜头，核查界面隐私。")
        else:
            lines.append("拍摄 "+("中景交代人物和环境。" if n == 1 else "近景突出操作，延续上一镜的视线和手势。")+
                         "动作前后各留剪辑余量，另录一条备选。")
        lines.extend(["配音或口播 "+(shot["narration"] or "此镜无口播"),
                      "后期字幕 "+(shot["subtitle"] or "此镜无字幕")])
    lines.extend(["", "交付前逐镜核对时间、字幕、口播和素材授权。真实操作使用本团队录屏，复杂文字由后期添加。",
                  "核对导出文件的总时长与字幕安全区，提交人工审核。" if edit else
                  "按镜号标记可用条次，备份画面和独立人声，交给剪辑人员。"])
    return "\n".join(lines)


def read(c, page, query, role):
    if page not in PAGES or set(query)-{"q","page"}:
        raise ValueError("制作方案筛选无效")
    valid = _eligible(c)
    scripts = [{k:r[k] for k in ("id","version","title")} for r in valid.values()]
    term = query.get("q","").strip().casefold()
    rows = []
    for r in c.execute("""SELECT * FROM ops_production_plan WHERE kind=? ORDER BY created_at DESC,id""",(page,)):
        if term in r["document"].casefold():
            rows.append(dict(r,current=(r["script_id"],r["version"]) in valid))
    if c.execute("SELECT 1 FROM sqlite_master WHERE name='library_link'").fetchone():
        import json
        from . import script_library
        for r in c.execute("SELECT * FROM library_link WHERE kind=? ORDER BY created_at DESC",(page,)):
            body=json.loads(r['body'])
            asset=script_library.get(c,r['script_id'],r['version'])
            if term in body['document'].casefold():
                rows.append(dict(r,**body,source_url=asset['source'].get('url'),
                                 current=not asset['archived'] and asset['head']==r['version']))
        rows.sort(key=lambda r:r['created_at'],reverse=True)
    return paged(rows,query,scripts=scripts)


def write(c, page, data, role):
    if role not in ("editor","admin"):
        raise PermissionError("仅运营人员可生成制作方案")
    if page not in PAGES or set(data)!={"action","script_id","version"} or data["action"]!="generate":
        raise ValueError("请指定制作方案和脚本版本")
    key = (text(data["script_id"],"脚本编号"),number(data["version"],"版本",1))
    script = _eligible(c).get(key)
    if not script:
        raise ValueError("请使用来源有效、时间轴和试读合格、已审核通过的当前脚本版本")
    pid = digest([page,*key])
    added = c.execute("""INSERT INTO ops_production_plan
        (id,kind,script_id,version,title,created_at,document,source_url)
        VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(kind,script_id,version) DO NOTHING""",
        (pid,page,*key,script["title"],stamp(),_document(page,script),script["source_url"])).rowcount
    return {"id":pid,"inserted":bool(added)}
