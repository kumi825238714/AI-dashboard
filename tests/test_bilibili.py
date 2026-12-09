import unittest
from urllib.error import HTTPError

from intelligence.bilibili import collect, normalize_record
from intelligence.catalog import keyword


class BilibiliCollectorTests(unittest.TestCase):
    def setUp(self):
        self.vid = "BV1fmKc6DEWk"
        self.source = f"https://www.bilibili.com/video/{self.vid}/"
        self.raw = {"bvid": self.vid, "title": "Codex 入门", "duration": 50, "stat": {"view": 0, "coin": 3},
                    "owner": {"name": "example", "mid": 1}, "pubdate": 1700000000}

    def test_native_duration_and_nullable_metrics(self):
        row = normalize_record(dict(self.raw, pic="//i0.hdslb.com/example.jpg"))
        self.assertEqual(row["metrics"]["views"], 0)
        self.assertEqual(row["metrics"]["coins"], 3)
        self.assertIsNone(row["metrics"]["followers"])
        self.assertIsNone(row["metrics"]["likes"])
        self.assertEqual(row["cover"], "https://i0.hdslb.com/example.jpg")
        self.assertEqual(row["published_at"], "2023-11-14T22:13:20+00:00")
        self.assertEqual(row["analysis"]["segments"], [])
        self.assertEqual(row["analysis"]["evidence_level"], "metadata")

    def test_search_keeps_true_observations_and_current_terms(self):
        query = {"scope": "keyword", "query": "Codex 教程"}
        raw = {"type": "video", "bvid": self.vid, "title": '<em class="keyword">Codex</em> 入门', "duration": "223:7",
               "favorites": 9, "review": 2, "video_review": 1, "play": "1万"}
        payload = {"code": 0, "data": {"result": [raw, {"type": "ketang"}]}}
        urls = []
        def fetch(url):
            urls.append(url)
            return payload
        term = keyword({"term": "研发工具", "category": "测试", "subcategory": "工具", "synonyms": ["Codex"]})
        config = {"keywords": [term], "track_min_favorites": 8}
        response = collect(query, config, fetch)
        row = response["items"][0]
        self.assertEqual(response["status"], "success")
        self.assertEqual(response["response"], payload)
        self.assertIn("keyword=Codex+", urls[0])
        self.assertEqual(row["raw"]["title"], raw["title"])
        self.assertEqual(row["title"], "Codex 入门")
        self.assertEqual(row["duration_seconds"], 13387)
        self.assertIsNone(row["metrics"]["views"])
        self.assertEqual(row["metrics"]["comments"], 2)
        self.assertEqual(row["analysis"]["matched_terms"], ["研发工具"])
        self.assertEqual(row["analysis"]["demand_signals"][0]["favorites"], 9)
        term["excludes"] = ["入门"]
        self.assertEqual(collect(query, config, fetch)["items"][0]["analysis"]["matched_terms"], [])

    def test_author_chapter_list_is_separate_from_subtitle_segments(self):
        row = normalize_record(dict(self.raw, desc="00:01 引言\n00:12 工具演示\n00:99 无效\n00:59 超出时长"))
        self.assertEqual([c["start"] for c in row["analysis"]["description_chapters"]], [1, 12])
        self.assertEqual(row["analysis"]["evidence_level"], "metadata")
        self.assertEqual(row["analysis"]["segments"], [])

    def test_timestamped_text_requires_real_valid_segments(self):
        source = dict(self.raw, subtitles=[{"from": 1.2, "to": 10.1, "content": "字幕示例"},
                                          {"from": 49, "to": 55, "content": "超出时长"},
                                          {"from": 20, "to": 25, "content": ""}])
        row = normalize_record(source)
        self.assertEqual(row["analysis"]["segments"], [{"start": 1.2, "end": 10.1, "evidence_text": "字幕示例"}])
        self.assertEqual(normalize_record(dict(self.raw, subtitle={"list": [{"subtitle_url": "url"}]}))
                         ["analysis"]["evidence_level"], "metadata")

    def test_public_question_sample_evidence(self):
        row = normalize_record(dict(self.raw, comments=[{"id": 123, "text": "怎么安装？"}, {"id": 123, "text": "怎么安装？"}],
                                    danmaku_messages=["怎么入门？"], ugc_season={"title": "工具课"}))
        signal = row["analysis"]["demand_signals"][0]
        self.assertEqual(signal["sample_count"], 2)
        self.assertEqual([entry["kind"] for entry in signal["sources"]], ["评论", "弹幕"])
        self.assertEqual(signal["sources"][0]["source"], self.source)
        self.assertEqual(row["analysis"]["series_evidence"]["title"], "工具课")

    def test_denials_preserve_response_and_never_retry(self):
        for code in (-352, -799):
            calls = []
            def fetch(url):
                calls.append(url)
                return {"code": code, "message": "来源限制"}
            result = collect({"scope": "account", "target": "https://space.bilibili.com/1"}, {}, fetch)
            self.assertEqual(result["status"], "blocked")
            self.assertEqual(result["response"]["code"], code)
            self.assertEqual(result["items"], [])
            self.assertEqual(len(calls), 1)
        def denied(url):
            raise HTTPError(url, 429, "Too Many Requests", {}, None)
        self.assertEqual(collect({"scope": "hot"}, {}, denied)["status"], "blocked")

    def test_validate_source_id_and_partial_results(self):
        for target in ("https://example.org/video/" + self.vid, "BV1"):
            with self.assertRaises(ValueError):
                normalize_record({"external_id": self.vid, "url": target, "title": "示例"})
        def fetch(url):
            return {"code": 0, "data": {"list": [self.raw, {}]}}
        result = collect({"scope": "hot"}, {}, fetch)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(len(result["items"]), 1)
        row = normalize_record({"external_id": self.vid, "url": self.source, "title": "示例", "metrics": {"coins": 2}})
        self.assertEqual(row["metrics"]["coins"], 2)
        wrong_video = {"scope": "snapshot", "target": "BV1PwxK64E8s"}
        result = collect(wrong_video, {}, lambda url: {"code": 0, "data": self.raw})
        self.assertEqual((result["status"], result["items"]), ("failed", []))

    def test_preserve_source_link_and_never_use_plays_as_impressions(self):
        link = f"https://m.bilibili.com/video/{self.vid}?p=2"
        raw = dict(self.raw, arcurl=link, metrics={"impressions": 70, "shares": 5})
        row = normalize_record(raw)
        self.assertEqual((row["original_url"], row["url"], row["url_kind"]), (link, self.source, "original"))
        self.assertEqual([row["metrics"][k] for k in ("impressions", "views", "shares")], [70, 0, 5])
        self.assertIsNone(normalize_record(self.raw)["metrics"]["impressions"])
        self.assertEqual(normalize_record(self.raw)["url_kind"], "canonical_from_id")
        hidden = normalize_record(dict(raw, approximate=[{"field": "metrics.impressions"}], exposure_count=70))
        self.assertIsNone(hidden["metrics"]["impressions"])
        self.assertEqual(hidden["metrics"]["views"], 0)
        with self.assertRaises(ValueError):
            normalize_record(dict(self.raw, url=f"https://user@www.bilibili.com/video/{self.vid}"))
        with self.assertRaises(ValueError):
            normalize_record({"external_id": "av5", "aid": 5, "url": "https://www.bilibili.com/video/av6", "title": "测试"})

    def test_dual_ids_keep_original_page_and_reject_unconfirmed_aliases(self):
        original = "https://www.bilibili.com/video/av123?p=2"
        raw = dict(self.raw, aid=123, arcurl=original)
        item = normalize_record(raw)
        self.assertEqual((item["external_id"], item["video_id_alias"], item["original_url"]),
                         (self.vid, "av123", original))
        reversed_ids = normalize_record(dict(raw, external_id="av123", arcurl=self.source + "?p=2"))
        self.assertEqual(reversed_ids["video_id_alias"], self.vid)
        self.assertIsNone(normalize_record(self.raw)["video_id_alias"])
        for changed in (dict(raw, aid=456), dict(raw, unavailable={"aid": "source"}),
                        dict(raw, external_id="BV1PwxK64E8s")):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                normalize_record(changed)

    def test_missing_video_metadata_is_not_restored_through_aliases(self):
        raw = dict(self.raw, arcurl=self.source + "?p=2", created=1700000000,
                   unavailable={"title": "source", "owner.name": "source", "url": "source"},
                   approximate=[{"field": "pubdate"}])
        item = normalize_record(raw)
        self.assertEqual((item["url_kind"], item["original_url"]), ("canonical_from_id", self.source))
        for key in ("title", "author", "published_at"):
            self.assertIsNone(item[key])
        self.assertIs(item["raw"], raw)
        self.assertEqual(item["analysis"]["topic_ideas"], [])
        result = collect({"scope": "hot"}, {}, lambda url: {"code": 0, "data": {"list": [raw]}})
        self.assertEqual((result["status"], result["items"][0]["title"]), ("success", None))
