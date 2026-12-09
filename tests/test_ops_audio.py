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

    def test_track_metrics_do_not_mix_sources_and_preserve_zero(self):
        data=dict(action="attribute",track="样本",artist="匿名",source="清单 A",
                  content_id=self.ids[0],user_count="137",hotness="0.5",mood="轻快",
                  applicable_scenes="开场、转场",license_scope="仅限内部分析")
        ops_audio.write(self.c,"musicAnalysis",data,"editor")
        correction=dict(data,content_id=self.ids[1],source="清单 B",user_count="0",
                        hotness="",license_scope=None,mood=" ")
        ops_audio.write(self.c,"musicAnalysis",correction,"admin")
        row,=ops_audio.read(self.c,"musicAnalysis",{},"editor")["items"]
        self.assertEqual((row["count"],row["user_count"],row["hotness"],row["mood"]),(2,0,None,None))
        latest,prior=row["examples"]
        self.assertEqual((latest["source"],latest["license_scope"]),("清单 B",None))
        self.assertEqual((prior["user_count"],prior["hotness"],prior["applicable_scenes"]),(137,0.5,"开场、转场"))
        self.assertTrue(prior["created_at"] and prior["observation_id"])
        self.assertNotIn("source",ops_audio.read(self.c,"musicAnalysis",{},"viewer")["items"][0]["examples"][0])

    def test_legacy_evidence_and_invalid_metadata(self):
        data=dict(action="attribute",track="样本",artist="匿名",source="清单",content_id=self.ids[0])
        self.c.execute("INSERT INTO ops_audio_observation VALUES(?,?,?,?,?,?)",
                       ("old",self.ids[0],"musicAnalysis","清单",'{"track":"样本","artist":"匿名"}',1))
        self.assertFalse(ops_audio.write(self.c,"musicAnalysis",data,"editor")["inserted"])
        row,=ops_audio.read(self.c,"musicAnalysis",{},"viewer")["items"]
        self.assertTrue(all(row[k] is None for k in ops_audio.TRACK_FIELDS))
        with self.assertRaises(PermissionError):
            ops_audio.write(self.c,"musicAnalysis",data,"viewer")
        for field,value in (("user_count",True),("user_count","1.4"),("user_count",-1),("hotness",False),
                            ("hotness","NaN"),("hotness","Infinity"),("hotness",-2),("license_scope","a"*301),
                            ("mood",{}),("applicable_scenes",1),("wav","data"),("track","")):
            with self.subTest(field=field,value=value),self.assertRaises(ValueError):
                ops_audio.write(self.c,"musicAnalysis",dict(data,**{field:value}),"editor")
        self.assertEqual(self.c.execute("SELECT count(*) FROM ops_audio_observation").fetchone()[0],1)

    def test_manual_voice_evidence_and_timecodes(self):
        data=dict(action="annotate",content_id=self.ids[0],source="人工核对表",duration="13.5",
                  characters_per_minute="210.5",timbre="明亮",mood="平静",
                  pause_intervals=[dict(start_sec=0,end_sec=0.2),dict(start_sec=12.3,end_sec=13.5)])
        self.assertTrue(ops_audio.write(self.c,"voiceAnalysis",data,"editor")["inserted"])
        self.assertFalse(ops_audio.write(self.c,"voiceAnalysis",data,"admin")["inserted"])
        row,=ops_audio.read(self.c,"voiceAnalysis",{},"viewer")["items"]
        self.assertEqual((row["mode"],row["characters_per_minute"],row["timbre"],row["mood"]),
                         ("manual",210.5,"明亮","平静"))
        self.assertEqual((row["pause_seconds"],row["pause_intervals"]),(1.4,data["pause_intervals"]))
        self.assertNotIn("source",row)
        self.assertNotIn("wav",row)
        self.assertNotIn("quiet_pct",row)
        self.assertTrue(ops_audio.write(self.c,"voiceAnalysis",dict(data,mood="克制"),"admin")["inserted"])
        for changed in (dict(duration=0),dict(characters_per_minute=True),dict(characters_per_minute="NaN"),
                        dict(pause_seconds=12),dict(mood="a"*61),dict(wav="无关"),
                        dict(pause_intervals=[dict(start_sec=0,end_sec=15)]),
                        dict(pause_intervals=[dict(start_sec=3,end_sec=4),dict(start_sec=3.5,end_sec=5)]),
                        dict(pause_intervals=[dict(start_sec=2,end_sec=2)]),dict(pause_intervals="1-3")):
            with self.subTest(changed=changed),self.assertRaises(ValueError):
                ops_audio.write(self.c,"voiceAnalysis",dict(data,**changed),"admin")
        with self.assertRaises(PermissionError):
            ops_audio.write(self.c,"voiceAnalysis",data,"viewer")

    def test_manual_voice_missing_and_zero_are_distinct(self):
        data=dict(action="annotate",content_id=self.ids[0],source="人工核对表",duration=10)
        with self.assertRaises(ValueError):
            ops_audio.write(self.c,"voiceAnalysis",data,"editor")
        for fields,expected in [({"pause_seconds":"0"},(0,None)),({"pause_intervals":[]},(0,[])),
                                ({"timbre":"偏厚"},(None,None))]:
            ops_audio.write(self.c,"voiceAnalysis",dict(data,**fields),"editor")
            row,=ops_audio.read(self.c,"voiceAnalysis",{},"admin")["items"]
            self.assertEqual((row["pause_seconds"],row["pause_intervals"]),expected)
            self.assertIsNone(row["characters_per_minute"])
            self.assertEqual(row["source"],"人工核对表")
