"""Package the cloud collector from a committed Git tree, without local configuration."""
import argparse
import base64
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import tarfile
import textwrap

ROOT = Path(__file__).resolve().parents[2]
MODULES = """__init__ ai_scope articles bilibili catalog china_models classifier competitors competitor_seed competitor_insights competitor_jobs free_peer_refresh dataxapi douyin
entities evaluation events government_feeds hotspots hourly_publish insights jobs model
public_competitors public_continuity public_export public_refresh public_release quality store taxonomy value_scoring value_signals hotspot_video video_metrics video_ranking video_scope webintel xiaohongshu""".split()
FILES = sorted([f"intelligence/{name}.py" for name in MODULES] + [
    "public_web/index.html", "public_web/public.js", "web/style.css", "deploy/hourly/install.sh",
    "deploy/hourly/competitor_seed.json", "deploy/hourly/baseline-scores.json.gz",
    "deploy/hourly/edu-dashboard-refresh.service", "deploy/hourly/edu-dashboard-refresh.timer"])
KEY = re.compile(rb"\b(?:dx_[a-zA-Z0-9]{16,}|sk-(?:proj-)?[a-zA-Z0-9_-]{20,}|"
                 rb"AKIA[0-9A-Z]{16}|LTAI[0-9a-zA-Z]{16,})\b|-----BEGIN [A-Z ]*PRIVATE KEY-----")
CHUNK = 24000

BOOTSTRAP = r"""#!/bin/bash
set -euo pipefail
umask 022
runtime=/opt/edu-dashboard-refresh
sha=__SHA__
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
archive="$scratch/runtime.tar.xz"
verify=0
if [[ ${1:-} == --verify ]]; then verify=1; shift; fi
if (( $# )); then
    cat -- "$@" > "$archive"
else
    sed '1,/^__PAYLOAD__$/d' "$0" | base64 -d > "$archive"
fi
printf '%s  %s\n' "$sha" "$archive" | sha256sum -c -
if (( verify )); then tar -tJf "$archive"; exit 0; fi
[[ $(id -u) == 0 ]]
[[ -L /srv/edu-dashboard-public/current ]]
/usr/bin/python3 -c 'import sys,sqlite3,lzma; assert sys.version_info >= (3,9); assert sqlite3.connect(":memory:").execute("select json_valid(?)", ("{}",)).fetchone()[0]'
command -v systemctl >/dev/null
install -d -m 0755 -o root -g root "$runtime" "$runtime/releases"
exec 9>"$runtime/install.lock"
flock -x 9
target="$runtime/releases/$sha"
stage=$(mktemp -d "$runtime/releases/.stage-XXXXXX")
# All archive entries are first-party regular files in this SHA-validated package.
trap 'rm -rf -- "$scratch" "$stage"' EXIT
tar --no-same-owner -xJf "$archive" -C "$stage"
chmod 0755 "$stage"
(cd "$stage" && /usr/bin/python3 -B -c 'from intelligence.hourly_publish import main; from intelligence.public_refresh import run; from intelligence.public_continuity import read_baseline')
if [[ -e "$target" ]]; then
    diff -qr -- "$stage" "$target"
else
    mv -T -- "$stage" "$target"
fi
previous=
if [[ -L "$runtime/current" ]]; then previous=$(readlink "$runtime/current"); fi
[[ ! -e "$runtime/current" || -L "$runtime/current" ]]
next="$runtime/.next-$$"
ln -s "releases/$sha" "$next"
mv -Tf -- "$next" "$runtime/current"
if ! /bin/sh "$runtime/current/deploy/hourly/install.sh"; then
    if [[ -n "$previous" ]]; then
        ln -s "$previous" "$next"
        mv -Tf -- "$next" "$runtime/current"
    else
        unlink "$runtime/current"
    fi
    exit 1
fi
printf 'INSTALLED_RUNTIME %s\n' "$sha"
exit 0
"""


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def build(rev, out):
    commit = git("rev-parse", "--verify", rev + "^{commit}").decode().strip()
    short = commit[:7]
    prefix = "edu-hourly-" + short
    out.mkdir(exist_ok=True, parents=True)
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w:xz", format=tarfile.USTAR_FORMAT, preset=9) as tar:
        for name in FILES:
            tree = git("ls-tree", commit, "--", name).decode()
            if not tree.startswith(("100644 blob ", "100755 blob ")):
                raise ValueError(f"运行文件缺失或不是常规文件：{name}")
            blob = git("show", commit + ":" + name)
            if KEY.search(blob):
                raise ValueError(f"运行文件含敏感标记：{name}")
            entry = tarfile.TarInfo(name)
            entry.mode = 0o755 if name.endswith("/install.sh") else 0o644
            entry.size = len(blob)
            tar.addfile(entry, io.BytesIO(blob))
    payload = stream.getvalue()
    digest = hashlib.sha256(payload).hexdigest()
    names = {}

    def write(suffix, data):
        target = out / (prefix + suffix)
        target.write_bytes(data)
        names[target.name] = hashlib.sha256(data).hexdigest()
        return target

    write(".tar.xz", payload)
    script = BOOTSTRAP.replace("__SHA__", digest)
    activate = write("-activate.sh", script.encode())
    activate.chmod(0o700)
    data64 = "\n".join(textwrap.wrap(base64.b64encode(payload).decode(), 76))
    installer = write("-install.sh", (script + "__PAYLOAD__\n" + data64 + "\n").encode())
    installer.chmod(0o700)
    parts = [write(f".part-{n // CHUNK:02d}", payload[n:n + CHUNK]) for n in range(0, len(payload), CHUNK)]
    assert b"".join(p.read_bytes() for p in parts) == payload
    summary = {"commit": commit, "archive_sha256": digest, "archive_bytes": len(payload), "members": FILES,
               "artifacts": names, "chunks": [p.name for p in parts]}
    (out / (prefix + "-manifest.json")).write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rev", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    build(args.rev, args.out)
