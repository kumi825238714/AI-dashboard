"""Speech-only PCM analysis and separate, metadata-only track usage research."""
from . import operation_progress as progress
import base64
import binascii
import io
import json
import math
import struct
import wave
from collections import defaultdict

from .ops_common import number, text, paged
from .store import digest, pack, stamp

SCHEMA = """
CREATE TABLE IF NOT EXISTS ops_audio_observation(
 id TEXT PRIMARY KEY, content_id TEXT NOT NULL REFERENCES raw_content(id),
 kind TEXT NOT NULL, source TEXT NOT NULL, result TEXT NOT NULL, created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ops_audio_lookup ON ops_audio_observation(kind,content_id,created_at);
"""
MAX_BYTES=5*1024*1024


TRACK_FIELDS = ("user_count", "hotness", "mood", "applicable_scenes", "license_scope")
VOICE_FIELDS = ("characters_per_minute", "timbre", "mood", "pause_intervals", "pause_seconds")


def measure_voice(encoded):
    if not isinstance(encoded,str) or not 1<=len(encoded)<=4*((MAX_BYTES+2)//3):
        raise ValueError("请提供 5 MB 以内的独立人声 WAV")
    try:
        raw=base64.b64decode(encoded,validate=True)
        with wave.open(io.BytesIO(raw),"rb") as w:
            hz,n=w.getframerate(),w.getnframes()
            if not (w.getnchannels()==1 and w.getsampwidth()==2 and 8000<=hz<=96000 and hz//10<=n<=120*hz):
                raise ValueError("仅支持单声道 16 位 PCM WAV，0.1 至 120 秒，采样率 8–96 kHz")
            samples=w.readframes(n)
            if len(samples)!=2*n or len(raw)>MAX_BYTES:
                raise ValueError("音频不完整或过大")
    except (EOFError,wave.Error,binascii.Error,struct.error,OverflowError):
        raise ValueError("无法识别 WAV 文件") from None
    squares=clipped=peak=quiet=0
    width=hz//10
    for index in range(0,n,width):
        part=samples[2*index:2*(index+width)]
        count=len(part)//2
        ss=0
        for (sample,) in struct.iter_unpack("<h",part):
            ss+=sample*sample
            peak=max(peak,abs(sample))
            clipped+=sample in (-32768,32767)
        if ss < count*(32768*0.01)**2:
            quiet+=count
        squares+=ss
        progress.advance(1, 30+55*min(n,index+width)/n, unit_current=min(n,index+width), unit_total=n, unit_label="采样点")
    def db(power):
        return round(10*math.log10(power/32768**2),2) if power else None
    return {"duration":round(n/hz,3),"peak_dbfs":db(peak**2),"rms_dbfs":db(squares/n),
            "quiet_pct":round(100*quiet/n,2),"clipped":clipped,"hz":hz}


def _optional(value, label, limit=120):
    if value is None or isinstance(value,str) and not value.strip():
        return None
    return text(value,label,limit)


def _decimal(value, label, high=10**12):
    if value in ("", None):
        return None
    if type(value) in (int,float,str) and len(str(value))<=32:
        try:
            result=float(value)
        except ValueError:
            pass
        else:
            if math.isfinite(result) and 0<=result<=high:
                return result
    raise ValueError(f"{label}须为 0 到 {high:g} 之间的数值")


def _annotation(data):
    duration=_decimal(data.get("duration"),"核对片段时长",86400)
    if not duration:
        raise ValueError("请填写正数的核对片段时长（秒）")
    result=dict(mode="manual",duration=duration,
                characters_per_minute=_decimal(data.get("characters_per_minute"),"语速",10000),
                timbre=_optional(data.get("timbre"),"音色",120),
                mood=_optional(data.get("mood"),"情绪",60),
                pause_seconds=_decimal(data.get("pause_seconds"),"停顿总时长",duration),
                pause_intervals=None)
    intervals=data.get("pause_intervals")
    if intervals is not None:
        if not isinstance(intervals,list) or len(intervals)>1000:
            raise ValueError("请按时间顺序登记不超过 1000 个停顿区间")
        parsed=[]
        last=0
        for part in intervals:
            if not isinstance(part,dict) or set(part)!={"start_sec","end_sec"}:
                raise ValueError("停顿区间须有起止秒数")
            start=_decimal(part["start_sec"],"停顿起点",duration)
            end=_decimal(part["end_sec"],"停顿终点",duration)
            if start is None or end is None or not last<=start<end:
                raise ValueError("停顿区间须递增且不能重叠")
            parsed.append(dict(start_sec=start,end_sec=end))
            last=end
        total=round(math.fsum(p["end_sec"]-p["start_sec"] for p in parsed),6)
        if result["pause_seconds"] is not None and not math.isclose(total,result["pause_seconds"],abs_tol=1e-6):
            raise ValueError("停顿总时长与起止时间不一致")
        result.update(pause_seconds=total,pause_intervals=parsed)
    if all(result[key] is None for key in VOICE_FIELDS):
        raise ValueError("请至少登记一项已核对的人声资料")
    return result


def _normalized(page, result):
    # Fill gaps in earlier observations without rewriting their evidence.
    keys = VOICE_FIELDS if page=="voiceAnalysis" else TRACK_FIELDS
    return {**dict.fromkeys(keys), **result}


def write(c,page,data,role):
    progress.declare('audio', '独立人声测量', ['读取 WAV', '100ms 电平与削波检测', '保存测量报告'])
    progress.advance(0, 20)
    if role not in ("admin","editor"):
        raise PermissionError("仅运营人员可登记")
    cid=text(data.get("content_id"),"视频")
    if not c.execute("SELECT 1 FROM content_item WHERE id=? AND content_type='video'",(cid,)).fetchone():
        raise ValueError("请选择已采集的视频")
    source=text(data.get("source"),"依据",200)
    common={"content_id","action","source","mood"}
    if page=="voiceAnalysis" and data.get("action")=="annotate":
        if set(data)-common-{"duration"}-set(VOICE_FIELDS):
            raise ValueError("人工登记仅接受人声文字和数值资料")
        result=_annotation(data)
        fingerprint=digest(result)
    elif page=="voiceAnalysis":
        if data.get("action")!="measure" or data.get("authorized_speech_only") is not True:
            raise ValueError("须确认是有权分析的独立人声，不含音乐")
        progress.advance(1, 65)
        result=measure_voice(data.get("wav"))
        fingerprint=digest(data["wav"])
    elif page=="musicAnalysis":
        if data.get("action")!="attribute" or set(data)-common-{"track","artist"}-set(TRACK_FIELDS):
            raise ValueError("这里只接受已核实的曲目信息")
        result={"track":text(data.get("track"),"曲名"),"artist":text(data.get("artist"),"署名")}
        usage=data.get("user_count")
        result.update(user_count=None if usage in (None,"") else number(usage,"平台使用量"),
                      hotness=_decimal(data.get("hotness"),"平台热度"),
                      mood=_optional(data.get("mood"),"情绪",60),
                      applicable_scenes=_optional(data.get("applicable_scenes"),"适用场景",200),
                      license_scope=_optional(data.get("license_scope"),"授权范围",300))
        fingerprint=digest(result)
    else:
        raise ValueError("未知分析类型")
    row=c.execute("SELECT id,result,source FROM ops_audio_observation WHERE content_id=? AND kind=? ORDER BY created_at DESC,rowid DESC LIMIT 1",(cid,page)).fetchone()
    if row and row["source"]==source and _normalized(page,json.loads(row["result"]))==_normalized(page,result):
        return {"id":row["id"],"inserted":False}
    oid=digest([page,cid,source,fingerprint,row["id"] if row else None])
    progress.advance(2, 95)
    c.execute("INSERT INTO ops_audio_observation VALUES(?,?,?,?,?,?)",(oid,cid,page,source,pack(result),stamp()))
    return {"id":oid,"inserted":True}


def read(c,page,query,role):
    videos=[dict(r) for r in c.execute("SELECT id,title,platform,original_url AS url FROM content_item WHERE content_type='video' ORDER BY last_seen DESC,id")]
    by_id={r["id"]:r for r in videos}
    seen=set()
    rows=[]
    tracks=defaultdict(list)
    for r in c.execute("SELECT * FROM ops_audio_observation WHERE kind=? ORDER BY created_at DESC,rowid DESC",(page,)):
        cid=r["content_id"]
        if cid in seen or cid not in by_id:
            continue
        seen.add(cid)
        v=by_id[cid]
        if query.get("platform") and query["platform"]!=v["platform"]:
            continue
        result=_normalized(page,json.loads(r["result"]))
        row=dict(v,created_at=r["created_at"],observation_id=r["id"],**result)
        if role in ("admin","editor"):
            row["source"]=r["source"]
        if page=="voiceAnalysis":
            rows.append(row)
        else:
            tracks[(result["track"].casefold(),result["artist"].casefold())].append(row)
    for group in tracks.values():
        latest=group[0]
        rows.append(dict(track=latest["track"],artist=latest["artist"],count=len(group),examples=group,
                         **{k:latest[k] for k in TRACK_FIELDS}))
    if tracks:
        rows.sort(key=lambda x:-x["count"])
    return paged(rows,query,videos=videos)
