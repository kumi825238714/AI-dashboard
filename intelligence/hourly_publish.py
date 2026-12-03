"""Run the isolated free collector and atomically publish its four guest assets."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tarfile
import tempfile
import time
from urllib.parse import urlsplit
from uuid import uuid4

from . import public_refresh
from .ai_scope import CODEX, PLATFORM_NAMES, social_url
from .public_release import ASSETS
from .store import Store, config
from .webintel import SOURCES, valid_article_url


STATE = Path("/var/lib/edu-dashboard-refresh")
PUBLIC = Path("/srv/edu-dashboard-public")
BASELINE = Path("/opt/edu-dashboard-refresh/baseline/dashboard.json")
ASSET_NAMES = frozenset((*ASSETS, "dashboard.json"))
COMPETITOR_SEED = Path(__file__).resolve().parents[1] / "deploy/hourly/competitor_seed.json"


def current_release(public):
    link = public / "current"
    active = link.resolve(strict=True)
    if (not link.is_symlink() or active.parent != (public / "releases").resolve(strict=True)
            or not re.fullmatch(r"[0-9a-f]{64}", active.name)):
        raise ValueError("上线版本链接与发布目录不匹配")
    return active


def validate_guest_data(data):
    if not isinstance(data, dict) or type(data.get("generated_at")) is not int:
        raise ValueError("缺少快照导出时间")
    for name in ("sources", "items", "keywords", "news", "hotspots", "competitors"):
        if not isinstance(data.get(name), list):
            raise ValueError("公开快照缺少记录列表")
    from .public_competitors import validate
    validate(data["competitors"])
    official = {src["label"]: k for k, src in SOURCES.items() if src.get("public_ai")}
    social = {v: k for k, v in PLATFORM_NAMES.items()}
    for section in ("news", "hotspots"):
        for row in data[section]:
            url = row["url"]
            title = row["title"]
            parts = urlsplit(url)
            if not title or CODEX.search(title) or parts.query or parts.fragment:
                raise ValueError("公开栏目含范围外标题或链接")
            if row["source"] in official:
                valid = valid_article_url(official[row["source"]], url)
            elif row["source"] in social:
                platform = social[row["source"]]
                ext = parts.path.rstrip("/").rsplit("/", 1)[-1]
                kind = "note" if parts.path.startswith("/note/") else "video"
                valid = url == social_url(platform, ext, kind)
            else:
                valid = False
            if not valid:
                raise ValueError("公开栏目原文与获准来源不一致")


def install_release(archive, public, old):
    sha = hashlib.sha256(archive.read_bytes()).hexdigest()
    releases = public / "releases"
    target = releases / sha
    with tarfile.open(archive, "r:gz") as tar:
        members = tar.getmembers()
        if (len(members) != len(ASSET_NAMES) or {m.name for m in members} != ASSET_NAMES
                or not all(m.isfile() for m in members)):
            raise ValueError("归档必须恰好包含四个公开文件")
        assets = {m.name: tar.extractfile(m).read() for m in members}
    data = json.loads(assets["dashboard.json"])
    validate_guest_data(data)
    if not target.exists():
        with tempfile.TemporaryDirectory(dir=releases) as folder:
            stage = Path(folder) / "release"
            site = stage / "ai-dashboard"
            site.mkdir(parents=True)
            stage.chmod(0o755)
            site.chmod(0o755)
            for name, content in assets.items():
                dest = site / name
                dest.write_bytes(content)
                dest.chmod(0o644)
            stage.rename(target)
    site = target / "ai-dashboard"
    if ({p.name for p in site.iterdir()} != ASSET_NAMES
            or any((site / n).read_bytes() != buf for n, buf in assets.items())):
        raise ValueError("写入后的公开文件与归档不符")
    if current_release(public) != old:
        raise RuntimeError("采集期间已有其他版本上线，本轮停止切换")
    temporary = public / (".next-" + uuid4().hex)
    try:
        temporary.symlink_to(Path("releases") / sha)
        os.replace(temporary, public / "current")
    finally:
        temporary.unlink(missing_ok=True)
    return {"release": sha, "previous_release": old.name, "generated_at": data["generated_at"],
            "news": len(data["news"]), "hotspots": len(data["hotspots"]),
            "scored_hotspots": sum(row.get("value_score", {}).get("total_score") is not None for row in data["hotspots"]),
            "competitor_accounts": len(data["competitors"]),
            "competitor_works": sum(len(a["items"]) for a in data["competitors"]),
            "competitor_observations": sum(len(w["history"]) for a in data["competitors"] for w in a["items"]),
            "json_sha256": hashlib.sha256(assets["dashboard.json"]).hexdigest()}


def save_receipt(path, report):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, path)


def execute(state=STATE, public=PUBLIC, baseline=BASELINE, *, competitor_seed_path=None):
    """The timer, a catch-up trigger and operator retries share the same lock."""
    with (state / "refresh.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"state": "skipped", "reason": "本轮已有执行器"}
        done = state / "last-success.json"
        now = time.time()
        if done.exists():
            elapsed = now - json.loads(done.read_text())["finished"]
            if 0 <= elapsed < 120:
                return {"state": "skipped", "reason": "定时器触发时间重叠，近期已有成功发布"}
        report = {"started": now, "invocation_id": os.environ.get("INVOCATION_ID")}
        try:
            old = current_release(public)
            required = int(os.getenv("EDU_MIN_FREE_MIB", "256")) * 1024**2
            if min(shutil.disk_usage(p).free for p in (state, public)) < required:
                raise OSError("剩余磁盘空间低于配置的发布保留量")
            store = Store(state / "intelligence.sqlite")
            with store.connect() as db:
                cfg = config(db)
            budgets = ("datax_daily_usd", "datax_max_call_usd", "daily_model_usd", "daily_model_calls")
            if any(cfg[k] for k in budgets):
                store.configure({**cfg, **dict.fromkeys(budgets, 0)})
            ledger_query = "select (select count(*) from datax_calls), (select count(*) from cost_ledger)"
            with store.connect() as db:
                before = tuple(db.execute(ledger_query).fetchone())
            if competitor_seed_path is not None:
                from . import competitor_seed, free_peer_refresh
                report["competitor_seed"] = competitor_seed.seed_if_needed(store, competitor_seed_path)
                report["competitor_refresh"] = free_peer_refresh.run(store)
            with tempfile.TemporaryDirectory(dir=state) as work:
                package = Path(work) / "guest.tar.gz"
                result = public_refresh.run(store, package, "人工智能", baseline=baseline)
                with store.connect() as db:
                    after = tuple(db.execute(ledger_query).fetchone())
                report.update(collections=result["collections"], classification=result["classification"], scoring=result.get("scoring"),
                              datax_calls=after[0] - before[0], model_calls=after[1] - before[1])
                if before != after:
                    raise RuntimeError("免费刷新出现额外计费流水")
                if (not result["archive"] or (result["classification"] or {}).get("state") != "success"
                        or (result.get("scoring") or {}).get("state") != "success"):
                    raise ValueError("本轮采集、分类或评分未成功，沿用上一版")
                report.update(install_release(package, public, old))
            report.update(state="published", finished=time.time())
            save_receipt(done, report)
        except Exception as exc:
            report.update(state="failed", finished=time.time(), error=f"{type(exc).__name__}: {exc}")
        save_receipt(state / "last-run.json", report)
        return report


def main():
    os.umask(0o077)
    report = execute(competitor_seed_path=COMPETITOR_SEED)
    print(json.dumps(report, ensure_ascii=False), flush=True)
    return int(report["state"] == "failed")


if __name__ == "__main__":
    sys.exit(main())
