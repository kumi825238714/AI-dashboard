"""Registry and immutable observations for competitor monitoring."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from intelligence import competitors as cp
from intelligence.store import Store, pack


class CompetitorRegistryTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        store = Store(Path(folder.name) / "historical.sqlite")
        with store.connect() as db:
            db.executescript(cp.SCHEMA)
        transaction = store.tx()
        self.c = transaction.__enter__()
        self.addCleanup(transaction.__exit__, None, None, None)

    def add(self, p="weibo", author="12345", **fields):
        return cp.add_account(self.c, dict(platform=p, external_id=author, name="开源学习账号", **fields))

    def work(self, account, external_id="AbC123", url=None, **values):
        url = url or "https://weibo.com/" + account["external_id"] + "/" + external_id
        return dict({"external_id": external_id, "author_id": account["external_id"], "url": url,
                     "title": "AI 教学记录", "observed_at": 1700000100,
                     "provenance": "测试专用的公开作品观测"}, **values)

    def test_group_updates_archive_and_reactivation_preserve_history(self):
        g = cp.add_group(self.c, {"name": "公开课"})
        a = self.add(group_id=g["id"])
        b = self.add(p="bilibili", author="12345")
        self.assertNotEqual(a["id"], b["id"])
        self.assertEqual((a["min_samples"], a["interval_minutes"], a["outlier_ratio"]), (5, 120, 3))
        self.assertEqual(cp.accounts(self.c, g["id"])[0]["id"], a["id"])
        cp.update_group(self.c, g["id"], {"name": "机构"})
        self.assertEqual(cp.account(self.c, a["id"])["group_name"], "机构")
        edited = cp.update_account(self.c, a["id"], {"kind": "institution", "enabled": False, "interval_minutes": 45})
        self.assertEqual((edited["kind"], edited["enabled"], edited["interval_minutes"]), ("institution", False, 45))
        cp.delete_group(self.c, g["id"])
        self.assertIsNone(cp.account(self.c, a["id"])["group_id"])
        oid = cp.add_observation(self.c, a["id"], self.work(a))["id"]
        cp.delete_account(self.c, a["id"])
        self.assertEqual([r["id"] for r in cp.accounts(self.c)], [b["id"]])
        with self.assertRaises(LookupError):
            cp.account(self.c, a["id"])
        self.assertEqual(self.add()["id"], a["id"])
        self.assertEqual(cp.manual_observations(self.c, a["id"])[0]["id"], oid)

    def test_four_native_platform_links_and_token_stripping(self):
        xhs = "65a123456789abcd01234567"
        cases = [("douyin","MS4wLj-abc","7312222222222222222","https://www.douyin.com/note/7312222222222222222"),
                 ("bilibili","12345","BV1ab411c7hL","https://www.bilibili.com/video/BV1ab411c7hL/"),
                 ("xiaohongshu",xhs,xhs,f"https://www.xiaohongshu.com/discovery/item/{xhs}?xsec_token=redacted"),
                 ("weibo","98765","Q123ab","https://weibo.com/98765/Q123ab")]
        types = {"douyin": "image", "bilibili": "video", "xiaohongshu": "image", "weibo": "text"}
        for platform, author, external_id, url in cases:
            with self.subTest(platform=platform):
                a = self.add(platform, author)
                work = self.work(a, external_id, url, media_type=types[platform])
                d = cp.add_observation(self.c, a["id"], work)
                self.assertTrue(d["inserted"])
                self.assertEqual(d["media_type"], types[platform])
                for bad_type in ([], "unknown", "text" if platform in ("bilibili", "xiaohongshu") else "audio"):
                    with self.assertRaisesRegex(ValueError, "平台支持"):
                        cp.add_observation(self.c, a["id"], dict(work, media_type=bad_type))
                self.assertTrue(d["url"].startswith("https://"))
                self.assertNotIn("?", d["url"])
                self.assertIsNone(d["metrics"]["followers"])
                self.assertIsNone(d["price"])
                self.assertIsNone(d["real_questions"])
                self.assertNotIn("xsec_token",self.c.execute(
                    "SELECT body FROM competitor_observation WHERE id=?",(d["id"],)).fetchone()[0])

    def test_snapshot_idempotence_zero_prices_and_unknown_metrics(self):
        a = self.add()
        w = self.work(a, metrics={"likes": 0, "followers": 60}, published_at=1700000000,
                      price={"amount": 0, "currency": "CNY", "unit": "每期"}, duration_seconds=8.5,
                      real_questions=["如何学习 AI？"], course_position="面向新手")
        first = cp.add_observation(self.c, a["id"], w)
        duplicate = cp.add_observation(self.c, a["id"], dict(w, metrics={"followers": 60, "likes": 0}))
        self.assertFalse(duplicate["inserted"])
        self.assertEqual(duplicate["id"], first["id"])
        self.assertIsNone(duplicate["metrics"]["views"])
        self.assertEqual(duplicate["metrics"]["likes"], 0)
        self.assertEqual(duplicate["price"], {"amount":0,"currency":"CNY","unit":"每期"})
        with self.assertRaises(ValueError):
            cp.add_observation(self.c, a["id"], dict(w,metrics={"likes": 2}))
        later = cp.add_observation(self.c, a["id"], dict(w,observed_at=1700005000,metrics={"likes": 2}))
        self.assertNotEqual(first["id"], later["id"])
        self.assertEqual([x["metrics"]["likes"] for x in cp.manual_observations(self.c,a["id"])], [2,0])

    def test_recorded_at_is_server_owned_and_retries_preserve_legacy(self):
        a = self.add()
        w = self.work(a)
        with self.assertRaises(ValueError):
            cp.add_observation(self.c, a["id"], dict(w, recorded_at=100))
        with patch.object(cp, "stamp", return_value=1700000200):
            first = cp.add_observation(self.c, a["id"], w)
        self.assertEqual(first["recorded_at"], 1700000200)
        with patch.object(cp, "stamp", side_effect=AssertionError("unexpected timestamp change")):
            again = cp.add_observation(self.c, a["id"], w)
        self.assertEqual(again["recorded_at"], first["recorded_at"])
        self.assertEqual(cp.manual_observations(self.c, a["id"])[0]["recorded_at"], first["recorded_at"])
        self.c.execute("""UPDATE competitor_observation SET body=json_remove(body,'$.recorded_at','$.media_type',
                       '$.metrics.reposts') WHERE id=?""", (first["id"],))
        legacy = self.c.execute("SELECT body FROM competitor_observation WHERE id=?", (first["id"],)).fetchone()[0]
        retry = cp.add_observation(self.c, a["id"], w)
        self.assertEqual((retry["id"], retry["inserted"], retry["recorded_at"]), (first["id"], False, None))
        self.assertIsNone(cp.manual_observations(self.c, a["id"])[0]["media_type"])
        self.assertEqual(self.c.execute("SELECT body FROM competitor_observation WHERE id=?",
                                        (first["id"],)).fetchone()[0], legacy)
        with self.assertRaisesRegex(ValueError, "不同证据"):
            cp.add_observation(self.c, a["id"], dict(w, media_type="image"))

    def test_reject_other_authors_conflicting_urls_private_fields_and_bad_values(self):
        a = self.add()
        w = self.work(a)
        for change in ({"author_id": "12346"}, {"url": "https://weibo.com/12346/AbC123"},
                       {"url": "https://weibo.com.example.org/12345/AbC123"},
                       {"url": "https://member:pass@weibo.com/12345/AbC123"},
                       {"metrics": {"likes": False}}, {"metrics": {"likes": -1}}, {"metrics":{"coins": 4}},
                       {"published_at": 1700000200}, {"observed_at": "2023-07-01"},
                       {"duration_seconds":float("nan")}, {"price":{"amount": 199,"currency":"CNY"}},
                       {"private_messages": "text"}, {"title": "Cookie: sid=example"}, {"provenance":"xsec_token=abc"}):
            with self.subTest(fields=list(change)), self.assertRaises(ValueError):
                cp.add_observation(self.c, a["id"], dict(w, **change))
        cp.add_observation(self.c, a["id"], w)
        rival = self.add(author="12346")
        with self.assertRaises(ValueError):
            cp.add_observation(self.c, rival["id"], self.work(rival, observed_at=1700000200))

    def test_uploaded_work_must_agree_with_native_snapshot_author(self):
        correct = self.add("bilibili", "123")
        other = self.add("bilibili", "124")
        work = "BV1ab411c7hL"
        url = f"https://www.bilibili.com/video/{work}/"
        self.c.execute("INSERT INTO raw_content(id,platform,external_id,body,first_seen,last_seen) VALUES(?,?,?,?,1,1)",
                       ("work", "bilibili", work, pack({"author_id": "124"})))
        self.c.execute("""INSERT INTO metric_snapshot(content,at,metrics,derived,raw,analysis)
                       VALUES('work',1,'{}','{}',?,'{}')""", (pack({"owner": {"mid": "123"}}),))
        with self.assertRaisesRegex(ValueError, "其他原生作者"):
            cp.add_observation(self.c, other["id"], self.work(other, work, url))
        self.assertTrue(cp.add_observation(self.c, correct["id"], self.work(correct, work, url))["inserted"])

    def test_unavailable_source_owner_cannot_override_an_attributed_manual_observation(self):
        correct = self.add("bilibili", "123")
        work = "BV1ab411c7hL"
        self.c.execute("INSERT INTO raw_content(id,platform,external_id,body,first_seen,last_seen) VALUES(?,?,?,?,1,1)",
                       ("work", "bilibili", work, pack({"author_id": "124"})))
        self.c.execute("INSERT INTO source_evidence(id,platform,response) VALUES('e','bilibili',?)",
                       (pack({"meta": {"unavailable": {"owner.mid": "权限不足"}}}),))
        self.c.execute("""INSERT INTO metric_snapshot(content,evidence,at,metrics,derived,raw,analysis)
                       VALUES('work','e',1,'{}','{}',?,'{}')""", (pack({"owner": {"mid": "124"}}),))
        url = f"https://www.bilibili.com/video/{work}/"
        self.assertTrue(cp.add_observation(self.c, correct["id"], self.work(correct, work, url))["inserted"])

    def test_reject_duplicate_accounts_and_invalid_configs(self):
        a = self.add()
        with self.assertRaises(ValueError):
            self.add()
        for change in ({"platform":"bilibili"},{"external_id":"65432"},{"name":[]},{"kind":"unregistered"},
                       {"enabled":1},{"interval_minutes":0},{"min_samples":1},{"outlier_ratio":float("inf")}):
            with self.subTest(fields=list(change)), self.assertRaises(ValueError):
                cp.update_account(self.c,a["id"],change)
        with self.assertRaises(ValueError):
            self.add("xiaohongshu","博主昵称")
        self.assertEqual(len(cp.accounts(self.c)),1)
