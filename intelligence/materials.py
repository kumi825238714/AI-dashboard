"""Attach analyses of operator-supplied authorized files to a specific observation."""
from contextlib import contextmanager
import hashlib
import json
import os
import shutil
import statistics
import subprocess
import tempfile
from pathlib import Path

from .store import digest, keywords, pack, stamp

FRAME_BYTES = 32 * 18
VIDEO_LIMIT = 512 * 1024 * 1024
VIDEO_SUFFIXES = {".mp4", ".mov", ".m4v"}
VERSION = "opening-gray-2fps-v1"


def find_ffmpeg():
    binary = os.environ.get("INTEL_FFMPEG") or shutil.which("ffmpeg") or next(
        (str(p) for p in (Path.home()/".local/bin/ffmpeg", Path("/opt/homebrew/bin/ffmpeg"),
                         Path("/usr/local/bin/ffmpeg")) if p.is_file() and os.access(p, os.X_OK)), None)
    return binary


def ffmpeg():
    binary = find_ffmpeg()
    if not binary:
        raise ValueError("需要安装 FFmpeg 或配置 INTEL_FFMPEG")
    return binary


def decode_frames(path, input_options, video_filter, limit):
    binary = ffmpeg()
    command = [binary, "-nostdin", "-v", "error", "-protocol_whitelist", "file,pipe",
               "-threads", "1", *input_options, "-i", str(path), "-map", "0:v:0",
               "-an", "-sn", "-dn", "-filter_threads", "1", "-vf", video_filter,
               "-frames:v", str(limit), "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1"]
    try:
        data = subprocess.run(command, capture_output=True, timeout=25, check=True).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("素材未能在时限内解码，请核实文件和 FFmpeg") from exc
    if not data or len(data) % FRAME_BYTES or len(data) > limit * FRAME_BYTES:
        raise ValueError("素材没有可验证的画面")
    return [data[i:i + FRAME_BYTES] for i in range(0, len(data), FRAME_BYTES)]


def opening(path):
    # Trim first so an arbitrarily long input can never contribute later frames.
    frames = decode_frames(path, ["-f", "mov"], "setpts=PTS-STARTPTS,trim=duration=3,fps=2:round=up,scale=32:18", 6)
    samples = []
    for i, frame in enumerate(frames):
        change = None
        if i:
            change = statistics.mean(abs(a - b) for a, b in zip(frames[i - 1], frame))
        samples.append({"sample_second": i / 2, "mean_luma_0_255": round(statistics.mean(frame), 2),
                        "mean_abs_change_0_255": round(change, 2) if change is not None else None})
    return {"scope": "开头三秒内以每秒两帧取样", "sample_count": len(samples), "samples": samples,
            "audience_retention": None}


def file_analysis(platform, body, path):
    note_type = body.get("content_type")
    extension = path.suffix.lower()
    if platform == "xiaohongshu" and note_type in ("image", "video") and extension in (".jpg", ".jpeg", ".png"):
        codec = "png" if extension == ".png" else "mjpeg"
        frame, = decode_frames(path, ["-f", "image2", "-pattern_type", "none", "-c:v", codec], "scale=32:18", 1)
        quadrants = []
        for top in (0, 9):
            for left in (0, 16):
                region = [frame[y * 32 + x] for y in range(top, top + 9) for x in range(left, left + 16)]
                quadrants.append(round(statistics.mean(region), 2))
        return "cover_design", "cover-gray-v1", {
            "scope": "授权封面按左上、右上、左下、右下分区的灰阶观测",
            "quadrant_mean_luma_0_255": quadrants,
            "rms_contrast_0_255": round(statistics.pstdev(frame), 2)}
    if platform in ("douyin", "xiaohongshu") and note_type == "video" and extension in VIDEO_SUFFIXES:
        kind = "first_three_seconds" if platform == "douyin" else "shot_analysis"
        return kind, VERSION, opening(path)
    raise ValueError("素材格式须与已收录内容类型一致；视频用 MP4 或 MOV，小红书封面用 PNG 或 JPEG")


@contextmanager
def local_evidence(original,limit):
    original = Path(original)
    if not original.is_file() or not 0 < original.stat().st_size <= limit:
        raise ValueError("文件为空或超过大小上限（字幕 4 MiB，视频／封面 512 MiB）")
    # Hash and analyze the same private copy, including when the input changes while reading.
    checksum = hashlib.sha256()
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / ("material" + original.suffix.lower())
        with original.open("rb") as src, path.open("wb") as dest:
            total = 0
            for block in iter(lambda: src.read(1024 * 1024), b""):
                total += len(block)
                if total > limit:
                    raise ValueError("素材超出大小限制")
                checksum.update(block)
                dest.write(block)
        yield path, checksum.hexdigest()


def attach(store, platform, external_id, original, provenance, part=None):
    if not isinstance(provenance, str) or not provenance.strip() or len(provenance) > 500:
        raise ValueError("请说明授权来源，最多 500 字")
    with store.connect() as con:
        terms = keywords(con) if platform == "bilibili" else []
        row = con.execute("""select r.id, r.body, s.raw, s.at from raw_content r join metric_snapshot s
                             on s.content=r.id where r.platform=? and r.external_id=?
                             order by s.at desc limit 1""", (platform, external_id)).fetchone()
    if row is None:
        raise ValueError("素材必须关联库中已有的平台内容和快照")
    body = json.loads(row["body"])
    original = Path(original)
    limit = VIDEO_LIMIT
    if platform == "bilibili":
        if original.suffix.lower() not in {".json", ".vtt", ".srt"}:
            raise ValueError("B 站授权字幕支持 JSON、VTT、SRT")
        limit = 4 * 1024 * 1024
    elif part is not None:
        raise ValueError("--part 只适用于 B 站字幕")
    with local_evidence(original,limit) as (path,file_hash):
        if platform == "bilibili":
            from . import subtitles
            result = subtitles.analyze(path, body, json.loads(row["raw"]), part, terms)
            kind = "timestamped_subtitles"
            version = "cues-v1-p%s-%s" % (result["part"], digest(terms)[:16])
        else:
            kind, version, result = file_analysis(platform, body, path)
    with store.tx() as con:
        con.execute("""insert into material_analysis(content,observed_at,kind,version,sha256,
                       source_url,provenance,created,result) values(?,?,?,?,?,?,?,?,?)
                       on conflict(content,observed_at,kind,version,sha256) do nothing""",
                    (row["id"], row["at"], kind, version, file_hash, body["url"], provenance.strip(), stamp(), pack(result)))
        saved = con.execute("""select id from material_analysis where content=? and observed_at=?
                             and kind=? and version=? and sha256=?""",
                            (row["id"], row["at"], kind, version, file_hash)).fetchone()
    return {"id": saved[0], "content": row["id"], "kind": kind, "version": version, "sha256": file_hash}


def history(con, content_id):
    result = []
    for row in con.execute("select * from material_analysis where content=? order by created desc,id desc", (content_id,)):
        result.append(dict(dict(row), result=json.loads(row["result"])))
    return result
