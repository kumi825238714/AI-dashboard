"""Speech-only PCM analysis and separate, metadata-only track usage research."""
import base64
import binascii
import io
import json
import math
import struct
import wave
from collections import defaultdict

from .ops_common import text, paged
from .store import digest, pack, stamp

SCHEMA = """
CREATE TABLE IF NOT EXISTS ops_audio_observation(
 id TEXT PRIMARY KEY, content_id TEXT NOT NULL REFERENCES raw_content(id),
 kind TEXT NOT NULL, source TEXT NOT NULL, result TEXT NOT NULL, created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ops_audio_lookup ON ops_audio_observation(kind,content_id,created_at);
"""
MAX_BYTES=5*1024*1024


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
    def db(power):
        return round(10*math.log10(power/32768**2),2) if power else None
    return {"duration":round(n/hz,3),"peak_dbfs":db(peak**2),"rms_dbfs":db(squares/n),
            "quiet_pct":round(100*quiet/n,2),"clipped":clipped,"hz":hz}


def write(c,page,data,role):
    if role not in ("admin","editor"):
        raise PermissionError("仅运营人员可登记")
    cid=text(data.get("content_id"),"视频")
    if not c.execute("SELECT 1 FROM content_item WHERE id=? AND content_type='video'",(cid,)).fetchone():
        raise ValueError("请选择已采集的视频")
    source=text(data.get("source"),"依据",200)
    if page=="voiceAnalysis":
        if data.get("action")!="measure" or data.get("authorized_speech_only") is not True:
            raise ValueError("须确认是有权分析的独立人声，不含音乐")
        result=measure_voice(data.get("wav"))
        fingerprint=digest(data["wav"])
    else:
        if data.get("action")!="attribute" or set(data)!={"content_id","action","source","track","artist"}:
            raise ValueError("这里只接受已核实的曲目信息")
        result={"track":text(data.get("track"),"曲名"),"artist":text(data.get("artist"),"署名")}
        fingerprint=digest(result)
    row=c.execute("SELECT id,result,source FROM ops_audio_observation WHERE content_id=? AND kind=? ORDER BY created_at DESC,rowid DESC LIMIT 1",(cid,page)).fetchone()
    if row and row["source"]==source and json.loads(row["result"])==result:
        return {"id":row["id"],"inserted":False}
    oid=digest([page,cid,source,fingerprint,row["id"] if row else None])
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
        result=json.loads(r["result"])
        row=dict(v,created_at=r["created_at"],observation_id=r["id"],**result)
        if role!="viewer":
            row["source"]=r["source"]
        if page=="voiceAnalysis":
            rows.append(row)
        else:
            tracks[(result["track"].casefold(),result["artist"].casefold())].append(row)
    for group in tracks.values():
        rows.append(dict(track=group[0]["track"],artist=group[0]["artist"],count=len(group),examples=group))
    if tracks:
        rows.sort(key=lambda x:-x["count"])
    return paged(rows,query,videos=videos)
