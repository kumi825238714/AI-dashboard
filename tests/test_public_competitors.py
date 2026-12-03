import copy
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from intelligence import competitors, jobs, public_competitors, store, xiaohongshu
from intelligence.store import Store


class PublicCompetitorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name) / "test.sqlite")
        connection = self.store.connect()
        self.db = connection.__enter__()
        self.addCleanup(connection.__exit__, None, None, None)
        self.owner = self.account("12345")

    def account(self, owner, **values):
        return competitors.add_account(self.db, dict(platform="weibo", external_id=owner,
                                                      name="公开同行", **values))

    def work(self, key, at, likes, account=None):
        ac = account or self.owner
        return competitors.add_observation(self.db, ac["id"], {
            "external_id": key, "author_id": ac["external_id"], "title": "公开 AI 课程",
            "url": f"https://weibo.com/{ac['external_id']}/{key}", "observed_at": at,
            "published_at": None, "metrics": {"likes": likes}, "provenance": "内部授权验收备注",
            "real_questions": ["课程如何报名？"], "course_position": "内部研究分类",
        })

    def test_readonly_projection_sorts_history_excludes_admin_fields_and_disabled(self):
        self.work("s1", 1000, 0)
        self.work("s2", 2000, 2)
        self.work("s1", 3000, None)
        self.work("p1", 1000, 50, self.account("23456", enabled=False))
        removed = self.account("34567")
        self.work("d1", 1000, 15, removed)
        competitors.delete_account(self.db, removed["id"])
        self.db.execute("PRAGMA query_only=ON")
        rows = public_competitors.build(self.db)
        account, = rows
        first, second = account["items"]
        self.assertEqual(list(account), ["platform","external_id","name","profile_url","items"])
        self.assertEqual((first["external_id"], second["external_id"]), ("s1", "s2"))
        self.assertIsNone(first["published_at"])
        self.assertEqual([p["at"] for p in first["history"]], [3000, 1000])
        self.assertEqual([p["metrics"]["likes"] for p in first["history"]], [None, 0])
        output = json.dumps(rows, ensure_ascii=False)
        for secret in ("内部", "provenance", "account_id", "evidence", "课程如何报名", self.owner["id"]):
            self.assertNotIn(secret, output)
        self.assertEqual(public_competitors.validate(rows), rows)

    def test_migrated_rows_with_injected_private_text_foreign_links_and_metrics(self):
        for key in ("clean", "leak", "foreign"):
            entry = self.work(key, 1000, 3)
            row = self.db.execute("select body from competitor_observation where id=?", (entry["id"],)).fetchone()
            raw = json.loads(row[0])
            if key == "clean":
                raw["url"] += "?xsec_token=example#tracking"
                raw["metrics"].update({"private-note": "访问口令", "views": "不可用"})
            elif key == "leak":
                raw["title"] = "课程顾问联系方式：user%40private.example"
            else:
                raw["url"] = "https://other.example/private"
            self.db.execute("update competitor_observation set body=? where id=?", (json.dumps(raw), entry["id"]))
        account, = public_competitors.build(self.db)
        item, = account["items"]
        self.assertEqual(item["url"], "https://weibo.com/12345/clean")
        self.assertNotIn("private-note", item["history"][0]["metrics"])
        self.assertIsNone(item["history"][0]["metrics"]["views"])

    def test_validation_fails_closed_on_nested_keys_links_duplicate_history_or_values(self):
        self.work("post", 1000, 0)
        valid = public_competitors.build(self.db)
        mutations = [
            lambda a,w,p: a.update(group_name="内部分类"),
            lambda a,w,p: a.update(name="学员13812345678"),
            lambda a,w,p: a.update(profile_url=a["profile_url"]+"?access_token=secret"),
            lambda a,w,p: w.update(url=w["url"]+"?from=private"),
            lambda a,w,p: w.update(title="Authorization: secret"),
            lambda a,w,p: w.update(title="密码：被粘贴的密码"),
            lambda a,w,p: p.update(raw_body={}),
            lambda a,w,p: p.update(at=float("nan")),
            lambda a,w,p: p["metrics"].update(likes=True),
            lambda a,w,p: p["metrics"].update(likes=-1),
            lambda a,w,p: p["metrics"].update(secret_name="value"),
            lambda a,w,p: w["history"].append(p),
            lambda a,w,p: a["items"].append(w),
        ]
        for modify in mutations:
            rows = copy.deepcopy(valid)
            a = rows[0]
            w = a["items"][0]
            modify(a, w, w["history"][0])
            with self.assertRaises(ValueError):
                public_competitors.validate(rows)
        with self.assertRaises(ValueError):
            public_competitors.validate(valid * 2)

    def test_native_and_authorized_observations_at_same_time_are_deduplicated(self):
        owner, ext = "b"*24, "c"*24
        account = competitors.add_account(self.db, {"platform":"xiaohongshu", "name":"笔记作者", "external_id":owner})
        item = xiaohongshu.normalize_record({"note_id":ext, "title":"AI课程", "type":"normal", "user":{"user_id":owner}})
        payload = {"platform":"xiaohongshu", "scope":"snapshot", "target":ext}
        task = jobs.create(self.db, "collect", payload)
        jobs.record_collection(self.db, task, payload,
                               {"items":[item], "response":{}, "status":"success", "observed_at":2000,
                                "source_url":"https://api.dataxapi.com/fixture"}, store.config(self.db))
        competitors.add_observation(self.db, account["id"], {
            "external_id":ext, "author_id":owner, "title":"AI课程", "observed_at":2000, "provenance":"独立测试",
            "url":"https://www.xiaohongshu.com/discovery/item/" + ext + "?xsec_token=example",
            "metrics":{"likes":0},
        })
        projected = next(a for a in public_competitors.build(self.db) if a["external_id"] == owner)
        note, = projected["items"]
        point, = note["history"]
        self.assertEqual(note["url"],"https://www.xiaohongshu.com/explore/"+ext)
        self.assertEqual((point["at"],point["metrics"]["likes"]),(2000,0))

    def test_legacy_database_without_registry_is_empty(self):
        with sqlite3.connect(":memory:") as db:
            self.assertEqual(public_competitors.build(db), [])
