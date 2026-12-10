"""Disposable acceptance server: real handlers/media, explicit zero-cost fixtures."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from intelligence import (jobs, operation_progress, reference_codex, reference_listen,
                          reference_watch, service, store, yyl_teardown)
from tests.test_reference_vision import images, transport
from tests.test_news_workspace import rss


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--folder',required=True)
    parser.add_argument('--port',type=int,default=18782)
    args=parser.parse_args()
    folder=Path(args.folder).resolve()
    if not str(folder).startswith(('/tmp/','/private/tmp/')) or args.port==18746:
        raise ValueError('只允许 /tmp 数据库和隔离端口')
    db=store.Store(folder/'test.sqlite')
    http=service.LocalServer(('127.0.0.1',args.port),db,service.load_keys(folder/'access.json'),local_role='admin')
    with db.tx() as c:
        c.execute('UPDATE reference_schedule SET enabled=0,next_at=NULL')
        c.execute("UPDATE reference_run SET state='failed' WHERE state='running'")
        c.execute("UPDATE reference_watch SET state='failed' WHERE state IN ('watching','analyzing')")
    video=dict(code=0,data=dict(result=[dict(bvid='BV9999999999',title='验收 AI 教程：进度演示（合成测试样本）',duration=2.15,
               pubdate=int(store.stamp()-60),stat=dict(like=1000,reply=80,favorite=800,share=300))]))
    jobs.run_free(db,'collect',dict(platform='bilibili',scope='keyword',query='验收 AI 教程'),fetch=lambda _:video)
    with db.connect() as c:
        cid=c.execute("SELECT id FROM raw_content WHERE external_id='BV9999999999'").fetchone()[0]
        sid=c.execute('SELECT id FROM metric_snapshot WHERE content=? ORDER BY at DESC,id DESC LIMIT 1',(cid,)).fetchone()[0]
    with patch.object(reference_codex,'ready',return_value=True):
        reference_watch.start(db,dict(content_id=cid,snapshot_id=sid,provider='codex',authorized=True,approve_calls=1),
            send=lambda *a,**k:dict(state='success',duration=2.15,frames=images()),transport=transport,background=False)
    network_original=jobs.network
    def network(db,platform):
        if platform=='bilibili':
            return lambda _:video
        if platform=='webintel':
            def fetch(url):
                time.sleep(.6)
                if 'google' in url or 'bing' in url or url.endswith('.xml'):
                    return rss(url='https://www.yn.gov.cn/news/unified-progress.html',title='AI 教育进度验收隔离样本')
                return '<html><title>AI 教育进度验收隔离样本</title><ul><li><a href="/news/unified-progress.html">人工智能教育职业培训进度验收样本</a><time>2026-12-10</time></li></ul><article><p>这是隔离验收资料，用于测试原文摘要、公开来源采集与进度展示。</p></article></html>'
            return fetch
        raise ValueError('隔离验收禁止付费或未注入平台请求')
    advance=operation_progress.advance
    def paced(*a,**k):
        advance(*a,**k)
        if operation_progress.current_kind():
            time.sleep(.55)
    sound=dict(windows=[dict(start=t,end=t+.975,scores=dict(speech=.98,music=.04)) for t in (0,.24,.48,.72,.96,1.175)],
               duration=2.15,levels=[-15.]*43,periodic=[180.]*43)
    with ExitStack() as stack:
        stack.enter_context(patch.object(jobs,'network',side_effect=network))
        stack.enter_context(patch.object(reference_codex,'ready',return_value=False))
        stack.enter_context(patch.object(yyl_teardown,'_fetch',side_effect=OSError('隔离验收网络关闭')))
        stack.enter_context(patch.object(reference_listen,'_run',return_value=sound))
        stack.enter_context(patch.object(operation_progress,'advance',side_effect=paced))
        print(json.dumps(dict(origin='http://127.0.0.1:'+str(args.port),database=str(db.path),fixture_mode=True,cid=cid,sid=sid)),flush=True)
        try:
            http.serve_forever()
        finally:
            http.server_close()


if __name__=='__main__':
    main()
