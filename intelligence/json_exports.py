import json
import os
import re
from pathlib import Path

ENV_EXPORT_DIR = "AI_DASHBOARD_JSON_EXPORT_DIR"
DEFAULT_EXPORT_DIR = Path.home() / "Desktop" / "json下载"
MAX_FILENAME_LENGTH = 120
_INVALID_CHARS = re.compile(r'[\x00-\x1f\x7f<>:"/\\|?*]+')


def export_dir() -> Path:
    configured = os.environ.get(ENV_EXPORT_DIR, "").strip()
    base = Path(configured).expanduser() if configured else DEFAULT_EXPORT_DIR
    return base.resolve()


def sanitize_filename(name) -> str:
    if not isinstance(name, str):
        raise ValueError("导出文件名必须为字符串")
    cleaned = name.strip()
    if not cleaned:
        raise ValueError("导出文件名不能为空")
    if "/" in cleaned or "\\" in cleaned or ".." in cleaned:
        raise ValueError("导出文件名不能包含路径分隔符或上级目录")
    cleaned = _INVALID_CHARS.sub("-", cleaned).strip(" .")
    if not cleaned:
        raise ValueError("导出文件名无效")
    if not cleaned.lower().endswith(".json"):
        cleaned += ".json"
    stem = cleaned[:-5].rstrip(" .")
    if not stem:
        raise ValueError("导出文件名无效")
    if len(stem) > MAX_FILENAME_LENGTH - 5:
        stem = stem[: MAX_FILENAME_LENGTH - 5].rstrip(" .")
    return f"{stem}.json"


def _next_available_path(directory: Path, filename: str) -> Path:
    candidate = directory / filename
    if not candidate.exists():
        return candidate
    stem = filename[:-5]
    index = 1
    while True:
        numbered = directory / f"{stem} ({index}).json"
        if not numbered.exists():
            return numbered
        index += 1


def save(data: dict) -> dict:
    if not isinstance(data, dict):
        raise ValueError("导出请求必须为 JSON 对象")
    if "payload" not in data:
        raise ValueError("缺少导出内容 payload")
    filename = sanitize_filename(data.get("filename"))
    payload = data["payload"]
    try:
        serialized = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    except (TypeError, ValueError) as exc:
        raise ValueError(f"导出内容无法序列化为 JSON：{exc}") from exc
    target_dir = export_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    target = _next_available_path(target_dir, filename)
    resolved = target.resolve()
    if resolved.parent != target_dir:
        raise ValueError("导出路径越界")
    raw = serialized.encode("utf-8")
    resolved.write_bytes(raw)
    return {
        "saved": True,
        "filename": resolved.name,
        "directory": str(target_dir),
        "path": str(resolved),
        "bytes": len(raw),
    }
