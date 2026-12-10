"""One real Gemini subscription smoke in a disposable database; no paid API calls."""
import argparse
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from intelligence import operation_progress, operations, yyl_prompt, yyl_studio, yyl_teardown
from intelligence.store import Store


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--folder', required=True)
    parser.add_argument('--kind', choices=('prompt', 'teardown'), default='prompt')
    args = parser.parse_args()
    root = Path(args.folder).resolve()
    if not str(root).startswith(('/tmp/', '/private/tmp/')):
        raise ValueError('必须使用 /tmp 隔离目录')
    root.mkdir(parents=True, exist_ok=True)
    if not yyl_teardown.agy_executable():
        raise ValueError('本机 agy 不可用；本验收不使用付费 API 替代')
    db = Store(root / 'live-gemini.sqlite')
    with db.connect() as con:
        operations.initialize(con)
    project = yyl_studio.write(db, dict(action='create_project', title='Gemini 真实订阅冒烟'))['project']
    events, original = [], operation_progress.advance
    op_id = 'live-gemini-' + project['id']
    def advance(*args, **kwargs):
        original(*args, **kwargs)
        events.append(operation_progress.get(op_id))
    began = time.monotonic()
    with operation_progress.bind(op_id), patch.object(operation_progress, 'advance', side_effect=advance):
        if args.kind == 'prompt':
            result = yyl_prompt.generate_prompts(db, project, dict(script_text='小猫抬起前爪，轻敲木门。门里传来两声轻响。',
                short_style='one_take', segment_max_seconds=9, provider='gemini', speed='deep'), 'editor')
            document, native, validation = result['full_markdown'], result['native_document'], result['validation']
            segment_count = len(result['segments'])
        else:
            result = yyl_teardown.run_breakdown(db, project, dict(source_mode='paste', title='隔离验收：核验输入的小练习',
                pasted_text='先把输入写清楚，再只改一个条件。把两次结果并排，检查差异。最后换成自己的例子再做一次。',
                provider='gemini', speed='deep'), 'editor', benchmarks_dir=root / 'benchmarks')
            document, native = result['markdown_report'], result['generation']['provider'] == 'gemini'
            validation, segment_count = {'valid': yyl_teardown._valid_analysis(result)}, len(result['timeline_alignment'])
    with db.connect() as con:
        ledger = [dict(row) for row in con.execute('SELECT provider,reserved_usd,actual_usd,state FROM cost_ledger')]
    passed = (result['generation']['provider'] == 'gemini' and result['generation']['model'] == 'gemini-4-carbon-high'
              and result['generation']['subscription'] and native
              and '鱼亦乐' not in document and segment_count > 0
              and bool(ledger) and all(row['reserved_usd'] == 0 and row['actual_usd'] == 0 for row in ledger))
    report = dict(passed=passed, elapsed_seconds=round(time.monotonic()-began, 2), database=str(db.path),
                  kind=args.kind, generation=result['generation'], status=result['status'], validation=validation,
                  segment_count=segment_count, bytes=len(document.encode()), ledger=ledger,
                  progress=events, scope='真实本机 agy Carbon High；未注入生成响应，未访问正式库或付费 API')
    (root / 'live-gemini-document.md').write_text(document)
    (root / 'live-gemini-report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps({k:v for k,v in report.items() if k != 'progress'}, ensure_ascii=False, indent=2))
    if not passed:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
