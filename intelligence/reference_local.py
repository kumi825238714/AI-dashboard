"""Private loopback dashboard bridge to a persistent, separate Chrome profile."""
import atexit
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from urllib.parse import urlsplit

from .runtime_paths import node_binary as _node
from . import ai_scope, hotspot_video, jobs, reference_search, reference_primary
from .store import config, pack, reserve, stamp, uid

PLATFORMS = ai_scope.PLATFORM_NAMES
HOSTS = {"douyin":{"www.douyin.com","douyin.com"}, "xiaohongshu":{"www.xiaohongshu.com","xiaohongshu.com"},
         "bilibili":{"www.bilibili.com","search.bilibili.com","bilibili.com"}}
SCHEMA = """
CREATE TABLE IF NOT EXISTS reference_page(
 run_id INTEGER NOT NULL REFERENCES reference_run(id),platform TEXT NOT NULL,at REAL NOT NULL,
 state TEXT NOT NULL,message TEXT NOT NULL,task TEXT REFERENCES tasks(id),count INTEGER NOT NULL,
 PRIMARY KEY(run_id,platform));
CREATE TABLE IF NOT EXISTS reference_hit(
 run_id INTEGER NOT NULL,platform TEXT NOT NULL,content TEXT NOT NULL REFERENCES raw_content(id),
 position INTEGER NOT NULL,original_url TEXT NOT NULL,
 PRIMARY KEY(run_id,platform,content),FOREIGN KEY(run_id,platform) REFERENCES reference_page(run_id,platform));
CREATE INDEX IF NOT EXISTS reference_by_work ON reference_hit(content,run_id);
"""
SCHEMA += reference_primary.SCHEMA
SCRIPT = Path(__file__).with_name("reference_browser.mjs")
_bridges = {}
_guard = threading.Lock()



PROFILE_NAME = "内容采集"


def profile_directory():
    state = Path(os.environ.get("REFERENCE_CHROME_LOCAL_STATE",
                                Path.home() / "Library/Application Support/Google/Chrome/Local State"))
    try:
        cache = json.loads(state.read_text(encoding="utf-8"))["profile"]["info_cache"]
        if not isinstance(cache, dict):
            return None
        matches = [key for key, info in cache.items()
                   if isinstance(info, dict) and info.get("name") == PROFILE_NAME]
        if len(matches) == 1 and re.fullmatch(r"Default|Profile [0-9]{1,4}", matches[0]):
            if stat.S_ISDIR((state.parent / matches[0]).lstat().st_mode):
                return matches[0]
    except (KeyError, OSError, TypeError, ValueError):
        pass
    return None


def open_profile(port):
    directory = profile_directory()
    if not directory:
        raise ValueError("未找到「内容采集」Chrome 个人资料，请检查本机 Chrome 设置")
    if sys.platform != "darwin":
        raise ValueError("仅支持在 macOS 上打开本机 Chrome 窗口")
    # LaunchServices needs -n to pass startup arguments when Chrome is already running.
    try:
        subprocess.run(["/usr/bin/open", "-n", "-a", "Google Chrome", "--args",
                        f"--profile-directory={directory}", f"http://127.0.0.1:{port}/#videoSearch"],
                       check=True, timeout=10, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("无法打开「内容采集」窗口，请检查 Google Chrome 是否已安装") from exc
    return {"message": "已请求在「内容采集」窗口打开本机看板"}


def root(c):
    return Path(c.execute("PRAGMA database_list").fetchone()[2]).parent


def credentials(c):
    path = root(c)/"reference-models.json"
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "r") as f:
            meta = os.fstat(f.fileno())
            if not stat.S_ISREG(meta.st_mode) or meta.st_uid!=os.getuid() or meta.st_mode & 0o077:
                raise ValueError("请检查本机密钥文件所有者和权限，应仅当前用户可读写")
            result = json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise ValueError("本机模型密钥文件无法安全读取，请检查所有者、格式和 0600 权限") from exc
    if not isinstance(result,dict) or set(result)-{"kimi","deepseek"} or not all(isinstance(v,str) for v in result.values()):
        raise ValueError("本机模型密钥配置无效")
    return result


def credential(c, data):
    if set(data)!={"provider","key"} or data["provider"] not in ("kimi","deepseek"):
        raise ValueError("请选择 Kimi 或 DeepSeek")
    provider, key = data["provider"], data["key"]
    if not isinstance(key,str) or key and not re.fullmatch(r"[!-~]{8,512}",key):
        raise ValueError("请检查 API 密钥格式")
    values = credentials(c)
    if key:
        values[provider] = key
    else:
        values.pop(provider,None)
    home = root(c)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w",prefix=".ref-credentials-",dir=home,delete=False) as f:
            temporary = Path(f.name)
            os.fchmod(f.fileno(),0o600)
            f.write(pack(values))
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary,home/"reference-models.json")
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)


