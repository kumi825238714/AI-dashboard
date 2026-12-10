#!/usr/bin/env python3
"""Explicit, reversible rollback. Dry-run is the default; never deletes a worktree."""
import argparse
import json
import sqlite3
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ANCHOR = "checkpoint/pre-fusion-v2-20261210"
EXPECTED = "a8658e797c8a1a48b40ac85ba9d88a6397f69d27"
REPO = Path(__file__).resolve().parents[1]
def primary_checkout():
    """Worktrees share the original workspace backup, not an empty child data folder."""
    try:
        value=subprocess.run(["git","-C",str(REPO),"rev-parse","--git-common-dir"],capture_output=True,text=True,check=True).stdout.strip()
        common=(REPO/value).resolve()
        return common.parent if common.name==".git" else REPO
    except (OSError,subprocess.CalledProcessError):
        return REPO


DB = primary_checkout() / "data/module-14/workspace/intelligence.sqlite"
BACKUP = DB.parent / "backups/intelligence-pre-fusion-v2-470f3a6.sqlite"


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def inspect_db(path):
    path = Path(path)
    result = dict(path=str(path), exists=path.is_file(), size_bytes=path.stat().st_size if path.is_file() else 0)
    if result["exists"]:
        try:
            with sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True) as c:
                result["integrity"] = c.execute("PRAGMA integrity_check").fetchone()[0]
                result["tables"] = c.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
        except sqlite3.Error as exc:
            result["integrity"] = "invalid: " + str(exc)
    else:
        result["integrity"] = "missing"
    return result


def status(repo=REPO, backup=BACKUP):
    try:
        anchor = git(repo, "rev-parse", ANCHOR+"^{commit}")
    except subprocess.CalledProcessError:
        anchor = None
    return dict(head=git(repo, "rev-parse", "HEAD"), dirty=bool(git(repo, "status", "--porcelain")),
                anchor=ANCHOR, anchor_commit=anchor, anchor_matches=bool(anchor and anchor.startswith(EXPECTED)),
                backup=inspect_db(backup))


def restore_code(repo=REPO, *, apply=False):
    report = status(repo)
    if not report["anchor_matches"]:
        raise ValueError(f"回退锚点缺失或不是预期 {EXPECTED}，未修改代码")
    report.update(operation="restore-code", applied=False, plan="保存 HEAD 标签；未提交更改 stash（含未跟踪文件）；检出锚点 detached HEAD，忽略文件不删除")
    if not apply:
        return report
    now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    snapshot = "checkpoint/pre-fusion-rollback-"+now
    git(repo, "tag", snapshot, "HEAD")
    report["head_snapshot"] = snapshot
    if report["dirty"]:
        git(repo, "stash", "push", "--include-untracked", "-m", snapshot)
        report["stash_snapshot"] = git(repo, "rev-parse", "stash@{0}")
        if git(repo, "status", "--porcelain"):
            raise ValueError("仍有未保存更改（可能属于子模块），已保留快照并停止检出")
    git(repo, "switch", "--detach", ANCHOR)
    report.update(applied=True, head=git(repo,"rev-parse","HEAD"), recovery="git switch --detach "+snapshot+"；需要时 git stash apply <stash_snapshot>（不要使用 pop）")
    return report


def restore_db(target, backup, *, apply=False):
    target, backup = Path(target).resolve(), Path(backup).resolve()
    source, current = inspect_db(backup), inspect_db(target)
    if target == backup or source["integrity"] != "ok" or source.get("tables",0) == 0:
        raise ValueError("备份必须是完整且非空的独立 SQLite 数据库")
    if not current["exists"] or current["integrity"] != "ok":
        raise ValueError("当前数据库不存在或损坏，无法先热备，停止恢复")
    report = dict(operation="restore-db", applied=False, source=source, target=current,
                  plan="先 Connection.backup 热备当前库并校验，再通过 SQLite backup 原位恢复；保留 WAL 一致性")
    if not apply:
        return report
    now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    folder = target.parent/"backups"
    folder.mkdir(parents=True,exist_ok=True)
    safety = folder/("pre-rollback-"+now+".sqlite")
    with sqlite3.connect(target,timeout=30) as live, sqlite3.connect(safety) as saved:
        live.backup(saved)
    if inspect_db(safety)["integrity"] != "ok":
        raise ValueError("当前库热备校验失败，未恢复")
    try:
        with sqlite3.connect(backup.as_uri()+"?mode=ro",uri=True,timeout=30) as src, sqlite3.connect(target,timeout=30) as dst:
            src.backup(dst)
        if inspect_db(target)["integrity"] != "ok":
            raise ValueError("恢复后的数据库完整性检查失败")
    except Exception:
        with sqlite3.connect(safety.as_uri()+"?mode=ro",uri=True) as src, sqlite3.connect(target,timeout=30) as dst:
            src.backup(dst)
        raise
    report.update(applied=True, safety_backup=str(safety), restored=inspect_db(target))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    operation=parser.add_mutually_exclusive_group(required=True)
    operation.add_argument("--status",action="store_true")
    operation.add_argument("--restore-code",action="store_true")
    operation.add_argument("--restore-db",action="store_true")
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run",action="store_true")
    mode.add_argument("--apply",action="store_true")
    parser.add_argument("--backup-file",type=Path,default=BACKUP)
    parser.add_argument("--db",type=Path,default=DB)
    parser.add_argument("--repo",type=Path,default=REPO)
    args=parser.parse_args()
    try:
        result=status(args.repo,args.backup_file) if args.status else restore_code(args.repo,apply=args.apply) if args.restore_code else restore_db(args.db,args.backup_file,apply=args.apply)
        print(json.dumps(result,ensure_ascii=False,indent=2))
    except (ValueError,sqlite3.Error,OSError,subprocess.CalledProcessError) as exc:
        print(json.dumps(dict(error=str(exc),applied=False),ensure_ascii=False))
        return 1
    return 0


if __name__=="__main__":
    raise SystemExit(main())
