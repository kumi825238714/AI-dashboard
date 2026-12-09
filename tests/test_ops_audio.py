import base64
import io
import unittest
import wave
from intelligence import ops_audio
from tests import test_dashboard14


class AudioTest(unittest.TestCase):
    def setUp(self):
        fixture=test_dashboard14.DashboardTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.c=fixture.c
        self.c.executescript(ops_audio.SCHEMA)
        fixture.observe([fixture.post("100","视频一"),fixture.post("101","视频二")],fixture.at)
        self.ids=[r[0] for r in self.c.execute("SELECT id FROM content_item")]

    def test_metadata_only_distinct_videos_and_corrections(self):
        data=dict(action="attribute",track="隔离曲目",artist="测试署名",source="测试凭据")
        for cid in self.ids:
            data["content_id"]=cid
            for expected in [True,False]:
                self.assertEqual(ops_audio.write(self.c,"musicAnalysis",data,"editor")["inserted"],expected)
        listing=lambda:ops_audio.read(self.c,"musicAnalysis",{},"viewer")["items"]
        self.assertEqual(listing()[0]["count"],2)
        self.assertNotIn("source",listing()[0]["examples"][0])
        ops_audio.write(self.c,"musicAnalysis",dict(data,track="更正"),"editor")
        self.assertEqual([r["count"] for r in listing()],[1,1])

    def test_voice_signal_silence_and_authorization(self):
        raw=io.BytesIO()
        with wave.open(raw,"wb") as wav:
            wav.setparams((1,2,8000,0,"NONE","NONE"))
            wav.writeframes(bytes(1600)+b"\xff\x7f"*800)
        data=dict(action="measure",content_id=self.ids[0],source="隔离测试",wav=base64.b64encode(raw.getvalue()).decode())
        with self.assertRaises(ValueError):
            ops_audio.write(self.c,"voiceAnalysis",data,"admin")
        data["authorized_speech_only"]=True
        ops_audio.write(self.c,"voiceAnalysis",data,"admin")
        row=ops_audio.read(self.c,"voiceAnalysis",{},"viewer")["items"][0]
        self.assertEqual((row["duration"],row["quiet_pct"],row["clipped"]),(.2,50,800))
        self.assertNotIn("wav",row)
        with self.assertRaises(ValueError):
            ops_audio.measure_voice("////")
