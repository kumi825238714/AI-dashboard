"""Manage per-work, administrator-approved visual analysis. Persist no frames or audio."""
import hashlib
import json
import math
import threading

from . import jobs, model, reference_analysis, reference_local, reference_sound
from .store import config, day, digest, pack, stamp, uid

SCHEMA = """
CREATE TABLE IF NOT EXISTS reference_watch(
 id TEXT PRIMARY KEY,content TEXT NOT NULL REFERENCES raw_content(id),
 snapshot_id INTEGER NOT NULL REFERENCES metric_snapshot(id),provider TEXT NOT NULL,model TEXT NOT NULL,
 started_at REAL NOT NULL,updated_at REAL NOT NULL,state TEXT NOT NULL,message TEXT NOT NULL,
 approved INTEGER NOT NULL,identity TEXT NOT NULL,duration REAL,frame_count INTEGER,
 frame_digest TEXT,calls INTEGER NOT NULL DEFAULT 0,expected INTEGER,report TEXT,
 progress_pct INTEGER NOT NULL DEFAULT 5,current_sec REAL,stage_key TEXT NOT NULL DEFAULT 'prepare',
 stage_started_at REAL,sampling_step REAL NOT NULL DEFAULT 1);
CREATE INDEX IF NOT EXISTS reference_watch_lookup ON reference_watch(content,snapshot_id,started_at DESC);
CREATE UNIQUE INDEX IF NOT EXISTS reference_watch_active ON reference_watch((1))
 WHERE state IN ('watching','analyzing');
CREATE TABLE IF NOT EXISTS reference_vision_policy(
 id INTEGER PRIMARY KEY CHECK(id=1), max_calls INTEGER NOT NULL CHECK(max_calls BETWEEN 1 AND 50),
 max_seconds INTEGER NOT NULL CHECK(max_seconds BETWEEN 1 AND 1800),
 reserve_usd_per_call REAL NOT NULL CHECK(reserve_usd_per_call>0));
INSERT OR IGNORE INTO reference_vision_policy VALUES(1,16,600,0.12);
CREATE TABLE IF NOT EXISTS reference_vision_call(
 watch TEXT NOT NULL REFERENCES reference_watch(id), seq INTEGER NOT NULL,
 task TEXT NOT NULL REFERENCES tasks(id), PRIMARY KEY(watch,seq));
"""
LEASE = 25*60
STEP = 1
VERSION = "visual-timeline-v1"


def migrate(c):
    columns={r['name'] for r in c.execute('PRAGMA table_info(reference_watch)')}
    for name,definition in (('progress_pct','INTEGER NOT NULL DEFAULT 5'),('current_sec','REAL'),
                            ('stage_key',"TEXT NOT NULL DEFAULT 'prepare'"),('stage_started_at','REAL'),
                            ('sampling_step','REAL NOT NULL DEFAULT 1')):
        if name not in columns:
            c.execute(f'ALTER TABLE reference_watch ADD COLUMN {name} {definition}')
    c.execute("""UPDATE reference_vision_policy SET max_calls=16,max_seconds=600
        WHERE max_calls=12 AND max_seconds=180 AND reserve_usd_per_call=0.12""")
    c.execute("UPDATE reference_watch SET progress_pct=100,stage_key='complete' WHERE state='success'")


