import json
import tempfile
import unittest
from pathlib import Path

from intelligence import jobs, materials, service
from intelligence.store import Store


class SubtitleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = Store(self.root / "test.sqlite")
        self.vid = "BV1PwxK64E8s"
        self.url = "https://www.bilibili.com/video/" + self.vid + "/"
        with self.store.tx() as con:
            jobs.create(con, "import", {"platform": "bilibili", "source_url": self.url,
                "provenance": "自制测试字幕", "observed_at": "2025-01-01T00:00:00Z",
                "records": [{"bvid": self.vid, "title": "字幕测试", "duration": 12,
                             "pages": [{"page": 1, "duration": 6}, {"page": 2, "duration": 6}]}]})
        jobs.run_one(self.store)

    def test_three_formats_and_part_specific_timecodes(self):
        formats = {"srt": "1\r\n00:00:01,500 --> 00:00:03,100\r\nCodex 入门",
                   "vtt": "WEBVTT\n\nNOTE authored test\n\ncue-a\n00:01.500 --> 00:03.100 align:start\nCodex 入门",
                   "json": json.dumps({"body": [{"from": 1.5, "to": 3.1, "content": "Codex 入门"}]})}
        for ext, data in formats.items():
            path = self.root / ("subtitles." + ext)
            path.write_text(data)
            a = materials.attach(self.store, "bilibili", self.vid, path, "自制字幕", 2)
            self.assertEqual(a, materials.attach(self.store, "bilibili", self.vid, path, "自制字幕", 2))
        with self.store.connect() as con:
            detail = service.history(con, a["content"])
            self.assertEqual(len(detail["materials"]), 3)
            for row in detail["materials"]:
                result = row["result"]
                self.assertEqual(result["segments"][0]["end"], 3.1)
                self.assertEqual(result["segments"][0]["source"], self.url + "?p=2&t=1")
                self.assertTrue(result["topic_ideas"])
                self.assertEqual(result["cost"]["analysis_tokens"], 0)
            self.assertEqual(detail["snapshots"][0]["analysis"]["segments"], [])

    def test_ambiguous_parts_and_invalid_cues_do_not_save(self):
        path = self.root / "captions.vtt"
        path.write_text("WEBVTT\n\n00:01.000 --> 00:08.000\n越界")
        for part in (None, 1, 3):
            with self.assertRaises(ValueError):
                materials.attach(self.store, "bilibili", self.vid, path, "自制字幕", part)
        path.write_text("WEBVTT\n\n缺失时间")
        with self.assertRaises(ValueError):
            materials.attach(self.store, "bilibili", self.vid, path, "自制字幕", 1)
        with self.store.connect() as con:
            self.assertEqual(con.execute("select count(*) from material_analysis").fetchone()[0], 0)
