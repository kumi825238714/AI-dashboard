import sqlite3
import unittest

from intelligence import ops_costs as costs


class OpsCostsTest(unittest.TestCase):
    def setUp(self):
        self.c = sqlite3.connect(":memory:")
        self.addCleanup(self.c.close)
        self.c.row_factory = sqlite3.Row
        self.c.execute("PRAGMA foreign_keys = ON")
        self.c.executescript(costs.SCHEMA)
        self.base = {"action": "add", "project": "培训 A", "kind": "video", "date": "2024-02-29",
                     "currency": "CNY", "amount": "0.10", "source": "授权凭据 A"}

    def save(self, **fields):
        with self.c:
            return costs.write(self.c, "roi", dict(self.base, **fields), "admin")

    def report(self, page="roi", role="viewer", **query):
        return costs.read(self.c, page, query, role)

    def test_precise_currency_profit_and_missing(self):
        self.assertEqual([r["missing"] for r in self.report()["summary"]], [list(costs.KINDS)] * 2)
        self.save()
        self.save(kind="ad", amount="0.20")
        self.assertIsNone(self.report()["summary"][0]["roi_pct"])
        self.save(kind="revenue", amount="0.45")
        self.save(currency="USD", amount="0.000003", source="另一笔")
        cny, usd = self.report()["summary"]
        self.assertEqual((cny["currency"], cny["cost"], cny["profit"], cny["roi_pct"]),
                         ("CNY", "0.30", "0.15", "50.00"))
        self.assertEqual(usd["video"], "0.000003")
        self.assertIsNone(usd["cost"])
        self.assertEqual(usd["missing"], ["ad", "revenue"])
        self.assertEqual(self.report("videoCost", currency="USD")["total"], 1)
        self.assertEqual(self.report("adCost")["total"], 1)
        self.assertEqual(self.report(month="2024-03")["total"], 0)

    def test_zero_cost_and_no_cross_subsidy(self):
        for kind in costs.KINDS:
            self.save(kind=kind, amount="0")
        row = self.report()["summary"][0]
        self.assertEqual(row["cost"], "0.00")
        self.assertIsNone(row["roi_pct"])
        self.save(project="新项目")
        self.assertIsNone(self.report()["summary"][0]["cost"])
        self.save(project="新项目", kind="ad", amount="0")
        self.assertIsNone(self.report()["summary"][0]["profit"])
        self.save(project="新项目", kind="revenue", amount="0")
        self.assertEqual(self.report(project="新项目")["summary"][0]["roi_pct"], "-100.00")

    def test_idempotency_immutable_history_and_redaction(self):
        first = self.save()["id"]
        self.assertEqual(self.save(amount="0.100000"), {"inserted": False, "id": first})
        with self.assertRaises(ValueError):
            self.save(amount="1.2")
        correction = dict(action="correct", id=first, reason="以校正账单为准", amount="0.2")
        second = self.save(**correction)["id"]
        self.assertEqual(self.save(**correction), {"id": second, "inserted": False})
        self.assertEqual(self.report()["summary"][0]["video"], "0.20")
        self.c.executescript(costs.SCHEMA)
        admin = {r["id"]: r for r in self.report(role="admin")["items"]}
        self.assertTrue(admin[first]["voided"])
        self.assertEqual(admin[second]["corrects"], first)
        self.assertEqual(admin[first]["void_reason"], correction["reason"])
        for role in ("editor", "viewer"):
            self.assertTrue(all(not {"source","void_reason"}.intersection(i) for i in self.report(role=role)["items"]))
            with self.assertRaises(PermissionError):
                costs.write(self.c, "roi", self.base, role)
        void = dict(action="void", id=second, reason="冲销")
        self.assertTrue(costs.write(self.c, "videoCost", void, "admin")["inserted"])
        self.assertFalse(costs.write(self.c, "videoCost", void, "admin")["inserted"])
        self.assertIsNone(self.report()["summary"][0]["video"])
        with self.assertRaises(ValueError):
            self.save()

    def test_correction_conflict_does_not_void_original_and_validates_fields(self):
        first = self.save()["id"]
        self.save(source="另一笔")
        with self.assertRaises(ValueError):
            self.save(action="correct", id=first, reason="纠正", source="另一笔")
        self.assertEqual(self.report()["summary"][0]["count"], 2)
        for invalid in ({"date":"2024-02-30"}, {"currency":"EUR"}, {"source":" "}, {"kind":"other"},
                        {"date":"2999-01-01"}, {"extra":"bypass"}, {"project":3}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.save(**invalid)
        for value in (0.1, None, True, "-0.01", "NaN", "0.0000001", "1e2", "1000000000", "Infinity"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.save(amount=value)
        with self.assertRaises(ValueError):
            costs.write(self.c, "adCost", self.base, "admin")
        for query in ({"page":"0"}, {"currency":"JPY"}, {"month":"2024-13"}, {"order":"desc"}):
            with self.assertRaises(ValueError):
                costs.read(self.c, "roi", query, "admin")

    def test_pagination_does_not_reduce_summary(self):
        for i in range(26):
            self.save(source="凭据"+str(i))
        report = costs.read(self.c, "videoCost", {"page": "2"}, "viewer")
        self.assertEqual((report["total"], report["pages"], len(report["items"])), (26, 2, 1))
        self.assertEqual(report["summary"][0]["video"], "2.60")
