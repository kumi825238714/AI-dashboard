import unittest

from intelligence import xiaohongshu as xhs

NOTE = "662deb5c0000000011000000"
LINK = "https://www.xiaohongshu.com/explore/" + NOTE


class XiaohongshuTests(unittest.TestCase):
    def test_native_note_types_and_exact_counts(self):
        item = xhs.normalize_record({"id": NOTE, "noteCard": {"type":"normal", "displayTitle":"怎么学 AI？",
            "desc":"第一步 准备数据\n2. 核对样本", "interactInfo":{"likedCount":"1万+", "collectedCount":"1,234", "commentCount":0},
            "tagList":[{"name":"AI"}], "time":1700000000000, "user":{"nickname":"作者"}}})
        self.assertEqual((item["content_type"], item["author"], item["tags"]), ("image", "作者", ["AI"]))
        self.assertEqual(item["metrics"]["favorites"], 1234)
        self.assertEqual(item["metrics"]["comments"], 0)
        self.assertIsNone(item["metrics"]["likes"])
        self.assertEqual(item["published_at"], "2023-11-14T22:13:20+00:00")
        self.assertEqual(len(item["analysis"]["step_excerpts"]), 2)
        self.assertEqual(item["analysis"]["demand_signals"][0]["field"], "title")
        self.assertEqual(xhs.normalize_record({"url": LINK, "content_type":"video"})["content_type"], "video")

    def test_missing_body_and_hidden_comments(self):
        item = xhs.normalize_record({"external_id": NOTE, "metrics":{"comments":99}, "generated_summary":"求教程",
            "comment_samples":[{"content":"有没有课？","public":False},{"text":"报错","generated":True}]})
        self.assertFalse(item["analysis"]["visibility"]["comments_available"])
        self.assertFalse(item["analysis"]["visibility"]["body_available"])
        self.assertIsNone(item["body"])
        self.assertEqual(item["analysis"]["demand_signals"], [])
        self.assertIsNone(item["analysis"]["cover_design"])

    def test_real_question_is_attributed_to_one_comment(self):
        comment = {"id":"c1", "content":"我一直报错怎么办？"}
        item = xhs.normalize_record({"external_id":NOTE, "comments":[comment,comment]})
        signals = item["analysis"]["demand_signals"]
        self.assertEqual(len(signals), 1)
        self.assertEqual((signals[0]["source"], signals[0]["comment_id"], signals[0]["category"]), (LINK, "c1", "学习障碍"))
        self.assertEqual(item["analysis"]["visibility"]["public_comment_samples"], 1)
        self.assertIsNone(item["metrics"]["comments"])

    def test_reject_domain_and_id_mismatch(self):
        for url in ("https://example.org/explore/" + NOTE, "https://www.xiaohongshu.com/user/profile/" + NOTE,
                    "https://www.xiaohongshu.com/explore/" + "e"*24):
            with self.subTest(url=url), self.assertRaises(ValueError):
                xhs.normalize_record({"external_id":NOTE, "url":url})

    def test_request_maps_contract_and_uses_latest_query(self):
        for term in ("AI 课程","新增关键词"):
            op, params = xhs.datax_request({"scope":"keyword","query":term,"sort":"most_favorites"})
            self.assertEqual((op,params["query"]),("xiaohongshu.notes.search",term))
        for scope, op in (("account","users.notes.list"),("snapshot","notes.get"),("topic","topics.notes.list"),("comments","notes.comments.list")):
            self.assertEqual(xhs.datax_request({"scope":scope,"target":NOTE}),("xiaohongshu."+op, {"id":NOTE,"view":"full"}))
        self.assertEqual(xhs.datax_request({"scope":"hot"})[0],"xiaohongshu.trends.list")
        self.assertRaises(ValueError,xhs.datax_request,{"scope":"snapshot","target":"https://example.org"})
        self.assertRaises(ValueError,xhs.datax_request,{"scope":"keyword","query":"  "})
        self.assertRaises(ValueError,xhs.datax_request,{"scope":"account","target":LINK})

    def test_dataxapi_note_and_unknowns(self):
        rec={"id":NOTE,"url":LINK+"?from=share","type":"video","title":"AI 绘画", "text":"求教程",
             "author":{"name":"小张","followers":80},"metrics":{"likes":20,"favorites":37,"views":300},
             "hashtags":["AI"], "images":[], "ext":{"duration":22.5,"cover_url":"https://cdn.example/cover.jpg"},
             "approximate":[{"field":"metrics.views","kind":"lower_bound"}]}
        env={"code":"ok","data":{"item":rec}, "meta":{"result_status":"complete","capability":"xiaohongshu.notes.get"}}
        out=xhs.datax_result({"scope":"snapshot","target":NOTE},env)
        self.assertEqual(out["status"],"success")
        item=out["items"][0]
        self.assertEqual((item["metrics"]["followers"],item["duration_seconds"],item["cover"],item["tags"]), (80,22.5,"https://cdn.example/cover.jpg",["AI"]))
        self.assertIsNone(item["metrics"]["views"])
        self.assertIsNone(item["metrics"]["comments"])
        self.assertIs(item["raw"],rec)
        self.assertIs(out["response"],env)
        self.assertEqual(item["url"],LINK+"?from=share")
        self.assertIsNone(item["analysis"]["shot_analysis"])

    def test_empty_partial_error_and_bad_id(self):
        job={"scope":"snapshot","target":NOTE}
        for env, state in (({"code":"insufficient_funds"},"failed"), ({"code":"ok","data":{}},"failed"),
                           ({"code":"ok","data":{"item":None}},"partial"), ({"code":"ok","data":{"item":{"id":"e"*24}}},"failed")):
            self.assertEqual(xhs.datax_result(job,env)["status"],state)
        mixed=xhs.datax_result({"scope":"keyword","query":"test"},{"code":"ok","data":{"items":[{"id":NOTE},None]}})
        self.assertEqual((mixed["status"],len(mixed["items"])),("partial",1))
        self.assertEqual(mixed["items"][0]["url_kind"], "canonical_from_id")
        self.assertIsNone(mixed["items"][0]["original_url"])

    def test_topic_without_platform_id_preserves_heat(self):
        job={"scope":"hot"}
        env={"code":"ok","data":{"items":[{"id":None,"name":"通用 AI 工作流","rank":None,"heat":18}]}}
        out=xhs.datax_result(job,env)
        item=out["items"][0]
        self.assertEqual(item["content_type"], "hot_topic")
        self.assertEqual(item["metrics"], {"heat":18})
        self.assertIsNone(item["platform_topic_id"])
        self.assertIsNone(item["rank"])
        self.assertEqual(item["url_kind"],"topic_search")
        self.assertEqual(item["external_id"],xhs.datax_result(job,env)["items"][0]["external_id"])

    def test_comment_evidence_does_not_become_note_or_trend(self):
        job={"scope":"comments","target":NOTE}
        rec={"id":"c1","post_id":NOTE,"text":"怎么学这个？"}
        out=xhs.datax_result(job, {"code":"ok","data":{"items":[rec]}})
        item=out["items"][0]
        self.assertEqual((item["external_id"],item["parent_external_id"],item["content_type"]),("comment:c1",NOTE,"comment"))
        self.assertEqual(len(item["analysis"]["demand_signals"]),1)
        self.assertEqual(item["analysis"]["demand_signals"][0]["source"],LINK)
        misattributed = dict(rec, post_id="f"*24)
        self.assertEqual(xhs.datax_result(job,{"code":"ok","data":{"items":[misattributed]}})["status"],"failed")

    def test_video_counters_are_independent_and_original_query_is_preserved(self):
        link = LINK + "?from=share"
        raw = {"id": NOTE, "type": "video", "original_url": link,
               "interactInfo": {"impressionCount": "9,876", "playCount": 23, "shareCount": 0},
               "images": ["https://example.org/sample.jpg"]}
        item = xhs.normalize_record(raw)
        self.assertEqual((item["original_url"], item["url_kind"]), (link, "original"))
        self.assertEqual([item["metrics"][k] for k in ("impressions", "views", "shares")], [9876, 23, 0])
        self.assertIsNone(item["cover"])
        hidden = xhs.normalize_record(dict(raw, exposure_count=9876), {"metrics.impressions"})
        self.assertIsNone(hidden["metrics"]["impressions"])
        self.assertEqual(hidden["metrics"]["views"], 23)
        self.assertIsNone(xhs.normalize_record({"id": NOTE, "views": 20})["metrics"]["impressions"])
        self.assertIsNone(xhs.normalize_record({"id": NOTE, "type":"video", "view_count":20})["metrics"]["views"])

    def test_nested_video_prefers_explicit_plays_and_honors_masked_aliases(self):
        for wrapper, interaction, plays, masked in (
                ("noteCard", "interactInfo", "playCount", "note_card.interact_info.play_count"),
                ("note_card", "interact_info", "play_count", "noteCard.interactInfo.playCount")):
            with self.subTest(wrapper=wrapper):
                card = {"type": "video", "view_count": 500, "metrics": {"views": 400},
                        interaction: {"viewCount": 300, plays: 0, "impressionCount": 900},
                        "cover": "https://example.org/cover", "ext": {"cover_url": "https://example.org/duplicate"}}
                raw = {"id": NOTE, wrapper: card}
                self.assertEqual(xhs.normalize_record(raw)["metrics"]["views"], 0)
                item = xhs.normalize_record(dict(raw, approximate=[{"field": masked}],
                                                 unavailable={"cover": "source"}))
                self.assertIsNone(item["metrics"]["views"])
                self.assertIsNone(item["cover"])
                self.assertEqual(item["metrics"]["impressions"], 900)
                self.assertEqual(card[interaction][plays], 0)
