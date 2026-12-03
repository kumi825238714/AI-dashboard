import io
import json
import os
import unittest
from decimal import Decimal
from email.message import Message
from urllib import error, parse
from unittest.mock import patch
from uuid import uuid4

from intelligence import dataxapi as dx


class Response(io.BytesIO):
    def __init__(self, payload, status=200, headers=None):
        super().__init__(json.dumps(payload).encode())
        self.status, self.headers = status, headers or {}

    def getcode(self):
        return self.status


class TransportTests(unittest.TestCase):
    secret = "testing-opaque-value"

    def setUp(self):
        env = patch.dict(os.environ, {"DATAXAPI_API_KEY": self.secret})
        env.start()
        self.addCleanup(env.stop)
        opener = patch("intelligence.dataxapi.request.build_opener")
        self.build = opener.start()
        self.addCleanup(opener.stop)
        self.opener = self.build.return_value

    def test_secret_precedence_and_macos_keychain(self):
        with patch("intelligence.dataxapi.subprocess.run") as runner, patch.object(dx.sys, "platform", "darwin"):
            self.assertEqual(dx.api_key(), self.secret)
            runner.assert_not_called()
            with patch.dict(os.environ, {}, clear=True):
                runner.return_value.returncode = 0
                runner.return_value.stdout = b"keychain-test-value\n"
                self.assertEqual(dx.api_key(), "keychain-test-value")
                self.assertEqual(runner.call_args.args[0][-5:], ["-s", "com.dataxapi.agent", "-a", "local-agent", "-w"])
                self.assertEqual(runner.call_args.kwargs["stderr"], dx.subprocess.DEVNULL)
                runner.return_value.returncode = 44
                with self.assertRaises(dx.DataXAPIError) as caught:
                    dx.api_key()
                self.assertNotIn("keychain-test-value", str(caught.exception))

    def test_free_account_returns_only_safe_fields(self):
        self.opener.open.return_value = Response({"code": "ok", "data": {"balance": "4.25", "currency": "USD",
            "key": {"label": self.secret}, "rate": {"tier": "private"}}})
        self.assertEqual(dx.account(), {"balance": "4.25", "currency": "USD"})
        req = self.opener.open.call_args.args[0]
        self.assertEqual(req.full_url, "https://api.dataxapi.com/v1/account")
        self.assertEqual(req.get_header("Authorization"), "Bearer " + self.secret)

    def test_paid_request_keys_price_and_projection(self):
        rid = str(uuid4())
        self.opener.open.side_effect = lambda *a, **kw: Response({"code": "ok", "request_id": rid, "data": {"items": []}})
        for endpoint in ("douyin.videos.search", "/v1/douyin/videos/search"):
            body, status = dx.fetch_paid(endpoint, {"query": "AI 教育", "view": "full", "fields": ["id", "author.name"]},
                                         "stable-id", Decimal("0.02"))
            self.assertEqual((status, body["request_id"]), (200, rid))
        first, second = [call.args[0] for call in self.opener.open.call_args_list]
        self.assertEqual(first.full_url, second.full_url)
        self.assertEqual(first.get_method(), "GET")
        self.assertEqual(parse.urlsplit(first.full_url).hostname, "api.dataxapi.com")
        self.assertEqual(parse.parse_qs(parse.urlsplit(first.full_url).query)["fields"], ["id,author.name"])
        self.assertEqual(first.get_header("Idempotency-key"), "stable-id")
        self.assertEqual(first.get_header("X-max-price"), "0.02")
        self.assertNotIn(self.secret, first.full_url)
        self.assertIsNone(dx._NoRedirect().redirect_request(first, None, 302, "", {}, "https://elsewhere.test/"))
        self.assertTrue(any(isinstance(h, dx._NoRedirect) for h in self.build.call_args.args))

    def test_invalid_boundaries_stop_before_credentials_or_network(self):
        cases = [
            ("https://elsewhere.test/v1/douyin/videos/search", {"query": "AI"}, "stable", ".02"),
            ("bilibili.videos.get", {"id": "abc"}, "stable", "0.01"),
            ("xiaohongshu.notes.search", {"query": "AI", "unknown": 1}, "stable", "0.02"),
            ("xiaohongshu.notes.search", {"sort": "latest"}, "stable", "0.02"),
            ("xiaohongshu.notes.search", {"query": "AI", "sort": "wrong"}, "stable", "0.02"),
            ("douyin.videos.get", {"id": "11", "url": "https://douyin.com/video/11"}, "stable", "0.002"),
            ("douyin.videos.get", {"url": "https://example.org/"}, "stable", "0.002"),
            ("douyin.videos.get", {"id": "11", "cursor": "abc"}, "stable", "0.002"),
            ("xiaohongshu.notes.get", {"id": "fake"}, "stable", "0.02"),
            ("douyin.trends.list", {}, "id\nother", "0.002"),
            ("douyin.trends.list", {}, "stable", "0.003"),
            ("douyin.trends.list", {}, "stable", "NaN"),
        ]
        with patch.object(dx, "api_key") as secret:
            for args in cases:
                with self.subTest(endpoint=args[0]), self.assertRaises(ValueError):
                    dx.fetch_paid(*args)
            secret.assert_not_called()
        self.opener.open.assert_not_called()

    def test_http_error_envelope_preserved_and_sanitized(self):
        rid = str(uuid4())
        payload = {"code": "settlement_unknown", "charged": None, "message": self.secret,
                   "details": [{"Authorization": "Bearer other-cache", "echo": self.secret}]}
        headers = Message()
        headers["X-Request-Id"] = rid
        self.opener.open.side_effect = error.HTTPError("https://api.dataxapi.com", 502, "error", headers,
                                                      io.BytesIO(json.dumps(payload).encode()))
        result, status = dx.fetch_paid("douyin.videos.search", {"query": "AI"}, "stable", "0.02")
        self.assertEqual((status, result["request_id"], result["code"], result["charged"]),
                         (502, rid, "settlement_unknown", None))
        self.assertNotIn(self.secret, str(result))
        self.assertNotIn("other-cache", str(result))
        self.assertEqual(self.opener.open.call_count, 1)

    def test_transport_error_never_contains_credentials(self):
        self.opener.open.side_effect = error.URLError(self.secret)
        with self.assertRaises(dx.DataXAPIError) as caught:
            dx.fetch_paid("douyin.videos.search", {"query": "AI"}, "stable", "0.02")
        self.assertNotIn(self.secret, str(caught.exception))
        self.assertEqual(self.opener.open.call_count, 1)

    def test_receipt_returns_matching_identity_and_accounting_only(self):
        rid = str(uuid4())
        receipt = {"request_id": rid, "capability": "douyin.videos.search", "status": "settled",
                   "charged": "0.02000000", "source": "internal-source", "end_user": "unrelated-metadata"}
        self.opener.open.return_value = Response({"code": "ok", "data": receipt})
        record = dx.receipt(rid)
        self.assertEqual(record["charged"], "0.02000000")
        self.assertNotIn("end_user", record)
        self.assertTrue(self.opener.open.call_args.args[0].full_url.endswith("/v1/calls/" + rid))
        self.opener.open.return_value = Response({"code": "ok", "data": receipt})
        with self.assertRaises(dx.DataXAPIError):
            dx.receipt(str(uuid4()))
        with self.assertRaises(ValueError):
            dx.receipt("../account")
