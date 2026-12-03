"""Parse local, authorized timestamped subtitles. Keep each cue tied to its video part."""
import json
import re

from .bilibili import _segments

TIME = re.compile(r"(?:(\d{1,4}):)?(\d{2}):([0-5]\d)[.,](\d{3})")


def seconds(value):
    match = TIME.fullmatch(value)
    if not match or int(match[2]) >= 60:
        raise ValueError("无效的字幕时间码")
    hours, minutes, sec, ms = match.groups()
    return int(hours or 0) * 3600 + int(minutes) * 60 + int(sec) + int(ms) / 1000


def cues(path):
    content = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() == ".json":
        obj = json.loads(content)
        rows = obj.get("body", obj.get("segments")) if isinstance(obj, dict) else obj
        if not isinstance(rows, list):
            raise ValueError("JSON 字幕缺少 body 或 segments 列表")
        return rows
    result = []
    for block in re.split(r"\n\s*\n", content.strip()):
        lines = block.splitlines()
        if not lines or lines[0].split(" ", 1)[0] in ("WEBVTT", "NOTE", "STYLE", "REGION"):
            continue
        timing = 0 if "-->" in lines[0] else 1
        if timing >= len(lines) or "-->" not in lines[timing]:
            raise ValueError("字幕缺少时间范围")
        start, end = lines[timing].split("-->", 1)
        end = end.strip().split()
        if not end:
            raise ValueError("字幕缺少结束时间")
        result.append({"start": seconds(start.strip()), "end": seconds(end[0]), "text": "\n".join(lines[timing + 1:]).strip()})
    return result


def analyze(path, body, raw, part, terms):
    pages = raw.get("pages") or []
    if not isinstance(pages, list):
        pages = []
    if len(pages) > 1 and part is None:
        raise ValueError("分 P 视频须指定 --part 和原始分 P 编号")
    part = 1 if part is None else part
    page = next((p for p in pages if isinstance(p, dict) and p.get("page") == part), None)
    if part < 1 or (part != 1 or pages) and page is None:
        raise ValueError("库中缺少指定分 P 的来源信息")
    duration = page.get("duration") if page else body.get("duration_seconds")
    rows = cues(path)
    segments = _segments({"subtitles": rows}, duration)
    if not segments or len(rows) != len(segments):
        raise ValueError("字幕为空或包含缺文、非法或超出视频时长的时间码")
    from .catalog import match
    topics = []
    used = set()
    for segment in segments:
        segment["source"] = f"{body['url']}?p={part}&t={int(segment['start'])}"
        for term in match(segment["evidence_text"], terms):
            if term["id"] not in used:
                used.add(term["id"])
                topics.append({"idea": f"用一个原创练习讲解「{term['term']}」", "keyword_id": term["id"],
                               "start": segment["start"], "end": segment["end"], "source": segment["source"]})
    return {"part": part, "evidence_level": "timestamped_text", "segments": segments, "topic_ideas": topics,
            "cost": {"analysis_tokens": 0, "transcription_usd": 0}, "format": path.suffix.lower()[1:]}