def progress(store, watch, event):
    """Untrusted browser ticks affect presentation only; final frame validation is unchanged."""
    if not isinstance(event,dict):
        return
    current,duration,frames=(event.get(k) for k in ('current_sec','duration','frames'))
    if (any(type(n) not in (int,float) or not math.isfinite(n) for n in (current,duration))
            or not 0<=current<=duration or duration<=0 or type(frames) is not int or not 0<=frames<=4096):
        return
    with store.tx() as c:
        row=c.execute("SELECT * FROM reference_watch WHERE id=? AND state='watching'",(watch,)).fetchone()
        if not row or duration>limits(c,row['provider'])['max_seconds'] or current<(row['current_sec'] or 0) or frames<(row['frame_count'] or 0):
            return
        now=stamp()
        message=f"正在静音观看并采样 · 已播放 {current:.1f} 秒 / 共 {duration:g} 秒（已采样 {frames} 帧）"
        # Local stage labels are selected by the in-process decoder, never rendered HTML.
        if event.get('operation')=='decode':
            message=f"FFmpeg 解码抽帧中 · {current:.1f} / {duration:g} 秒（已采样 {frames} 帧）"
        elif event.get('operation')=='listen':
            message=f"全片 {frames} 帧已提取 · 本机 Swift 声音分类中"
        pct=min(62,12+round(50*current/duration))
        if event.get('operation')=='listen':pct=61
        # The first browser heartbeat arrives after playback has already begun.
        # Local decoding emits an initial zero tick; it must use measured decode speed.
        stage_start=now-current if event.get('operation') not in ('decode','listen') else now
        c.execute("""UPDATE reference_watch SET progress_pct=max(progress_pct,?),current_sec=?,duration=?,frame_count=?,
            stage_started_at=CASE WHEN stage_key='sampling' THEN stage_started_at ELSE ? END,
            stage_key='sampling',updated_at=?,message=? WHERE id=?""",
            (pct,current,duration,frames,stage_start,now,message,watch))


def limits(c,provider=None):
    prefs=dict(c.execute("SELECT max_calls,max_seconds,reserve_usd_per_call FROM reference_vision_policy WHERE id=1").fetchone())
    cfg=config(c)
    current=day()
    used=c.execute("SELECT count FROM usage WHERE day=? AND kind='model_attempt'",(current,)).fetchone()
    spent=c.execute("SELECT coalesce(sum(coalesce(actual_usd,reserved_usd)),0) FROM cost_ledger WHERE day=?",(current,)).fetchone()[0]
    remaining=min(cfg["daily_model_calls"]-(used[0] if used else 0),
                  math.floor((cfg["daily_model_usd"]-spent+1e-9)/prefs["reserve_usd_per_call"]))
    calls_left=max(0,cfg["daily_model_calls"]-(used[0] if used else 0))
    return dict(prefs,step=STEP,long_step=2,adaptive_after_seconds=180,daily_limit=cfg["daily_model_calls"],codex_remaining=calls_left,
                remaining=calls_left if provider=="codex" else max(0,remaining))


def providers(c):
    from . import reference_vision
    return reference_vision.providers(credentials=reference_local.credentials(c))


def _latest(c, cid, sid):
    return c.execute("""SELECT * FROM reference_watch WHERE content=? AND snapshot_id=?
                        ORDER BY started_at DESC,rowid DESC LIMIT 1""",(cid,sid)).fetchone()


def analysis(c, cid):
    row,_=reference_analysis._load(c,cid)
    result={k:row[k] for k in ("content_id","snapshot_id","original_url","observed_at")}
    item=_latest(c,cid,row["snapshot_id"])
    view=dict(state="idle",message="尚未完成全片视觉分析",calls=0,segments=[],locked=False,
              progress_pct=0,current_sec=None,stage_key='prepare',elapsed_sec=0,eta_sec=None)
    dims=[]
    if item:
        view.update({k:item[k] for k in ("id","state","message","provider","model","duration","frame_count",
                                         "calls","expected","started_at","updated_at","progress_pct","current_sec","stage_key","sampling_step")})
        active=item['state'] in ('watching','analyzing')
        now=stamp() if active else item['updated_at']
        view['elapsed_sec']=max(0,round(now-item['started_at']))
        stage_elapsed=max(0,now-(item['stage_started_at'] or item['started_at']))
        if active and item['stage_key']=='sampling' and item['duration'] and item['current_sec'] and item['current_sec']<item['duration'] and stage_elapsed>0:
            view['eta_sec']=max(1,round(stage_elapsed*(item['duration']-item['current_sec'])/item['current_sec']))
        elif active and item['stage_key']=='inference' and item['calls']>1:
            view['eta_sec']=max(1,round(stage_elapsed/(item['calls']-1)*max(1,(item['expected'] or 1)-item['calls']+1)))
        elif item['state']=='success':
            view.update(progress_pct=100,stage_key='complete',eta_sec=0)
        view["locked"]=bool(item["calls"]) and (item["provider"]!="codex" or item["state"]=="success")
        if item["state"]=="success":
            report=json.loads(item["report"])
            dims=reference_sound.dimensions(c,cid,report)
            view["annotations"]=report.get("annotations",{})
            if "local_sound" in report:
                view["local_sound"]=report["local_sound"]
            if "local_sound_notice" in report:
                view["local_sound_notice"]=report["local_sound_notice"]
            view.update(summary=report["summary"],segments=report["segments"],usage=report.get("usage",{}),frame_digest=item["frame_digest"])
    return dict(result,version=VERSION,vision=view,dimensions=dims)


