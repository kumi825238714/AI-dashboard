#!/usr/bin/env python3
import argparse
import json
import os
import sys
import threading
from pathlib import Path

from intelligence import jobs
from intelligence.service import LocalServer, load_keys
from intelligence.store import Store, pack, task_row

ROOT=Path(__file__).resolve().parent


def queue_loop(store, event, *, schedule=True):
    """Consume ready/approved tasks independently of periodic task creation."""
    import time
    last = 0
    while not event.is_set():
        try:
            now = time.monotonic()
            if schedule and (now-last > 20 or not last):
                jobs.tick(store)
                last = now
            if jobs.run_one(store):
                continue
        except Exception as exc:
            print("调度异常", type(exc).__name__, file=sys.stderr, flush=True)
        event.wait(1)


def main():
    p=argparse.ArgumentParser(description="AI 教培热点情报总控")
    workspace_db = ROOT / "data/module-14/workspace/intelligence.sqlite"
    p.add_argument("--db", default=str(workspace_db if workspace_db.is_file() else ROOT / "data/intelligence.sqlite"))
    sub=p.add_subparsers(dest="command",required=True)
    public=sub.add_parser("export-public",help="从数据库生成仅含公开展示文件的压缩包")
    public.add_argument("--archive",required=True,help="输出 .tar.gz 路径")
    refresh=sub.add_parser("refresh-public",help="单次免费采集国内官方来源和 B 站、按范围分类并导出游客包")
    refresh.add_argument("--archive",required=True,help="输出 .tar.gz 路径")
    refresh.add_argument("--bili-query",default="人工智能",help="B 站按发布时间排序的 AI 关键词")
    material=sub.add_parser("analyze-material",help="分析经授权的本地素材并关联已有内容")
    material.add_argument("platform",choices=["douyin","xiaohongshu","bilibili"])
    material.add_argument("external_id")
    material.add_argument("file",type=Path)
    material.add_argument("--part",type=int,help="B 站分 P 编号")
    material.add_argument("--provenance",required=True,help="经核对的素材授权来源")
    full=sub.add_parser("attach-structure-video",help="对照平台快照，分析本地授权完整视频的画面变化")
    full.add_argument("platform",choices=["douyin","xiaohongshu","bilibili"])
    full.add_argument("external_id")
    full.add_argument("file",type=Path)
    full.add_argument("--provenance",required=True,help="本地完整素材的授权来源")
    full.add_argument("--observations",type=Path,help="操作员结合授权完整作品核验的可见表现与时间码 JSON")
    full.add_argument("--change-threshold",type=int,default=24,help="相邻灰阶采样的平均绝对差阈值（1–255）")
    server=sub.add_parser("serve")
    server.add_argument("--port",type=int,default=18746)
    server.add_argument("--no-worker",action="store_true")
    server.add_argument("--no-schedule",action="store_true",help="消费已就绪/已审批队列，不自动派发周期任务")
    server.add_argument("--require-role-login",action="store_true",help="本机默认只读，编辑和审批须使用角色密钥登录")
    server.add_argument("--reference-worker",action="store_true",help="停用通用队列时仍运行免费的参考视频调度")
    en=sub.add_parser("enqueue")
    en.add_argument("kind",choices=jobs.KINDS)
    en.add_argument("input",help="JSON 对象或 @本地文件")
    en.add_argument("--depends",action="append",default=[])
    worker=sub.add_parser("work")
    worker.add_argument("--limit",type=int,default=1)
    sub.add_parser("tick")
    visit=sub.add_parser("view-link",help="生成两分钟有效的一次性只读登录链接")
    visit.add_argument("--port",type=int,default=18746)
    inspect=sub.add_parser("task")
    inspect.add_argument("id")
    args=p.parse_args()
    os.umask(0o077)
    if args.command=="export-public":
        from intelligence.public_release import write_release
        write_release(args.db,args.archive)
        return
    store=Store(args.db)
    if args.command=="refresh-public":
        from intelligence.public_refresh import run
        result=run(store,args.archive,args.bili_query)
        print(pack(result))
        return 0 if result["archive"] else 1
    elif args.command=="serve":
        base=Path(store.path).parent
        keys=load_keys(base/"access.json")
        http=LocalServer(("127.0.0.1",args.port),store,keys,local_role="viewer" if args.require_role_login else "admin")
        event=threading.Event()
        if not args.no_worker:
            threading.Thread(target=queue_loop,args=(store,event),kwargs={"schedule":not args.no_schedule},daemon=True).start()
        if not args.no_worker or args.reference_worker:
            from intelligence import reference_schedule
            threading.Thread(target=reference_schedule.loop,args=(store,event),daemon=True).start()
        print(f"http://127.0.0.1:{http.server_port}  本机访问密钥文件：{base/'access.json'}",flush=True)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            event.set()
            http.server_close()
    elif args.command=="attach-structure-video":
        from intelligence import structure_media
        try:
            print(pack(structure_media.attach(store,args.platform,args.external_id,args.file,args.provenance,args.change_threshold,args.observations)))
        except (OSError,ValueError) as exc:
            p.error(str(exc))
    elif args.command=="analyze-material":
        from intelligence.materials import attach
        try:
            print(pack(attach(store,args.platform,args.external_id,args.file,args.provenance,args.part)))
        except (OSError,ValueError) as exc:
            p.error(str(exc))
    elif args.command=="view-link":
        import hashlib,secrets,time
        token="visit-"+secrets.token_urlsafe(32)
        with store.tx() as c:
            c.execute("delete from tickets where expires<=?",(time.time(),))
            c.execute("insert into tickets values(?,?)",(hashlib.sha256(token.encode()).hexdigest(),time.time()+120))
        print(f"http://127.0.0.1:{args.port}/#"+token)
    elif args.command=="enqueue":
        val=args.input
        data=json.loads(Path(val[1:]).read_text() if val.startswith("@") else val)
        with store.tx() as c:
            print(jobs.create(c,args.kind,data,args.depends))
    elif args.command=="tick":
        jobs.tick(store)
    elif args.command=="work":
        for _ in range(args.limit):
            task=jobs.run_one(store)
            if not task:
                break
            print(task)
    else:
        with store.connect() as c:
            r=c.execute("select * from tasks where id=?",(args.id,)).fetchone()
            if r:
                print(pack(task_row(c,r,True)))
            else:
                p.error("任务不存在")
if __name__=="__main__":
    sys.exit(main())