class Bridge:
    def __init__(self, directory):
        self.directory = directory
        self.lock = threading.Lock()
        self.process = None

    def close(self):
        child, self.process = self.process, None
        if not child:
            return
        try:
            child.stdin.close()
            child.wait(timeout=4)
        except (OSError,subprocess.TimeoutExpired):
            child.kill()
            child.wait()
        finally:
            child.stdout.close()

    def request(self, command, on_progress=None):
        if not self.lock.acquire(timeout=3):
            raise jobs.Blocked("专用 Chrome 正在执行其他搜集或观片，请稍后重试")
        try:
            if not _node() or not SCRIPT.is_file():
                raise jobs.Blocked("缺少本机浏览器连接程序或 Node.js")
            if not self.process or self.process.poll() is not None:
                self.close()
                profile = self.directory/"reference-chrome"
                if profile.is_symlink():
                    raise jobs.Blocked("专用浏览器配置目录不允许使用符号链接")
                profile.mkdir(mode=0o700,exist_ok=True)
                profile.chmod(0o700)
                # The browser subprocess needs no model keys or dashboard credentials.
                env = {k:os.environ[k] for k in ("HOME","PATH","LANG","USER","TMPDIR","DISPLAY","CHROME_BIN",
                       "XDG_RUNTIME_DIR","LC_ALL","DBUS_SESSION_BUS_ADDRESS") if k in os.environ}
                self.process = subprocess.Popen([_node(),str(SCRIPT),"--profile",str(profile)],
                    stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,env=env)
            proc = self.process
            timeout = command.get("max_seconds",0)+80
            timer = threading.Timer(timeout,proc.kill)
            timer.daemon = True
            timer.start()
            try:
                proc.stdin.write((pack(command)+"\n").encode())
                proc.stdin.flush()
                while True:
                    result = proc.stdout.readline(48*1024*1024)
                    if not result.endswith(b"\n"):
                        raise ValueError()
                    data = json.loads(result)
                    if isinstance(data,dict) and data.get('type')=='progress':
                        if on_progress:on_progress(data)
                        continue
                    if not isinstance(data,dict) or data.get("state") not in ("success","partial","failed","blocked"):
                        raise ValueError()
                    return data
            finally:
                timer.cancel()
        except (OSError,ValueError,subprocess.SubprocessError) as exc:
            self.close()
            raise jobs.Blocked("未能连接本机 Chrome，请确认已安装浏览器并关闭冲突的专用窗口") from exc
        finally:
            self.lock.release()


def request(store, on_progress=None, **command):
    home = Path(store.path).parent
    with store.connect() as c:
        main = reference_primary.selected(c)
    if main:
        return reference_primary.channel(home).request(command,on_progress=on_progress)
    with _guard:
        if home not in _bridges:
            _bridges[home]=Bridge(home)
    return _bridges[home].request(command,on_progress=on_progress)


@atexit.register
def shutdown():
    for bridge in list(_bridges.values()):
        bridge.close()


def _message(value):
    text = value if isinstance(value,str) else ""
    return re.sub(r"https?://\S+|(?i:xsec_token)=\S+","[网页地址]",text)[:180]


def open_page(store, platform):
    if platform not in tuple(PLATFORMS):
        raise ValueError("请选择抖音、小红书或哔哩哔哩")
    try:
        result = request(store,action="open",platform=platform)
        return {"state":result["state"],"message":_message(result.get("message"))}
    except jobs.Blocked as exc:
        return {"state":"blocked","message":str(exc)}


def status(c):
    platforms=[]
    for pid,label in PLATFORMS.items():
        last = c.execute("SELECT state,message,at,count FROM reference_page WHERE platform=? ORDER BY run_id DESC LIMIT 1",(pid,)).fetchone()
        platforms.append(dict(id=pid,label=label,**(dict(last) if last else
                         dict(state="idle",message="尚未网页搜集，请先在专用 Chrome 窗口登录"))))
    profile = {"profile_name": PROFILE_NAME, "profile_installed": profile_directory() is not None}
    if reference_primary.selected(c):
        connected=reference_primary.channel(root(c)).online()
        return {**profile,"primary":True,"available":connected,"platforms":platforms,
                "message":"当前使用内容采集，请保持本机看板标签页打开" if connected else "请在内容采集窗口连接扩展，断开时不会切换其他账号"}
    available=bool(_node() and SCRIPT.is_file())
    return {**profile,"available":available,"message":"首次使用请在看板专用 Chrome 登录各平台，后续复用登录状态" if available else
            "本机需要 Node.js 和 Chrome","platforms":platforms}


