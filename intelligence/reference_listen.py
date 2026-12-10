"""Offline classification of an explicitly selected original. No network or playback."""
from . import operation_progress as progress
import base64
import binascii
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading

from . import reference_analysis
from .store import pack, stamp

SCRIPT = Path(__file__).with_suffix(".swift")
VERSION = "soundanalysis-v1.2"
MODEL = "Apple SoundAnalysis · version1"
MAX_BYTES = 40 * 1024 * 1024
LOCK = threading.Lock()
VOICE = {"speech": "说话声", "whispering": "耳语", "shout": "高声说话", "yell": "喊声",
         "chatter": "交谈声", "laughter": "笑声"}
MUSIC = {"music": "音乐", "singing": "歌声", "choir_singing": "合唱声", "guitar": "吉他声",
         "piano": "钢琴声", "flute": "长笛声", "percussion": "打击乐声", "drum": "鼓声", "saxophone": "萨克斯声"}
LABELS = {**VOICE, **MUSIC, "silence": "安静"}
TYPES = {"mp4", "m4v", "mov", "m4a", "wav", "aif", "aiff", "mp3", "caf"}


def _file(data):
    ext, encoded = data["extension"], data["file"]
    if (not isinstance(ext, str) or ext not in TYPES or not isinstance(encoded, str)
            or not 0 < len(encoded) <= 4*((MAX_BYTES+2)//3)):
        raise ValueError("请提交 40 MiB 以内的本机带声原件")
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        raise ValueError("音视频文件编码不完整") from None
    if ext == "wav":
        valid = raw[:4] == b"RIFF" and raw[8:12] == b"WAVE"
    elif ext in ("aif", "aiff"):
        valid = raw[:4] == b"FORM" and raw[8:12] in (b"AIFF", b"AIFC")
    elif ext == "caf":
        valid = raw[:4] == b"caff"
    elif ext == "mp3":
        valid = raw[:3] == b"ID3" or (len(raw)>1 and raw[0]==255 and raw[1]&224==224)
    else:
        valid = raw[4:8] in (b"ftyp", b"moov", b"mdat", b"wide")
    if not valid or not 32 <= len(raw) <= MAX_BYTES:
        raise ValueError("文件与所选格式不符，请使用原始音视频文件")
    return raw


def _run(source, duration, tolerance, cache):
    if sys.platform != "darwin" or not Path("/usr/bin/swift").is_file():
        raise ValueError("需要在装有 Swift 和声音分类器的 Mac 上使用本机听音")
    try:
        cache.mkdir(mode=0o700, parents=True, exist_ok=True)
        progress.advance(2, 78, "Apple SoundAnalysis 单声道解码与逐时窗听音分类")
        result = subprocess.run(["/usr/bin/swift", "-suppress-warnings", "-module-cache-path", str(cache),
            str(SCRIPT.resolve()), str(source), str(duration), str(tolerance)],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=180,
            env={k: os.environ[k] for k in ("PATH","HOME","TMPDIR","USER","LANG") if k in os.environ})
        if result.returncode == 20:
            raise ValueError("需要一个可读取的音轨。多音轨、无音轨或受保护的文件不支持分析。")
        if result.returncode == 21:
            raise ValueError("原件时长和本片不符，请核实是否为同一版本")
        if result.returncode == 22:
            raise ValueError("音轨开头、结尾或中间不完整，未保存结果")
        if result.returncode or len(result.stdout) > 12*1024*1024:
            raise ValueError("Mac 未完成声音分类，请核对文件格式和本机 Swift 环境")
        return json.loads(result.stdout)
    except (OSError, subprocess.TimeoutExpired, UnicodeError, json.JSONDecodeError):
        raise ValueError("本机听音超时或未返回可用结果，已保留已有报告") from None


def _num(x):
    return type(x) in (int,float) and math.isfinite(x)


def _intervals(rows, keys, threshold):
    # Coalesce consecutive hits. Window counts are never added as durations.
    hits, groups, prior = 0, [], -2
    for i, row in enumerate(rows):
        scores = row["scores"]
        key = max(keys, key=lambda k: scores.get(k, 0))
        score = scores.get(key, 0)
        if score < threshold:
            continue
        hits += 1
        if prior == i-1 and groups[-1]["label"] == LABELS[key]:
            groups[-1]["end"] = round(row["end"],3)
            groups[-1]["confidence"] = max(groups[-1]["confidence"], round(score,4))
        else:
            groups.append(dict(start=round(row["start"],3), end=round(row["end"],3),
                               label=LABELS[key], confidence=round(score,4)))
        prior = i
    return hits, groups


def _quiet(levels):
    # A relative drop in the mix can identify a useful review point, never a
    # verified pause in speech. Ignore the leading/trailing quiet sections.
    ordered = sorted(levels)
    peak = ordered[int(.90*len(ordered))]
    gate = max(-60, peak-22)
    gaps, start = [], None
    for i, value in enumerate(levels):
        if value <= gate:
            if start is None:
                start = i
        elif start is not None:
            if start and i-start >= 6:
                gaps.append([round(start*.05,2),round(i*.05,2)])
            start = None
    return gaps


def _speech_profile(rows, levels, periodic, threshold):
    # Exclude all blocks overlapping any mixed or ambiguous window. Require
    # at least one second of confident voiced observations, in aggregate.
    eligible, mixed = set(), set()
    for row in rows:
        scores = row["scores"]
        clear = (scores["speech"] >= max(.85, threshold)
                 and max(scores.get(k, 0) for k in MUSIC) < .15)
        indices = range(math.ceil(row["start"]*20-.5),math.ceil(row["end"]*20-.5))
        (eligible if clear else mixed).update(indices)
    usable = [i for i in sorted(eligible - mixed) if 0 <= i < len(levels)
              and periodic[i] is not None and levels[i] > -55]
    if len(usable) < 20:
        return None
    pitch = sorted(periodic[i] for i in usable)
    volume = sorted(levels[i] for i in usable)
    lo, hi = int(.1*len(usable)), int(.9*len(usable))
    return dict(blocks=len(usable), pitch_hz=[round(pitch[lo]),round(pitch[len(usable)//2]),round(pitch[hi])],
                level_span_db=round(volume[hi]-volume[lo],1))


def summarize(raw, expected, tolerance, threshold):
    duration, rows, levels = (raw.get(k) for k in ("duration","windows","levels")) if isinstance(raw,dict) else (None,)*3
    if not _num(duration) or not 1 <= duration <= 1801 or abs(duration-expected) > tolerance:
        raise ValueError("原件音轨时长与观片记录不符")
    if (not isinstance(rows,list) or not 1<=len(rows)<=7600 or not isinstance(levels,list)
            or abs(len(levels)*.05-duration)>.051
            or any(not _num(v) or not -120<=v<=30 for v in levels)):
        raise ValueError("音轨测量不完整")
    periodic = raw.get("periodic")
    if (not isinstance(periodic,list) or len(periodic)!=len(levels)
            or any(v is not None and (not _num(v) or not 69<=v<=458) for v in periodic)):
        raise ValueError("声音周期测量无效")
    previous = None
    for row in rows:
        if not isinstance(row,dict) or set(row)!={"start","end","scores"}:
            raise ValueError("声音分类时窗格式错误")
        start,end,scores = row["start"],row["end"],row["scores"]
        if (not _num(start) or not _num(end) or not 0<=start<end<=duration+.001
                or abs(end-start-.975)>.001 or (start>.001 if previous is None else not 0<start-previous<=.246)):
            raise ValueError("声音分析时窗不连续或缺失")
        if (not isinstance(scores,dict) or not {"speech","music"}<=scores.keys()<=LABELS.keys()
                or any(not _num(v) or not 0<=v<=1 for v in scores.values())):
            raise ValueError("声音类别或置信度无效")
        previous = start
    if abs(duration-rows[-1]["end"])>.001:
        raise ValueError("未能核对音轨结尾")
    voice, speech = _intervals(rows, VOICE, threshold)
    music, accompaniment = _intervals(rows, MUSIC, threshold)
    _, silence = _intervals(rows, ["silence"], threshold)
    intervals = sorted(speech+accompaniment+silence, key=lambda r:r["start"])
    return dict(model=MODEL,duration=round(duration,3),windows=len(rows),first=round(rows[0]["start"],3),
                last=round(rows[-1]["end"],3),threshold=threshold,voice_hits=voice,music_hits=music,
                quiet=_quiet(levels),observations=intervals,
                speech_profile=_speech_profile(rows,levels,periodic,threshold))


def _current(c, data):
    from .reference_watch import _latest
    item,_ = reference_analysis._load(c, data["content_id"])
    if item["snapshot_id"] != data["snapshot_id"]:
        raise ValueError("作品快照已更新，请重新打开报告")
    watch = _latest(c, item["content_id"],item["snapshot_id"])
    if not watch or watch["id"] != data["watch_id"] or watch["state"]!="success":
        raise ValueError("请先完成当前作品的全片观片，再核对同版本原件")
    return watch, json.loads(watch["report"])


def _check_duplicate(c, cid, fingerprint):
    if c.execute("""SELECT 1 FROM reference_watch WHERE content<>? AND state='success'
            AND json_extract(report,'$.sound_identity.digest')=? LIMIT 1""",(cid,fingerprint)).fetchone():
        raise ValueError("该文件已经关联到另一作品，请核实原件")


def analyze(store,data):
    progress.declare('reference_sound', '用本机原件核验声音', ['读取并校验本机媒体原件', '校验本机音轨与解码环境', 'Apple SoundAnalysis 逐时窗听音分类', '写入人声与配乐证据'])
    progress.advance(0, 15)
    from .reference_watch import analysis
    if (set(data)!={"content_id","snapshot_id","watch_id","extension","file","same_edition"}
            or data["same_edition"] is not True or type(data["snapshot_id"]) is not int
            or any(not isinstance(data[k],str) or not 0<len(data[k])<=128 for k in ("content_id","watch_id"))):
        raise ValueError("请核对作品、版本和观片记录，只选择对应的本机原件")
    threshold = float(os.environ.get("INTEL_SOUND_CONFIDENCE","0.65"))
    if not .5 <= threshold <= 1:
        raise ValueError("声音分类置信度阈值须为 0.5 至 1")
    if not LOCK.acquire(blocking=False):
        raise ValueError("本机正在分析另一份原件，请稍后再试")
    try:
        raw = _file(data)
        fingerprint = hashlib.sha256(raw).hexdigest()
        identity = dict(digest=fingerprint,version=VERSION,threshold=threshold)
        with store.connect() as c:
            watch, report = _current(c,data)
            previous = report.get("sound_identity")
            if previous==identity:
                return analysis(c, data["content_id"])
            _check_duplicate(c,data["content_id"],fingerprint)
        duration = watch["duration"]
        tolerance = 1.05 if report.get("annotations",{}).get("clock")=="player" else .35
        with tempfile.TemporaryDirectory(prefix="edu-local-sound-") as folder:
            source = Path(folder)/("original."+data["extension"])
            source.write_bytes(raw)
            progress.advance(1, 42)
            result = _run(source,duration,tolerance,Path(store.path).resolve().parent/".sound-modules")
            progress.advance(2, 78)
            summary = summarize(result,duration,tolerance,threshold)
        with store.tx() as c:
            watch,report = _current(c,data)
            if report.get("sound_identity")!=previous:
                raise ValueError("本片已有更新的声音核验，请刷新报告")
            _check_duplicate(c,data["content_id"],fingerprint)
            progress.advance(3, 95)
            report.update(local_sound=dict(summary,analyzed_at=stamp()),sound_identity=identity)
            c.execute("UPDATE reference_watch SET report=? WHERE id=?",(pack(report),watch["id"]))
            return analysis(c,data["content_id"])
    finally:
        LOCK.release()
