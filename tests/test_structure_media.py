from pathlib import Path
import json
import os
import shutil
import subprocess
import tempfile
import unittest

from intelligence import structure_media, jobs
from intelligence.store import Store, stamp


class WholeFileEvidence(unittest.TestCase):
    def test_full_length_binding_scope_replay_and_mismatched_clip(self):
        ffmpeg=os.environ.get("INTEL_FFMPEG") or shutil.which("ffmpeg")
        if not ffmpeg:
            self.skipTest("需要 FFmpeg")
        with tempfile.TemporaryDirectory() as folder:
            store=Store(Path(folder)/"test.sqlite")
            url="https://www.douyin.com/video/176"
            with store.tx() as c:
                tid=jobs.create(c,"import",{"platform":"douyin","observed_at":stamp()-10,
                    "source_url":url,"provenance":"隔离测试私人制作片","records":[
                        {"aweme_id":"176","desc":"隔离 AI 学习教程","duration_seconds":4},
                        {"aweme_id":"177","desc":"隔离 AI 实践教程","duration_seconds":18}]})
            self.assertEqual(jobs.run_one(store),tid)
            file=Path(folder)/"self-made-test.mp4"
            subprocess.run([ffmpeg,"-nostdin","-v","error","-f","lavfi","-i","testsrc2=size=96x64:rate=10:duration=4",
                            "-c:v","mpeg4",str(file)],check=True)
            first=structure_media.attach(store,"douyin","176",file,"隔离测试私人制作片",8)
            self.assertTrue(first["complete"])
            self.assertEqual(first["sample_count"],8)
            self.assertEqual(first["comparisons"],7)
            self.assertEqual(first["ending"][-1]["second"],3.5)
            self.assertEqual(first["version"],"full-gray-2fps-v1-delta8")
            self.assertEqual(structure_media.attach(store,"douyin","176",file,"隔离测试私人制作片",8),first)
            with self.assertRaisesRegex(ValueError,"时长"):
                structure_media.attach(store,"douyin","177",file,"隔离测试私人制作片",8)
            notes=Path(folder)/"observations.json"
            note={"dimension":"people","start":0,"end":2,"observation":"测试画面中没有出镜人物。"}
            notes.write_text(json.dumps([note]))
            reviewed=structure_media.attach(store,"douyin","176",file,"隔离测试私人制作片",8,notes)
            self.assertNotEqual(reviewed["material_id"],first["material_id"])
            self.assertEqual(reviewed["observations"],[note])
            notes.write_text(json.dumps([dict(note,end=12)]))
            with self.assertRaisesRegex(ValueError,"时间码"):
                structure_media.attach(store,"douyin","176",file,"隔离测试私人制作片",8,notes)
            with store.connect() as c:
                self.assertEqual(c.execute("SELECT count(*) FROM material_analysis").fetchone()[0],2)
                self.assertEqual(c.execute("SELECT count(*) FROM cost_ledger").fetchone()[0],0)