def _url(platform, value):
    try:
        url = urlsplit(value)
        return (isinstance(value,str) and len(value)<=4096 and url.scheme=="https"
                and url.netloc in HOSTS[platform] and not re.search(r"[\s\x00-\x1f\\]",value))
    except (ValueError,TypeError,AttributeError):
        return False


def _record(platform, item):
    if not isinstance(item,dict):
        return None
    ext = item.get("external_id")
    href = item.get("original_url")
    if not ai_scope.social_url(platform,ext,"video") or not _url(platform,href):
        return None
    if hotspot_video.permalink(platform,ext,{"original_url":href}) != href:
        return None
    title = item.get("title")
    if not isinstance(title,str) or not title.strip():
        return None
    author = item.get("author")
    seconds = item.get("duration_seconds")
    metrics = item.get("metrics") if isinstance(item.get("metrics"),dict) else {}
    exact = {k:v if type(v) is int and 0<=v<=2**53-1 else None
             for k in hotspot_video.COUNTERS for v in [metrics.get(k)]}
    published = reference_search._timestamp(item)
    record = dict(external_id=ext,content_type="video",title=" ".join(title.split())[:500],
                  original_url=href,url=href,url_kind="original",source_url=href,
                  author=author.strip()[:120] if isinstance(author,str) else None,
                  cover=hotspot_video._cover(item.get("cover")),metrics=exact,
                  published_at=item.get("published_at") if published and 0<published<=stamp() else None,
                  duration_seconds=seconds if type(seconds) in (int,float) and 0<seconds<=86400 else None)
    return dict(record,raw=record,analysis={"basis":"本机 Chrome 搜索页可见视频卡片"})


def collect(store, run, platform, term, send=None):
    label=PLATFORMS[platform]
    try:
        if send is None:
            reserve(store,"request","daily_requests")
        result = (send or request)(store,action="search",platform=platform,query=term,limit=20)
        state = result["state"]
        if state not in ("success","partial","failed","blocked"):
            raise ValueError()
        message = _message(result.get("message"))
        source = result.get("source_url")
        if not _url(platform,source):
            if state in ("success","partial"):
                state,message="failed","搜索页来源无法核实"
            source=None
        items = {}
        if state in ("success","partial"):
            for raw in result.get("items",[])[:100]:
                item = _record(platform,raw)
                if item:
                    items.setdefault(item["external_id"],item)
                if len(items)>=20:
                    break
            if not items:
                state,message = "partial","未发现可核验的视频卡片，请检查登录、搜索词或网页限制"
    except jobs.Blocked as exc:
        state,message,source,items="blocked",str(exc),None,{}
    except Exception as exc:
        state,message,source,items="failed","网页搜索失败（"+type(exc).__name__+"）",None,{}
    with store.tx() as c:
        if not c.execute("SELECT 1 FROM reference_run WHERE id=? AND state='running'",(run,)).fetchone():
            raise jobs.Blocked("此轮搜集已结束")
        now,task=stamp(),uid()
        params={"platform":platform,"scope":"browser","query":term,"run":run}
        c.execute("""INSERT INTO tasks(id,kind,state,input,created,due,started) VALUES(?,'reference_page','running',?,?,?,?)""",
                  (task,pack(params),now,now,now))
        # DOM snippets can be sparser than the platform snapshots. Do not erase
        # precise historical counters or invalidate an analysis on every search.
        new = [v for ext,v in items.items() if not c.execute(
            "SELECT 1 FROM raw_content WHERE platform=? AND external_id=?",(platform,ext)).fetchone()]
        evidence={"status":state,"message":message,"source_url":source,"items":new,
                  "response":{"method":"browser_dom","cards":[v["raw"] for v in items.values()]}}
        state,output=jobs.record_collection(c,task,params,evidence,config(c))
        count=len(items)
        if count:
            message=f"找到 {count} 条，新增 {output['snapshots_added']} 条"+("。"+message if state=="partial" and message else "")
        jobs.change(c,task,state,message,dict(output,message=message,matched=count))
        c.execute("INSERT INTO reference_page VALUES(?,?,?,?,?,?,?)",(run,platform,now,state,message,task,count))
        for pos,(ext,item) in enumerate(items.items(),1):
            c.execute("""INSERT INTO reference_hit SELECT ?,platform,id,?,? FROM raw_content
                         WHERE platform=? AND external_id=? AND json_extract(body,'$.content_type')='video'""",
                      (run,pos,item["original_url"],platform,ext))
    return dict(state=state,message=label+" "+message,count=count,task=task)
