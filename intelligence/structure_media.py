"""Bind whole-file, locally measured visual structure to an existing source snapshot."""
import json
import math
from pathlib import Path

from . import materials
from .store import digest, pack, stamp

FPS=2
VERSION="full-gray-2fps-v1"
MAX_SAMPLES=43200
DEFAULT_CHANGE=24


def measure(path, expected, change_threshold=DEFAULT_CHANGE):
    if type(change_threshold) is not int or not 1<=change_threshold<=255:
        raise ValueError("灰阶变化阈值须为 1 至 255 的整数")
    if type(expected) not in (float,int) or not math.isfinite(expected) or expected<=0:
        raise ValueError("平台未提供可核对的单视频时长")
    # Half-second sampling with integer-rounded platform durations can differ by one second.
    tolerance=min(1,expected/10)
    limit=math.ceil((expected+tolerance)*FPS)+1
    if limit>MAX_SAMPLES:
        raise ValueError("素材超过本次全片取样的六小时时限")
    frames=materials.decode_frames(path,["-f","mov"],"setpts=PTS-STARTPTS,fps=2:round=up,scale=32:18",limit)
    measured=len(frames)/FPS
    if len(frames)==limit or abs(measured-expected)>tolerance:
        raise ValueError("实测素材时长与来源快照不符，请核对完整作品及分 P")
    lumas=[round(sum(frame)/len(frame),2) for frame in frames]
    samples=[{"second":i/FPS,"luma":v} for i,v in enumerate(lumas)]
    threshold_sum=change_threshold*materials.FRAME_BYTES
    changes=sum(sum(abs(x-y) for x,y in zip(left,right))>=threshold_sum
                for left,right in zip(frames,frames[1:]))
    return {"complete":True,"expected_seconds":expected,"measured_seconds":measured,
            "sample_fps":FPS,"sample_count":len(frames),"opening":samples[:3*FPS],"ending":samples[-3*FPS:],
            "change_threshold":change_threshold,"change_count":changes,"comparisons":len(frames)-1,
            "min_luma":min(lumas),"max_luma":max(lumas)}


def reviewed_segments(notes_path,duration):
    if notes_path is None:
        return []
    path=Path(notes_path)
    if not path.is_file() or path.stat().st_size>256*1024:
        raise ValueError("时间码观察须为最多 256 KiB 的本地 JSON 文件")
    notes=json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(notes,list) or len(notes)>100:
        raise ValueError("时间码观察须为最多 100 项的数组")
    for note in notes:
        if not isinstance(note,dict) or set(note)!={"dimension","start","end","observation"}:
            raise ValueError("请提供观察维度、起止秒数与观察文字")
        if note["dimension"] not in ("people","emotion","narrative","opening","ending","visual_contrast"):
            raise ValueError("不支持的时间码观察维度")
        if any(type(note[k]) not in (float,int) or not math.isfinite(note[k]) for k in ("start","end")):
            raise ValueError("观察时间码须为有限秒数")
        if not 0<=note["start"]<note["end"]<=duration:
            raise ValueError("观察时间码超出已解码视频的范围")
        if note["dimension"]=="opening" and note["end"]>3:
            raise ValueError("开场观察只接受前三秒")
        if note["dimension"]=="ending" and note["start"]<max(0,duration-5):
            raise ValueError("结尾观察只接受最后五秒")
        if not isinstance(note["observation"],str) or not 1<=len(note["observation"].strip())<=300:
            raise ValueError("每项观察须为 1 至 300 字")
        note["observation"]=note["observation"].strip()
    return notes


def attach(store,platform,external_id,original,provenance,change_threshold=DEFAULT_CHANGE,notes_path=None):
    if not isinstance(provenance,str) or not 1<=len(provenance.strip())<=500:
        raise ValueError("请填写可核对的素材授权来源（1 至 500 字）")
    if Path(original).suffix.lower() not in materials.VIDEO_SUFFIXES:
        raise ValueError("完整视频支持 MP4、MOV、M4V 格式")
    with store.connect() as c:
        row=c.execute("""SELECT r.id,r.body,s.id snapshot_id,s.at,e.id evidence_id
            FROM raw_content r JOIN metric_snapshot s ON s.content=r.id AND s.at=r.last_seen
            JOIN source_evidence e ON s.evidence=e.id AND e.platform=r.platform
            JOIN collection_status cs ON cs.evidence=e.id AND cs.task=e.task AND cs.platform=r.platform
            WHERE r.platform=? AND r.external_id=? AND cs.status IN ('success','partial')
            AND json_extract(r.body,'$.content_type')='video'""",(platform,external_id)).fetchone()
    if not row:
        raise ValueError("需要已有成功来源快照的视频作品")
    body=json.loads(row["body"])
    if not body.get("url"):
        raise ValueError("来源快照缺少作品链接")
    with materials.local_evidence(original,materials.VIDEO_LIMIT) as (path,sha):
        result=measure(path,body.get("duration_seconds"),change_threshold)
    result.update(snapshot_id=row["snapshot_id"],evidence_id=row["evidence_id"])
    version=VERSION+"-delta"+str(change_threshold)
    notes=reviewed_segments(notes_path,min(result["measured_seconds"],result["expected_seconds"]))
    if notes:
        result["observations"]=notes
        version+="-notes"+digest(notes)
    with store.tx() as c:
        c.execute("""INSERT INTO material_analysis(content,observed_at,kind,version,sha256,source_url,provenance,created,result)
                  VALUES(?,?,'full_video_structure',?,?,?,?,?,?) ON CONFLICT DO NOTHING""",
                  (row["id"],row["at"],version,sha,body["url"],provenance.strip(),stamp(),pack(result)))
        saved=c.execute("""SELECT id FROM material_analysis WHERE content=? AND observed_at=?
                  AND kind='full_video_structure' AND version=? AND sha256=?""",(row["id"],row["at"],version,sha)).fetchone()
    return {"material_id":saved["id"],"content_id":row["id"],"sha256":sha,"version":version,**result}
