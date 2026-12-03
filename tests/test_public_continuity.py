import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from intelligence.public_export import build_snapshot
from intelligence.public_release import write_release
from intelligence.store import Store, pack


class CloudContinuityTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.store = Store(self.root / "cloud.sqlite")
        self.baseline = self.root / "baseline.json"
        self.url = "https://www.bilibili.com/video/BV1fmKc6DEWk/"
        self.gov = "https://jtj.km.gov.cn/c/2026-11-27/5129409.shtml"
        self.historical = build_snapshot(self.store.path)
        self.historical["generated_at"] = 100
        self.historical["items"] = [{"url": self.url, "platform": "bilibili", "title": "原始教程",
                                     "first_seen": 5, "last_seen": 10,
                                     "snapshots": [{"at": 10, "metrics": {"views": 15}, "rates": {}}]}]
        for row in self.historical["sources"]:
            row.update(at=10, last_success_at=10, status="success", quality_status="fresh")
        self.historical["news"] = [
            {"url": url, "title": "AI 实操", "source": name, "last_seen": 10, "published_at": 5, "published_date": None}
            for url, name in ((self.url, "哔哩哔哩"), (self.gov, "昆明市教育体育局"))]
        self.historical["hotspots"] = [dict(row, category="A", classified_at=15, score=69)
                                      for row in self.historical["news"]]
        b = json.dumps(self.historical, ensure_ascii=False).encode()
        self.baseline.write_bytes(b)
        pin = patch("intelligence.public_continuity.BASELINE_SHA256", hashlib.sha256(b).hexdigest())
        pin.start()
        self.addCleanup(pin.stop)

    def test_approved_projection_preserves_observed_and_classified_times(self):
        out = build_snapshot(self.store.path, baseline=self.baseline)
        self.assertCountEqual(out["news"], self.historical["news"])
        self.assertCountEqual(out["hotspots"], self.historical["hotspots"])
        self.assertEqual(out["items"], self.historical["items"])
        bili = next(s for s in out["sources"] if s["platform"] == "bilibili")
        self.assertEqual((bili["content_count"], bili["last_success_at"], bili["quality_status"]), (1, 10, "stale"))
        with self.store.connect() as db:
            self.assertEqual(db.execute("select count(*) from tasks").fetchone()[0], 0)

    def test_new_observation_with_no_public_classification_suppresses_historical_card(self):
        with self.store.tx() as db:
            for key, platform, external_id, url in (("b", "bilibili", "BV1fmKc6DEWk", self.url),
                                                   ("w", "webintel", "web-article", self.gov + "?utm_source=feed")):
                db.execute("""insert into raw_content(id,platform,external_id,body,first_seen,last_seen)
                              values(?,?,?,?,20,20)""", (key, platform, external_id, pack({"title": "后来观测", "url": url})))
            db.execute("""insert into metric_snapshot(content,at,metrics,derived,raw,analysis)
                          values('b',20,'{"views":90}','{}','{}','{}')""")
        first = build_snapshot(self.store.path, baseline=self.baseline)
        second = build_snapshot(self.store.path, baseline=self.baseline)
        self.assertEqual(first["news"], [])
        self.assertEqual(first["hotspots"], [])
        self.assertEqual([s["at"] for s in first["items"][0]["snapshots"]], [20, 10])
        self.assertEqual((first["items"][0]["first_seen"], first["items"][0]["last_seen"]), (5, 20))
        self.assertEqual(first["items"], second["items"])

    def test_tampered_baseline_cannot_replace_last_release(self):
        archive = self.root / "published.tar.gz"
        archive.write_bytes(b"previous release")
        self.baseline.write_bytes(self.baseline.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            write_release(self.store.path, archive, baseline=self.baseline)
        self.assertEqual(archive.read_bytes(), b"previous release")