def _finish(c, item, state, message, report=None):
    # A call with uncertain billing remains reserved, even on a malformed response.
    c.execute("""UPDATE reference_watch SET state=?,updated_at=?,message=?,report=?,
                 progress_pct=CASE WHEN ?='success' THEN 100 ELSE progress_pct END,
                 stage_key=CASE WHEN ?='success' THEN 'complete' ELSE stage_key END
                 WHERE id=? AND state IN ('watching','analyzing')""",
              (state,stamp(),message,pack(report) if report is not None else None,state,state,item))
    for record in c.execute("SELECT task FROM reference_vision_call WHERE watch=?",(item,)):
        c.execute("UPDATE cost_ledger SET state='unconfirmed' WHERE task=? AND state='reserved'",(record[0],))
        jobs.change(c,record[0],"success" if state=="success" else "failed",message,dict(watch=item,message=message))


def recover(c):
    active=c.execute("""SELECT id FROM reference_watch WHERE state IN ('watching','analyzing')
                        AND updated_at<?""",(stamp()-LEASE,)).fetchall()
    for row in active:
        _finish(c,row["id"],"failed","上次观片或模型请求已中断。已提交的调用不自动重试，请核对账单。")


def _charge(store, watch):
    with store.tx() as c:
        row=c.execute("SELECT * FROM reference_watch WHERE id=? AND state='analyzing'",(watch,)).fetchone()
        if not row or row["calls"]>=min(row["approved"],row["expected"]):
            raise jobs.Blocked("已达到当前视频的审批请求次数")
        policy=limits(c,row["provider"])
        if policy["remaining"]<1:
            raise jobs.Blocked("今日模型次数或费用预留不足，已停止")
        seq=row["calls"]+1
        task,now,today=uid(),stamp(),day()
        spec=dict(watch=watch,provider=row["provider"],model=row["model"],snapshot_id=row["snapshot_id"],number=seq)
        c.execute("""INSERT INTO tasks(id,kind,state,input,created,due,started,dedup)
                     VALUES(?,'reference_vision','running',?,?,?,?,?)""",
                  (task,pack(spec),now,now,now,"vision:"+watch+":"+str(seq)))
        c.execute("INSERT INTO reference_vision_call VALUES(?,?,?)",(watch,seq,task))
        if row["provider"]=="codex":
            c.execute("INSERT INTO cost_ledger(task,day,reserved_usd,actual_usd,state,provider) VALUES(?,?,0,0,'subscription','codex')",
                      (task,today))
        else:
            c.execute("INSERT INTO cost_ledger(task,day,reserved_usd,state,provider) VALUES(?,?,?,'reserved',?)",
                      (task,today,policy["reserve_usd_per_call"],row["provider"]))
        c.execute("""INSERT INTO usage VALUES(?,'model_attempt',1)
                     ON CONFLICT(day,kind) DO UPDATE SET count=count+1""",(today,))
        c.execute("UPDATE reference_watch SET updated_at=?,calls=?,progress_pct=?,stage_key='inference',message=? WHERE id=?",
                  (now,seq,62+round(30*(seq-.5)/max(1,row['expected'])),
                   f"已看完（共 {row['frame_count']} 帧），正在进行七维视觉推理 · 第 {seq}/{row['expected']} 批请求",watch))


