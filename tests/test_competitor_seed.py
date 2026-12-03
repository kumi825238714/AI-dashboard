import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from intelligence import competitor_insights, competitor_seed, competitors
from intelligence.store import Store

SEED = Path(__file__).resolve().parents[1] / "deploy/hourly/competitor_seed.json"


class CompetitorSeedTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = Store(self.root / "private.sqlite")
        self.data = json.loads(SEED.read_text(encoding="utf-8"))

    def test_concurrent_first_install_and_later_runs(self):
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: competitor_seed.seed_if_needed(self.store, SEED), range(2)))
        self.assertEqual(sorted(r["state"] for r in results), ["already_applied", "applied"])
        self.assertEqual(sum(r["accounts_added"] for r in results), 4)
        self.assertEqual(sum(r["observations_added"] for r in results), 9)
        with self.store.connect() as c:
            details = {a["platform"]: competitor_insights.detail(c, a["id"]) for a in competitors.accounts(c)}
            self.assertEqual(sum(len(d["items"]) for d in details.values()), 6)
            self.assertEqual(details["douyin"]["follower_history"][0]["followers"], 11078)
            weibo = details["weibo"]["items"][0]
            self.assertIn("https://weibo.com/qbitai", weibo["evidence"]["provenance"])
            self.assertIsNone(weibo["published_at"])
            self.assertTrue(all(v is None for v in weibo["metrics"].values()))
            for table in ("raw_content", "metric_snapshot", "source_evidence", "datax_calls", "cost_ledger", "tasks"):
                self.assertEqual(c.execute("SELECT count(*) FROM " + table).fetchone()[0], 0)
        retry = competitor_seed.seed_if_needed(self.store, self.root / "unavailable.json")
        self.assertEqual((retry["state"], retry["observations_added"]), ("already_applied", 0))

    def test_preserves_existing_edits_and_archives(self):
        bilibili, archived = self.data["accounts"][:2]
        work = bilibili["works"][0]
        with self.store.tx() as c:
            group = competitors.add_group(c, {"name": "我的分组"})
            existing = competitors.add_account(c, {"platform": "bilibili", "external_id": bilibili["external_id"],
                    "name": "人工修改名", "group_id": group["id"], "enabled": False, "outlier_ratio": 12})
            before = competitors.add_observation(c, existing["id"], dict(work["history"][0],
                    external_id=work["external_id"], author_id=existing["external_id"], title="人工核对标题",
                    url=work["url"], provenance="已核验的公开来源"))
            old = competitors.add_account(c, {k: archived[k] for k in ("platform", "external_id", "name")})
            competitors.delete_account(c, old["id"])
        result = competitor_seed.seed_if_needed(self.store, SEED)
        self.assertEqual((result["accounts_existing"], result["accounts_archived"]), (1, 1))
        self.assertEqual((result["observations_added"], result["observations_existing"]), (5, 1))
        with self.store.connect() as c:
            current = competitors.account(c, existing["id"])
            self.assertEqual(current, existing)
            row = c.execute("SELECT body FROM competitor_observation WHERE id=?", (before["id"],)).fetchone()
            self.assertEqual(json.loads(row["body"])["title"], "人工核对标题")
            with self.assertRaises(LookupError):
                competitors.account(c, old["id"])
            self.assertEqual(competitors.manual_observations(c, old["id"]), [])

    def test_invalid_input_rolls_back_and_allows_retry(self):
        self.data["accounts"][-1]["works"][0]["history"][0]["metrics"] = {"likes": -1}
        invalid = self.root / "invalid.json"
        invalid.write_text(json.dumps(self.data))
        with self.assertRaises(ValueError):
            competitor_seed.seed_if_needed(self.store, invalid)
        with self.store.connect() as c:
            self.assertEqual(competitors.accounts(c), [])
            self.assertEqual(c.execute("SELECT count(*) FROM competitor_observation").fetchone()[0], 0)
        self.assertEqual(competitor_seed.seed_if_needed(self.store, SEED)["observations_added"], 9)

    def test_unattributed_native_snapshot_blocks_without_overwriting(self):
        entry = self.data["accounts"][0]
        work = entry["works"][0]
        observed = work["history"][0]["observed_at"]
        with self.store.tx() as c:
            c.execute("""INSERT INTO raw_content(id,platform,external_id,body,first_seen,last_seen)
                         VALUES('existing',?,?,'{}',?,?)""", (entry["platform"], work["external_id"], observed, observed))
            c.execute("""INSERT INTO metric_snapshot(content,at,metrics,derived,raw,analysis)
                         VALUES('existing',?,'{}','{}','{}','{}')""", (observed,))
        with self.assertRaisesRegex(ValueError, "来源或作者"):
            competitor_seed.seed_if_needed(self.store, SEED)
        with self.store.connect() as c:
            self.assertEqual(competitors.accounts(c), [])
            self.assertEqual(c.execute("SELECT count(*) FROM metric_snapshot").fetchone()[0], 1)
