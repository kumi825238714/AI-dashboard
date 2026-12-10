"""Analyze only the submitted, time-stamped 32x18 grayscale samples."""
from . import operation_progress as progress
import base64
import binascii
import json
from statistics import fmean, pstdev

from .materials import FRAME_BYTES
from .ops_common import paged, text, url
from .store import digest, pack, stamp

VERSION = "sample-gray32x18-v1"
PAGES = ("motion", "lighting")
SCHEMA = """
CREATE TABLE IF NOT EXISTS ops_optics(
 id TEXT PRIMARY KEY NOT NULL, content_id TEXT NOT NULL REFERENCES raw_content(id),
 snapshot_id INTEGER NOT NULL REFERENCES metric_snapshot(id), title TEXT NOT NULL,
 url TEXT NOT NULL, created_at REAL NOT NULL, source TEXT NOT NULL,
 version TEXT NOT NULL, motion TEXT NOT NULL, lighting TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS optics_content ON ops_optics(content_id,created_at DESC);
"""
VIDEOS = """
SELECT r.id, COALESCE(NULLIF(json_extract(r.body,'$.title'),''),r.external_id) title,
       json_extract(r.body,'$.url') url, json_extract(r.body,'$.duration_seconds') duration,
       s.id AS snapshot_id
FROM raw_content r JOIN metric_snapshot s ON s.content=r.id AND s.at=r.last_seen
JOIN source_evidence e ON e.id=s.evidence AND e.platform=r.platform
JOIN collection_status cs ON cs.task=e.task AND cs.evidence=e.id AND cs.platform=r.platform
WHERE cs.status IN ('success','partial') AND json_extract(r.body,'$.content_type')='video'
 AND json_extract(r.body,'$.url') IS NOT NULL
"""


def _decode(frames, duration):
    if not isinstance(frames, list) or not 2 <= len(frames) <= 120:
        raise ValueError("请提供 2 至 120 个灰度采样帧")
    times, images = [], []
    for row in frames:
        if not isinstance(row, dict) or set(row) != {"ms", "gray"}:
            raise ValueError("每个样本须包含毫秒时间和灰度数据")
        ms, gray = row["ms"], row["gray"]
        if type(ms) is not int or not 0 <= ms <= 86400000 or (duration is not None and ms > duration*1000):
            raise ValueError("采样时间须为视频时长内的非负整数毫秒")
        if times and not 20 <= ms-times[-1] <= 5000:
            raise ValueError("采样时间须递增，间隔 20 至 5000 毫秒")
        if not isinstance(gray, str) or len(gray) != FRAME_BYTES*4//3:
            raise ValueError("灰度数据必须为 32 × 18 像素")
        try:
            image = base64.b64decode(gray, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise ValueError("灰度数据的 Base64 编码无效") from exc
        if len(image) != FRAME_BYTES:
            raise ValueError("灰度数据长度不符")
        times.append(ms)
        images.append(image)
    return times, images


def _measure(times, images):
    def metric(label, value, unit="灰阶"):
        return {"label":label, "value":round(value, 2), "unit":unit}

    def timeline(ms, values):
        return [{"ms":t, "value":round(v, 2)} for t,v in zip(ms, values)]

    scope = f"仅分析 {times[0]} 至 {times[-1]} 毫秒内的 {len(images)} 个采样帧，灰阶范围 0 至 255。"
    changes = [fmean(abs(a-b) for a,b in zip(left,right)) for left,right in zip(images, images[1:])]
    peak = changes.index(max(changes))
    motion = {
        "timeline":timeline(times[1:], changes),
        "metrics":[metric("采样帧数",len(times),"帧"),metric("平均相邻帧差",fmean(changes)),
                   metric("最大相邻帧差",max(changes))],
        "insights":[scope, (f"逐像素灰度变化最大的区间为 {times[peak]} 至 {times[peak+1]} 毫秒。"
                           if max(changes) else "相邻采样帧之间没有测得灰度变化。"),
                    "帧差受采样间隔、光线与剪辑影响，不能单独判断运镜、特效种类或实际切镜次数。"]
    }
    luma = [fmean(frame) for frame in images]
    light = {
        "timeline":timeline(times, luma),
        "metrics":[metric("平均亮度",fmean(luma)),metric("最暗帧均值",min(luma)),
                   metric("最亮帧均值",max(luma)),metric("平均帧内对比度",fmean(map(pstdev,images)))],
        "insights":[scope, (f"最亮采样帧出现在 {times[luma.index(max(luma))]} 毫秒。"
                           if min(luma) != max(luma) else "各采样帧的平均亮度相同。"),
                    "帧内对比度按像素灰度标准差计算。灰度样本不能识别色温、灯位或具体布光设备。"]
    }
    return motion, light


def write(c, page, data, role):
    progress.declare('optics', '画面抽样分析', ['校验授权与来源', '计算灰度变化曲线', '保存测量结果'])
    progress.advance(0, 20)
    if role not in ("editor","admin"):
        raise PermissionError("只读用户不能提交素材")
    if page not in PAGES or set(data) != {"action","content_id","source","frames"} or data["action"] != "measure":
        raise ValueError("请提交带授权来源的样本")
    source = text(data["source"],"授权说明",500)
    video = c.execute(VIDEOS+" AND r.id=?", (text(data["content_id"],"视频 ID"),)).fetchone()
    if not video:
        raise ValueError("请关联已采集、可核对来源的视频")
    href = url(video["url"])
    times, samples = _decode(data["frames"],video["duration"])
    # Frame data is ephemeral. Stable content and ordered samples identify both analyses.
    key = digest([VERSION, video["id"], [(r["ms"],r["gray"]) for r in data["frames"]]])
    if c.execute("SELECT 1 FROM ops_optics WHERE id=?",(key,)).fetchone():
        return {"id":key,"inserted":False}
    progress.advance(1, 65, "计算逐帧灰度与变化曲线")
    motion, lighting = _measure(times,samples)
    c.execute("""INSERT INTO ops_optics(id,content_id,snapshot_id,title,url,created_at,source,version,motion,lighting)
                 VALUES(?,?,?,?,?,?,?,?,?,?)""",
              (key,video["id"],video["snapshot_id"],video["title"],href,stamp(),source,VERSION,pack(motion),pack(lighting)))
    progress.advance(2, 100)
    return {"id":key,"inserted":True}


def read(c, page, query, role):
    if page not in PAGES or set(query)-{"page","q"}:
        raise ValueError("无效的光影或动效筛选")
    videos = [{"id":r["id"],"title":r["title"]} for r in c.execute(VIDEOS+" ORDER BY r.last_seen DESC,r.id")]
    term = query.get("q","").strip().casefold()
    rows = [r for r in c.execute("SELECT id,title FROM ops_optics ORDER BY created_at DESC,id")
            if term in r["title"].casefold()]
    result = paged(rows,query,videos=videos)
    ids = [row["id"] for row in result["items"]]
    if not ids:
        return result
    items = []
    marks = ",".join("?" for _ in ids)
    for r in c.execute(f"SELECT * FROM ops_optics WHERE id IN ({marks}) ORDER BY created_at DESC,id",ids):
        item = {k:r[k] for k in ("id","content_id","snapshot_id","title","url","created_at","version")}
        item["source"] = r["source"] if role in ("editor","admin") else None
        items.append({**item, **json.loads(r[page])})
    result["items"] = items
    return result
