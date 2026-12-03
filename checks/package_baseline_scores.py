"""Build a public score supplement from an accepted guest baseline and scoring run."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import sys
import tarfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from intelligence.public_continuity import BASELINE_SHA256
from intelligence.public_export import build_snapshot


def build(source, baseline, run, output):
    with tarfile.open(baseline, "r:gz") as tar:
        original = tar.extractfile("dashboard.json").read()
    if hashlib.sha256(original).hexdigest() != BASELINE_SHA256:
        raise ValueError("历史归档与已验收快照不符")
    expected = {row["url"]: row for row in json.loads(original)["hotspots"]}
    scores = {}
    for row in build_snapshot(source, scoring_id=run)["hotspots"]:
        score = row.pop("value_score", None)
        if expected.get(row["url"]) != row or not score or score["policy_version"] != 1:
            raise ValueError("历史记录或初始评分策略不匹配")
        scores[row["url"]] = score
    if scores.keys() != expected.keys():
        raise ValueError("历史评分清单不完整")
    payload = {"baseline_sha256": BASELINE_SHA256, "scores": scores}
    raw = json.dumps(payload, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")).encode()
    output.write_bytes(gzip.compress(raw, mtime=0))
    print(f"{len(scores)} 条原始快照热点及默认策略评分")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("source", "baseline", "output"):
        parser.add_argument("--" + option, type=Path, required=True)
    parser.add_argument("--run", required=True)
    args = parser.parse_args()
    build(args.source, args.baseline, args.run, args.output)