def _work(store, watch, platform, url, expected_seconds, policy, keys, send, transport, local_file=False):
    from . import reference_vision
    try:
        page=(send or reference_local.request)(store,action="watch",platform=platform,url=url,
                                               step=STEP,max_seconds=policy["max_seconds"],on_progress=lambda event:progress(store,watch,event))
        if page.get("state")!="success":
            raise jobs.Blocked(reference_local._message(page.get("message")) or "没有完整看完视频，未提交模型")
        duration,frames=page["duration"],page["frames"]
        if (type(duration) not in (int,float) or not 0<duration<=policy["max_seconds"]
                or not isinstance(frames,list) or len(frames)>policy["max_seconds"]*4+20):
            raise jobs.Blocked("作品时长或采样超出本次允许范围，未提交模型")
        if type(expected_seconds) in (int,float) and expected_seconds>0 and abs(duration-expected_seconds)>1.5:
            raise jobs.Blocked("网页视频时长和作品快照不一致，未提交模型")
        step=reference_vision.sampling_step(duration)
        expected=reference_vision.estimate_calls(duration,frames,step=step)
        checksum=hashlib.sha256()
        for frame in frames:
            checksum.update(pack([frame["at"],frame["jpeg"]]).encode())
        with store.tx() as c:
            row=c.execute("SELECT * FROM reference_watch WHERE id=? AND state='watching'",(watch,)).fetchone()
            if not row:
                return
            live,_=reference_analysis._load(c,row["content"])
            if live["snapshot_id"]!=row["snapshot_id"]:
                raise jobs.Blocked("观片期间视频快照已更新，请重新核对后再提交")
            if expected>min(row["approved"],limits(c,row["provider"])["remaining"]):
                raise jobs.Blocked(f"完整分析需要 {expected} 次请求，超过本次授权或今日剩余额度。未调用模型。")
            c.execute("""UPDATE reference_watch SET duration=?,frame_count=?,frame_digest=?,expected=?,
                         state='analyzing',updated_at=?,stage_started_at=?,stage_key='inference',
                         progress_pct=62,current_sec=?,sampling_step=?,message='已看完，正在准备视觉分析' WHERE id=?""",
                      (duration,len(frames),checksum.hexdigest(),expected,stamp(),stamp(),duration,step,watch))
            # Pixel measurements are deterministic and independent of the model call.
            # A damaged JPEG or unavailable decoder must not interrupt visual analysis.
            from . import reference_quant
            try:
                reference_quant.record_from_frames(c,row['content'],row['snapshot_id'],duration,frames,
                                                   source_kind='authorized_file' if local_file else 'watch')
            except ValueError:
                pass
        opts=dict(step=step,before_call=lambda:_charge(store,watch),credentials=keys)
        if transport is not None:
            opts["transport"]=transport
        report=reference_vision.analyze(row["provider"],duration,frames,**opts)
        report["annotations"]=reference_sound.summarize(page.get("annotations"),duration)
        # Only the in-process file decoder can supply local sound evidence. A
        # browser/extension reply must never impersonate the offline classifier.
        if local_file:
            for field in ('local_sound','sound_identity','local_sound_notice'):
                if field in page:
                    report[field] = page[field]
        with store.tx() as c:
            current=c.execute("SELECT * FROM reference_watch WHERE id=?",(watch,)).fetchone()
            if current["state"]!="analyzing":
                return
            if current["calls"]!=expected or not report.get("segments") or len(report["dimensions"])!=7:
                raise ValueError("分析分段或证据不完整")
            _finish(c,watch,"success",f"{'已在本机解码完整原件' if local_file else '已从片头连续观看至片尾'}，分析了 {len(frames)} 帧无声画面。",report)
    except Exception as exc:
        with store.tx() as c:
            row=c.execute("SELECT calls,state,provider FROM reference_watch WHERE id=?",(watch,)).fetchone()
            if not row or row["state"] not in ("watching","analyzing"):
                return
            if row["calls"] and row["provider"]=="codex":
                message=str(exc) if isinstance(exc,model.Unavailable) else "本机 Codex 未返回完整有效的逐帧证据，可手动重试。"
                _finish(c,watch,"partial",message)
            elif row["calls"]:
                _finish(c,watch,"partial","未取得全部有效分段，未生成完整拆解。已发出模型请求，请核对账单，禁止自动重试。")
            elif isinstance(exc,jobs.Blocked):
                _finish(c,watch,"blocked",str(exc)[:200])
            elif isinstance(exc,model.Unavailable):
                _finish(c,watch,"blocked","模型配置不可用，请检查服务端密钥和模型设置。")
            else:
                _finish(c,watch,"failed","无法确认视频起止、帧间连续性或有效画面，未提交模型。")


