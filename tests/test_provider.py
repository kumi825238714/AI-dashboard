import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4

from intelligence import dataxapi, douyin, jobs, provider
from intelligence.store import Store, digest, pack, stamp, uid


class ProviderRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name) / "audit.db")
        self.job = {"platform": "douyin", "scope": "keyword", "query": "原关键词"}
        with self.store.tx() as c:
            self.task = jobs.create(c, "collect", self.job)
            jobs.review(c, self.task, True)
        self.transport = Mock()
        self.rid = str(uuid4())
        self.ok = {"code": "ok", "request_id": self.rid, "data": {"items": []},
                   "meta": {"capability": "douyin.videos.search", "result_status": "empty",
                            "fetched_at": "2026-12-03T04:00:00Z", "billing": {"currency": "USD", "amount": "0.02"}}}
        self.transport.fetch_paid.return_value = self.ok, 200

    def collect(self, job=None):
        return provider.collect(self.store, self.task, job or self.job, douyin, self.transport)

    def call_row(self):
        with self.store.connect() as c:
            row = c.execute("select * from datax_calls where task=?", (self.task,)).fetchone()
            return dict(row) if row else None

    def count(self):
        with self.store.connect() as c:
            return c.execute("select coalesce(sum(count),0) from usage where kind='request'").fetchone()[0]

    def proof(self, status, charged, result_status=None, error_code=None):
        return dict(request_id=self.rid, capability="douyin.videos.search", status=status, charged=charged,
                    result_status=result_status, error_code=error_code)

    def test_new_charge_and_local_frozen_replay_under_hold(self):
        self.assertEqual(self.collect()["status"], "success")
        row = self.call_row()
        self.assertEqual(row["actual_micros"], 20000)
        with self.store.tx() as c:
            c.execute("insert into provider_hold values('dataxapi','余额不足',null)")
        self.transport.reset_mock()
        self.assertEqual(self.collect({"scope": "impossible"})["response"], self.ok)
        self.assertEqual(self.transport.mock_calls, [])
        self.assertEqual(self.count(), 1)

    def test_unknown_no_response_only_resends_frozen_key_and_params(self):
        self.transport.fetch_paid.side_effect = [OSError("connection lost"), (self.ok, 200)]
        with self.assertRaises(jobs.Blocked):
            self.collect()
        row = self.call_row()
        self.assertEqual(row["state"], "unconfirmed")
        self.assertIsNone(row["actual_micros"])
        self.assertEqual(self.collect({"scope": "snapshot", "target": "99"})["status"], "success")
        calls = self.transport.fetch_paid.call_args_list
        self.assertEqual(calls[0], calls[1])
        self.assertEqual(calls[1].args, ("douyin.videos.search", {"query": "原关键词", "view": "full"},
                                       row["idem"], "0.02"))
        self.assertEqual(self.count(), 1)

    def test_unknown_receipt_free_result_precedes_paid_network(self):
        self.transport.fetch_paid.return_value = ({"code": "settlement_unknown", "request_id": self.rid,
                                                  "charged": None, "retry": "same_key"}, 503)
        self.transport.receipt.return_value = self.proof("in_progress", None)
        self.assertEqual(self.collect()["status"], "blocked")
        with self.assertRaises(jobs.Blocked):
            self.collect()
        self.assertEqual(self.transport.fetch_paid.call_count, 1)
        self.transport.receipt.return_value = self.proof("settled", "0.02", "empty")
        self.transport._read.return_value = dict(self.ok, meta=dict(self.ok["meta"], replayed=True)), 200
        self.assertEqual(self.collect()["status"], "success")
        self.transport._read.assert_called_once_with("/v1/calls/" + self.rid + "/result", {}, {})
        self.assertEqual(self.transport.fetch_paid.call_count, 1)
        self.assertEqual(json.loads(self.call_row()["receipt"])["status"], "settled")
        self.assertEqual(self.count(), 1)

    def test_terminal_response_and_expired_keys_never_resend(self):
        for code, http, charge in (("not_found", 404, True), ("insufficient_balance", 402, False)):
            with self.subTest(code=code):
                env = dict(code=code, charged=charge, amount="0.02", request_id=self.rid, retry="same_key")
                if code == "insufficient_balance":
                    env["top_up_url"] = "https://dataxapi.com/zh/top-up"
                self.transport.fetch_paid.return_value = env, http
                self.assertEqual(self.collect()["status"], "blocked")
                self.transport.reset_mock()
                cached = self.collect()
                self.assertEqual(cached["response"]["code"], code)
                if code == "insufficient_balance":
                    self.assertIn(env["top_up_url"], cached["message"])
                self.transport.fetch_paid.assert_not_called()
                with self.store.tx() as c:
                    c.execute("delete from datax_calls")
                    c.execute("delete from provider_hold")
        self.transport.fetch_paid.side_effect = OSError()
        with self.assertRaises(jobs.Blocked):
            self.collect()
        with self.store.tx() as c:
            c.execute("update datax_calls set at=at-86401")
        self.transport.reset_mock()
        with self.assertRaisesRegex(jobs.Blocked, "24"):
            self.collect()
        self.transport.fetch_paid.assert_not_called()

    def test_missing_key_before_or_during_preflight_keeps_no_reserve(self):
        self.transport.api_key.side_effect = dataxapi.CredentialUnavailable("无凭证")
        with self.assertRaises(jobs.Blocked):
            self.collect()
        self.transport.fetch_paid.assert_not_called()
        self.assertIsNone(self.call_row())
        self.transport.api_key.side_effect = None
        self.transport.fetch_paid.side_effect = dataxapi.CredentialUnavailable("凭证失效")
        with self.assertRaises(jobs.Blocked):
            self.collect()
        self.assertIsNone(self.call_row())
        self.assertEqual(self.count(), 0)

    def test_legacy_source_evidence_is_replayed_without_account_access(self):
        self.collect()
        with self.store.tx() as c:
            c.execute("update datax_calls set response=null,job=null")
            c.execute("insert into source_evidence values(?,?,?,?,?,?,?)", (uid(), self.task, "douyin", "https://api.dataxapi.com",
                      stamp(), pack(self.ok), digest(self.ok)))
        self.transport.reset_mock()
        self.assertEqual(self.collect({"scope": "keyword", "query": "其他词"})["response"], self.ok)
        self.assertEqual(json.loads(self.call_row()["job"])["query"], "原关键词")
        self.assertEqual(self.transport.mock_calls, [])

    def test_provider_retry_policy_and_receipt_terminal_error(self):
        self.transport.fetch_paid.return_value = ({"code": "settlement_unknown", "request_id": self.rid,
                                                   "charged": None, "retry": "same_key"}, 503)
        self.transport.receipt.return_value = self.proof("in_progress", None)
        self.collect()
        self.transport.receipt.return_value = self.proof("settled", "0.02", error_code="not_found")
        with self.assertRaisesRegex(jobs.Blocked, "not_found"):
            self.collect()
        self.assertEqual(self.transport.fetch_paid.call_count, 1)
        self.assertEqual(self.call_row()["actual_micros"], 20000)

    def test_same_key_instructions_are_enforced(self):
        for retry, expected in (("no", 0), ("same_key", 1)):
            with self.subTest(retry=retry):
                self.transport.fetch_paid.return_value = ({"code": "upstream_busy", "charged": False, "retry": retry}, 503)
                self.collect()
                self.transport.reset_mock()
                self.transport.fetch_paid.return_value = self.ok, 200
                result = self.collect()
                self.assertEqual(self.transport.fetch_paid.call_count, expected)
                self.assertEqual(result["status"], "success" if expected else "blocked")
                with self.store.tx() as c:
                    c.execute("delete from datax_calls")
                self.transport.reset_mock()

    def test_concurrent_attempts_use_exclusive_lease(self):
        entered, finished = threading.Event(), threading.Event()
        def pause(*args):
            entered.set()
            self.assertTrue(finished.wait(3))
            return self.ok, 200
        self.transport.fetch_paid.side_effect = pause
        observed = []
        thread = threading.Thread(target=lambda: observed.append(self.collect()))
        thread.start()
        try:
            self.assertTrue(entered.wait(3))
            with self.assertRaisesRegex(jobs.Blocked, "正在处理"):
                self.collect()
            with self.assertRaises(jobs.Blocked):
                provider.reconcile(self.store, self.task, self.transport)
        finally:
            finished.set()
            thread.join()
        self.assertEqual(observed[0]["status"], "success")
        self.assertEqual(self.count(), 1)
        self.assertEqual(self.transport.fetch_paid.call_count, 1)
