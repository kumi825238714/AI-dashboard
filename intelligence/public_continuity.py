"""Carry the first cloud installation's previously published observations forward."""
import hashlib
import gzip
import json
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

from .insights import source_quality

# The last approved public dashboard before cloud scheduling. Its evidence and
# classification remain in the original workspace. Only its anonymous projection
# is inherited, with the actual observation/classification timestamps.
BASELINE_SHA256 = "117b780c69f8db8b317da82fa62b0211b1b33df069920d1ab6f20b49f5ce00dc"


def read_baseline(path):
    data = Path(path).read_bytes()
    if hashlib.sha256(data).hexdigest() != BASELINE_SHA256:
        raise ValueError("云端初始公开快照与已验收的 SHA-256 不符")
    baseline = json.loads(data)
    archive = Path(__file__).resolve().parents[1] / "deploy/hourly/baseline-scores.json.gz"
    with gzip.open(archive, "rt", encoding="utf-8") as handle:
        historical = json.load(handle)
    if historical["baseline_sha256"] == hashlib.sha256(data).hexdigest():
        for card in baseline["hotspots"]:
            score = historical["scores"].get(card["url"])
            if score:
                card["value_score"] = score
    return baseline


def _url_key(url):
    if not isinstance(url, str):
        return None
    try:
        parts = urlsplit(url)
        if parts.scheme == "https" and parts.hostname:
            return parts.hostname, parts.path.rstrip("/")
    except ValueError:
        pass
    return None


def _merge_items(current, historical):
    history = {_url_key(row["url"]): row for row in historical}
    merged = []
    for row in current:
        old = history.pop(_url_key(row["url"]), None)
        if old is not None:
            snapshots = {s["at"]: s for s in old["snapshots"]}
            snapshots.update((s["at"], s) for s in row["snapshots"])
            row = dict(row, first_seen=min(old["first_seen"], row["first_seen"]),
                       snapshots=sorted(snapshots.values(), key=lambda s: s["at"], reverse=True))
        merged.append(row)
    return sorted([*merged, *history.values()], key=lambda r: r["last_seen"], reverse=True)


def carry_forward(snapshot, baseline, db, stale_hours):
    """Merge only authenticated historical public rows the cloud has not assessed.

    The fixed baseline is never replaced by an hourly output. The cloud database
    is authoritative for every URL it has handled, including a rejected card.
    """
    # Cover even non-exportable raw documents, e.g. a previously-A item now
    # determined unrelated, or a rejected cluster with no public card.
    handled = {_url_key(row[0]) for row in db.execute(
        "select json_extract(body,'$.url') from raw_content where platform='webintel'")}
    handled.update(_url_key(row["url"]) for row in snapshot["items"])
    handled.update(_url_key(row["url"]) for row in snapshot["news"])
    for name in ("news", "hotspots"):
        snapshot[name].extend(row for row in baseline[name] if _url_key(row["url"]) not in handled)

    snapshot["items"] = _merge_items(snapshot["items"], baseline["items"])
    counts = Counter(row["platform"] for row in snapshot["items"])
    old_sources = {row["platform"]: row for row in baseline["sources"]}
    for row in snapshot["sources"]:
        platform = row["platform"]
        old = old_sources[platform]
        if (old["at"] or 0) > (row["at"] or 0):
            row["at"], row["status"] = old["at"], old["status"]
        observed_times = [v for v in (row["last_success_at"], old["last_success_at"]) if v is not None]
        row["last_success_at"] = max(observed_times, default=None)
        row["content_count"] = counts[platform]
        row["quality_status"] = source_quality(row["status"], row["last_success_at"], snapshot["generated_at"], stale_hours)
