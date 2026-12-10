"""Single-use work items for the Chrome profile selected by a dashboard administrator."""
import hashlib
import re
import secrets
import threading
import time
from pathlib import Path

from . import jobs

SCHEMA = """
CREATE TABLE IF NOT EXISTS reference_browser_choice(
 id INTEGER PRIMARY KEY CHECK(id=1),main_profile INTEGER NOT NULL CHECK(main_profile IN (0,1)));
INSERT OR IGNORE INTO reference_browser_choice VALUES(1,0);
CREATE TABLE IF NOT EXISTS reference_profile_binding(
 id INTEGER PRIMARY KEY CHECK(id=1), fingerprint TEXT NOT NULL CHECK(length(fingerprint)=64));

"""
_profiles={}
_lock=threading.Lock()


def selected(c):
    return bool(c.execute("SELECT main_profile FROM reference_browser_choice WHERE id=1").fetchone()[0])


def channel(directory):
    with _lock:
        key=Path(directory).resolve()
        if key not in _profiles:
            _profiles[key]=Channel()
        return _profiles[key]


class Channel:
    def __init__(self):
        self.signal=threading.Condition()
        self.client=None
        self.last=None
        self.pending=None
        self.result=None
        self.on_progress=None

    def online(self):
        return bool(self.client and self.last and (self.pending or time.monotonic()-self.last<45))

    def select(self, fingerprint):
        with self.signal:
            if self.pending:
                raise ValueError("请在本轮网页操作结束后切换浏览器")
            self.client=fingerprint
            self.last=None
            self.signal.notify_all()
            return {"primary":bool(fingerprint)}

    def _check(self, client):
        if not self.client or not isinstance(client,str) or not client.isascii() or not secrets.compare_digest(client,self.client):
            raise PermissionError("请在AI教培专用看板重新连接浏览器")

    def poll(self, client, timeout=15, *, preview=False, accept=None):
        with self.signal:
            self._check(client)
            self.last=time.monotonic()
            self.signal.wait_for(lambda:self.client!=client or self.pending and not self.pending["claimed"],timeout)
            self._check(client)
            self.last=time.monotonic()
            if not self.pending or self.pending["claimed"]:
                return {}
            # A tab that was closed or refreshed may still have an outstanding
            # long poll. Let a live extension confirm before consuming the job.
            if preview:
                return {"offer":self.pending["id"]}
            if accept is not None and accept!=self.pending["id"]:
                return {}
            self.pending["claimed"]=True
            return {"id":self.pending["id"],"job":self.pending["job"]}

    def reply(self, client, task, result):
        with self.signal:
            self._check(client)
            if (not self.pending or not self.pending["claimed"] or self.pending["id"]!=task or self.result is not None
                    or not isinstance(result,dict) or result.get("state") not in ("blocked","success","partial","failed")):
                raise ValueError("浏览器任务已过期或结果无效")
            self.result=result
            self.last=time.monotonic()
            self.signal.notify_all()
            return {"accepted":True}

    def progress(self, client, task, event):
        with self.signal:
            self._check(client)
            if (not self.pending or not self.pending['claimed'] or self.pending['id']!=task or self.result is not None
                    or self.pending['job'].get('action')!='watch' or not isinstance(event,dict)
                    or set(event)!={'type','current_sec','duration','frames'} or event.get('type')!='progress'):
                raise ValueError('浏览器进度任务已过期或无效')
            callback=self.on_progress
            self.last=time.monotonic()
        # Database writes must not hold the channel lock: profile selection takes
        # the database lock first. A late callback is harmless after watch finishes.
        if callback:callback(event)
        return {'accepted':True}

    def request(self, job, on_progress=None):
        with self.signal:
            if not self.online():
                raise jobs.Blocked("AI教培专用未连接，请在对应 Chrome 账号中打开本机看板")
            if self.pending:
                raise jobs.Blocked("AI教培专用正在观片或采集，请稍后再试")
            self.pending={"job":job,"id":secrets.token_hex(16),"claimed":False}
            self.on_progress=on_progress
            self.signal.notify_all()
            try:
                if not self.signal.wait_for(lambda:self.result is not None,job.get("max_seconds",0)+65):
                    self.last=None
                    raise jobs.Blocked("AI教培专用网页未按时返回，已保留原有数据")
                return self.result
            finally:
                self.pending=self.result=self.on_progress=None


def authorize(store,secret):
    """The extension proves profile possession without receiving a dashboard session."""
    if not isinstance(secret,str) or not re.fullmatch("[0-9a-f]{64}",secret):
        raise PermissionError("请先在指定 Chrome 账号配对")
    digest=hashlib.sha256(secret.encode("ascii")).hexdigest()
    link=channel(Path(store.path).parent)
    with store.connect() as c:
        row=c.execute("SELECT fingerprint FROM reference_profile_binding WHERE id=1").fetchone()
        if not row or not selected(c) or not secrets.compare_digest(row[0],digest):
            raise PermissionError("此 Chrome 账号尚未配对")
    with link.signal:
        if link.client is None:
            link.select(digest)
        link._check(digest)
    return digest


def handle(store,path,data,role):
    link=channel(Path(store.path).parent)
    if path=="browser" and role=="admin":
        fingerprint=data.get("fingerprint")
        if data.get("primary") is True:
            if set(data)!={"primary","fingerprint"} or not isinstance(fingerprint,str) or not re.fullmatch("[0-9a-f]{64}",fingerprint):
                raise ValueError("请使用 AI教培专用 窗口提供的配对指纹")
        elif data!={"primary":False} or type(data["primary"]) is not bool:
            raise ValueError("请选择已配对账号或独立窗口")
        with store.tx() as c:
            choice=link.select(fingerprint)
            c.execute("UPDATE reference_browser_choice SET main_profile=? WHERE id=1",(data["primary"],))
            c.execute("DELETE FROM reference_profile_binding WHERE id=1")
            if fingerprint:
                c.execute("INSERT INTO reference_profile_binding VALUES(1,?)",(fingerprint,))
            return choice
    if role!="browser":
        raise PermissionError("请在管理员看板绑定指定浏览器")
    if path=="next" and set(data)=={"client"}:
        return link.poll(data["client"])
    if path=="next" and set(data)=={"client","preview"} and data["preview"] is True:
        return link.poll(data["client"],preview=True)
    if path=="next" and set(data)=={"client","accept"} and isinstance(data["accept"],str) and re.fullmatch("[0-9a-f]{32}",data["accept"]):
        return link.poll(data["client"],0,accept=data["accept"])
    if path=="reply" and set(data)=={"client","id","result"}:
        return link.reply(data["client"],data["id"],data["result"])
    if path=='progress' and set(data)=={'client','id','progress'}:
        return link.progress(data['client'],data['id'],data['progress'])
    raise ValueError("浏览器请求无效")
