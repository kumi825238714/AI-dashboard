"""Local API. Role keys stay with the service owner; browser sessions use HttpOnly cookies."""
import hashlib
import hmac
import json
import mimetypes
import os
import secrets
import socket
import sqlite3
import threading
import time
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import operation_progress
from . import catalog, hotspot_video, insights, jobs, taxonomy, materials, xiaohongshu, operations
from .store import config, day, keywords, log, pack, stamp, task_row

WEB=Path(__file__).resolve().parent.parent/"web"
ROLES=("viewer","editor","admin")
def load_keys(location):
    if not location.exists():
        keys={r:secrets.token_urlsafe(32) for r in ROLES}
        try:
            fd=os.open(location, os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(fd,"w") as f:
                json.dump(keys,f,indent=2)
    keys=json.loads(location.read_text())
    if any(not keys.get(k) for k in ROLES) or len(set(keys.values()))!=3:
        raise ValueError("本地角色密钥文件无效")
    return keys

def overview(c):
    feeds=[]
    for p in (*catalog.PLATFORMS, "webintel"):
        row=c.execute("select * from collection_status where platform=? order by at desc limit 1",(p,)).fetchone()
        good=c.execute("select at from collection_status where platform=? and status in ('success','partial') and count>0 order by at desc limit 1",(p,)).fetchone()
        entry=dict(row) if row else {"platform":p,"status":"idle","message":"尚未运行"}
        entry["last_success"]=good[0] if good else None
        entry["last_success_at"]=entry["last_success"]
        entry["quality_status"]=insights.source_quality(entry["status"],entry["last_success_at"],stamp(),config(c)["governance"]["stale_hours"])
        entry["stale"]=bool(good and row and row["status"] in ("blocked","failed","partial"))
        entry["content_count"]=c.execute("select count(*) from raw_content where platform=?",(p,)).fetchone()[0]
        feeds.append(entry)
    return {"sources":feeds,"content":c.execute("select count(*) from raw_content").fetchone()[0],
            "snapshots":c.execute("select count(*) from metric_snapshot").fetchone()[0],
            "queue":c.execute("select count(*) from tasks where state in ('running','queued')").fetchone()[0],
            "reviews":c.execute("select count(*) from tasks where state in ('review','approval')").fetchone()[0],
            "keywords":c.execute("select count(*) from keywords").fetchone()[0],
            "budget":dict(c.execute("select kind,count from usage where day=?",(day(),))),
            "settings":config(c)}

def content(c,platform=None):
    sql="""select r.*,s.metrics,s.analysis,s.derived from raw_content r join metric_snapshot s
         on s.id=(select id from metric_snapshot where content=r.id order by at desc,id desc limit 1)"""
    result=[]
    cfg = config(c)
    rule = cfg["douyin_growth"]
    for r in c.execute(sql+(" where r.platform=?" if platform else "")+" order by last_seen desc limit 500",(platform,) if platform else ()):
        d=dict(r)
        for k in ("metrics","body","analysis","derived"):
            d[k]=json.loads(d[k])
        if d["body"].get("content_type") == "video":
            d["video"] = hotspot_video.card(d["id"], d["platform"], d["external_id"], d["body"], d["metrics"])
        if d["platform"] == "douyin":
            d["derived"]["rapid_growth"] = insights.douyin_growth(d["body"], d["derived"], rule)
        if d["platform"] == "xiaohongshu" and d["body"].get("content_type") in ("image", "video"):
            d["derived"]["low_follower_high_favorites"] = note_saves(d["metrics"], cfg)
        result.append(d)
    return result

def note_saves(metrics, cfg):
    followers, favorites = metrics.get("followers"), metrics.get("favorites")
    if followers is None or favorites is None:
        return None
    return followers <= cfg["low_follower_limit"] and favorites >= cfg["track_min_favorites"]

def history(c,cid):
    r=c.execute("select * from raw_content where id=?",(cid,)).fetchone()
    if not r:
        raise LookupError()
    snaps=[]
    body = json.loads(r["body"])
    cfg = config(c)
    rule = cfg["douyin_growth"] if r["platform"] == "douyin" else None
    for row in c.execute("""select s.*, e.source_url,e.task from metric_snapshot s join source_evidence e on s.evidence=e.id
                          where s.content=? order by s.at desc,s.id desc""",(cid,)):
        d=dict(row)
        for k in ("metrics","derived","analysis","raw"):
            d[k]=json.loads(d[k])
        if rule is not None:
            d["derived"]["rapid_growth"] = insights.douyin_growth(body, d["derived"], rule)
        if r["platform"] == "xiaohongshu" and body.get("content_type") in ("image", "video"):
            d["derived"]["low_follower_high_favorites"] = note_saves(d["metrics"], cfg)
        snaps.append(d)
    result = {"id":cid,"platform":r["platform"],"body":body,"snapshots":snaps,"materials":materials.history(c,cid)}
    if body.get("content_type") == "video" and snaps:
        result["video"] = hotspot_video.card(cid, r["platform"], r["external_id"], body, snaps[0]["metrics"])
    if r["platform"] == "xiaohongshu" and body.get("content_type") in ("image", "video"):
        result["linked_comments"] = xiaohongshu.linked_comments(c, r["external_id"])
    return result

class LocalServer(ThreadingHTTPServer):
    # Accept browser bursts for the independent module assets on loopback.
    request_queue_size=64
    daemon_threads=True
    def __init__(self,address,store,keys,*,local_role="viewer"):
        if local_role not in ROLES:
            raise ValueError("无效的本机工作台默认角色")
        from . import dashboard_workspace, production_courses, video_structures, reference_schedule, reference_watch, yyl_studio
        with store.connect() as c:
            dashboard_workspace.initialize(c)
            operations.initialize(c)
            c.executescript(production_courses.SCHEMA + video_structures.SCHEMA + reference_schedule.SCHEMA)
            reference_watch.migrate(c)
            c.executescript(yyl_studio.SCHEMA)
        self.store=store
        self.keys=keys
        self.local_role=local_role
        self.sessions={}
        self.lock=threading.Lock()
        super().__init__(address,Handler)

class Handler(BaseHTTPRequestHandler):
    server_version="EduIntel"
    def log_message(self,fmt,*args):
        # Dispatch and review actions are stored in SQLite. Omit URLs and keys from stdout.
        pass

    def send(self,status,data=None,ctype="application/json; charset=utf-8",extra=None):
        raw=pack(data).encode() if ctype.startswith("application/json") else data
        self.send_response(status)
        self.send_header("Content-Type",ctype)
        self.send_header("Content-Length",str(len(raw)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; "
                         f"img-src 'self' data: {hotspot_video.IMAGE_SOURCES}; media-src 'self' blob:; "
                         "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        for k,v in (extra or {}).items():
            self.send_header(k,v)
        self.end_headers()
        self.wfile.write(raw)
        if status >= 400 and self.command != "GET" and not getattr(self, "body_read", False):
            # Flush the refusal before closing with unread upload bytes. macOS
            # otherwise resets the connection and discards the HTTP status.
            self.wfile.flush()
            remaining = 1024 * 1024
            deadline = time.monotonic() + .25
            try:
                self.connection.shutdown(socket.SHUT_WR)
                while remaining and time.monotonic() < deadline:
                    self.connection.settimeout(max(.001, deadline - time.monotonic()))
                    chunk = self.rfile.read1(min(65536, remaining))
                    if not chunk:
                        break
                    remaining -= len(chunk)
            except OSError:
                pass

    def role(self):
        auth=self.headers.get("Authorization","")
        if "Authorization" in self.headers:
            return self.key_role(auth[7:]) if auth.startswith("Bearer ") else None
        cookies=SimpleCookie()
        cookies.load(self.headers.get("Cookie",""))
        sid=cookies.get("session")
        with self.server.lock:
            session=self.server.sessions.get(sid.value) if sid else None
        return session[0] if session and session[1]>stamp() else None

    def local_view_request(self):
        """Automatic local access never replaces an explicit key or a valid session.

        The constructor's viewer mode retains its original GET-only, marked-read
        contract. An opted-in operator role also permits explicitly same-origin writes.
        """
        origins={f"http://127.0.0.1:{self.server.server_port}",f"http://localhost:{self.server.server_port}"}
        marked=self.headers.get("X-Local-Dashboard")=="view"
        if self.server.local_role=="viewer" and (self.command!="GET" or not marked):
            return False
        return (self.server.server_address[0] == "127.0.0.1"
                and self.client_address[0] == "127.0.0.1"
                and "Authorization" not in self.headers
                and self.headers.get("Origin") in (None,*origins)
                and (self.command=="GET" or marked or self.headers.get("Origin") in origins)
                and self.headers.get("Sec-Fetch-Site") in (None, "same-origin")
                and not any(k.lower().startswith("x-forwarded-") or k.lower() in ("forwarded", "x-real-ip")
                            for k in self.headers))

    def key_role(self,value):
        return next((r for r,k in self.server.keys.items() if isinstance(value,str) and value.isascii() and hmac.compare_digest(k,value)),None)

    def send_media(self,file,ctype):
        import re
        size=file.stat().st_size
        start,end,status=0,size-1,200
        header=self.headers.get("Range")
        if header:
            match=re.fullmatch(r"bytes=(\d*)-(\d*)",header)
            if not match or not any(match.groups()):
                return self.send(416,{"error":"无效媒体字节区间"},extra={"Content-Range":f"bytes */{size}"})
            left,right=match.groups()
            start=int(left) if left else max(0,size-int(right))
            end=min(size-1,int(right)) if left and right else size-1
            if start>end or start>=size:
                return self.send(416,{"error":"媒体区间越界"},extra={"Content-Range":f"bytes */{size}"})
            status=206
        self.send_response(status)
        self.send_header("Content-Type",ctype)
        self.send_header("Content-Length",str(end-start+1))
        self.send_header("Accept-Ranges","bytes")
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'none'; frame-ancestors 'none'")
        self.send_header("Content-Disposition",('attachment' if file.suffix in ('.zip','.txt','.srt') else 'inline')+f'; filename="{file.name}"')
        if status==206:
            self.send_header("Content-Range",f"bytes {start}-{end}/{size}")
        self.end_headers()
        with file.open("rb") as source:
            source.seek(start)
            remaining=end-start+1
            while remaining:
                chunk=source.read(min(65536,remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining-=len(chunk)

    def dispatch(self):
        port=self.server.server_port
        allowed={f"127.0.0.1:{port}",f"localhost:{port}"}
        if self.headers.get("Host") not in allowed:
            return self.send(403,{"error":"无效主机"})
        parts=urlsplit(self.path)
        path=parts.path.rstrip("/") or "/"
        method=self.command
        origins={"http://"+h for h in allowed}
        forwarded=any(k.lower().startswith("x-forwarded-") or k.lower() in ("forwarded","x-real-ip") for k in self.headers)
        duplicate=any(len(self.headers.get_all(k,[]))>1 for k in ('Host','Origin','Sec-Fetch-Site','Authorization','X-Local-Dashboard','X-Progress-Id','X-Progress-Span'))
        site=self.headers.get("Sec-Fetch-Site")
        # Top-level address-bar navigation uses "none"; API access must still be same-origin.
        if (forwarded or duplicate or self.headers.get("Origin") not in (None,*origins)
                or site not in (None,'same-origin',*(() if path.startswith('/api/') else ('none',)))):
            return self.send(401 if method=='GET' and not self.role() else 403,{"error":"仅允许本机同源直连请求"})
        if not path.startswith("/api/"):
            if method=="GET" and path=="/favicon.ico":
                return self.send(204,b"","image/x-icon")
            if method!="GET" or path not in operations.ASSETS and path not in ("/","/index.html","/app.js","/style.css","/dashboard14.js","/dashboard14.css","/production14.js","/production14.css","/agents1516.js","/agents1516.css","/studio1820.js","/reference_search.js","/reference_search.css","/reference_shelves.js","/news_workspace.js","/news_workspace.css"):
                raise LookupError()
            file=WEB/("index.html" if path=="/" else path[1:])
            return self.send(200,file.read_bytes(),(mimetypes.guess_type(file)[0] or "text/plain")+"; charset=utf-8")
        role=self.role()
        self.local_workbench=False
        if not role and self.local_view_request():
            role=self.server.local_role
            self.local_workbench=role=='admin'
        data={}
        browser_client=None
        if method!="GET":
            if self.headers.get("Origin") not in (None,*["http://"+h for h in allowed]):
                return self.send(403,{"error":"请从本机看板提交"})
            if self.headers.get_content_type()!="application/json":
                return self.send(415,{"error":"请提交 JSON"})
            n=int(self.headers.get("Content-Length","0"))
            if method=="POST" and path in ("/api/references/next","/api/references/reply","/api/references/progress"):
                from . import reference_primary
                browser_client=reference_primary.authorize(self.server.store,self.headers.get("X-Reference-Client"))
            maximum=48 if browser_client and path.endswith("/reply") else 8
            if method=="POST" and path=="/api/exports/json":
                maximum=32
            if method=="POST" and path=="/api/yyl-studio":
                if role not in ("editor","admin"):
                    return self.send(403,{"error":"需要编辑权限"})
                maximum=54
            if method=="POST" and path in ("/api/references/sound","/api/references/watch-file"):
                if (self.server.server_address[0]!="127.0.0.1" or self.client_address[0]!="127.0.0.1"
                        or any(k.lower().startswith("x-forwarded-") or k.lower() in ("forwarded","x-real-ip")
                               for k in self.headers) or role not in ("editor","admin")):
                    return self.send(403,{"error":"仅限本机已登录的编辑或管理员核对原件"})
                maximum=54  # 40 MiB encoded as base64 plus the JSON envelope.
            if not 0<=n<=maximum*1024*1024:
                return self.send(413,{"error":"请求过大"})
            data=json.loads(self.rfile.read(n) or b"{}")
            self.body_read = True
            if not isinstance(data,dict):
                raise ValueError("请求需要 JSON 对象")
            if path=="/api/yyl-studio" and n>8*1024*1024 and not (
                    data.get("action")=="run_step1_breakdown" and (data.get("video_base64") or data.get("file_base64"))
                    or data.get("action")=="run_step4_thumbnail" and data.get("photo_base64")):
                return self.send(413,{"error":"常规工坊请求最大 8 MiB"})
        if path=="/api/login" and method=="POST":
            role=self.key_role(data.get("token"))
            token=data.get("token")
            if not role and isinstance(token,str) and token.startswith("visit-") and len(token)<128:
                with self.server.store.tx() as c:
                    consumed=c.execute("delete from tickets where digest=? and expires>?",(hashlib.sha256(token.encode()).hexdigest(),stamp())).rowcount
                if consumed:role="viewer"
            if not role:
                return self.send(401,{"error":"访问密钥无效"})
            sid=secrets.token_urlsafe(40)
            with self.server.lock:
                self.server.sessions={k:v for k,v in self.server.sessions.items() if v[1]>stamp()}
                self.server.sessions[sid]=(role,stamp()+8*3600)
            return self.send(200,{"role":role},extra={"Set-Cookie":f"session={sid}; HttpOnly; SameSite=Strict; Path=/; Max-Age=28800"})
        role="browser" if browser_client else role
        if browser_client:
            data["client"]=browser_client
        if not role:
            return self.send(401,{"error":"请使用本机访问密钥登录"})
        op_id = self.headers.get("X-Progress-Id")
        span = self.headers.get("X-Progress-Span")
        if op_id is not None:
            operation_progress.validate_id(op_id)
        if span is not None:
            operation_progress.parse_span(span)
            if not op_id:
                raise ValueError("进度区间需要操作 ID")
        if method == "GET" and path.startswith("/api/progress/"):
            key = operation_progress.validate_id(path[len("/api/progress/"):])
            result = operation_progress.get(key) or dict(op_id=key, state="pending", progress_pct=4,
                stage_index=0, stages=[], detail="已建立分析通道", elapsed_sec=0, eta_sec=None)
            return self.send(200, result)
        with operation_progress.bind(op_id if method != "GET" else None, role=role, span=span):
            if method != "GET":
                operation_progress.declare("operation", "工作台操作", ["准备上下文与校验版本", "执行业务计算", "核验并保存结果"])
                operation_progress.advance(0, 8)
            return self.dispatch_business(method, path, parts, data, role)

    def dispatch_business(self, method, path, parts, data, role):
        if path=="/api/yyl-studio" or path.startswith("/api/yyl-studio/"):
            from . import yyl_studio
            if path.startswith("/api/yyl-studio/media/"):
                if method!="GET" or parts.query:
                    raise LookupError()
                pieces=path[len("/api/yyl-studio/media/"):].split("/",1)
                if len(pieces)!=2:
                    raise ValueError("媒体路径无效")
                yyl_studio.get_project(self.server.store,pieces[0])
                file=yyl_studio.safe_file(self.server.store,*pieces)
                return self.send_media(file,yyl_studio.MEDIA_TYPES[file.suffix.lower()])
            if path!="/api/yyl-studio":
                raise LookupError()
            if method=="GET":
                query=parse_qs(parts.query)
                return self.send(200,yyl_studio.snapshot(self.server.store,query.get("project_id",[None])[0]))
            if method!="POST" or parts.query:
                raise LookupError()
            result=yyl_studio.write(self.server.store,data,role)
            with self.server.store.tx() as c:
                c.execute("insert into audit(at,role,action,resource) values(?,?,?,?)",(stamp(),role,data.get("action"),path))
            return self.send(200,result)
        if path.startswith("/api/fusion/media/"):
            if method!="GET" or parts.query:
                raise LookupError()
            from . import fusion_media
            pieces=path[len("/api/fusion/media/"):].split("/")
            if len(pieces)!=2:
                raise ValueError("媒体路径无效")
            file=fusion_media.safe_file(self.server.store,*pieces)
            with self.server.store.connect() as c:
                if not c.execute("SELECT 1 FROM ops_original_project WHERE id=?",(pieces[0],)).fetchone():
                    raise LookupError()
            return self.send_media(file,fusion_media.MEDIA_TYPES[file.suffix])
        if path=="/api/exports/json" and method=="POST":
            if parts.query:
                raise LookupError()
            if (self.server.server_address[0]!="127.0.0.1" or self.client_address[0]!="127.0.0.1"
                    or role not in ("viewer","editor","admin")):
                return self.send(403,{"error":"仅限本机看板保存 JSON 导出文件"})
            from . import json_exports
            result=json_exports.save(data)
            with self.server.store.tx() as c:
                c.execute("insert into audit(at,role,action,resource) values(?,?,?,?)",(stamp(),role,method,path))
            return self.send(200,result)
        if path=="/api/logout" and method=="POST":
            cookies=SimpleCookie()
            cookies.load(self.headers.get("Cookie",""))
            if cookies.get("session"):
                with self.server.lock:
                    self.server.sessions.pop(cookies["session"].value,None)
            return self.send(200,{"signed_out":True},extra={"Set-Cookie":"session=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0"})
        if path.startswith("/api/references/"):
            from . import reference_schedule
            endpoint=path[len("/api/references/"):]
            if method=="GET":
                with self.server.store.connect() as c:
                    c.execute("PRAGMA query_only=ON")
                    c.execute("BEGIN")
                    result=reference_schedule.read(c,endpoint,parse_qs(parts.query,keep_blank_values=True))
            elif method=="POST" and not parts.query:
                if endpoint == "open-profile":
                    if (role not in ("editor", "admin") or self.server.server_address[0] != "127.0.0.1"
                            or self.client_address[0] != "127.0.0.1"):
                        raise PermissionError("仅限本机编辑或管理员打开 Chrome 窗口")
                    if data:
                        raise ValueError("打开个人资料无需参数")
                    from . import reference_local
                    result = reference_local.open_profile(self.server.server_port)
                else:
                    result=reference_schedule.write(self.server.store,endpoint,data,role)
                if endpoint in ('next','progress'):  # Presentation heartbeats are not business events.
                    return self.send(200,result)
                with self.server.store.tx() as c:
                    c.execute("insert into audit(at,role,action,resource) values(?,?,?,?)",(stamp(),role,method,path))
            else:
                raise LookupError()
            return self.send(200,result)
        if path.startswith("/api/ops/"):
            return self.send(200,operations.handle(self.server.store,method,path,parse_qs(parts.query),data,role))
        if method=="GET":
            with self.server.store.connect() as c:
                result=self.read(c,path,parse_qs(parts.query),role)
            return self.send(200,result)
        required="admin"
        if path=="/api/tasks" and data.get("kind")!="import" or path in ("/api/pipeline","/api/creation-pipeline") or path.endswith("/draft") or path.endswith("/track"):
            required="editor"
        if path in ("/api/structures/reports","/api/topic-agent/priority") and method=="POST":
            required="editor"
        if path.startswith("/api/web-intelligence/") and method=="POST":
            required="editor"
        dashboard = path.startswith("/api/dashboard/")
        if dashboard:
            required = "admin" if path.endswith("/merge") or data.get("action") in ("review_script", "review_storyboard") else "editor"
        if ROLES.index(role)<ROLES.index(required):
            return self.send(403,{"error":"当前角色没有此权限"})
        if path=="/api/topic-agent/priority" and method=="POST":
            from . import priority_topics
            if data:
                raise ValueError("优先池使用已保存的评分及当前证据")
            with self.server.store.tx() as c:
                result=priority_topics.generate(c,role)
        elif dashboard:
            from . import dashboard_workspace
            result=dashboard_workspace.write(self.server.store,method,path,data,role)
        else:
            result=self.write(method,path,data)
        with self.server.store.tx() as c:
            c.execute("insert into audit(at,role,action,resource) values(?,?,?,?)",(stamp(),role,method,path))
        return self.send(200,result)

    def read(self,c,path,query,role):
        if path=="/api/seedance/studio":
            from . import seedance_prompts
            return seedance_prompts.studio(c)
        if path=="/api/production-courses":
            from . import production_courses
            return production_courses.listing(c)
        if path.startswith("/api/structures/"):
            from . import video_structures
            c.execute("BEGIN")
            if any(len(v)!=1 for v in query.values()):
                raise ValueError("筛选参数不能重复")
            filters={k:v[0] for k,v in query.items()}
            if path=="/api/structures/candidates":
                return video_structures.candidates(c,filters)
            if path=="/api/structures/reports":
                return video_structures.reports(c,filters)
            parts=path.strip("/").split("/")
            if len(parts)==4 and parts[2]=="reports":
                return video_structures.get_report(c,parts[3])
            raise LookupError()
        if path=="/api/dashboard" or path.startswith("/api/dashboard/"):
            from . import dashboard_workspace
            return dashboard_workspace.read(c,path,query)
        if path == "/api/competitors" or path.startswith("/api/competitors/"):
            from . import competitors, competitor_insights, competitor_jobs
            c.execute("BEGIN")
            if path == "/api/competitors":
                return {"accounts":competitors.accounts(c, query.get("group",[None])[0]), "groups":competitors.groups(c)}
            bits = path.strip("/").split("/")
            if len(bits) == 4 and bits[2] == "accounts":
                result = competitor_insights.detail(c, bits[3])
                tasks = competitor_jobs.task_history(c, bits[3])
                return dict(result, tasks=tasks, research_tasks=[t for t in tasks if t["kind"] == "competitor_research"])
            raise LookupError()
        if path == "/api/value-scores" or path.startswith("/api/value-scores/"):
            from . import value_scoring
            c.execute("BEGIN")
            if path == "/api/value-scores":
                return value_scoring.listing(c, query.get("run", [None])[0])
            if path == "/api/value-scores/policy":
                return value_scoring.get_policy(c)
            if path == "/api/value-scores/history":
                return value_scoring.history(c)
            if path == "/api/value-scores/backtest":
                if not query.get("run") or not query.get("policy"):
                    raise ValueError("请选择历史批次和权重版本")
                return value_scoring.backtest(c, query["run"][0], query["policy"][0])
            raise LookupError()
        if path == "/api/hotspots":
            from . import hotspots
            return hotspots.cards(c)
        if path.startswith("/api/hotspots/content/"):
            from . import hotspots
            return hotspots.for_content(c,path.rsplit("/",1)[-1])
        if path == "/api/evaluation/samples" and role == "admin":
            from . import evaluation
            return evaluation.listing(c,include_assisted=query.get("assisted")==["1"])
        if path == "/api/evaluation/results" and role == "admin":
            from . import evaluation
            return evaluation.evaluate(c)
        if path.startswith("/api/governance/"):
            from . import entities, events, quality
            if path == "/api/governance/events":
                return events.listing(c)
            if path.startswith("/api/governance/content/"):
                cid = path.rsplit("/", 1)[-1]
                as_of = jobs.observed(float(query["at"][0])) if "at" in query else None
                return {"quality":quality.get(c,cid,as_of), "windows":quality.windows(c,cid,as_of),
                        "percentile":quality.percentiles(c,cid,as_of=as_of)}
            if path.startswith("/api/governance/records/"):
                kind = path.rsplit("/",1)[-1]
                records = entities.list_records(c,kind)
                if kind == "content_item":
                    for record in records:
                        state = quality.get(c, record["id"])
                        record["collection_status"] = record["data_quality_status"]
                        record.update(data_quality_status=state["status"],last_success_at=state["last_success_at"])
                return records
        if path=="/api/overview":
            return dict(overview(c),role=role,local_workbench=getattr(self,'local_workbench',False))
        if path=="/api/content":
            return content(c,query.get("platform",[None])[0])
        if path=="/api/web-intelligence":
            from .news_workspace import listing
            return listing(c)
        if path=="/api/categories":
            return taxonomy.list_categories(c)
        if path=="/api/keywords":
            return keywords(c)
        if path=="/api/settings":
            return config(c)
        if path=="/api/tasks":
            return [task_row(c,r) for r in c.execute("select * from tasks order by created desc limit 300")]
        if path=="/api/audit" and role=="admin":
            return [dict(r) for r in c.execute("select * from audit order by id desc limit 200")]
        if path=="/api/status":
            return [dict(r) for r in c.execute("select * from collection_status order by at desc limit 300")]
        group,_,item=path.removeprefix("/api/").partition("/")
        if group=="tasks":
            r=c.execute("select * from tasks where id=?",(item,)).fetchone()
            if r:
                result=task_row(c,r,True)
                cost=c.execute("select * from cost_ledger where task=?",(r["id"],)).fetchone()
                result["cost"]=dict(cost) if cost else None
                if jobs.is_paid(r["kind"],result["input"]):
                    from . import dataxapi
                    import importlib
                    job=dict(result["input"])
                    job.setdefault("query","关键词")
                    try:
                        ep,_=importlib.import_module("intelligence."+job["platform"]).datax_request(job)
                        result["quote"]={"endpoint":ep,"max_usd":dataxapi.CAPABILITIES[ep][2]}
                    except ValueError:
                        pass
                charge=c.execute("select endpoint,cap_micros,actual_micros,state,request_id,http_status,retry from datax_calls where task=?",(item,)).fetchone()
                result["datax_billing"]=dict(charge) if charge else None
                return result
        if group=="content":
            return history(c,item)
        if group=="evidence":
            r=c.execute("select * from source_evidence where id=?",(item,)).fetchone()
            if not r:
                old=c.execute("select evidence from attempts where id=?",(item,)).fetchone()
                if old and old[0]:r=json.loads(old[0])
            if r:
                return dict(dict(r),response=json.loads(r["response"]))
        raise LookupError()

    def write(self,method,path,data):
        if path.startswith("/api/web-intelligence/") and method == "POST":
            from .news_workspace import write
            return write(self.server.store, path.rsplit("/", 1)[-1], data)
        s=self.server.store
        bits=path.strip("/").split("/")
        if bits[:2] == ["api","production-courses"]:
            from . import production_courses
            with s.tx() as c:
                if len(bits)==2 and method=="POST":
                    return production_courses.save(c,data)
                if len(bits)==3 and method=="PUT":
                    return production_courses.save(c,data,bits[2])
            raise LookupError()
        if path=="/api/structures/reports" and method=="POST":
            from . import video_structures
            if set(data)!={"content_id"} or not isinstance(data["content_id"],str) or not data["content_id"]:
                raise ValueError("请选择一个已有视频")
            with s.tx() as c:
                return video_structures.analyze(c,data["content_id"])
        if bits[:2] == ["api","competitors"]:
            from . import competitors, competitor_jobs
            with s.tx() as c:
                if bits[2:] == ["groups"] and method == "POST":
                    return competitors.add_group(c, data)
                if len(bits) == 4 and bits[2] == "groups":
                    if method == "PUT":
                        return competitors.update_group(c, bits[3], data)
                    if method == "DELETE":
                        return competitors.delete_group(c, bits[3])
                if bits[2:] == ["accounts"] and method == "POST":
                    a = competitors.add_account(c, data)
                    if a["enabled"]:
                        jobs.create(c, "competitor_scan", {"account_id":a["id"]})
                    return a
                if len(bits) == 4 and bits[2] == "accounts":
                    if method == "PUT":
                        previous = competitors.account(c, bits[3])
                        a = competitors.update_account(c, bits[3], data)
                        if not a["enabled"]:
                            competitor_jobs.stop_pending(c, bits[3])
                        elif not previous["enabled"]:
                            jobs.create(c, "competitor_scan", {"account_id":a["id"]})
                        return a
                    if method == "DELETE":
                        result = competitors.delete_account(c, bits[3])
                        competitor_jobs.stop_pending(c, bits[3])
                        return result
                if len(bits) == 5 and bits[2] == "accounts" and method == "POST":
                    if bits[4] == "collect":
                        return competitor_jobs.collect_account(c, bits[3])
                    if bits[4] == "observations":
                        observation = competitors.add_observation(c, bits[3], data)
                        if competitors.account(c,bits[3])["enabled"] and observation["inserted"]:
                            jobs.create(c, "competitor_scan", {"account_id":bits[3]}, dedup="competitor-observation:"+observation["id"])
                        return observation
                raise LookupError()
        if path == "/api/value-scores/policy" and method == "PUT":
            from . import value_scoring
            with s.tx() as c:
                return value_scoring.save_policy(c, data)
        if len(bits) in (2,3) and bits[1]=="categories":
            with s.tx() as c:
                if method=="POST" and len(bits)==2:
                    return {"id":taxonomy.create_category(c,data["name"],data.get("parent_id"))}
                if method=="PUT" and len(bits)==3:
                    taxonomy.rename_category(c,bits[2],data["name"])
                    return {"saved":True}
                if method=="DELETE" and len(bits)==3:
                    taxonomy.delete_category(c,bits[2])
                    return {"deleted":True}
            raise LookupError()
        if path=="/api/settings" and method=="PUT":
            s.configure(data)
            return {"saved":True}
        if path=="/api/keywords" and method=="POST":
            return {"id":s.set_keyword(data)}
        if len(bits)==3 and bits[1]=="keywords":
            if method=="DELETE":
                s.delete_keyword(bits[2])
                return {"deleted":True}
            if method=="PUT":
                return {"id":s.set_keyword(data,bits[2])}
        if method!="POST":
            raise LookupError()
        if len(bits)==4 and bits[1]=="tasks" and bits[3]=="receipt":
            from .provider import reconcile
            return reconcile(s,bits[2])
        if path=="/api/provider/resume":
            from .dataxapi import account
            result=account()
            if float(result["balance"])<=0:
                raise ValueError("供应商余额不足")
            with s.tx() as c:
                c.execute("delete from provider_hold where provider='dataxapi' and until is null")
            return result
        if path == "/api/tasks" and data.get("kind") in ("classify", "score", "competitor_scan") and operation_progress.current_kind():
            # These are existing deterministic, unbilled jobs; retain the ordinary
            # queue contract for clients without a progress header.
            with s.tx() as c:
                task_id=jobs.create(c,data["kind"],data.get("input",{}),data.get("dependencies",[]))
                job=jobs.claim_created(c,task_id)
            if job:
                def calculate():
                    jobs.run_claimed(s,job)
                    with s.connect() as c:
                        row=c.execute("SELECT state,output FROM tasks WHERE id=?",(task_id,)).fetchone()
                    if row["state"] not in ("success", "partial"):
                        raise ValueError(json.loads(row["output"] or "{}").get("message") or "任务执行失败，请查看任务记录")
                operation_progress.start_background(calculate)
            return {"id":task_id,"progress_async":bool(job)}
        with s.tx() as c:
            if path.startswith("/api/hotspots/review/"):

                from . import hotspots
                return hotspots.review(c,path.rsplit("/",1)[-1],data)
            if path == "/api/evaluation/seed":
                from . import evaluation
                return {"samples":evaluation.seed(c)}
            if path == "/api/evaluation/samples":
                from . import evaluation
                return evaluation.sample(c,data)
            if path.startswith("/api/evaluation/label/"):
                from . import evaluation
                return evaluation.label(c,path.rsplit("/",1)[-1],data)
            if path == "/api/governance/events/rebuild":
                from . import events
                events.rebuild(c,config(c))
                return {"saved":True}
            if path == "/api/governance/events/decision":
                from . import events
                events.decision(c,data.get("action"),data.get("left"),data.get("right"))
                events.rebuild(c, config(c))
                return {"saved":True}
            if path.startswith("/api/governance/records/"):
                from . import entities
                if path.endswith("/storyboard") and c.execute(
                        "SELECT 1 FROM tasks WHERE id=? AND json_extract(input,'$.workflow')='dashboard_production'",
                        (data.get("script_id"),)).fetchone():
                    raise ValueError("请在热点制作工作台保存分镜及其版本")
                return {"record":entities.record(c,path.rsplit("/",1)[-1],data)}
            if path=="/api/tasks":
                return {"id":jobs.create(c,data["kind"],data.get("input",{}),data.get("dependencies",[]))}
            if path=="/api/creation-pipeline":
                return jobs.creation_pipeline(c,data["input"],data.get("dependencies",[]))
            if path=="/api/pipeline":
                parent=jobs.create(c,"collect",data)
                trend=jobs.create(c,"trend",{},[parent])
                market=jobs.create(c,"market",{},[parent])
                topics=jobs.create(c,"topics",{},[trend,market])
                daily=jobs.create(c,"daily",{},[topics])
                return {"ids":[parent,trend,market,topics,daily]}
            if len(bits)==4 and bits[1]=="content" and bits[3]=="track":
                row=c.execute("select * from raw_content where id=?",(bits[2],)).fetchone()
                if not row:
                    raise LookupError()
                jobs.track(c,row,config(c))
                return {"tracked":True}
            if len(bits)==4 and bits[1]=="tasks":
                tid=bits[2]
                row=c.execute("select * from tasks where id=?",(tid,)).fetchone()
                if not row:
                    raise LookupError()
                if json.loads(row["input"]).get("workflow")=="dashboard_production":
                    raise ValueError("请在热点制作工作台操作，以保留审核与版本记录")
                if bits[3]=="review":
                    jobs.review(c,tid,catalog.flag(data["approve"]))
                    return {"saved":True}
                if bits[3]=="retry":
                    if c.execute("SELECT 1 FROM tasks WHERE id=? AND kind='fusion_director'",(tid,)).fetchone():
                        raise ValueError("编导调用必须从原创项目核对版本与预算后发起，不能通过通用任务重试")
                    return {"id":jobs.retry(c,tid)}
                if bits[3]=="draft":
                    if row["kind"] not in jobs.GEN or row["state"] in ("running","queued","success","rejected"):
                        raise ValueError("当前阶段不能编辑草稿")
                    inp=json.loads(row["input"])
                    jobs.generation_gate(c,inp["content_id"])
                    body=jobs.validate_draft(inp,data["draft"])
                    if body["source_url"]!=jobs.draft_context(c,inp)["url"]:
                        raise ValueError("请保留原始来源链接")
                    prev=json.loads(row["output"] or "{}")
                    if data.get("version")!=prev.get("version",0):
                        raise ValueError("草稿版本已变化，请刷新")
                    jobs.change(c,tid,"review","人工保存草稿",{"draft":body,"provider":"manual","version":prev.get("version",0)+1})
                    return {"saved":True}
        raise LookupError()

    def handle_request(self):
        try:
            self.dispatch()
        except PermissionError as e:
            self.send(403,{"error":str(e)})
        except (ValueError,TypeError,KeyError,sqlite3.IntegrityError) as e:
            self.send(400,{"error":str(e)[:200]})
        except LookupError:
            self.send(404,{"error":"记录或接口不存在"})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            self.send(500,{"error":"本地服务异常，请检查数据库及服务日志"})
    do_GET=do_POST=do_PUT=do_DELETE=handle_request
