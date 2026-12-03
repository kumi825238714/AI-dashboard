import fcntl
import hashlib
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from intelligence import hourly_publish as hourly
from intelligence.store import config


class HourlyPublishTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.state = self.base / "state"
        self.state.mkdir()
        self.public = self.base / "public"
        self.old = self.public / "releases" / ("a" * 64)
        (self.old / "ai-dashboard").mkdir(parents=True)
        (self.public / "current").symlink_to(self.old.relative_to(self.public))
        self.baseline = self.base / "baseline.json"

    def write_guest(self, path, site="https://www.douyin.com/video/123"):
        row = {"title": "人工智能入门", "url": site, "source": "抖音"}
        payload = {"generated_at": 10, "sources": [], "items": [], "keywords": [], "competitors": [],
                   "news": [row], "hotspots": [{**row, "category": "A"}]}
        with tarfile.open(path, "w:gz") as tar:
            for name in sorted(hourly.ASSET_NAMES):
                content = json.dumps(payload).encode() if name == "dashboard.json" else b"public"
                entry = tarfile.TarInfo(name)
                entry.size = len(content)
                tar.addfile(entry, io.BytesIO(content))
        return {"archive": str(path), "collections": [{"count": 1}],
                "classification": {"state": "success", "task": "test"}, "scoring": {"state": "success"}}

    def test_switch_once_preserving_old_and_receipt(self):
        def refresh(store, archive, query, *, baseline):
            self.assertEqual(baseline, self.baseline)
            with store.connect() as c:
                self.assertEqual(config(c)["datax_max_call_usd"], 0)
                self.assertEqual(config(c)["daily_model_calls"], 0)
            return self.write_guest(archive)

        with patch.object(hourly.public_refresh, "run", side_effect=refresh) as collector:
            report = hourly.execute(self.state, self.public, self.baseline)
            self.assertEqual(report["state"], "published", report)
            self.assertEqual(report["model_calls"], 0)
            self.assertEqual(report["datax_calls"], 0)
            self.assertEqual(report["previous_release"], self.old.name)
            self.assertEqual(json.loads((self.state / "last-run.json").read_text()), report)
            self.assertEqual(hourly.current_release(self.public).name, report["release"])
            site = self.public / "current" / "ai-dashboard"
            self.assertEqual({f.name for f in site.iterdir()}, hourly.ASSET_NAMES)
            self.assertEqual(hashlib.sha256((site / "dashboard.json").read_bytes()).hexdigest(), report["json_sha256"])
            self.assertTrue(self.old.is_dir())
            self.assertEqual(hourly.execute(self.state, self.public, self.baseline)["state"], "skipped")
            collector.assert_called_once()

    def test_failed_collection_and_out_of_scope_records_keep_current(self):
        with patch.object(hourly.public_refresh, "run", return_value={
                "archive": None, "collections": [], "classification": None}):
            self.assertEqual(hourly.execute(self.state, self.public, self.baseline)["state"], "failed")
        archive = self.state / "candidate.tar.gz"
        self.write_guest(archive, site="https://github.com/openai/codex")
        with self.assertRaises(ValueError):
            hourly.install_release(archive, self.public, self.old)
        self.assertEqual(hourly.current_release(self.public), self.old)
        self.assertEqual(list(self.old.parent.iterdir()), [self.old])

    def test_busy_run_does_not_start_a_second_collection(self):
        with (self.state / "refresh.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with patch.object(hourly.public_refresh, "run") as collector:
                self.assertEqual(hourly.execute(self.state, self.public, self.baseline)["state"], "skipped")
                collector.assert_not_called()


if __name__ == "__main__":
    unittest.main()
