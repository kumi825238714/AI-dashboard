import json
import sqlite3
import unittest

from intelligence import catalog, events, store


class EventTests(unittest.TestCase):
    def setUp(self):
        self.c = sqlite3.connect(":memory:")
        self.addCleanup(self.c.close)
        self.c.row_factory = sqlite3.Row
        self.c.execute("pragma foreign_keys=on")
        self.c.executescript(store.SCHEMA + events.SCHEMA)

    def item(self, cid, platform, title, seen, **body):
        payload = dict(title=title, url=f"https://example.org/post/{cid}", **body)
        self.c.execute("insert into raw_content(id,platform,external_id,body,first_seen,last_seen) values(?,?,?,?,?,?)",
                       (cid, platform, cid, store.pack(payload), seen, seen))
        return payload["url"]

    def rebuild(self, **settings):
        events.rebuild(self.c, {"governance": settings})
        return events.listing(self.c)

    def test_aggregate_preserves_sources_and_first_observation_without_summing_metrics(self):
        a = self.item("a", "bilibili", "规范化标题：Codex 开源课堂发布", 150, published_at="2026-12-02T13:00:00+08:00")
        b = self.item("b", "douyin", "规范化标题！codex 开源课堂发布", 160, published_at="2026-12-01T13:00:00+08:00")
        self.item("c", "douyin", "规范化标题！codex 开源课堂发布", 170,
                  published_at="2026-11-01T13:00:00+08:00")
        view = self.rebuild()
        event = next(e for e in view["events"] if e["content_count"] == 2)
        self.assertEqual((event["platform_count"], event["platforms"], event["first_platform"]),
                         (2, ["bilibili", "douyin"], "bilibili"))
        self.assertEqual([(r["id"], r["url"]) for r in event["members"]], [("a", a), ("b", b)])
        self.assertEqual(event["links"][0]["method"], "similarity")
        self.assertEqual(event["algorithm_version"], events.ALGORITHM_VERSION)
        self.assertNotIn("metrics", event)
        self.assertEqual(view["candidates"], [])
        self.assertEqual(len(view["events"]), 2)
        self.assertEqual(view, self.rebuild())
        self.item("d", "xiaohongshu", "规范化标题！codex 开源课堂发布", 30, published_at="2026-12-01T18:00:00+08:00")
        updated = next(e for e in self.rebuild()["events"] if e["content_count"] == 3)
        self.assertEqual((updated["id"], updated["first_platform"]), (event["id"], "xiaohongshu"))

    def test_explicit_original_global_does_not_conflate_shared_board_or_comment_links(self):
        original = "https://example.org/post/o"
        self.item("o", "webintel", "原文", 1)
        b = self.item("b", "webintel", "编译稿另起标题", 999999, original_url=original + "?utm_source=feed#info")
        for cid, title in (("x", "城市预警"), ("y", "高校开学")):
            self.item(cid, "douyin", title, 9, content_type="hot_topic", original_url=original)
            self.c.execute("update raw_content set body=json_set(body,'$.url',?) where id=?",
                           ("https://www.douyin.com/hot", cid))
        self.item("comment", "xiaohongshu", "原文", 1, content_type="comment", original_url=original)
        view = self.rebuild()
        self.assertEqual(len(view["events"]), 3)
        article = next(e for e in view["events"] if e["content_count"] == 2)
        self.assertEqual(article["links"][0]["method"], "original_url")
        self.assertEqual([m["url"] for m in article["members"]], [original, b])
        self.assertFalse(view["candidates"])
        with self.assertRaises(ValueError):
            events.decision(self.c, "merge", "x", "comment")

    def test_editorial_aliases_and_candidates_recomputed_when_keywords_change(self):
        self.item("a", "bilibili", "Flux 正式上线教学指南", 12)
        self.item("b", "douyin", "流光 发布教程", 13)
        obj = catalog.keyword(dict(term="流光", synonyms=["Flux"], brand=True, category="产品", subcategory="工具"))
        self.c.execute("insert into keywords values(?,?,?)", ("kw", "流光", json.dumps(obj)))
        view = self.rebuild()
        self.assertEqual(len(view["events"]), 2)
        pair, = view["candidates"]
        self.assertEqual((pair["left"], pair["right"]), ("a", "b"))
        self.assertGreaterEqual(pair["confidence"], events.DEFAULTS["event_candidate_threshold"])
        self.assertIn("实体重合 流光", pair["reasons"])
        self.assertIn("关键词重合 流光", pair["reasons"])
        self.assertTrue(any("同义词向量" in reason for reason in pair["reasons"]))
        self.c.execute("update keywords set body=json_set(body,'$.enabled',json('false'))")
        self.assertFalse(self.rebuild()["candidates"])

    def test_reprint_links_to_an_original_platform_permalink(self):
        self.item("source", "douyin", "课程预告", 1)
        url = "https://www.douyin.com/video/123456"
        self.c.execute("update raw_content set body=json_set(body,'$.url',?) where id='source'", (url,))
        self.item("reprint", "webintel", "另一个标题", 999999, original_url=url)
        event, = self.rebuild()["events"]
        self.assertEqual(event["platform_count"], 2)
        self.assertEqual(event["links"][0]["method"], "original_url")

    def test_conflicting_manual_chains_fail_before_any_decision_is_changed(self):
        for cid in ("a", "b", "c"):
            self.item(cid, "bilibili", cid, 1)
        events.decision(self.c, "merge", "a", "b")
        events.decision(self.c, "merge", "b", "c")
        with self.assertRaisesRegex(ValueError, "其他人工合并"):
            events.decision(self.c, "split", "a", "c")
        events.decision(self.c, "split", "b", "c")
        with self.assertRaisesRegex(ValueError, "已有人工拆分"):
            events.decision(self.c, "merge", "a", "c")
        self.assertEqual(self.c.execute("select count(*) from hotspot_decision").fetchone()[0], 2)
        self.assertEqual(len(self.rebuild()["events"]), 2)

    def test_manual_merges_splits_and_rebuild_with_transitive_original_edges(self):
        for cid in ("a", "b", "c"):
            self.item(cid, "webintel", "人工拆分示例", 100, original_url="https://example.org/original")
        self.assertEqual(len(self.rebuild()["events"]), 1)
        events.decision(self.c, "split", "b", "a")
        view = self.rebuild()
        self.assertEqual(len(view["events"]), 2)
        self.assertFalse(view["candidates"])
        for event in view["events"]:
            self.assertFalse({"a", "b"} <= {m["id"] for m in event["members"]})
        self.assertEqual(self.rebuild(), view)
        events.decision(self.c, "merge", "a", "b")
        self.assertEqual(len(self.rebuild()["events"]), 1)
        events.decision(self.c, "merge", "b", "a")
        self.assertEqual(self.c.execute("select count(*) from hotspot_decision").fetchone()[0], 1)
        self.item("d", "bilibili", None, 1000000)
        events.decision(self.c, "merge", "a", "d")
        event, = self.rebuild()["events"]
        self.assertEqual(event["content_count"], 4)
        self.assertTrue(any(edge["method"] == "manual" for edge in event["links"]))
        for args in [("merge", "a", "a"), ("approve", "a", "b"), ("split", "a", "missing")]:
            with self.assertRaises(ValueError):
                events.decision(self.c, *args)

    def test_distinct_versions_and_underidentified_titles_stay_in_review(self):
        self.item("a", "webintel", "Codex 1.2 开放课堂全球发布", 1)
        self.item("b", "douyin", "Codex 1.3 开放课堂全球发布", 1)
        self.item("x", "douyin", "Codex", 2)
        self.item("y", "bilibili", "Codex", 3)
        view = self.rebuild(event_auto_threshold=0.70)
        self.assertEqual(len(view["events"]), 4)
        self.assertTrue({("a", "b"), ("x", "y")} <= {(r["left"], r["right"]) for r in view["candidates"]})
        events.decision(self.c, "merge", "a", "b")
        event = next(e for e in self.rebuild()["events"] if e["content_count"] == 2)
        self.assertIsNone(event["first_platform"])
        self.assertEqual(event["first_platforms"], ["douyin", "webintel"])

    def test_unknown_titles_and_windows_do_not_bridge_indefinitely(self):
        self.item("x", "douyin", None, 1)
        self.item("y", "bilibili", None, 2)
        for i in range(3):
            self.item(str(i), "bilibili", "独立开发者作品公开发布", i * 3600)
        view = self.rebuild(event_window_hours=1)
        self.assertEqual(sorted(e["content_count"] for e in view["events"]), [1, 1, 1, 2])
