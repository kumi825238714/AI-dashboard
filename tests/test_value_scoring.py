"""Exercise score policy revisions, missing observations and frozen policy replays."""
import sqlite3
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from intelligence import value_scoring as vs
from intelligence.store import Store


def evidence(values, confidence=0.9, eligible=True):
    factors = {}
    for key in vs.FACTORS:
        value = values.get(key)
        factors[key] = {"value": value, "reason": "观测结果" if value is not None else "缺少观测",
                        "evidence": [{"snapshot_id": 124}] if value is not None else []}
    return {"factors": factors, "indicators": {}, "confidence": confidence, "eligible": eligible,
            "gate_reasons": [] if eligible else ["原分类未通过"], "signal_version": "test-evidence-v1"}


class ValueScoringTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name) / "value.sqlite")
        with self.store.connect() as c:
            c.executescript(vs.SCHEMA)
            for task in ("t1", "t2"):
                c.execute("INSERT INTO tasks(id,kind,state,input,created,due) VALUES(?, 'value_score','running','{}',1,1)",
                          (task,))

    def calculate(self, c, frozen, task="t1", at=1000):
        mod = types.ModuleType("intelligence.value_signals")
        mod.freeze = lambda db, card, now: frozen[card["id"]]
        cards = [{"id": k, "version": "v1", "title": k} for k in frozen]
        with patch.dict(sys.modules, {"intelligence.value_signals": mod}):
            return vs.calculate(c, task, cards, at)

    def test_missing_and_zero_are_distinct_sorted_with_provenance(self):
        frozen = {
            "a": evidence({"conversion": 100}),
            "b": evidence({"relevance": 0}),
            "c": evidence({"relevance": 80, "demand": 40}),
        }
        with self.store.tx() as c:
            view = self.calculate(c, frozen)
            positive, zero, absent = view["items"]
            self.assertEqual([r["event_id"] for r in view["items"]], ["c", "b", "a"])
            self.assertEqual((positive["total_score"], positive["status"]), (65.0, "partial"))
            factor = positive["factors"]["relevance"]
            self.assertEqual((factor["weight"], factor["effective_weight"], factor["evidence"]),
                             (25, 62.5, [{"snapshot_id": 124}]))
            self.assertIsNone(positive["factors"]["growth"]["value"])
            self.assertIsNone(positive["factors"]["growth"]["effective_weight"])
            self.assertEqual(zero["total_score"], 0)
            self.assertEqual((absent["total_score"], absent["pool"]), (None, "unscored"))
            self.assertEqual(absent["required_missing"], ["relevance"])
            self.assertIsNone(absent["factors"]["conversion"]["effective_weight"])
            self.assertEqual(positive["card_version"], "v1")

    def test_thresholds_and_credibility_gate(self):
        def value(n, confidence=.9, eligible=True):
            return evidence(dict.fromkeys(vs.FACTORS, n), confidence, eligible)
        with self.store.tx() as c:
            # Low confidence still blocks automatic promotion when the configurable
            # cutoff is relaxed below the low-confidence band.
            vs.save_policy(c, {"min_confidence": 0.1})
            result = self.calculate(c, {"x": value(85), "y": value(84.999), "z": value(70),
                                        "v": value(69.999), "poor": value(99, .2), "risk": value(100, .99, False)})
            rows = {r["event_id"]: r for r in result["items"]}
            self.assertEqual([rows[k]["pool"] for k in ("x", "y", "z", "v")],
                             ["priority", "observe", "observe", "low"])
            self.assertTrue(rows["x"]["auto_eligible"])
            for k in ("poor", "risk"):
                self.assertEqual(rows[k]["pool"], "observe")
                self.assertFalse(rows[k]["auto_eligible"])
                self.assertTrue(rows[k]["gate_reasons"])

    def test_versioned_replay_does_not_consult_newer_input_or_replace_history(self):
        with self.store.tx() as c:
            p1 = vs.get_policy(c)
            first = self.calculate(c, {"e": evidence({"relevance": 90, "growth": 40})})
            p2 = vs.save_policy(c, {"id": p1["id"], "weights": dict.fromkeys(vs.FACTORS, 0) | {"growth": 100}})
            self.assertNotEqual(p1["id"], p2["id"])
            self.assertEqual(vs.save_policy(c, p2)["id"], p2["id"])
            later = self.calculate(c, {"e": evidence({"relevance": 60, "growth": 75})}, "t2", 3000)
            # A late duplicate carrying different evidence must return its original run.
            self.assertEqual(self.calculate(c, {"e": evidence({})}, at=4000), first)
            replay = vs.backtest(c, "t1", p2["id"])
            row, = replay["items"]
            self.assertEqual((row["computed_at"], row["total_score"], row["original_total_score"]),
                             (1000, 40, first["items"][0]["total_score"]))
            self.assertEqual(row["score_delta"], 40 - row["original_total_score"])
            self.assertEqual(vs.listing(c), later)
            self.assertEqual(vs.listing(c, "t1"), first)
            self.assertEqual(vs.history(c)["runs"][0]["id"], "t2")
            self.assertEqual([p["id"] for p in vs.history(c)["policies"]], [p2["id"], p1["id"]])
            with self.assertRaises(ValueError):
                vs.save_policy(c, dict(p1, priority_threshold=83))
            with self.assertRaises(LookupError):
                vs.backtest(c, "missing", p1["id"])

    def test_unscorable_with_no_weight_and_invalid_configs(self):
        with self.store.tx() as c:
            p = vs.get_policy(c)
            for bad in ({"weights": {"a": 100}}, {"weights": dict(p["weights"], relevance=24)},
                        {"weights": dict(p["weights"], growth=True)}, {"required": ["wrong"]},
                        {"required": [None]}, {"required": ["growth", "growth"]},
                        {"observe_threshold": float("nan")}, {"priority_threshold": 55},
                        {"min_confidence": 1.1}):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    vs.save_policy(c, bad)
            self.assertEqual(vs.get_policy(c), p)
            vs.save_policy(c, {"weights": dict.fromkeys(vs.FACTORS, 0) | {"growth": 100}})
            item, = self.calculate(c, {"t": evidence({"relevance": 60})})["items"]
            self.assertIsNone(item["total_score"])
            self.assertIn("可用项目的总权重为零", item["gate_reasons"])

    def test_rollback_malformed_input(self):
        invalid = evidence({"relevance": 82})
        invalid["factors"]["relevance"]["evidence"] = []
        with self.assertRaises(ValueError), self.store.tx() as c:
            self.calculate(c, {"a": evidence({"relevance": 88}), "b": invalid})
        with self.store.connect() as c:
            self.assertEqual(vs.history(c)["runs"], [])
            self.assertEqual(vs.listing(c)["items"], [])
            with self.assertRaises(LookupError):
                vs.listing(c, "t1")
            with self.assertRaises(sqlite3.IntegrityError):
                c.execute("INSERT INTO value_score_run VALUES('absent-task','education-value-default-v1',1,'x')")
