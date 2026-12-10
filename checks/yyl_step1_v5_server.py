"""Disposable UI acceptance: real HTTP/FFmpeg, explicitly simulated v5/Whisper/Codex.

No production DB, external requests, paid models, or 18746 process access.
"""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from intelligence import materials, service, store, yyl_teardown as teardown

REPORT = '''# 拆解：隔离验收合成作品

## 一、可复用爆款公式
- **选题公式**：核对输入后演示一个可验证动作
- **结构公式**：输入 → 操作 → 核验

## 二、画面 + 口播逐段拆解
| 段落 | 时间 | 画面 | 口播 | 协同方式 | 为什么有效 |
|---|---|---|---|---|---|
| 开头 | 0–2 秒 | 合成测试画面 | 完整测试口播 | 并排核对 | 明确操作条件 |

## 三、人设与内容定位
这是隔离验收合成样本，不能推断真实账号规律。

## 最值得我抄的 3 个点
1. 核对输入
2. 展示动作
3. 保留证据
'''


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--folder', required=True)
    parser.add_argument('--port', type=int, default=18787)
    args = parser.parse_args()
    folder = Path(args.folder).resolve()
    if not str(folder).startswith(('/tmp/', '/private/tmp/')) or args.port == 18746:
        raise ValueError('必须使用 /tmp 隔离目录和隔离端口')
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'benchmarks').mkdir(exist_ok=True)
    db = store.Store(folder / 'test.sqlite')
    video = folder / 'fixture.mp4'
    subprocess.run([materials.ffmpeg(), '-nostdin', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=320x180:rate=10:duration=2',
                    '-f', 'lavfi', '-i', 'sine=frequency=440:duration=2', '-c:v', 'libx264', '-c:a', 'aac', str(video)], capture_output=True, check=True)
    http = service.LocalServer(('127.0.0.1', args.port), db, service.load_keys(folder / 'access.json'), local_role='admin')
    with db.tx() as con:
        con.execute('UPDATE reference_schedule SET enabled=0,next_at=NULL')
    original_heartbeat = teardown._run_heartbeat
    original_which = shutil.which
    original_v5 = teardown._dtk_v5_fetch
    original_advance = teardown.progress.advance

    def curl(url, output, **kwargs):
        time.sleep(.6)
        if '/auth/demo' in url:
            data = dict(enabled=True, username='fixture-user', password='fixture-password')
        elif '/auth/login' in url:
            kwargs['cookie'].write_text('fixture-cookie')
            data = dict(ok=True)
        elif '/parse?' in url:
            data = dict(state='queued', task_id='fixture-task')
        elif '/tasks/' in url:
            data = dict(state='completed', result=dict(title='隔离验收合成作品', description='合成视频', tags=['测试'],
                        author=dict(nickname='验收样本', stats=dict(follower_count=1000, total_digg=5000)),
                        stats=dict(digg_count=100, collect_count=50),
                        media=dict(video=dict(url='https://example.com/fixture.mp4'))))
        else:
            shutil.copyfile(video, output)
            return 200
        output.write_text(json.dumps(dict(success=True, data=data)))
        return 202 if '/parse?' in url else 200

    def heartbeat(args, **kwargs):
        if args[0] == 'fixture-whisper':
            output = Path(args[1]).with_suffix('.txt')
            args = ['/usr/bin/python3', '-c', 'import sys,time; from pathlib import Path; time.sleep(4); Path(sys.argv[1]).write_text("完整测试口播。")', str(output)]
        return original_heartbeat(args, **kwargs)

    def codex(body):
        original_heartbeat(['/usr/bin/python3', '-c', 'import time; time.sleep(4)'], timeout=10,
                           stage=3, start=80, end=93, detail='Codex 正在结合接触表撰写原版 Markdown 拆解报告')
        return REPORT

    def paced(*args, **kwargs):
        original_advance(*args, **kwargs)
        time.sleep(.25)

    with ExitStack() as stack:
        for target, name, value in ((teardown, '_curl_request', curl), (teardown, '_url_source', lambda _: {}),
            (teardown, '_prepare_native', lambda *a: {}), (teardown, '_fallback_url', lambda *a: {}),
            (teardown, '_dtk_v5_fetch', lambda identified, *a: {} if identified.get('external_id') == 'blocked' else original_v5(identified, *a)),
            (teardown, '_run_heartbeat', heartbeat), (teardown, '_run_native_codex', codex),
            (teardown.reference_codex, 'ready', lambda: True), (teardown, '_probe_local_docs', lambda _: False),
            (teardown, '_fetch', lambda *a, **k: (_ for _ in ()).throw(OSError('fixture offline'))),
            (teardown.shutil, 'which', lambda name: 'fixture-whisper' if name == 'whisper' else original_which(name)),
            (teardown.progress, 'advance', paced)):
            stack.enter_context(patch.object(target, name, side_effect=value))
        print(json.dumps(dict(origin=f'http://127.0.0.1:{args.port}', database=str(db.path), fixture_mode=True)), flush=True)
        try:
            http.serve_forever()
        finally:
            http.server_close()


if __name__ == '__main__':
    main()
