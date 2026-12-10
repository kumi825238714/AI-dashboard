"""Native documents are immutable; extracted fields are only navigation aids."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from intelligence import materials, operations, yyl_prompt, yyl_remotion, yyl_studio, yyl_teardown, yyl_thumbnail
from intelligence.store import Store

SAMPLE = Path('/Users/kumi/Desktop/AI数据看板/benchmarks/douyin-谷导鼓捣AI/2026-12-10-手把手带你做宠物AI搞笑视频-看完交作业.md')
ROOT = Path(__file__).resolve().parents[1]


class VerbatimParity(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='yyl-parity-', dir='/tmp')
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.store = Store(self.folder / 'isolated.sqlite')
        with self.store.connect() as con:
            operations.initialize(con)
        self.project = yyl_studio.write(self.store, dict(action='create_project', title='原生报告验收'))['project']

    def copy_sample(self):
        target = self.folder / 'benchmarks' / SAMPLE.parent.name / SAMPLE.name
        target.parent.mkdir(parents=True)
        shutil.copyfile(SAMPLE, target)
        return target

    def test_sample_archive_load_is_byte_exact_and_extracts_eight_six_column_rows(self):
        path = self.copy_sample()
        result = yyl_studio.write(self.store, dict(action='load_benchmark_archive', project_id=self.project['id'], archive_relpath=str(path.relative_to(self.folder / 'benchmarks'))))['project']
        report = result['step1']
        self.assertEqual(report['markdown_report'].encode(), SAMPLE.read_bytes())
        self.assertEqual(len(report['timeline_alignment']), 8)
        self.assertTrue(all(len(row) == 6 for row in report['timeline_alignment']))
        self.assertIn('县城老板方言小剧场', result['script'])
        self.assertTrue(report['full_transcript'].endswith('学会没有,学会赶紧交作业,别光收藏。\n'))
        media = report['markdown_url'].split('/' + self.project['id'] + '/')[1]
        self.assertEqual(yyl_studio.safe_file(self.store, self.project['id'], media).read_bytes(), SAMPLE.read_bytes())
        self.assertEqual(len(yyl_studio.benchmark_archives(self.store)), 1)

    def test_archive_loader_rejects_traversal_symlinks_and_viewer(self):
        path = self.copy_sample()
        (path.parent / 'link.md').symlink_to(SAMPLE)
        self.assertEqual(len(yyl_studio.benchmark_archives(self.store)), 1)
        for relative in ('../x.md', str(SAMPLE), path.parent.name + '/link.md'):
            with self.assertRaises(ValueError):
                yyl_studio._archive_file(self.store, relative)
        with self.assertRaises(PermissionError):
            yyl_studio.write(self.store, dict(action='load_benchmark_archive'), 'viewer')

    def test_scan_absent_workspace_does_not_search_parent_or_desktop(self):
        with patch.object(yyl_studio, '_archive_root', return_value=self.folder / 'absent'):
            self.assertEqual(yyl_studio.benchmark_archives(self.store), [])

    def test_native_report_model_receives_all_skill_docs_and_preserves_report(self):
        expected = SAMPLE.read_bytes().decode()
        transcript = expected.split('## 完整文字转写稿\n\n')[1]
        def runner(body):
            self.assertNotIn('response_format', body)
            evidence = json.loads(body['messages'][1]['content'])
            self.assertEqual(len(evidence['skill_documents']), 5)
            self.assertIn('输出模板', evidence['skill_documents']['references/output-template.md'])
            return expected
        # Audio is evidence, including its final newline; it is not a summary field.
        source = dict(platform='douyin', granularity='single', full_transcript=transcript, transcript_status='transcribed', title='真实报告', evidence_level='video_frames_and_transcript')
        with patch.object(yyl_teardown, '_database_source', return_value=source):
            result = yyl_teardown.run_breakdown(self.store, self.project, dict(source_mode='content', content_id='fixture', provider='codex'), 'editor', runner=runner, benchmarks_dir=self.folder / 'benchmarks')
        self.assertEqual(result['markdown_report'], expected)
        self.assertEqual(Path(result['archive_path']).read_bytes(), expected.encode())
        self.assertIn('两段式连续剧情', result['markdown_report'])

    def test_model_cannot_summarize_or_replace_full_audio_transcript(self):
        expected = SAMPLE.read_text()
        result = yyl_teardown.run_breakdown(self.store, self.project, dict(source_mode='paste', pasted_text='真实完整第一句。\n完整第二句。', provider='codex'), 'editor', runner=lambda _: expected, benchmarks_dir=self.folder)
        self.assertTrue(result['markdown_report'].endswith('## 完整文字转写稿\n\n真实完整第一句。\n完整第二句。'))
        self.assertEqual(result['markdown_report'].count('## 完整文字转写稿'), 1)

    def test_native_prompt_document_and_director_notes_survive(self):
        options = yyl_prompt._options(dict(short_style='one_take'))
        block = yyl_prompt._compile('小猫伸出前爪，轻敲门扉。', options)[0]['full_block_markdown']
        document = '## 导演判断\n\n档位选择与理由：短视频，动作清晰。\n\n分段概览：段1｜纯文生｜无\n\n我的判断：爪子接触细写，风声轻写；备选是固定全景。\n\n' + block + '\n'
        def runner(body):
            evidence = json.loads(body['messages'][1]['content'])
            self.assertEqual(len(evidence['skill_documents']), 7)
            self.assertIn('丹眉', evidence['skill_documents']['examples/short-video.md'])
            return document
        result = yyl_prompt.generate_prompts(self.store, self.project, dict(script_text='小猫伸出前爪，轻敲门扉。', short_style='one_take'), 'editor', runner=runner)
        self.assertEqual(result['full_markdown'], document)
        self.assertEqual(result['director_notes'], document[:document.index('## 段1')])
        self.assertNotIn('背靠椅背', result['full_markdown'])
        self.assertNotIn('桌面纸卡', result['full_markdown'])
        self.assertTrue(json.loads(result['skill_validator_output'])['pass'])

    def test_all_tool_reference_syntax_in_native_blocks(self):
        for tool, reference in [('seedance_2_5', '@图片1'), ('dreamina', '参考图1'), ('libtv', '{{Node "图片1"}}'), ('tt_ai', '@图像1')]:
            options = yyl_prompt._options(dict(tool=tool, references=[dict(slot='图片1', lock='面部', exclude='背景')]))
            fallback = yyl_prompt._compile('镜头前人物轻轻回头。', options)
            native = {'markdown_report': fallback[0]['full_block_markdown']}
            segments = yyl_prompt._normalize_model(native, options, fallback)
            self.assertIn(reference, segments[0]['prompt_text'])
            self.assertTrue(yyl_prompt.validate_prompts(segments[0]['full_block_markdown'])['valid'])

    def test_native_document_failing_validation_is_saved_for_review_not_replaced(self):
        options = yyl_prompt._options(dict(short_style='one_take'))
        original = yyl_prompt._compile('小猫看向门缝。', options)[0]['full_block_markdown']
        original = original.replace('## 段1：', '## 段1 ').replace('档位：', '**档位**　').replace('段尾状态：', '**段尾状态**　')
        result = yyl_prompt.generate_prompts(self.store, self.project, dict(script_text='小猫看向门缝。'), 'editor', runner=lambda _: original)
        self.assertEqual(result['full_markdown'], original)
        self.assertEqual(result['status'], 'needs_review')
        self.assertEqual(result['generation']['provider'], 'codex')
        with patch.object(yyl_prompt, 'generate_prompts', return_value=result):
            saved = yyl_studio.write(self.store, dict(action='run_step2_prompts', project_id=self.project['id'], script='小猫看向门缝。'))['project']['step2']
        self.assertEqual(saved['full_markdown'], original)
        self.assertFalse(saved['validated'])

    def test_remotion_native_files_theme_tokens_and_charity_template(self):
        def renderer(jobs):
            for job in jobs:
                Path(job['output']).write_bytes(b'\x89PNG\r\n\x1a\n' + b'\x00'*8 + struct.pack('>II', job['width'], job['height']))
        result = yyl_remotion.generate(self.folder / 'media', dict(script='看见一次具体行动。', layout='charity-doodle-poster'), renderer=renderer)
        self.assertTrue(result['execution_strength_line'].startswith('I will use Quick because '))
        files = result['native_files']
        for name in ('article.md', 'outline.md', 'script.md', 'notes.md', 'remotion/src/Root.tsx', 'remotion/src/Composition.tsx', 'remotion/src/chapters/01-main/Chapter.tsx', 'remotion/src/chapters/01-main/narrations.ts', 'remotion/src/chapters/01-main/timing.ts'):
            self.assertIn(name, files)
        native = 'templates/charity-doodle-poster/CharityDoodlePoster.tsx'
        self.assertEqual(files['remotion/src/' + native], (yyl_remotion.SKILL / native).read_text())
        self.assertEqual(files['remotion/src/tokens.css'], (yyl_remotion.SKILL / 'themes/studio-white/tokens.css').read_text())
        self.assertIn('still-01.png', files['notes.md'])

    def test_thumbnail_native_template_html_is_unchanged(self):
        spec = importlib.util.spec_from_file_location('native_thumbnail_test', yyl_thumbnail.SKILL / 'src/render.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        for template in ('popout', 'ui', 'paper'):
            brief = dict(template=template, title='给 [宠物]\n写段新故事', kicker='AI', person_side='left', person_grade='color', subtitle='', brand_name='@鱼亦乐', component=dict(type='terminal', lines=['<script>危险</script>']))
            original, side = module.build_html(brief)
            for ratio, focus in yyl_thumbnail.FOCUS.items():
                self.assertEqual(yyl_thumbnail.build_html(brief, ratio), original.replace('{{BODY_CLASS}}', side + ' ratio-' + ratio).replace('{{FOCUS}}', focus))
        self.assertEqual(yyl_thumbnail.FOCUS['3x4'], '50% 50%')
        self.assertIn('GITHUB', yyl_thumbnail.component_html(dict(type='github', repo='a/b')))
        with self.assertRaises(ValueError):
            yyl_thumbnail._focus({'focus':'50%;background:url(https://bad)'}, '16x9')

    def test_brief_draft_semantic_keyword_and_six_honest_visual_checks(self):
        result = yyl_thumbnail.draft_brief(self.store, self.project, dict(title='手把手带你做宠物搞笑视频', provider='local_rules'))
        self.assertIn('[宠物]', result['brief']['title'])
        self.assertNotIn('[手把手带]', result['brief']['title'])
        self.assertEqual(len(result['brand_checklist']), 6)
        self.assertTrue(all(r['status'] == '待人工目视核验' for r in result['brand_checklist']))

    def test_focus_overrides_and_title_not_automatically_rewritten(self):
        self.assertEqual(yyl_thumbnail._focus({'focus':{'3x4':'30% 70%'}},'3x4'), '30% 70%')
        self.assertEqual(yyl_thumbnail._focus({'focus':'40% 20%'},'16x9'), '40% 20%')
        def renderer(jobs):
            for job in jobs:
                Path(job['output']).write_bytes(b'\x89PNG\r\n\x1a\n' + b'\x00'*8 + struct.pack('>II',job['width']*2,job['height']*2))
        brief = dict(title='标题完整保留', template='popout', focus='40% 20%', component=dict(type='github', repo='safe/repo'))
        result = yyl_thumbnail.generate(self.folder / 'covers', dict(brief_json=json.dumps(brief)), renderer=renderer)
        self.assertEqual(result['brief']['title'], brief['title'])
        self.assertEqual(result['brief_json'], (self.folder / 'covers/brief.json').read_text())
        self.assertEqual(len(result['brand_checklist']), 6)

    def test_frontend_csp_and_progress_contract(self):
        javascript = (ROOT / 'web/agents1516.js').read_text()
        for token in ('style=', '正在处理', '请稍等', '请稍候', '请稍后', '请保留', 'toast("正在'):
            self.assertNotIn(token, javascript)
        self.assertIn('ProgressUI.run', javascript)
        self.assertIn('id="yyl-progress-slot"', javascript)
        self.assertNotIn('studioProgressMarkup', javascript)
        self.assertIn('<progress value=', (ROOT / 'web/app.js').read_text())
        self.assertIn('function renderSkillMarkdown', javascript)

    def test_native_local_video_pipeline_uses_all_sheets_and_hard_cuts(self):
        source = self.folder / 'native.mp4'
        subprocess.run([materials.ffmpeg(), '-nostdin', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=320x180:rate=10:duration=2', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(source)], capture_output=True, check=True, timeout=30)
        result = yyl_teardown._upload_source(dict(file=str(source), extension='mp4'), self.folder / 'benchmarks', None)
        self.assertEqual(result['full_transcript'], '无口播')
        self.assertIn('cuts=', result['video_stats_text'])
        self.assertIn('6x6', result['manifest_text'])
        self.assertTrue(result['contact_sheet_paths'])
        self.assertTrue(all(Path(p).name.startswith('sheet_') for p in result['contact_sheet_paths']))
        media = yyl_studio._external_media(self.store, self.project, result)
        self.assertEqual(len(media['contact_sheet_urls']), len(result['contact_sheet_paths']))

    def test_tikhub_approval_reservation_and_dedup_never_persist_key(self):
        identified = yyl_teardown.identify_url('https://www.douyin.com/video/1234567890')
        endpoint = 'https://api.tikhub.io/api/v1/douyin/app/v3/fetch_one_video?aweme_id=1234567890'
        with patch.object(yyl_teardown, '_tikhub_endpoint', return_value=endpoint), patch.object(yyl_teardown, '_fetch', return_value=b'{"data":{"video_url":"https://example.com/owned.mp4"}}') as fetch:
            self.assertIsNone(yyl_teardown._tikhub_fetch(self.store, self.project, identified, {}, 'never-persist-this-key'))
            fetch.assert_not_called()
            first = yyl_teardown._tikhub_fetch(self.store, self.project, identified, {'approved':True,'budget_cap_usd':.1}, 'never-persist-this-key')
            second = yyl_teardown._tikhub_fetch(self.store, self.project, identified, {'approved':True,'budget_cap_usd':.1}, 'never-persist-this-key')
            self.assertEqual(first, second)
            self.assertEqual(fetch.call_count, 1)
            self.assertEqual(fetch.call_args.kwargs['headers']['Authorization'], 'Bearer never-persist-this-key')
        with self.store.connect() as con:
            task = dict(con.execute("SELECT * FROM tasks WHERE kind='yyl_tikhub'").fetchone())
            self.assertNotIn('never-persist-this-key', json.dumps(task))
            ledger = dict(con.execute('SELECT * FROM cost_ledger').fetchone())
            self.assertEqual(ledger['state'], 'unconfirmed')
            self.assertIsNone(ledger['actual_usd'])

    def test_tikhub_endpoint_uses_required_query_contract(self):
        identified = yyl_teardown.identify_url('https://www.youtube.com/watch?v=owned123')
        schema = {'paths': {'/api/v1/youtube/web/fetch_video_info': {'get': {'parameters':[{'name':'video_id','in':'query','required':True}]}}}}
        with patch.object(yyl_teardown, '_tikhub_schema', return_value=schema):
            self.assertEqual(yyl_teardown._tikhub_endpoint(identified), 'https://api.tikhub.io/api/v1/youtube/web/fetch_video_info?video_id=owned123')

    def test_native_url_chain_ends_at_existing_snapshot(self):
        source = dict(platform='douyin', granularity='single', title='历史快照', full_transcript='快照完整口播。', transcript_status='provided', evidence_level='database_watch')
        order = []
        with patch.object(yyl_teardown, '_database_source', return_value=source), patch.object(yyl_teardown, '_prepare_native', side_effect=lambda *a: order.append('native') or {}), patch.object(yyl_teardown, '_url_source', side_effect=lambda *a: order.append('local') or {}), patch.object(yyl_teardown, '_fallback_url', side_effect=lambda *a: order.append('tikhub_jina') or {}), patch.object(yyl_teardown, '_model_json', return_value=(None, {'provider':'local_rules'})):
            result = yyl_teardown.run_breakdown(self.store, self.project, dict(source_mode='url', url='https://www.douyin.com/video/1234567890'), 'editor', benchmarks_dir=self.folder)
        self.assertEqual(order, ['native','local','tikhub_jina'])
        self.assertEqual(result['full_transcript'], source['full_transcript'])


if __name__ == '__main__':
    unittest.main()
