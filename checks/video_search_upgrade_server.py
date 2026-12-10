"""Disposable Chrome acceptance server. Synthetic media/model fixtures, no paid calls."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys
import time
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from intelligence import jobs, reference_codex, reference_file, reference_vision, service, store
from tests.test_reference_vision import transport


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--copy-from',required=True)
    parser.add_argument('--folder',required=True)
    parser.add_argument('--port',type=int,default=18778)
    parser.add_argument('--progress',action='store_true',help='20 秒合成原件按实际播放速度解码，便于截图真实进度')
    args=parser.parse_args()
    folder=Path(args.folder).resolve()
    if not str(folder).startswith('/tmp/') and not str(folder).startswith('/private/tmp/'):
        raise ValueError('验收数据库必须位于 /tmp')
    if args.port==18746:raise ValueError('禁止使用正式服务端口')
    folder.mkdir(parents=True,exist_ok=True)
    target=folder/'intelligence.sqlite'
    if target.exists():raise ValueError('使用新的隔离数据库目录，避免覆盖已有证据')
    with sqlite3.connect(Path(args.copy_from).resolve().as_uri()+'?mode=ro',uri=True) as source, sqlite3.connect(target) as dest:
        source.backup(dest)
    db=store.Store(target)
    keys=service.load_keys(folder/'access.json')
    http=service.LocalServer(('127.0.0.1',args.port),db,keys,local_role='admin')
    with db.tx() as c:
        c.execute('UPDATE reference_schedule SET enabled=0,next_at=NULL')
        c.execute("UPDATE reference_watch SET state='failed' WHERE state IN ('watching','analyzing')")
        c.execute("UPDATE reference_run SET state='failed' WHERE state='running'")
    fixture=dict(code=0,data=dict(result=[dict(bvid='BV9999999999',title='验收 AI 教程：如何三步制作动效（合成测试样本）',
                    duration=20 if args.progress else 2.2,pubdate=int(store.stamp()-60),stat=dict(like=1000,reply=80,favorite=800,share=300))]))
    jobs.run_free(db,'collect',dict(platform='bilibili',scope='keyword',query='验收 AI 教程'),fetch=lambda _:fixture)
    original=reference_vision.analyze
    def model_fixture(*a):
        if args.progress:time.sleep(4)
        return transport(*a)
    def analyze(*a,**k):return original(*a,transport=model_fixture,**k)
    decoder=reference_file._run
    def paced_decode(command,**kwargs):
        if args.progress and kwargs.get('on_progress'):
            index=command.index('-i');command=command[:index]+['-readrate','1']+command[index:]
        return decoder(command,**kwargs)
    # Explicit fixture mode: never invoke a paid model or real provider while clicking UI.
    with patch.object(reference_codex,'ready',return_value=True),patch.object(reference_vision,'analyze',side_effect=analyze),\
            patch.object(jobs,'network',return_value=lambda _:fixture),patch.object(reference_file,'_run',side_effect=paced_decode):
        print(json.dumps(dict(origin=f'http://127.0.0.1:{args.port}',db=str(target),fixture_mode=True)),flush=True)
        try:http.serve_forever()
        finally:http.server_close()


if __name__=='__main__':main()
