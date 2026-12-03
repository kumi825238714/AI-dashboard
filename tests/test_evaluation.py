"""All labels, observations and test authors in these unit tests are isolated fixtures."""
import json
import sqlite3
import unittest
from unittest.mock import patch

from intelligence import catalog, classifier, evaluation, store


class EvaluationTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(store.SCHEMA + evaluation.SCHEMA)
        self.db.execute("INSERT INTO settings VALUES(1,?)", (store.pack(catalog.DEFAULT_SETTINGS),))

    def scenario(self, title="盲测题", text=""):
        return evaluation.sample(self.db, {"kind": "scenario", "title": title, "text": text, "source": "独立测试夹具"})

    def content(self, index, platform="bilibili", *, invalid=False):
        cid = f"{platform}-{index}"
        meta = {"title": f"盲测资料 {index}", "description": "冻结正文",
                "url": None if invalid else f"https://example.org/item/{index}"}
        self.db.execute("INSERT INTO raw_content(id,platform,external_id,body,first_seen,last_seen) VALUES(?,?,?,?,1,1)",
                        (cid, platform, str(index), store.pack(meta)))
        self.db.execute("INSERT INTO source_evidence(id,platform,source_url) VALUES(?,?,?)",
                        (cid, platform, "https://example.org/observations"))
        self.db.execute("""INSERT INTO metric_snapshot(content,evidence,at,metrics,derived,raw,analysis)
                           VALUES(?,?,1,'{}','{}','{}','{}')""", (cid, cid))
        return cid

    def mark(self, sample, category="A", relevance=80, **kwargs):
        return evaluation.label(self.db, sample["id"],
                                dict({"category": category, "relevance": relevance, "annotator": "夹具标注者"}, **kwargs))

    def test_scenario_frozen_source_required_and_isolated(self):
        sample = self.scenario(text="分析原文")
        self.assertEqual(sample, self.scenario(text="分析原文"))
        self.assertNotEqual(sample["input_version"], self.scenario(text="修订原文")["input_version"])
        self.assertIsNone(sample["source_url"])
        self.assertIsNone(sample["content_id"])
        self.assertIsNone(sample["label"])
        self.assertNotIn("predicted_category", sample)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM raw_content").fetchone()[0], 0)
        for bad in ({"kind": "scenario", "title": "题目"}, {"kind": "scenario", "title": "题目", "source": "  "},
                    {"kind": "scenario", "source": "test", "title": "题目", "category": "A"},
                    {"kind": "content", "content_id": "不存在"}, {"kind": "content", "content_id": "id", "text": "替换"}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                evaluation.sample(self.db, bad)

    def test_frozen_real_input_survives_source_change_and_preserves_evidence(self):
        cid = self.content(1)
        self.db.execute("""UPDATE metric_snapshot SET analysis=? WHERE content=?""",
                        (json.dumps({"segments": [{"evidence_text": "字幕原话"}]}), cid))
        sample = evaluation.sample(self.db, {"kind": "content", "content_id": cid})
        self.assertEqual(sample["evidence_id"], cid)
        self.assertEqual(sample["observed_at"], 1)
        self.assertEqual(sample["text"], "冻结正文\n字幕原话")
        self.assertEqual(sample, evaluation.sample(self.db, {"kind": "content", "content_id": cid}))
        self.db.execute("""UPDATE raw_content SET body=json_set(body,'$.description','回写新正文') WHERE id=?""", (cid,))
        fresh = evaluation.sample(self.db, {"kind": "content", "content_id": cid})
        self.assertNotEqual(sample["id"], fresh["id"])
        self.mark(sample)
        with patch.object(classifier, "classify", wraps=classifier.classify) as predict:
            report = evaluation.evaluate(self.db)
        self.assertEqual(predict.call_args.args[0]["description"], "冻结正文")
        self.assertEqual(predict.call_args.args[1]["segments"][0]["evidence_text"], "字幕原话")
        self.assertEqual(report["by_kind"]["content"]["labeled"], 1)
        self.assertEqual(report["unlabeled"], 1)
        self.assertEqual(report["cases"][0]["input_version"], sample["input_version"])

    def test_seed_takes_evidence_only_and_is_repeatable(self):
        self.content(0, invalid=True)
        for index in range(1, 8):
            self.content(index)
        self.content(1, "douyin")
        self.scenario()
        self.assertEqual(evaluation.seed(self.db)["added"], 6)
        self.assertEqual(evaluation.seed(self.db)["added"], 0)
        report = evaluation.evaluate(self.db)
        self.assertEqual(report["status"], "no_labels")
        self.assertEqual(report["labeled"], 0)
        self.assertIsNone(report["accuracy"])
        self.assertIsNone(report["relevance_mae"])
        self.assertEqual(report["missing_classes"], list(evaluation.CLASSES))
        self.assertEqual(report["by_kind"]["scenario"]["total"], 1)
        self.assertEqual(report["by_kind"]["content"]["total"], 6)

    def test_versions_and_blind_independence(self):
        sample = self.scenario()
        suggestion = dict(origin="codex", annotator="Codex", reason="规则夹具")
        assisted = self.mark(sample, "B", 10, **suggestion)
        self.assertEqual(assisted["assisted_label"]["origin"], "codex")
        self.assertIsNone(assisted["label"])
        self.assertNotIn("assisted_label", evaluation.listing(self.db)[0])
        report = evaluation.evaluate(self.db)
        self.assertEqual(report["by_origin"]["codex"]["labeled"], 1)
        self.assertEqual(report["labeled"], 0)
        self.assertEqual(report["cases"], [])
        human = self.mark(sample)
        self.assertEqual(human["label"]["origin"], "human")
        self.assertEqual(human["label"]["version"], 1)
        self.assertEqual(human, self.mark(sample))
        with self.assertRaisesRegex(ValueError, "版本"):
            self.mark(sample, "D", 30)
        corrected = self.mark(sample, "C", 20, expected_version=1, reason="人工复核")
        self.assertEqual(corrected["label"]["version"], 2)
        self.assertEqual(corrected, self.mark(sample, "C", 20, expected_version=1, reason="人工复核"))
        visible = evaluation.listing(self.db, include_assisted=True)[0]
        self.assertEqual(visible["assisted_label"], assisted["assisted_label"])
        self.assertEqual(visible["label"]["reason"], "人工复核")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM education_eval_label").fetchone()[0], 3)
        with patch.object(classifier, "classify", wraps=classifier.classify) as predict:
            report = evaluation.evaluate(self.db)
        self.assertEqual(predict.call_count, 1)
        self.assertEqual(report["cases"][0]["category"], "C")
        self.assertEqual(report["by_origin"]["codex"]["cases"][0]["category"], "B")
        self.assertEqual(report["by_origin"]["human"]["labeled"], 1)

    def test_confusion_matrix_mae_and_coverage(self):
        first, second = self.scenario("样本一"), self.scenario("样本二")
        self.scenario("未标样本")
        self.mark(first, "A", 80)
        self.mark(second, "D", 30)
        def classify_fixture(body, analysis, terms, cfg):
            values = {"样本一": ("A", 66), "样本二": ("E", 0)}
            cat, score = values[body["title"]]
            return {"category": cat, "score": score, "algorithm_version": "fixture"}
        with patch.object(classifier, "classify", side_effect=classify_fixture):
            report = evaluation.evaluate(self.db)
        self.assertEqual((report["labeled"], report["total"], report["accuracy"], report["relevance_mae"]),
                         (2, 3, 0.5, 22))
        self.assertEqual(report["confusion_matrix"]["D"]["E"], 1)
        self.assertEqual(report["by_class"]["D"]["accuracy"], 0)
        self.assertEqual(report["by_class"]["D"]["relevance_mae"], 30)
        self.assertIsNone(report["by_class"]["C"]["accuracy"])
        self.assertEqual(report["missing_classes"], ["B", "C", "E"])
        self.assertEqual(report["status"], "partial_coverage")
        self.assertEqual(report["by_kind"]["content"]["status"], "no_labels")
        for category in ("B", "C", "E"):
            self.mark(self.scenario(category), category, 10)
        self.assertEqual(evaluation.evaluate(self.db)["status"], "covered")

    def test_validation(self):
        sample = self.scenario()
        for overrides in ({"category": "F"}, {"category": ["A"]}, {"relevance": None}, {"relevance": True},
                          {"relevance": -1}, {"relevance": 101}, {"relevance": float("nan")},
                          {"relevance": float("inf")}, {"annotator": " "}, {"origin": "prediction"},
                          {"annotator": "Codex"}, {"origin": "codex"}, {"origin": "codex", "reason": " "}, {"expected_version": False}):
            with self.subTest(fields=overrides), self.assertRaises(ValueError):
                self.mark(sample, **overrides)
        self.assertIsNone(evaluation.listing(self.db)[0]["label"])
