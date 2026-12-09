"""Evidence-only reference analysis. All source rows and metrics here are isolated fixtures."""
import json
import sqlite3
import unittest

from intelligence import ops_audio, ops_optics, reference_analysis as ref, store, video_structures


class ReferenceAnalysisTests(unittest.TestCase):
    def setUp(self):
        self.c = sqlite3.connect(":memory:")
        self.addCleanup(self.c.close)
        self.c.row_factory = sqlite3.Row
        self.c.executescript(store.SCHEMA)
        self.c.execute("INSERT INTO source_evidence VALUES('e','t','douyin','https://example.org/feed',10,'{}',?)", ("a"*64,))
        self.c.execute("INSERT INTO collection_status VALUES('t','douyin','hot','partial','',4,10,'e')")

    def video(self, cid="123", title="动效、逆光、配音都很棒的三步教程", metrics=None, raw=None, analysis=None,
              platform="douyin", **more):
        if platform != "douyin":
            self.c.execute("UPDATE source_evidence SET platform=?", (platform,))
            self.c.execute("UPDATE collection_status SET platform=?", (platform,))
        body = dict(title=title, url=ref.ai_scope.social_url(platform, cid, "video"), content_type="video", duration_seconds=20)
        body.update(more)
        self.c.execute("INSERT INTO raw_content(id,platform,external_id,body,first_seen,last_seen) VALUES(?,?,?,?,10,10)",
                       (cid, platform, cid, store.pack(body)))
        self.c.execute("""INSERT INTO metric_snapshot(content,evidence,at,metrics,derived,raw,analysis)
                          VALUES(?,'e',10,?,'{}',?,?)""", (cid, store.pack(metrics or {}), store.pack(raw or {}), store.pack(analysis or {})))
        return body["url"]

    def material(self, cid, href, kind, version, result):
        self.c.execute("""INSERT INTO material_analysis(content,observed_at,kind,version,sha256,source_url,provenance,created,result)
                          VALUES(?,10,?,?,?,?,'私有凭据',11,?)""", (cid, kind, version, "b"*64, href, store.pack(result)))

    def dims(self, cid="123"):
        data = ref.analyze(self.c, cid)
        self.assertEqual(data["content_id"], cid)
        self.assertEqual(data["version"], ref.VERSION)
        result = {d["key"]: d for d in data["dimensions"]}
        self.assertEqual(list(result), ["motion", "lighting", "visual", "script", "voice", "music", "appeal"])
        for d in result.values():
            self.assertTrue(d["advice"] and d["summary"])
            self.assertIn(d["status"], ("verified", "inferred", "missing"))
            self.assertEqual(bool(d["evidence"]), d["status"] != "missing")
        return result

    def test_metadata_never_stands_in_for_a_watched_video(self):
        self.c.execute("DROP TABLE material_analysis")
        self.video(metrics={"likes": 900000}, cover="https://example.org/cover.jpg")
        self.c.execute("PRAGMA query_only=ON")
        dims = self.dims()
        self.assertEqual(dims["script"]["status"], "inferred")
        self.assertIn("标题", dims["script"]["summary"])
        for k, d in dims.items():
            if k != "script":
                self.assertEqual(d["status"], "missing", k)
        self.assertEqual(ref.signals(self.c, "123"), {})
        self.assertEqual(ref.signals(self.c, "absent"), {})
        with self.assertRaises(LookupError):
            ref.analyze(self.c, "absent")

    def test_valid_current_source_required(self):
        self.video(content_type="image")
        self.video("124")
        with self.assertRaises(LookupError):
            self.dims()
        self.c.execute("UPDATE collection_status SET status='failed'")
        self.assertEqual(ref.signals(self.c, "124"), {})
        with self.assertRaises(LookupError):
            self.dims("124")
        self.c.execute("DROP TABLE source_evidence")
        self.assertEqual(ref.signals(self.c, "124"), {})

    def test_partial_opening_and_timed_captions_do_not_imply_retention(self):
        url = self.video(analysis={"first_three_seconds":{"captions":[{"start":.1,"end":2.5,"text":"如何写开头？"}]}})
        self.material("123", url, "first_three_seconds", "opening-gray-2fps-v1", {"samples":[
            {"sample_second":0, "mean_luma_0_255":23, "mean_abs_change_0_255":None},
            {"sample_second":.5, "mean_luma_0_255":40, "mean_abs_change_0_255":31},
            {"sample_second":3, "mean_luma_0_255":252, "mean_abs_change_0_255":254}]})
        self.c.execute("PRAGMA query_only=ON")
        dims = self.dims()
        signals = ref.signals(self.c, "123")
        self.assertEqual(set(signals), {"lighting", "motion", "script"})
        self.assertIn("疑问", dims["script"]["advice"])
        self.assertIn("31", signals["motion"])
        self.assertNotIn("252", signals["lighting"])
        self.assertIn("前三秒字幕出现提问", signals["script"])
        self.assertIn("留存效果未知", "".join(dims["script"]["evidence"]))

    def test_authorized_subtitles_group_by_part_and_exclude_unrelated_materials(self):
        native = {"evidence_level":"timestamped_text","segments":[{"start":0,"end":1,"text":"为什么"}]}
        url = self.video("av1", platform="bilibili", analysis=native, raw={"pages":[{"page":1,"duration":10},{"page":2,"duration":10}]})
        self.material("av1", url, "timestamped_subtitles", "cues-v1-p2-ab", {
            "part":2, "evidence_level":"timestamped_text", "segments":[
                {"start":0,"end":1,"text":"为什么？"},{"start":2,"end":3,"text":"第一步输入"},
                {"start":8,"end":10,"text":"请关注我"}]})
        self.material("av1", "https://www.bilibili.com/video/av3/", "timestamped_subtitles", "cues-v1-p1-ab", {
            "part":1, "evidence_level":"timestamped_text", "segments":[{"start":0,"end":1,"text":"为什么"}]})
        summary = self.dims("av1")["script"]["summary"]
        self.assertIn("提出问题 → 演示步骤", summary)
        self.assertIn("关注引导", summary)
        self.assertNotIn("前三秒", summary)
        self.assertNotIn("请关注我", summary)

    def test_verified_full_video_bounded_notes_and_invalid_observations(self):
        url = self.video()
        full = {"complete":True, "sample_fps":2, "sample_count":40, "expected_seconds":20, "measured_seconds":20,
                "comparisons":39,"change_count":8,"change_threshold":24,"min_luma":10,"max_luma":111,
                "observations":[{"dimension":"opening","start":0,"end":2,"observation":"镜头推近，人物位于左侧。"},
                                {"dimension":"emotion","start":5,"end":6,"observation":"语速放慢并停顿。"},
                                {"dimension":"ending","start":3,"end":6,"observation":"不应展示"}]}
        self.material("123", url, "full_video_structure", "full-gray-2fps-v1", full)
        self.c.execute("PRAGMA query_only=ON")
        signals = ref.signals(self.c, "123")
        self.assertIn("推近", self.dims()["motion"]["summary"])
        self.assertIn("左侧", signals["visual"])
        self.assertIn("语速", signals["voice"])
        self.assertIn("111", signals["lighting"])
        self.assertNotIn("不应展示", str(signals))

    def test_optics_and_voice_evidence_is_scoped_and_private(self):
        self.c.executescript(ops_optics.SCHEMA + ops_audio.SCHEMA)
        url = self.video()
        motion, lighting = ops_optics._measure([0, 100, 300], [bytes([s])*576 for s in (10, 50, 90)])
        self.c.execute("INSERT INTO ops_optics VALUES('opt','123',1,'作品',?,12,'私有凭据',?,?,?)",
                       (url, ops_optics.VERSION, store.pack(motion), store.pack(lighting)))
        self.c.execute("INSERT INTO ops_audio_observation VALUES('voice','123','voiceAnalysis','私有凭据',?,12)",
                       (store.pack({"duration":2.5,"quiet_pct":0}),))
        dims = self.dims()
        self.assertIn("40", dims["motion"]["summary"])
        self.assertIn("90", dims["lighting"]["summary"])
        self.assertIn("0%", dims["voice"]["summary"])
        self.assertNotIn("私有凭据", str(dims))
        self.c.execute("UPDATE ops_optics SET snapshot_id=99")
        self.assertNotIn("motion", ref.signals(self.c, "123"))

    def test_cover_and_chapter_evidence_stay_within_scope(self):
        cid = "a"*24
        url = self.video(cid, platform="xiaohongshu")
        self.material(cid, url, "cover_design", "cover-gray-v1", {"quadrant_mean_luma_0_255":[12,56,78,96]})
        self.assertEqual(set(ref.signals(self.c, cid)), {"visual"})
        self.assertIn("封面", self.dims(cid)["visual"]["summary"])

    def test_author_chapters_and_missing_music_fields(self):
        self.video("av1", platform="bilibili",
                   raw={"music":{"title":"隔离数据"},"unavailable":{"music":"hidden"}},
                   analysis={"description_chapters":[{"start":0,"label":"问题"},{"start":8,"label":"回答"}]})
        dims = self.dims("av1")
        self.assertIn("章节", dims["script"]["summary"])
        self.assertIn("0 秒 问题 → 8 秒 回答", dims["script"]["summary"])
        self.assertEqual(dims["music"]["status"], "missing")

    def test_music_metadata_corrections_never_infer_license_or_hotness(self):
        self.c.executescript(ops_audio.SCHEMA)
        self.video(raw={"music":{"title":"隔离曲目","artist":"试验署名","user_count":200,
                                 "mood":"舒缓","applicable_scenes":["访谈"],"license_scope":"仅限登记用途"}})
        summary = self.dims()["music"]["summary"]
        for s in ("隔离曲目", "200", "舒缓", "访谈", "仅限登记用途", "热度暂无数据"):
            self.assertIn(s, summary)
        self.c.execute("INSERT INTO ops_audio_observation VALUES('credit','123','musicAnalysis','私有凭据',?,12)",
                       (store.pack({"track":"已更正","artist":"署名"}),))
        new = self.dims()["music"]
        self.assertIn("已更正", new["summary"])
        self.assertIn("授权范围暂无数据", new["summary"])
        self.assertNotIn("仅限登记用途", new["summary"])
        self.assertNotIn("私有凭据", json.dumps(new, ensure_ascii=False))

    def test_appeal_requires_real_peer_metrics_and_respects_policy(self):
        self.c.executescript(video_structures.SCHEMA)
        for cid, value in (("123",1000),("124",10),("125",0),("126",58)):
            self.video(cid, metrics={"shares":value})
        self.video("127", metrics={"shares":5000}, content_type="image")
        self.video("128", metrics={"shares":None})
        dim = self.dims()["appeal"]
        self.assertEqual(dim["status"], "inferred")
        self.assertIn("转发", dim["summary"])
        self.assertIn("假说", dim["summary"])
        self.assertIn("同平台 4 条视频", "".join(dim["evidence"]))
        self.assertEqual(self.dims("125")["appeal"]["status"], "missing")
        self.c.execute("UPDATE video_structure_policy SET min_samples=5")
        self.assertEqual(self.dims()["appeal"]["status"], "missing")
