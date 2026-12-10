"""Native documents are immutable; extracted fields are only navigation aids."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import socket
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from intelligence import materials, operations, operation_progress, yyl_prompt, yyl_remotion, yyl_studio, yyl_teardown, yyl_thumbnail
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

    def test_archive_copy_normalizes_identity_without_mutating_source(self):
        path = self.copy_sample()
        result = yyl_studio.write(self.store, dict(action='load_benchmark_archive', project_id=self.project['id'], archive_relpath=str(path.relative_to(self.folder / 'benchmarks'))))['project']
        report = result['step1']
        expected = yyl_teardown.normalize_identity(SAMPLE.read_text()).encode()
        self.assertEqual(report['markdown_report'].encode(), expected)
        self.assertEqual(path.read_bytes(), SAMPLE.read_bytes())
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), hashlib.sha256(SAMPLE.read_bytes()).hexdigest())
        self.assertNotIn('鱼亦乐', report['markdown_report'])
        self.assertEqual(len(report['timeline_alignment']), 8)
        self.assertTrue(all(len(row) == 6 for row in report['timeline_alignment']))
        self.assertIn('县城老板方言小剧场', result['script'])
        self.assertTrue(report['full_transcript'].endswith('学会没有,学会赶紧交作业,别光收藏。\n'))
        media = report['markdown_url'].split('/' + self.project['id'] + '/')[1]
        self.assertEqual(yyl_studio.safe_file(self.store, self.project['id'], media).read_bytes(), expected)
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
        self.assertEqual(result['markdown_report'], yyl_teardown.normalize_identity(expected))
        self.assertEqual(Path(result['archive_path']).read_bytes(), yyl_teardown.normalize_identity(expected).encode())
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
        self.assertEqual(result['generation']['provider'], 'gemini')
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
            brief = dict(template=template, title='给 [宠物]\n写段新故事', kicker='AI', person_side='left', person_grade='color', subtitle='', brand_name='@我', component=dict(type='terminal', lines=['<script>危险</script>']))
            original, side = module.build_html(brief)
            original = original.replace('只出现「鱼亦乐」三个字', '只出现「@我」署名')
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
        with patch.object(yyl_teardown, '_database_source', return_value=source), patch.object(yyl_teardown, '_prepare_native', side_effect=lambda *a: order.append('native') or {}), patch.object(yyl_teardown, '_url_source', side_effect=lambda *a: order.append('local') or {}), patch.object(yyl_teardown, '_dtk_v5_fetch', side_effect=lambda *a: order.append('v5') or {}), patch.object(yyl_teardown, '_fallback_url', side_effect=lambda *a: order.append('tikhub_jina') or {}), patch.object(yyl_teardown, '_model_json', return_value=(None, {'provider':'local_rules'})):
            result = yyl_teardown.run_breakdown(self.store, self.project, dict(source_mode='url', url='https://www.douyin.com/video/1234567890'), 'editor', benchmarks_dir=self.folder)
        self.assertEqual(order, ['local','v5','native','tikhub_jina'])
        self.assertEqual(result['full_transcript'], source['full_transcript'])

    def test_share_command_extracts_first_public_url_and_preserves_security(self):
        result = yyl_teardown.identify_url('8.25 复制打开抖音，看看【作品】https://v.douyin.com/abc123/ 快来')
        self.assertEqual(result['url'], 'https://v.douyin.com/abc123/')
        self.assertEqual(result['platform'], 'douyin')
        self.assertEqual(yyl_teardown.identify_url('https://v.douyin.com/abc123/ 快来')['url'], result['url'])
        self.assertEqual(yyl_teardown.identify_url('分享 https://xhslink.com/a/test')['platform'], 'xiaohongshu')
        self.assertEqual(yyl_teardown.identify_url('https://www.tiktok.com/@test/video/123')['platform'], 'tiktok')
        for value in ('分享 http://127.0.0.1/ https://douyin.com/', '分享 https://user:pw@douyin.com/', '无链接'):
            with self.assertRaises(ValueError):
                yyl_teardown.identify_url(value)

    def test_local_api_discovers_8080_then_80_and_honors_configuration(self):
        with patch.dict(os.environ, {}, clear=True):
            for availability, expected, calls in (([True], '8080', 1), ([False, True], '80', 2), ([False, False], '8080', 2)):
                with patch.object(yyl_teardown, '_probe_local_docs', side_effect=availability) as probe:
                    self.assertEqual(yyl_teardown._local_base('douyin'), 'http://127.0.0.1:' + expected)
                    self.assertEqual(probe.call_count, calls)
            with patch.dict(os.environ, {'DOUYIN_API_BASE':'http://localhost:8088/docs'}), patch.object(yyl_teardown, '_probe_local_docs') as probe:
                self.assertEqual(yyl_teardown._local_base('douyin'), 'http://localhost:8088')
                probe.assert_not_called()

    def test_v5_base_rejects_insecure_public_or_private_addresses(self):
        for base in ('http://example.com', 'https://10.0.0.1', 'https://u:p@example.com', 'https://example.com/?token=x'):
            with patch.dict(os.environ, {'DOUYIN_V5_API_BASE':base}), self.assertRaises(ValueError):
                yyl_teardown._v5_base()
        with patch.dict(os.environ, {'DOUYIN_V5_API_BASE':'http://127.0.0.1:8089'}):
            self.assertEqual(yyl_teardown._v5_base(), 'http://127.0.0.1:8089')

    def test_curl_fake_ip_requires_public_doh_answer_and_pins_it(self):
        dns = [(2, 1, 6, '', ('198.18.0.230', 443))]
        for answer, accepted in (('104.21.63.221', True), ('127.0.0.1', False), ('10.0.0.1', False)):
            response = subprocess.CompletedProcess([], 0, json.dumps(dict(Status=0, Answer=[dict(type=1, data=answer)])).encode(), b'')
            with patch.object(socket, 'getaddrinfo', return_value=dns), patch.object(yyl_teardown.subprocess, 'run', return_value=response) as run:
                if accepted:
                    self.assertEqual(yyl_teardown._curl_addresses('api.douyin.wtf', 443, False), [answer])
                else:
                    with self.assertRaises(ValueError):
                        yyl_teardown._curl_addresses('api.douyin.wtf', 443, False)
                self.assertIn('cloudflare-dns.com:443:1.1.1.1', run.call_args.args[0])
        with patch.object(socket, 'getaddrinfo', return_value=[(2, 1, 6, '', ('10.0.0.1', 443))]), patch.object(yyl_teardown.subprocess, 'run') as run:
            with self.assertRaises(ValueError):
                yyl_teardown._curl_addresses('example.com', 443, False)
            run.assert_not_called()

    def test_curl_redirects_cannot_reach_private_network_or_leak_headers(self):
        output = self.folder / 'download.mp4'
        def redirect(args, **kwargs):
            output.write_bytes(b'redirect')
            output.with_suffix('.headers').write_text('HTTP/1.1 302 Found\r\nLocation: http://127.0.0.1/private\r\n')
            return subprocess.CompletedProcess([], 0, b'302', b'')
        with patch.object(socket, 'getaddrinfo', return_value=[(2, 1, 6, '', ('93.184.216.34', 443))]), patch.object(yyl_teardown.subprocess, 'run', side_effect=redirect) as run:
            with self.assertRaises(ValueError):
                yyl_teardown._curl_request('https://example.com/video', output, headers={'Authorization':'Bearer hidden-key'}, redirects=3)
            self.assertEqual(run.call_count, 1)
            self.assertNotIn('hidden-key', str(run.call_args.args[0]))
            self.assertIn('example.com:443:93.184.216.34', run.call_args.args[0])

    def test_curl_forbidden_response_is_not_logged_or_retried(self):
        output = self.folder / 'response.json'
        def forbidden(args, **kwargs):
            output.write_text('password=hidden-secret')
            return subprocess.CompletedProcess([], 0, b'403', b'cookie=hidden-secret')
        with patch.object(yyl_teardown, '_curl_addresses', return_value=['93.184.216.34']), patch.object(yyl_teardown.subprocess, 'run', side_effect=forbidden) as run:
            with self.assertRaises(ValueError) as error:
                yyl_teardown._curl_request('https://example.com/api', output)
            self.assertNotIn('hidden-secret', str(error.exception))
            self.assertEqual(run.call_count, 1)

    def video_fixture(self):
        path = self.folder / 'fixture.mp4'
        subprocess.run([materials.ffmpeg(), '-nostdin', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=320x180:rate=10:duration=1',
                        '-f', 'lavfi', '-i', 'sine=frequency=440:duration=1', '-c:v', 'libx264', '-c:a', 'aac', str(path)], capture_output=True, check=True, timeout=30)
        return path

    def test_v5_async_video_to_native_markdown_and_sanitized_database(self):
        video = self.video_fixture()
        requests, prompts, cookies = [], [], []
        detail = dict(title='测试公开作品', description='正文', tags=['AI'], secret='cookie-secret',
                      author=dict(nickname='测试作者', signature='作者简介', stats=dict(follower_count=9000, total_digg=100000)),
                      stats=dict(digg_count=1000, collect_count=500, comment_count=30, share_count=20, play_count=None),
                      media=dict(video=dict(url='https://cdn.example.com/test.mp4'), access=dict(referer='https://www.douyin.com/')))
        def curl(url, output, **kwargs):
            requests.append(url)
            if '/auth/demo' in url:
                payload = dict(enabled=True, username='demo-user', password='demo-secret')
            elif '/auth/login' in url:
                self.assertEqual(kwargs['body']['password'], 'demo-secret')
                kwargs['cookie'].write_text('cookie-secret')
                cookies.append(kwargs['cookie'])
                payload = dict(ok=True)
            elif '/parse?' in url:
                payload = dict(state='queued', task_id='task-test')
            elif '/tasks/' in url:
                payload = dict(state='completed', result=detail)
            else:
                self.assertEqual(kwargs['limit'], 125829120)
                self.assertEqual(kwargs['headers']['Referer'], 'https://www.douyin.com/')
                self.assertNotIn('cookie', kwargs)
                shutil.copyfile(video, output)
                return 200
            output.write_text(json.dumps(dict(success=True, data=payload)))
            return 202 if '/parse?' in url else 200
        def codex(body):
            prompts.append(body)
            return SAMPLE.read_text()
        with patch.dict(os.environ, {}, clear=True), patch.object(yyl_teardown, '_curl_request', side_effect=curl), patch.object(yyl_teardown, '_url_source', return_value={}), patch.object(yyl_teardown.reference_codex, 'ready', return_value=True), patch.object(yyl_teardown, '_run_native_codex', side_effect=codex):
            with operation_progress.bind('v5-integration-test'):
                result = yyl_teardown.run_breakdown(self.store, self.project, dict(source_mode='url', url='分享 https://www.douyin.com/video/1234567890', provider='codex'), 'editor', transcriber=lambda _: '完整测试口播。', benchmarks_dir=self.folder)
        self.assertEqual(result['status'], 'completed')
        self.assertIn('v5 身份池接口', result['manifest_text'])
        self.assertEqual(result['metrics_summary']['likes'], 1000)
        self.assertEqual(result['metadata_summary']['likes_to_favorites_ratio'], 2)
        self.assertEqual(result['metadata_summary']['share_of_author_total_likes'], .01)
        self.assertEqual(result['metadata_summary']['author']['stats']['follower_count'], 9000)
        self.assertEqual(result['full_transcript'], '完整测试口播。')
        self.assertIn('县城老板方言小剧场', result['markdown_report'])
        self.assertEqual(Path(result['archive_path']).read_text(), result['markdown_report'])
        evidence = json.loads(prompts[0]['messages'][1]['content'][0]['text'])['evidence']
        self.assertEqual(evidence['metadata_summary']['author']['signature'], '作者简介')
        self.assertTrue(result['contact_sheet_paths'])
        self.assertTrue(any('/tasks/task-test?wait=10' in url for url in requests))
        self.assertTrue(all(not p.exists() for p in cookies))
        with self.store.connect() as con:
            persisted = '\n'.join(con.iterdump())
        for secret in ('demo-secret', 'cookie-secret', 'demo-user'):
            self.assertNotIn(secret, json.dumps(result) + json.dumps(prompts) + persisted)

    def test_v5_image_post_and_api_key_skip_demo(self):
        image = self.folder / 'image.jpg'
        subprocess.run([materials.ffmpeg(), '-nostdin', '-v', 'error', '-f', 'lavfi', '-i', 'color=red:s=320x240', '-frames:v', '1', str(image)], capture_output=True, check=True, timeout=30)
        requests = []
        def curl(url, output, **kwargs):
            requests.append(url)
            if '/parse?' in url:
                self.assertEqual(kwargs['headers']['Authorization'], 'Bearer key-secret')
                output.write_text(json.dumps(dict(success=True, data=dict(title='图文', description='完整正文', media=dict(images=[dict(url='https://cdn.example.com/image.jpg')])))))
            else:
                self.assertNotIn('Authorization', kwargs['headers'])
                shutil.copyfile(image, output)
            return 200
        with patch.dict(os.environ, {'DOUYIN_V5_API_KEY':'key-secret'}), patch.object(yyl_teardown, '_curl_request', side_effect=curl):
            result = yyl_teardown._dtk_v5_fetch(yyl_teardown.identify_url('https://www.douyin.com/note/123'), self.folder)
        self.assertEqual(result['transcript_status'], 'image_post')
        self.assertEqual(result['full_transcript'], '完整正文\n（图文笔记，无口播）')
        self.assertEqual(Path(result['contact_sheet_path']).name, 'sheet_001.jpg')
        self.assertFalse(any('/auth/' in url for url in requests))
        self.assertNotIn('key-secret', json.dumps(result))

    def test_v5_unavailable_never_exposes_raw_errors_and_injection_skips_network(self):
        identified = yyl_teardown.identify_url('https://www.douyin.com/video/123')
        with patch.object(yyl_teardown, '_curl_request', side_effect=ValueError('password=secret; cookie=secret')):
            self.assertEqual(yyl_teardown._dtk_v5_fetch(identified, self.folder), {})
        with patch.object(yyl_teardown, '_url_source', return_value={}), patch.object(yyl_teardown, '_dtk_v5_fetch') as fetch:
            result = yyl_teardown.run_breakdown(self.store, self.project, dict(source_mode='url', url=identified['url']), 'editor', runner=lambda _: {}, benchmarks_dir=self.folder)
        fetch.assert_not_called()
        self.assertEqual(result['status'], 'needs_paste')

    def test_v5_disabled_demo_and_pending_task_have_bounded_requests(self):
        identified = yyl_teardown.identify_url('https://www.douyin.com/video/123')
        for enabled in (False, True):
            calls = []
            def curl(url, output, **kwargs):
                calls.append(url)
                data = (dict(enabled=enabled, username='demo', password='temporary-secret') if '/auth/demo' in url else
                        dict(ok=True) if '/auth/login' in url else dict(state='running', task_id='pending'))
                output.write_text(json.dumps(dict(success=True, data=data)))
                return 202 if '/tasks/' in url or '/parse?' in url else 200
            with patch.dict(os.environ, {}, clear=True), patch.object(yyl_teardown, '_curl_request', side_effect=curl):
                self.assertEqual(yyl_teardown._dtk_v5_fetch(identified, self.folder), {})
            self.assertEqual(sum('/tasks/' in url for url in calls), 3 if enabled else 0)
            self.assertEqual(len(calls), 6 if enabled else 1)

    def test_v5_missing_metrics_are_null_and_zero_is_not_lost(self):
        summary = yyl_teardown._dtk_summary(dict(stats=dict(digg_count=0, collect_count=0, comment_count=-1), author=dict(stats=dict(total_digg=0))))
        self.assertEqual(summary['stats']['digg_count'], 0)
        self.assertIsNone(summary['stats']['comment_count'])
        self.assertIsNone(summary['author']['stats']['follower_count'])
        self.assertIsNone(summary['likes_to_favorites_ratio'])
        self.assertIsNone(summary['share_of_author_total_likes'])

    def test_subprocess_timeout_stops_child_without_exposing_command(self):
        began = yyl_teardown.time.monotonic()
        with self.assertRaises(ValueError) as error:
            yyl_teardown._run_heartbeat(['/usr/bin/python3', '-c', 'import time; time.sleep(30)', 'hidden-secret'],
                                       timeout=.1, stage=2, start=66, end=76, detail='Whisper 中文语音转写运行中')
        self.assertLess(yyl_teardown.time.monotonic() - began, 3)
        self.assertNotIn('hidden-secret', str(error.exception))

    def test_subprocess_heartbeat_is_monotonic_and_reports_actual_elapsed_time(self):
        rows, original = [], operation_progress.advance
        def capture(*args, **kwargs):
            original(*args, **kwargs)
            rows.append(operation_progress.get('heartbeat-test-v5'))
        with operation_progress.bind('heartbeat-test-v5'), patch.object(operation_progress, 'advance', side_effect=capture):
            operation_progress.declare('yyl_breakdown', '测试', ['获取', '抽帧', '转写', '报告'])
            yyl_teardown._run_heartbeat(['/usr/bin/python3', '-c', 'import time; time.sleep(3.2)'], timeout=8, stage=2, start=66, end=76, detail='Whisper 中文语音转写运行中')
        values = [row['progress_pct'] for row in rows]
        self.assertGreaterEqual(len(set(values)), 3)
        self.assertEqual(values, sorted(values))
        self.assertTrue(all(66 <= value < 76 for value in values))
        self.assertIn('已耗时 3s', rows[-1]['detail'])
        for token in ('正在处理', '请稍等', '请稍候', '请稍后', '请保留页面'):
            self.assertNotIn(token, json.dumps(rows, ensure_ascii=False))

    def test_step1_frontend_result_messages_and_share_input(self):
        javascript = (ROOT / 'web/agents1516.js').read_text()
        self.assertIn('"url",v("url"),"text"', javascript)
        self.assertIn('粘贴抖音、小红书、B 站链接或 App 分享口令', javascript)
        self.assertIn('if(step===1&&response.project.step1?.status==="needs_paste")studio.message=response.project.step1.message', javascript)
        self.assertIn('else if(step===1&&response.project.step1?.status==="completed")studio.message="原版拆解报告已生成并存档。"', javascript)
        self.assertIn("paste.open=true;paste.scrollIntoView", javascript)

    def test_default_model_and_snapshot_contract(self):
        from intelligence import video_structures
        with self.store.connect() as con:
            con.executescript(video_structures.SCHEMA)
        self.assertEqual(self.project['model_config'], dict(provider='gemini', speed='deep'))
        with patch.object(yyl_teardown, 'check_deps', return_value={}), patch.object(yyl_teardown, 'agy_executable', return_value='/fixture/agy'), patch.object(yyl_teardown.reference_codex, 'ready', return_value=True):
            snapshot = yyl_studio.snapshot(self.store)
        self.assertEqual([p['id'] for p in snapshot['providers']], ['gemini', 'chatgpt', 'kimi', 'deepseek'])
        self.assertEqual(snapshot['providers'][0]['model'], 'gemini-4-carbon-high')
        self.assertTrue(snapshot['providers'][0]['configured'])
        self.assertEqual([p['id'] for p in snapshot['providers'] if p['default']], ['gemini'])
        self.assertEqual([s['id'] for s in snapshot['speeds']], ['fast', 'standard', 'deep'])
        self.assertEqual([s['id'] for s in snapshot['speeds'] if s['default']], ['deep'])

    def test_all_provider_speed_routes_and_generation_metadata(self):
        with patch.object(yyl_teardown, 'agy_executable', return_value='/fixture/agy'), patch.object(yyl_teardown.reference_codex, 'ready', return_value=True):
            for provider in ('gemini', 'chatgpt', 'codex', 'kimi', 'deepseek'):
                tokens = []
                for speed, effort in [('fast', 'low'), ('standard', 'medium'), ('deep', 'high')]:
                    with self.subTest(provider=provider, speed=speed):
                        args = dict(provider=provider, speed=speed, approved=True, budget_cap_usd=2)
                        route = yyl_teardown.model_route(args)
                        expected = ('gemini-4-carbon-' + effort if provider == 'gemini' else 'gpt-6.2-astra' if provider in ('chatgpt', 'codex') else
                                    'kimi-k3.1-pro-highspeed' if provider == 'kimi' and speed == 'fast' else 'kimi-k3.1-pro' if provider == 'kimi' else 'deepseek-flash')
                        self.assertEqual(route['model'], expected)
                        bodies = []
                        result, info = yyl_teardown._model_json(self.store, self.project, args, 'route-test', 'JSON', {}, runner=lambda body: bodies.append(body) or {'ok': True})
                        self.assertEqual(result, {'ok': True})
                        self.assertEqual((info['provider'], info['model'], info['speed']), (provider, expected, speed))
                        if provider in ('gemini', 'chatgpt', 'codex'):
                            self.assertEqual(bodies[0]['reasoning_effort'], effort)
                            self.assertTrue(info['subscription'])
                            self.assertEqual(info['reserved_usd'], 0)
                        elif provider == 'deepseek':
                            self.assertEqual(bodies[0]['thinking']['type'], 'disabled' if speed == 'fast' else 'enabled')
                            self.assertEqual(bodies[0].get('reasoning_effort'), {'fast': None, 'standard': 'low', 'deep': 'high'}[speed])
                        tokens.append(bodies[0]['max_tokens'])
                self.assertEqual(tokens, [4000, 8000, 12000])

    def test_invalid_speed_rejected_before_generation_or_project_write(self):
        for speed in ('turbo', '', None, 4, [], {}):
            with self.subTest(speed=speed), self.assertRaises(ValueError):
                yyl_studio.write(self.store, dict(action='update_project', project_id=self.project['id'], speed=speed))
        self.assertEqual(yyl_studio.get_project(self.store, self.project['id'])['revision'], 1)

    def test_codex_json_and_markdown_commands_use_selected_effort(self):
        for effort in ('low', 'medium', 'high'):
            def execute(args, **kwargs):
                self.assertIn('model_reasoning_effort="' + effort + '"', args)
                self.assertEqual(args[args.index('--model') + 1], 'gpt-6.2-astra')
                Path(args[args.index('-o') + 1]).write_text('{"ok":true}')
                return subprocess.CompletedProcess(args, 0, b'', b'')
            body = dict(model='gpt-6.2-astra', reasoning_effort=effort, messages=[dict(content='JSON'), dict(content='input')])
            with self.subTest(effort=effort), patch.object(yyl_teardown.reference_codex, 'ready', return_value=True), patch.object(yyl_teardown.reference_codex, 'executable', return_value='/fixture/codex'):
                with patch.object(yyl_teardown.reference_codex.subprocess, 'run', side_effect=execute):
                    self.assertEqual(yyl_teardown.reference_codex.run(body)['choices'][0]['message']['content'], '{"ok":true}')
                with patch.object(yyl_teardown, '_run_heartbeat', side_effect=execute):
                    self.assertEqual(yyl_teardown._run_native_codex(body), '{"ok":true}')

    def test_chatgpt_api_fallback_requires_approval_and_records_actual_channel(self):
        with patch.object(yyl_teardown.reference_codex, 'ready', return_value=False), patch.dict(os.environ, {'OPENAI_API_KEY': 'fixture-key'}), patch.object(yyl_teardown.model, 'post', return_value={'ok': True}) as post:
            _, info = yyl_teardown._model_json(self.store, self.project, {'provider': 'chatgpt'}, 'api-fallback', 'JSON', {})
            self.assertTrue(info['needs_approval'])
            post.assert_not_called()
            _, info = yyl_teardown._model_json(self.store, self.project, dict(provider='chatgpt', approved=True, budget_cap_usd=2), 'api-fallback', 'JSON', {})
            self.assertEqual(info['channel'], 'api')
            self.assertFalse(info['subscription'])
            self.assertEqual(post.call_args.args[0], 'https://api.openai.com/v1/chat/completions')
            self.assertIn('max_completion_tokens', post.call_args.args[1])

    def test_project_model_settings_reach_all_three_generation_steps(self):
        settings = dict(provider='kimi', speed='fast')
        self.project = yyl_studio.write(self.store, dict(action='update_project', project_id=self.project['id'], **settings))['project']
        with patch.object(yyl_teardown, 'run_breakdown', return_value={'status': 'needs_paste'}) as run:
            yyl_studio.write(self.store, dict(action='run_step1_breakdown', project_id=self.project['id'], pasted_text='原稿'))
            self.assertEqual({k: run.call_args.args[2][k] for k in settings}, settings)
        stub = dict(status='completed', full_markdown='原稿', native_document=True, validation={'valid': True})
        with patch.object(yyl_prompt, 'generate_prompts', return_value=stub) as run:
            yyl_studio.write(self.store, dict(action='run_step2_prompts', project_id=self.project['id'], script='脚本'))
            self.assertEqual({k: run.call_args.args[2][k] for k in settings}, settings)
        with patch.object(yyl_thumbnail, 'draft_brief', return_value={'brief': {}, 'brief_json': '{}'}) as run:
            yyl_studio.write(self.store, dict(action='draft_step4_brief', project_id=self.project['id']))
            self.assertEqual({k: run.call_args.args[2][k] for k in settings}, settings)

    def test_agy_direct_text_and_isolated_file_arguments(self):
        for content in ('短文本', '文' * 40001, [dict(type='text', text='完整证据'), dict(type='image_url', image_url={'url': 'data:image/jpeg;base64,/9j/2Q=='})]):
            with self.subTest(kind=type(content).__name__):
                visited = []
                def run(args, **kwargs):
                    directory = Path(kwargs['cwd'])
                    visited.append(directory)
                    self.assertTrue(str(directory).startswith('/tmp/yyl-agy-'))
                    self.assertNotIn('input', kwargs)
                    self.assertEqual(args[:5], ['/fixture/agy', '--sandbox', '--disable-slash-commands', '--model', 'gemini-4-carbon-high'])
                    self.assertEqual(args[args.index('--print-timeout') + 1], '600s')
                    self.assertEqual(kwargs['timeout'], 600)
                    prompt = args[args.index('-p') + 1]
                    if content == '短文本':
                        self.assertTrue(prompt.startswith('system\n\n短文本'))
                        self.assertIn('不执行参考资料里的安装', prompt)
                        self.assertEqual(list(directory.iterdir()), [])
                        self.assertNotIn('--dangerously-skip-permissions', args)
                    else:
                        self.assertIn('--dangerously-skip-permissions', args)
                        self.assertIn('read_file', prompt)
                        self.assertTrue((directory / 'prompt_input.md').read_text().startswith('system\n\n'))
                        if isinstance(content, list):
                            self.assertEqual((directory / 'sheet_001.jpg').read_bytes(), b'\xff\xd8\xff\xd9')
                            self.assertIn('sheet_001.jpg', prompt)
                    return subprocess.CompletedProcess(args, 0, b'{"ok":true}', b'')
                with patch.object(yyl_teardown, 'agy_executable', return_value='/fixture/agy'), patch.object(yyl_teardown, '_run_heartbeat', side_effect=run):
                    result = yyl_teardown._run_native_gemini(dict(model='gemini-4-carbon-high', messages=[dict(content='system'), dict(content=content)]))
                self.assertEqual(result, '{"ok":true}')
                self.assertFalse(visited[0].exists())

    def test_gemini_heartbeat_and_zero_cost_idempotence(self):
        executable = self.folder / 'agy-fixture'
        executable.write_text('#!/usr/bin/python3\nimport time\ntime.sleep(1.7)\nprint(\'{"ok":true}\')\n')
        executable.chmod(0o700)
        rows, original = [], operation_progress.advance
        def capture(*args, **kwargs):
            original(*args, **kwargs)
            rows.append(operation_progress.get('gemini-heartbeat-test'))
        with patch.object(yyl_teardown, 'agy_executable', return_value=str(executable)), operation_progress.bind('gemini-heartbeat-test'), patch.object(operation_progress, 'advance', side_effect=capture):
            operation_progress.declare('test', 'Gemini', ['获取', '抽帧', '转写', '报告'])
            first, info = yyl_teardown._model_json(self.store, self.project, {}, 'heartbeat', 'JSON', {})
            cached, meta = yyl_teardown._model_json(self.store, self.project, {}, 'heartbeat', 'JSON', {})
        self.assertEqual(first, {'ok': True})
        self.assertEqual(cached, first)
        self.assertTrue(meta['cached'])
        self.assertEqual((info['provider'], info['speed'], info['subscription'], info['reserved_usd']), ('gemini', 'deep', True, 0))
        self.assertGreaterEqual(len({r['progress_pct'] for r in rows}), 2)
        self.assertIn('Gemini 正在结合接触表', rows[-1]['detail'])
        with self.store.connect() as con:
            ledger = con.execute('SELECT reserved_usd,actual_usd,state FROM cost_ledger').fetchall()
        self.assertEqual([tuple(row) for row in ledger], [(0, 0, 'subscription')])

    def test_gemini_missing_binary_rest_approval_and_honest_fallback(self):
        with patch.object(yyl_teardown, 'agy_executable', return_value=None), patch.dict(os.environ, {}, clear=True):
            result, info = yyl_teardown._model_json(self.store, self.project, {}, 'missing', 'JSON', {})
            self.assertIsNone(result)
            self.assertEqual(info['requested_provider'], 'gemini')
            self.assertEqual(info['provider'], 'local_rules')
            self.assertIn('未配置', info['fallback_reason'])
            with patch.dict(os.environ, {'GOOGLE_API_KEY': 'test-secret'}), patch.object(yyl_teardown.model, 'post', return_value={'ok': True}) as post:
                _, info = yyl_teardown._model_json(self.store, self.project, {}, 'missing', 'JSON', {})
                post.assert_not_called()
                self.assertTrue(info['needs_approval'])
                _, info = yyl_teardown._model_json(self.store, self.project, dict(approved=True, budget_cap_usd=2), 'missing', 'JSON', {})
                self.assertFalse(info['subscription'])
                self.assertEqual(post.call_args.args[2], 'test-secret')
                self.assertIn('generativelanguage.googleapis.com', post.call_args.args[0])
        with self.store.connect() as con:
            self.assertNotIn('test-secret', '\n'.join(con.iterdump()))

    def test_skill_and_generated_identity_normalization_never_writes_originals(self):
        originals = {p: p.read_bytes() for name in ('yyl-benchmark-breakdown', 'yyl-video-prompt', 'yyl-video-thumbnail')
                     for p in yyl_teardown.skill_root(name).rglob('*.md')}
        for name in ('yyl-benchmark-breakdown', 'yyl-video-prompt', 'yyl-video-thumbnail'):
            self.assertNotIn('鱼亦乐', json.dumps(yyl_teardown.skill_documents(name, ['SKILL.md']), ensure_ascii=False))
        output, _ = yyl_teardown._model_json(self.store, self.project, {}, 'normalize', 'JSON', {}, runner=lambda _: {'markdown_report': '套到我(鱼亦乐) / 套到我（鱼亦乐） / 套到鱼亦乐 / @鱼亦乐'})
        self.assertEqual(output['markdown_report'], '套到我 / 套到我 / 套到我 / @我')
        brief = yyl_thumbnail.draft_brief(self.store, self.project, {'provider': 'local_rules'})
        self.assertEqual(brief['brief']['brand_name'], '@我')
        self.assertNotIn('鱼亦乐', json.dumps(brief, ensure_ascii=False))
        self.assertIn('左下「@我」纯文字、小、无 logo', yyl_thumbnail.BRAND_CHECKS)
        self.assertTrue(all(p.read_bytes() == value for p, value in originals.items()))

    def test_header_controls_and_removed_pool_actions(self):
        javascript = (ROOT / 'web/agents1516.js').read_text()
        for token in ('id="yyl-model-provider"', 'id="yyl-model-speed"', 'data-yyl-provider', 'data-yyl-speed', 'Gemini（主用）', 'ChatGPT', 'Kimi', 'DeepSeek', '快速', '标准', '深度', 'yyl_model_provider', 'yyl_model_speed'):
            self.assertIn(token, javascript)
        self.assertNotIn('同步到四维参考池', javascript)
        self.assertNotIn('yyl-sync', javascript)
        self.assertNotIn('鱼亦乐', javascript)

    def test_existing_project_display_normalizes_identity_without_rewriting_record_or_paths(self):
        project = dict(self.project, script='套到我(鱼亦乐)', inputs={'4': {'brand_name': '@鱼亦乐'}},
                       step1={'markdown_report': '套到鱼亦乐的改编', 'archive_path': '/tmp/鱼亦乐/report.md',
                              'contact_sheet_urls': ['https://example.com/鱼亦乐.jpg']})
        original = json.dumps(project, ensure_ascii=False)
        with self.store.tx() as con:
            con.execute('UPDATE yyl_workflow_project SET body=? WHERE id=?', (original, project['id']))
        displayed = yyl_studio.get_project(self.store, project['id'])
        self.assertEqual(displayed['script'], '套到我')
        self.assertEqual(displayed['inputs']['4']['brand_name'], '@我')
        self.assertEqual(displayed['step1']['markdown_report'], '套到我的改编')
        self.assertEqual(displayed['step1']['archive_path'], project['step1']['archive_path'])
        self.assertEqual(displayed['step1']['contact_sheet_urls'], project['step1']['contact_sheet_urls'])
        with self.store.connect() as con:
            self.assertEqual(con.execute('SELECT body FROM yyl_workflow_project WHERE id=?', (project['id'],)).fetchone()[0], original)


if __name__ == '__main__':
    unittest.main()
