"""Build a static, self-contained public release without copying the private workspace."""
import io
import json
import os
import tarfile
import tempfile
from pathlib import Path

from .public_export import build_snapshot

ROOT = Path(__file__).resolve().parent.parent
ASSETS = {"index.html": ROOT / "public_web/index.html", "public.js": ROOT / "public_web/public.js",
          "style.css": ROOT / "web/style.css"}

def write_release(db_path, archive, *, classification_id=None, scoring_id=None, baseline=None):
    output = Path(archive)
    if not output.name.endswith(".tar.gz") or output.resolve() == Path(db_path).resolve():
        raise ValueError("请提供独立的 .tar.gz 归档路径")
    snapshot = build_snapshot(db_path, classification_id=classification_id, scoring_id=scoring_id, baseline=baseline)
    public = {name: source.read_bytes() for name, source in ASSETS.items()}
    public["dashboard.json"] = json.dumps(snapshot, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        stage = Path(folder) / "release.tar.gz"
        with tarfile.open(stage, mode="w:gz",format=tarfile.USTAR_FORMAT) as bundle:
            for name, content in public.items():
                entry = tarfile.TarInfo(name)
                entry.size = len(content)
                entry.mode = 0o644
                entry.mtime = snapshot["generated_at"]
                bundle.addfile(entry, io.BytesIO(content))
        os.replace(stage, output)