def start(store, data, *, background=True, send=None, transport=None, local_file=False):
    if set(data)!={"content_id","snapshot_id","provider","authorized","approve_calls"} or data.get("authorized") is not True:
        raise ValueError("请确认有权将本条视频的无声画面交给指定模型分析，并批准本次调用")
    cid,sid,provider,approved=(data[k] for k in ("content_id","snapshot_id","provider","approve_calls"))
    if not isinstance(cid,str) or type(sid) is not int or provider not in ("codex","kimi","deepseek"):
        raise ValueError("请选择正确的视频、快照与视觉模型")
    with store.tx() as c:
        recover(c)
        source,_=reference_analysis._load(c,cid)
        if source["snapshot_id"]!=sid:
            raise ValueError("视频快照已更新，请刷新并重新确认")
        old=_latest(c,cid,sid)
        if old and (old["state"] in ("watching","analyzing","success") or old["calls"] and old["provider"]!="codex"):
            if old["provider"]!=provider:
                raise ValueError("此快照已有模型任务，请先核对原任务")
            return analysis(c,cid)
        if c.execute("SELECT 1 FROM reference_watch WHERE state IN ('watching','analyzing')").fetchone():
            raise ValueError("已在观看或分析其他视频，请稍后再试")
        policy=limits(c,provider)
        if type(approved) is not int or not 1<=approved<=policy["max_calls"]:
            raise ValueError("请输入有效的单片请求次数上限")
        if not policy["remaining"]:
            raise ValueError("今日模型次数或预算已用尽")
        selected=next((p for p in providers(c) if p["id"]==provider and p["configured"]),None)
        if not selected:
            raise ValueError("请先在本机使用 ChatGPT 账号登录 Codex" if provider=="codex" else "当前视觉模型尚未配置服务端 API 密钥")
        keys=reference_local.credentials(c)
        expected=source["body"].get("duration_seconds")
        if type(expected) in (int,float) and expected>policy["max_seconds"]:
            raise ValueError(f"视频超过本机 {policy['max_seconds']} 秒上限，不能只分析前一段")
        hit=c.execute("SELECT original_url FROM reference_hit WHERE content=? ORDER BY run_id DESC LIMIT 1",(cid,)).fetchone()
        url=hit[0] if hit else source["original_url"]
        if not local_file and not reference_local._url(source["platform"],url):
            raise ValueError("请通过平台搜索获取可核验的作品页")
        watch,now=uid(),stamp()
        identity=digest([cid,sid,provider,selected["model"],STEP,VERSION])
        c.execute("""INSERT INTO reference_watch(id,content,snapshot_id,provider,model,started_at,updated_at,state,
                     message,approved,identity) VALUES(?,?,?,?,?,?,?,'watching',?,?,?)""",
                  (watch,cid,sid,provider,selected["model"],now,now,"正在本机解码原件并核对全片覆盖" if local_file else "正从片头静音观看，结束后核对全片覆盖",approved,identity))
        c.execute('UPDATE reference_watch SET duration=?,stage_started_at=? WHERE id=?',
                  (expected if type(expected) in (int,float) and expected>0 else None,now,watch))
        first=analysis(c,cid)
    args=store,watch,source["platform"],url,expected,policy,keys,send,transport,local_file
    if background:
        threading.Thread(target=_work,args=args,name="reference-watch",daemon=True).start()
        return first
    _work(*args)
    with store.connect() as c:
        return analysis(c,cid)
