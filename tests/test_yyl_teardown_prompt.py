"""YYL contract acceptance: real FFmpeg, disposable SQLite, no paid requests."""
import base64
import importlib.util
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import tempfile
import unittest
import wave
from unittest.mock import patch

from intelligence import (dashboard_workspace, materials, operations, production_courses,
                          reference_quant, reference_schedule, reference_watch, runtime_paths,
                          video_structures, yyl_prompt as prompt, yyl_teardown as teardown)
from intelligence.store import day, pack, stamp
from tests import test_dashboard_production as fixture


class YYLBase(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="yyl-test-", dir="/tmp")
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name).resolve()
        self.fixture = fixture.ProductionTest()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.db = self.fixture.store
        with self.db.connect() as c:
            dashboard_workspace.initialize(c)
            operations.initialize(c)
            c.executescript(production_courses.SCHEMA + video_structures.SCHEMA + reference_schedule.SCHEMA)
            reference_watch.migrate(c)
            self.cid, self.sid = c.execute("SELECT content,id FROM metric_snapshot LIMIT 1").fetchone()
        self.project = {"id": "isolated-yyl", "revision": 1, "title": "AI 工作流核验"}

    def breakdown(self, **data):
        return teardown.run_breakdown(self.db, self.project, dict(source_mode="paste", pasted_text="先核对输入。再只改一个条件，比较结果。现在自己试一次。", provider="local_rules", **data),
                                      "editor", benchmarks_dir=self.root / "benchmarks")

    def generate(self, **data):
        return prompt.generate_prompts(self.db, self.project, dict(script_text="先看这一张纸卡。把输入写清楚，核对结果，再换一个自己的例子试试。", provider="local_rules", **data), "editor")


