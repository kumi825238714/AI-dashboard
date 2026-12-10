"""Disposable browser fixture: real HTTP and persistence, simulated model outputs."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import shutil
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from intelligence import service, store, yyl_prompt, yyl_teardown

SAMPLE = Path(__file__).resolve().parents[1] / 'benchmarks/douyin-谷导鼓捣AI/2026-12-10-手把手带你做宠物AI搞笑视频-看完交作业.md'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--folder', required=True)
    parser.add_argument('--port', type=int, default=0)
    args = parser.parse_args()
    root = Path(args.folder).resolve()
    if not str(root).startswith(('/tmp/', '/private/tmp/')) or args.port == 18746:
        raise ValueError('必须使用 /tmp 隔离目录与独立端口')
    archive = root / 'benchmarks' / SAMPLE.parent.name / SAMPLE.name
    archive.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(SAMPLE, archive)
    db = store.Store(root / 'browser.sqlite')
    server = service.LocalServer(('127.0.0.1', args.port), db, service.load_keys(root / 'access.json'), local_role='admin')
    with db.tx() as con:
        con.execute('UPDATE reference_schedule SET enabled=0,next_at=NULL')

    def fixture(body):
        system = body['messages'][0]['content']
        evidence = json.loads(body['messages'][1]['content'])
        if 'yyl-video-prompt' in system:
            blocks = yyl_prompt._compile(evidence['script_text'], evidence['options'])
            return '## 导演判断\n\n这是隔离验收合成文档。\n\n' + '\n\n'.join(b['full_block_markdown'] for b in blocks)
        if 'brief.json' in system:
            return json.dumps(dict(title='用[宠物]\n拍出原创小故事', template='popout', person_side='right', brand_name='@鱼亦乐'))
        return SAMPLE.read_text()

    with ExitStack() as stack:
        for target, name, value in ((yyl_teardown, '_run_native_gemini', fixture), (yyl_teardown, '_run_native_codex', fixture),
                                   (yyl_teardown.reference_codex, 'run', fixture), (yyl_teardown.reference_codex, 'ready', lambda: True),
                                   (yyl_teardown, 'agy_executable', lambda: '/fixture/agy'),
                                   (yyl_teardown, 'check_deps', lambda: {'summary': '隔离模型响应样本'})):
            stack.enter_context(patch.object(target, name, side_effect=value))
        stack.enter_context(patch.object(yyl_teardown.model, 'post', side_effect=AssertionError('Browser fixture cannot call a paid model')))
        print(json.dumps(dict(origin=f'http://127.0.0.1:{server.server_port}', database=str(db.path), fixture_mode=True)), flush=True)
        try:
            server.serve_forever()
        finally:
            server.server_close()


if __name__ == '__main__':
    main()
