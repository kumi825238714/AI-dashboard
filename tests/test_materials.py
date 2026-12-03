import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from intelligence import jobs, materials, service
from intelligence.store import Store


class MaterialTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = Store(self.root / "test.sqlite")

    def add_record(self, platform, record, url):
        with self.store.tx() as con:
            jobs.create(con, "import", {"platform": platform, "records": [record],
                        "source_url": url, "observed_at": "2025-01-02T00:00:00Z",
                        "provenance": "隔离测试数据"})
        jobs.run_one(self.store)

    def test_authorized_opening_and_idempotent_evidence(self):
        ffmpeg = os.environ.get("INTEL_FFMPEG") or shutil.which("ffmpeg")
        if not ffmpeg:
            self.skipTest("需要 FFmpeg")
        url = "https://www.douyin.com/video/123"
        self.add_record("douyin", {"aweme_id": "123", "desc": "测试素材", "followers": 12}, url)
        path = self.root / "own.mp4"
        subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                        "testsrc2=size=96x64:rate=10:duration=4", "-c:v", "mpeg4", str(path)], check=True)
        result = materials.attach(self.store, "douyin", "123", path, "自制测试片")
        self.assertEqual(result, materials.attach(self.store, "douyin", "123", path, "自制测试片"))
        with self.store.connect() as con:
            detail = service.history(con, result["content"])
            rows = detail["materials"]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["source_url"], url)
            self.assertEqual(rows[0]["observed_at"], detail["snapshots"][0]["at"])
            self.assertEqual(rows[0]["result"]["sample_count"], 6)
            self.assertEqual(rows[0]["result"]["samples"][-1]["sample_second"], 2.5)
            self.assertGreater(max(s["mean_abs_change_0_255"] or 0 for s in rows[0]["result"]["samples"]), 0)
            self.assertIsNone(rows[0]["result"]["audience_retention"])
            self.assertIsNone(detail["snapshots"][0]["analysis"]["first_three_seconds"])
            self.assertIsNone(detail["snapshots"][0]["analysis"]["low_follower_high_engagement"])
            self.assertEqual(con.execute("select count(*) from datax_calls").fetchone()[0], 0)
        path.write_bytes(b"not an mp4")
        with self.assertRaises(ValueError):
            materials.attach(self.store, "douyin", "123", path, "隔离测试")
        with self.store.connect() as con:
            self.assertEqual(con.execute("select count(*) from material_analysis").fetchone()[0], 1)

    def test_image_and_video_notes_use_separate_observations(self):
        ffmpeg = os.environ.get("INTEL_FFMPEG") or shutil.which("ffmpeg")
        if not ffmpeg:
            self.skipTest("需要 FFmpeg")
        nid = "0123456789abcdef00000000"
        url = "https://www.xiaohongshu.com/explore/" + nid
        self.add_record("xiaohongshu", {"id": nid, "type": "normal"}, url)
        cover = self.root / "cover.png"
        subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                        "color=black:s=64x36,drawbox=x=32:y=0:w=32:h=36:color=white:t=fill",
                        "-frames:v", "1", str(cover)], check=True)
        item = materials.attach(self.store, "xiaohongshu", nid, cover, "自制封面")
        with self.store.connect() as con:
            saved = service.history(con, item["content"])["materials"][0]
            quadrants = saved["result"]["quadrant_mean_luma_0_255"]
            self.assertGreater(quadrants[1] - quadrants[0], 200)
            self.assertGreater(saved["result"]["rms_contrast_0_255"], 100)
        video = self.root / "own.mp4"
        subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                        "testsrc2=size=96x64:rate=10:duration=1", "-c:v", "mpeg4", str(video)], check=True)
        with self.assertRaises(ValueError):
            materials.attach(self.store, "xiaohongshu", nid, video, "类型不匹配")
        vid = "0123456789abcdef00000001"
        self.add_record("xiaohongshu", {"id": vid, "type": "video"}, url.replace(nid, vid))
        result = materials.attach(self.store, "xiaohongshu", vid, video, "自制短片")
        with self.store.connect() as con:
            detail = service.history(con, result["content"])
            self.assertEqual(detail["materials"][0]["kind"], "shot_analysis")
            self.assertEqual(detail["materials"][0]["result"]["sample_count"], 2)
            self.assertEqual(detail["linked_comments"], [])
            self.assertIsNone(detail["snapshots"][0]["derived"]["low_follower_high_favorites"])
            self.assertTrue(service.note_saves({"followers":5,"favorites":100},{"low_follower_limit":10,"track_min_favorites":100}))
            self.assertFalse(detail["snapshots"][0]["analysis"]["visibility"]["comments_available"])

    def test_missing_source_record(self):
        with self.assertRaisesRegex(ValueError, "已有"):
            materials.attach(self.store, "douyin", "123", self.root / "absent.mp4", "测试")