class TeardownTest(YYLBase):
    def test_dependencies_are_readonly_and_optional(self):
        with patch.object(teardown.shutil, "which", return_value=None), patch.object(teardown.materials, "ffmpeg", side_effect=ValueError()), \
                patch.object(teardown, "_fetch", side_effect=OSError()), patch.object(teardown.reference_codex, "ready", return_value=False):
            result = teardown.check_deps()
        for key in ("ffmpeg", "whisper", "docker_cli", "docker_running", "douyin_local_api", "xhs_local_api", "codex"):
            self.assertIs(type(result[key]), bool)
        self.assertFalse(result["ffmpeg"])
        self.assertIn("不影响拆解", result["summary"])

    def test_dependency_probes_have_short_timeouts(self):
        with patch.object(teardown.shutil, "which", return_value="/usr/local/bin/tool"), \
                patch.object(teardown.subprocess, "run", side_effect=subprocess.TimeoutExpired("docker", 2)) as process, \
                patch.object(teardown, "_fetch", return_value=b"ok") as fetch, patch.object(teardown.reference_codex, "ready", return_value=True):
            result = teardown.check_deps()
        self.assertFalse(result["docker_running"])
        self.assertTrue(result["douyin_local_api"])
        self.assertEqual(process.call_args.kwargs["timeout"], 2)
        self.assertTrue(all(call.kwargs["timeout"] == 1.2 for call in fetch.call_args_list))

    def test_whisper_discovery_precedence_and_executable_permissions(self):
        user_bin = self.root / ".local/bin/whisper"
        python_bin = self.root / "Library/Python/3.9/bin/whisper"
        path_bin = self.root / "bin/whisper"
        override = self.root / "custom/whisper"
        for binary in (user_bin, python_bin, path_bin, override):
            binary.parent.mkdir(parents=True)
            binary.touch()
            binary.chmod(0o755)
        with patch.object(Path, "home", return_value=self.root), patch.dict(
                os.environ, {"PATH": str(path_bin.parent), "INTEL_WHISPER": str(override)}):
            self.assertEqual(runtime_paths.whisper_binary(), str(override))
            override.chmod(0o644)
            self.assertEqual(runtime_paths.whisper_binary(), str(path_bin))
            path_bin.unlink()
            self.assertEqual(runtime_paths.whisper_binary(), str(user_bin))
            user_bin.unlink()
            self.assertEqual(runtime_paths.whisper_binary(), str(python_bin))

    def test_captured_frames_with_unavailable_transcript_request_only_text(self):
        sheet = self.root / "sheet_001.jpg"
        captured = dict(contact_sheet_path=str(sheet), transcript_status="unavailable",
                        capture_notice=teardown.NEEDS_PASTE)
        with patch.object(teardown, "_url_source", return_value=captured):
            result = teardown.run_breakdown(self.db, self.project, dict(source_mode="url",
                url="https://www.douyin.com/video/90001", provider="local_rules"), "editor", benchmarks_dir=self.root)
        self.assertEqual(result["status"], "needs_paste")
        self.assertEqual(result["captured"]["contact_sheet_path"], str(sheet))
        self.assertIn("原片画面已提取", result["message"])
        self.assertIn("Whisper", result["message"])
        self.assertNotIn("暂未直接抓到原片", result["message"])

    def test_platform_granularity_and_domain_boundary(self):
        cases = [("https://www.douyin.com/video/123", "douyin", "single"),
                 ("https://www.douyin.com/user/abc", "douyin", "account"),
                 ("https://www.douyin.com/user/abc?modal_id=123", "douyin", "single"),
                 ("https://www.xiaohongshu.com/user/profile/abc", "xiaohongshu", "account"),
                 ("https://xhslink.com/a/abc", "xiaohongshu", "single"),
                 ("https://www.bilibili.com/video/BV1fmKc6DEWk/", "bilibili", "single"),
                 ("https://space.bilibili.com/123", "bilibili", "account"),
                 ("https://youtube.com/@example", "youtube", "account"),
                 ("https://youtu.be/video1", "youtube", "single"),
                 ("https://mp.weixin.qq.com/s/abc", "weixin", "single"),
                 ("https://douyin.com.evil.example/article", "web", "single")]
        for url, platform, granularity in cases:
            with self.subTest(url=url):
                found = teardown.identify_url(url)
                self.assertEqual((found["platform"], found["granularity"]), (platform, granularity))

    def test_ssrf_rejected_and_dns_pinned_no_redirect(self):
        for url in ("file:///etc/passwd", "http://127.0.0.1/", "http://10.0.0.1/", "http://[::1]/", "http://localhost/", "http://127.1/", "http://2130706433/", "https://user:pw@example.com/", "https://example.com:123/", "https://app.internal/", "https://example.com/\nHost:abc"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                teardown.identify_url(url)
        with patch.object(socket, "getaddrinfo", return_value=[(2, 1, 6, "", ("10.0.0.1", 443))]), \
                patch.object(teardown, "_HTTPS") as connection, self.assertRaises(ValueError):
            teardown._fetch("https://public.example.org/")
        connection.assert_not_called()
        with patch.object(socket, "getaddrinfo", return_value=[(2, 1, 6, "", ("93.184.216.34", 443))]), patch.object(teardown, "_HTTPS") as connection:
            connection.return_value.getresponse.return_value.status = 302
            with self.assertRaises(ValueError):
                teardown._fetch("https://example.org/")
            self.assertEqual(connection.call_args.args[:2], ("example.org", "93.184.216.34"))
            self.assertEqual(connection.return_value.request.call_count, 1)

    def test_unconfigured_local_api_is_rejected(self):
        with patch.dict(os.environ, {"DOUYIN_API_BASE": "http://10.20.30.40:80"}):
            with self.assertRaises(ValueError):
                teardown._local_base("douyin")
        with self.assertRaises(ValueError):
            teardown._url_parts("http://127.0.0.1:6553/secret", local=True)

    def test_blocked_url_then_paste_complete_full_report(self):
        with patch.object(teardown, "_url_source", side_effect=OSError("login required")):
            result = teardown.run_breakdown(self.db, self.project, dict(source_mode="url", url="https://www.douyin.com/video/90001", provider="local_rules"), "editor", benchmarks_dir=self.root)
        self.assertEqual(result["status"], "needs_paste")
        self.assertEqual(result["captured"]["platform"], "douyin")
        self.assertIn("MP4", result["message"])
        report = self.breakdown(url=result["url"], author="讲师", title="核对")
        self.assertEqual(report["status"], "completed")
        self.assertTrue(teardown._valid_analysis(report))
        self.assertTrue(report["formula"]["adaptation_example"]["spoken_script"])
        self.assertEqual(Path(report["archive_path"]).read_text(), report["markdown_report"])
        self.assertTrue(report["markdown_report"].endswith(report["full_transcript"] + "\n"))
        for title in ("可复用爆款公式", "画面 + 口播逐段拆解", "人设与内容定位", "最值得我抄的 3 个点", "完整文字转写稿"):
            self.assertIn(title, report["markdown_report"])
        self.assertIsNone(report["metrics_summary"]["likes"])

    def test_archive_names_and_symlink_escape(self):
        report = self.breakdown(author="../../../../../逃逸", title="../../../危险/文件")
        path = Path(report["archive_path"])
        self.assertTrue(path.is_relative_to(self.root / "benchmarks"))
        self.assertRegex(path.name, r"^[\w\-]+\.md$")
        outside = self.root / "outside"
        outside.mkdir()
        (self.root / "benchmarks" / "web-链接").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.breakdown(author="链接")
        self.assertEqual(list(outside.iterdir()), [])

    def test_content_reads_snapshot_observations_and_quant(self):
        with self.db.tx() as c:
            c.execute("UPDATE raw_content SET body=json_set(body,'$.transcript',?,'$.duration_seconds',10)", ("真实全文第一句。\n真实全文第二句。",))
            c.execute("UPDATE metric_snapshot SET metrics=? WHERE id=?", (pack(dict(likes=12, favorites=3, comments=2)), self.sid))
            reference_quant._persist(c, self.cid, self.sid, "authorized_file", dict(duration_seconds=10, cut_count=4, avg_shot_sec=2,
                palette_hex=[{"hex": "#123456", "ratio": 1}], mean_luma=120, lighting_key="均衡自然"))
            c.execute("""INSERT INTO reference_watch(id,content,snapshot_id,provider,model,started_at,updated_at,state,message,approved,identity,duration,report)
                         VALUES('watch',?,?,'codex','gpt-6.2-astra',?,?,'success','done',1,'test',10,?)""",
                      (self.cid, self.sid, stamp(), stamp(), pack(dict(segments=[dict(start=0, end=3, summary="桌面中景，指向卡片")]))))
        result = teardown.run_breakdown(self.db, self.project, dict(source_mode="content", content_id=self.cid, provider="local_rules"), "editor", benchmarks_dir=self.root)
        self.assertEqual(result["evidence_level"], "database_watch")
        self.assertEqual(result["metrics_summary"]["cut_count"], 4)
        self.assertEqual(result["metrics_summary"]["palette_hex"], ["#123456"])
        self.assertIn("0–3s", result["timeline_alignment"][0]["time_range"])
        self.assertEqual(result["full_transcript"], "真实全文第一句。\n真实全文第二句。")

    def test_url_matches_existing_database_without_fetch(self):
        with patch.object(teardown, "_url_source") as fetch:
            result = teardown.run_breakdown(self.db, self.project, dict(source_mode="url", url=self.fixture.url, provider="local_rules"), "editor", benchmarks_dir=self.root)
        fetch.assert_not_called()
        self.assertEqual(result["content_id"], self.cid)
        self.assertEqual(result["transcript_status"], "description_only")
        self.assertIn("未取得完整口播", " ".join(result["limitations"]))

    def test_article_full_text_and_bilibili_metadata_not_transcript(self):
        text = "这是公开文章正文。" * 20
        with patch.object(teardown, "_fetch", return_value=("<title>正文</title><article>" + text + "</article><script>secret</script>").encode()):
            article = teardown.run_breakdown(self.db, self.project, dict(source_mode="url", url="https://example.org/article", provider="local_rules"), "editor", benchmarks_dir=self.root)
            video = teardown.run_breakdown(self.db, self.project, dict(source_mode="url", url="https://www.bilibili.com/video/BV1000000000", provider="local_rules"), "editor", benchmarks_dir=self.root)
        self.assertEqual(article["full_transcript"], text)
        self.assertNotIn("secret", article["full_transcript"])
        self.assertEqual(video["status"], "needs_paste")
        self.assertEqual(video["captured"]["title"], "正文")

    def test_sync_to_boxes_and_external_library_idempotence(self):
        result = teardown.run_breakdown(self.db, self.project, dict(source_mode="content", content_id=self.cid, provider="local_rules"), "editor", benchmarks_dir=self.root)
        with self.db.tx() as c:
            synced = teardown.sync_to_pool(c, result, "editor")
            self.assertEqual(set(synced["items"]), {"structure", "hotspot"})
            for row in c.execute("SELECT body FROM reference_box_item"):
                self.assertIn("yyl_breakdown", json.loads(row[0]))
        pasted = self.breakdown()
        with self.db.tx() as c:
            first = teardown.sync_to_pool(c, pasted, "editor")
            second = teardown.sync_to_pool(c, pasted, "editor")
            self.assertEqual(first["target"], "yyl_external_reference")
            self.assertEqual(first["id"], second["id"])
            self.assertEqual(c.execute("SELECT count(*) FROM yyl_external_reference").fetchone()[0], 1)
            stored = json.loads(c.execute("SELECT body FROM yyl_external_reference WHERE id=?", (first["id"],)).fetchone()[0])
            self.assertEqual(stored["source"]["full_transcript"], pasted["full_transcript"])

    def test_permissions_and_bad_upload_gracefully_guide(self):
        with self.assertRaises(PermissionError):
            teardown.run_breakdown(self.db, {}, {}, "viewer")
        with self.db.connect() as c, self.assertRaises(PermissionError):
            teardown.sync_to_pool(c, {}, "viewer")
        result = teardown.run_breakdown(self.db, self.project, dict(source_mode="upload", file="broken", extension="mp4", provider="local_rules"), "editor", benchmarks_dir=self.root)
        self.assertEqual(result["status"], "needs_paste")


class UploadAndModelTest(YYLBase):
    @classmethod
    def setUpClass(cls):
        cls.media = tempfile.TemporaryDirectory(prefix="yyl-mp4-", dir="/tmp")
        cls.addClassCleanup(cls.media.cleanup)
        cls.video = Path(cls.media.name) / "sample.mp4"
        subprocess.run([materials.ffmpeg(), "-nostdin", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=10:duration=4",
                        "-f", "lavfi", "-i", "sine=frequency=700:sample_rate=16000:duration=4", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-shortest", str(cls.video)], capture_output=True, check=True, timeout=30)

    def test_real_upload_sheet_quant_transcript_multimodal_no_write_lock(self):
        transcripts = []
        def transcribe(path):
            with wave.open(path) as wav:
                self.assertEqual((wav.getnchannels(), wav.getframerate()), (1, 16000))
            with self.db.tx() as c:
                c.execute("SELECT 1")
            transcripts.append(path)
            return "这是实测音轨的注入转写。\n完整第二句不能丢失。"
        calls = []
        def runner(body):
            with self.db.tx() as c:
                self.assertEqual(c.execute("SELECT state FROM cost_ledger").fetchone()[0], "subscription")
            calls.append(body)
            content = body["messages"][1]["content"]
            self.assertEqual(content[1]["type"], "image_url")
            self.assertTrue(content[1]["image_url"]["url"].startswith("data:image/jpeg;base64,"))
            return json.loads(content[0]["text"])["example"]
        data = dict(source_mode="upload", extension="mp4", file=base64.b64encode(self.video.read_bytes()).decode(),
                    provider="codex", title="../真实九宫格", author="../../讲师")
        result = teardown.run_breakdown(self.db, self.project, data, "editor", transcriber=transcribe, runner=runner, benchmarks_dir=self.root)
        self.assertEqual(len(transcripts), 1)
        self.assertEqual(len(calls), 1)
        self.assertEqual(result["full_transcript"], "这是实测音轨的注入转写。\n完整第二句不能丢失。")
        self.assertEqual(result["evidence_level"], "video_frames_and_transcript")
        self.assertEqual(len(result["contact_sheet_frames"]), 9)
        sheet = Path(result["contact_sheet_path"])
        self.assertTrue(sheet.is_relative_to(self.root))
        self.assertTrue(sheet.read_bytes().startswith(b"\xff\xd8"))
        info = subprocess.run([materials.ffmpeg(), "-hide_banner", "-i", str(sheet)], capture_output=True, timeout=10)
        self.assertIn(b"1936x1096", info.stderr)
        self.assertAlmostEqual(result["metrics_summary"]["duration_seconds"], 4, places=1)
        self.assertIsInstance(result["metrics_summary"]["cut_count"], int)
        self.assertEqual(len(result["metrics_summary"]["palette_hex"]), 5)
        self.assertFalse(Path(transcripts[0]).exists())
        second = teardown.run_breakdown(self.db, self.project, data, "editor", transcriber=transcribe, runner=runner, benchmarks_dir=self.root)
        self.assertEqual(len(calls), 1)
        self.assertTrue(second["generation"]["cached"])

    def test_temporary_path_upload_and_no_audio(self):
        silent = self.root / "no-audio.mp4"
        subprocess.run([materials.ffmpeg(), "-nostdin", "-v", "error", "-i", str(self.video), "-an", "-c:v", "copy", str(silent)], capture_output=True, check=True, timeout=15)
        transcriber = unittest.mock.Mock()
        result = teardown.run_breakdown(self.db, self.project, dict(source_mode="upload", file=str(silent), extension="mp4", provider="local_rules"), "editor", transcriber=transcriber, benchmarks_dir=self.root)
        self.assertEqual(result["full_transcript"], "无口播")
        transcriber.assert_not_called()

    def test_paid_model_reservation_idempotence_and_no_sqlite_lock(self):
        calls = []
        def transport(url, body, key):
            with self.db.tx() as c:
                ledger = dict(c.execute("SELECT * FROM cost_ledger").fetchone())
            self.assertEqual(ledger["state"], "reserved")
            self.assertGreater(ledger["reserved_usd"], 0)
            calls.append(url)
            return json.loads(body["messages"][1]["content"])["example"]
        data = dict(source_mode="paste", pasted_text="原文完整。", provider="deepseek", approved=True, budget_cap_usd=1)
        first = teardown.run_breakdown(self.db, self.project, data, "editor", transport=transport, benchmarks_dir=self.root)
        second = teardown.run_breakdown(self.db, self.project, data, "editor", transport=transport, benchmarks_dir=self.root)
        self.assertEqual(len(calls), 1)
        self.assertTrue(second["generation"]["cached"])
        self.assertEqual(first["formula"], second["formula"])
        with self.db.connect() as c:
            self.assertEqual(c.execute("SELECT state FROM cost_ledger").fetchone()[0], "unconfirmed")
            self.assertEqual(c.execute("SELECT count FROM usage WHERE kind='model_attempt'").fetchone()[0], 1)

    def test_failed_paid_call_retains_reservation_and_does_not_retry(self):
        send = unittest.mock.Mock(side_effect=OSError("unconfirmed request"))
        for _ in range(2):
            result = teardown.run_breakdown(self.db, self.project, dict(source_mode="paste", pasted_text="完整文字。", provider="kimi", approved=True, budget_cap_usd=1), "editor", transport=send, benchmarks_dir=self.root)
            self.assertEqual(result["generation"]["provider"], "local_rules")
        self.assertEqual(send.call_count, 1)
        with self.db.connect() as c:
            ledger = dict(c.execute("SELECT * FROM cost_ledger").fetchone())
            self.assertEqual(ledger["state"], "unconfirmed")
            self.assertIsNone(ledger["actual_usd"])

    def test_budget_exhaustion_never_sends_paid_request(self):
        with self.db.tx() as c:
            c.execute("UPDATE settings SET body=json_set(body,'$.daily_model_usd',0)")
        send = unittest.mock.Mock()
        result = teardown.run_breakdown(self.db, self.project, dict(source_mode="paste", pasted_text="完整文字。", provider="kimi", approved=True, budget_cap_usd=1), "editor", transport=send, benchmarks_dir=self.root)
        send.assert_not_called()
        self.assertIn("预算不足", result["generation"]["fallback_reason"])

    def test_paid_requires_existing_business_approval(self):
        send = unittest.mock.Mock()
        result = teardown.run_breakdown(self.db, self.project, dict(source_mode="paste", pasted_text="完整文字。", provider="kimi"), "editor", transport=send, benchmarks_dir=self.root)
        send.assert_not_called()
        self.assertTrue(result["generation"]["needs_approval"])
        self.assertGreater(result["generation"]["required_budget_usd"], 0)
        with self.db.connect() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM cost_ledger").fetchone()[0], 0)

    def test_invalid_model_schema_and_no_dependency_fallback(self):
        result = teardown.run_breakdown(self.db, self.project, dict(source_mode="paste", pasted_text="完整文字。", provider="codex"), "editor", runner=lambda _: {"formula": "invalid"}, benchmarks_dir=self.root)
        self.assertEqual(result["generation"]["provider"], "local_rules")
        self.assertTrue(teardown._valid_analysis(result))


class PromptTest(YYLBase):
    def test_three_director_writings_and_complete_script(self):
        script = "先核对输入。再比较结果。" * 18
        for gear, style, label in (("short_video", "one_take", "一镜到底"), ("short_video", "multi_shot", "多分镜"), ("cinematic", "multi_shot", "电影精品")):
            with self.subTest(gear=gear, style=style):
                result = prompt.generate_prompts(self.db, self.project, dict(script_text=script, provider="local_rules", gear=gear, short_style=style, segment_max_seconds=12), "editor")
                self.assertTrue(result["validation"]["valid"], result["validation"])
                self.assertIn(label, result["full_markdown"])
                self.assertEqual("".join(s["source_text"] for s in result["segments"]), script)
                self.assertTrue(all(s["duration_seconds"] <= 12 for s in result["segments"]))
                self.assertIn("0.5", result["full_markdown"])
                self.assertIn("无 BGM", result["full_markdown"])
                self.assertTrue(result["validation"]["suggestions"])

    def test_three_tool_reference_syntax_and_seedance_20_cap(self):
        refs = [dict(slot="图片1", lock="锁定讲师面部与深蓝衬衫", exclude="不使用原图背景")]
        for tool, marker in (("seedance_2_5", "@图片1"), ("libtv", '{{Node "图片1"}}'), ("dreamina", "参考图1"), ("seedance_2_0", "@图片1")):
            result = self.generate(tool=tool, references=refs, segment_max_seconds=30)
            self.assertTrue(result["validation"]["valid"], result["validation"])
            self.assertIn(marker, result["segments"][0]["prompt_text"])
            self.assertEqual(result["segments"][0]["generation_mode"], "首帧图生")
            if tool == "seedance_2_0":
                self.assertTrue(all(s["duration_seconds"] <= 15 for s in result["segments"]))

    def test_missing_end_state_and_carryover_phone_undefined_ref_are_errors(self):
        block = self.generate()["segments"][0]["full_block_markdown"]
        cases = [(block.replace("段尾状态：", "结束："), "段尾状态"),
                 (block.replace("【基础设定】", "【基础设定】同上"), "同上"),
                 (block.replace("【基础设定】", "【基础设定】IMAX 大片"), "基调冲突"),
                 (block.replace("【基础设定】", "【基础设定】@图片9"), "图片9"),
                 (block.replace("【基础设定】", "【基础设定】她很悲伤地说"), "孤立情绪标签")]
        for changed, expected in cases:
            with self.subTest(expected=expected):
                report = prompt.validate_prompts(changed, tone="phone")
                self.assertFalse(report["valid"])
                self.assertIn(expected, " ".join(report["issues"]))

    def test_reference_lock_exclusion_and_declared_gear_required(self):
        result = self.generate(references=[dict(slot="图片1", lock="面部", exclude="背景")])
        text = result["full_markdown"].replace("；不使用背景", "")
        self.assertIn("须写明", " ".join(prompt.validate_prompts(text)["issues"]))
        text = re.sub(r"档位：[^\n]+", "", result["full_markdown"])
        self.assertIn("档位", " ".join(prompt.validate_prompts(text)["issues"]))
        text = result["full_markdown"].replace("锁定面部", "锁定面部和背景空间")
        self.assertIn("多个任务", " ".join(prompt.validate_prompts(text)["issues"]))

    def test_model_duration_and_per_shot_fields_strict(self):
        text = self.generate()["segments"][0]["full_block_markdown"]
        oversized = re.sub(r"模型参数：[^\n]+", "模型参数：Seedance 2.0 | 1080p | 9:16 | 16s", text)
        self.assertIn("上限 15", " ".join(prompt.validate_prompts(oversized)["issues"]))
        oversized = re.sub(r"模型参数：[^\n]+", "模型参数：Seedance 2.5 | 1080p | 9:16 | 31s", text)
        self.assertIn("上限 30", " ".join(prompt.validate_prompts(oversized)["issues"]))
        missing = text.replace("构图：人物右侧", "布局：人物右侧", 1)
        self.assertIn("分镜 1 缺少『构图』", " ".join(prompt.validate_prompts(missing)["issues"]))

    def test_chinese_header_segmentation_and_external_validator_parity(self):
        text = self.generate(short_style="one_take")["full_markdown"]
        text = re.sub(r"## 段1：", "片段一：", text)
        self.assertTrue(prompt.validate_prompts(text)["valid"])
        movie = self.generate(gear="cinematic", tone="cinema")["full_markdown"]
        script = teardown.skill_root("yyl-video-prompt") / "scripts/prompt_builder.py"
        if script.exists():
            spec = importlib.util.spec_from_file_location("installed_prompt_builder", script)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            for generated in (text, movie, self.generate()["full_markdown"]):
                self.assertTrue(module.validate_prompt(generated)["pass"], module.validate_prompt(generated))

    def test_generated_hard_constraint_repair_and_tool_conversion(self):
        refs = [dict(slot="图片1", lock="面部", exclude="背景")]
        def runner(body):
            with self.db.tx() as c:
                c.execute("SELECT 1")
            plan = json.loads(body["messages"][1]["content"])["plan"]
            rows = []
            for row in plan:
                match = re.search(r"```text\n(.*?)\n```", row["full_block_markdown"], re.S)
                rows.append(dict(duration_seconds=row["duration_seconds"], prompt_text=match[1].replace("【基础设定】", "【基础设定】IMAX 同上 ").replace('{{Node "图片1"}}', "@图片1")))
            return dict(segments=rows)
        result = prompt.generate_prompts(self.db, self.project, dict(script_text="先看结果。再验证条件。", references=refs, tool="libtv", provider="codex"), "editor", runner=runner)
        self.assertTrue(result["validation"]["valid"], result["validation"])
        self.assertNotIn("IMAX", result["full_markdown"])
        self.assertNotIn("同上", result["full_markdown"])
        self.assertIn('{{Node "图片1"}}', result["segments"][0]["prompt_text"])
        self.assertTrue(result["segments"][0]["end_state"])

    def test_invalid_model_falls_back_and_bad_inputs_denied(self):
        result = prompt.generate_prompts(self.db, self.project, dict(script_text="检查结果。", provider="codex"), "editor", runner=lambda _: {"segments": [{"prompt_text": "invalid"}]})
        self.assertTrue(result["validation"]["valid"])
        self.assertEqual(result["generation"]["provider"], "local_rules")
        for change in (dict(script_text=""), dict(segment_max_seconds=31), dict(tool="invalid"), dict(gear="invalid")):
            with self.assertRaises(ValueError):
                prompt.generate_prompts(self.db, self.project, dict(dict(script_text="脚本", provider="local_rules"), **change), "editor")
        with self.assertRaises(PermissionError):
            prompt.generate_prompts(self.db, self.project, dict(script_text="脚本"), "viewer")


if __name__ == "__main__":
    unittest.main()
