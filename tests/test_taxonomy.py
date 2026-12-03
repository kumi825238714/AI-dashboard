import json
import sqlite3
import unittest

from intelligence import taxonomy


class TaxonomyTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript("CREATE TABLE keywords(id TEXT PRIMARY KEY, term TEXT, body TEXT);" + taxonomy.SCHEMA)

    def keyword(self, kid, parent, child):
        body = {"term":kid, "category":parent, "subcategory":child, "synonyms":["原词"], "priority":7}
        self.db.execute("INSERT INTO keywords VALUES (?,?,?)", (kid, kid, json.dumps(body)))
        return body

    def read(self, kid):
        return json.loads(self.db.execute("SELECT body FROM keywords WHERE id=?", (kid,)).fetchone()[0])

    def test_legacy_backfill_is_repeatable_and_scoped_to_parent(self):
        self.keyword("a", "工具", "入门")
        self.keyword("b", "工具", "高级")
        self.keyword("c", "教学", "入门")
        taxonomy.bootstrap(self.db)
        initial = taxonomy.list_categories(self.db)
        taxonomy.bootstrap(self.db)
        self.assertEqual(initial, taxonomy.list_categories(self.db))
        self.assertEqual(len(initial), 5)
        roots = {r["name"]:r for r in initial if r["level"] == 1}
        self.assertEqual(roots["工具"]["keyword_count"], 2)
        self.assertEqual(roots["教学"]["keyword_count"], 1)
        self.assertEqual(len({r["id"] for r in initial if r["name"]=="入门"}), 2)

    def test_rename_keeps_stable_ids_and_updates_only_related_keyword_fields(self):
        self.keyword("a", "工具", "入门")
        self.keyword("b", "工具", "高级")
        unchanged = self.keyword("c", "教学", "入门")
        taxonomy.bootstrap(self.db)
        categories = taxonomy.list_categories(self.db)
        root = next(i["id"] for i in categories if i["name"] == "工具")
        child = next(i["id"] for i in categories if i["parent_id"] == root and i["name"] == "入门")
        self.assertEqual(taxonomy.rename_category(self.db, root, "应用"), root)
        self.assertEqual(taxonomy.rename_category(self.db, child, "基础"), child)
        self.assertEqual((self.read("a")["category"], self.read("a")["subcategory"]), ("应用", "基础"))
        self.assertEqual(self.read("b")["subcategory"], "高级")
        self.assertEqual(self.read("c"), unchanged)
        self.assertEqual(self.read("a")["priority"], 7)
        self.assertEqual(self.read("a")["synonyms"], ["原词"])
        mapping = self.db.execute("SELECT category_id FROM keyword_categories WHERE keyword_id='a'").fetchone()
        self.assertEqual(mapping[0], child)

    def test_empty_categories_move_and_delete(self):
        root = taxonomy.create_category(self.db, "新一级")
        leaf = taxonomy.create_category(self.db, "新二级", root)
        self.assertTrue(all(r["keyword_count"] == 0 for r in taxonomy.list_categories(self.db)))
        body = self.keyword("a", "工具", "入门")
        old = taxonomy.sync_keyword(self.db, "a", body)
        body.update(category="新一级", subcategory="新二级")
        self.db.execute("UPDATE keywords SET body=? WHERE id='a'", (json.dumps(body),))
        self.assertEqual(taxonomy.sync_keyword(self.db, "a", body), leaf)
        taxonomy.delete_category(self.db, old)
        with self.assertRaises(ValueError):
            taxonomy.delete_category(self.db, leaf)
        with self.assertRaises(ValueError):
            taxonomy.delete_category(self.db, root)
        self.db.execute("DELETE FROM keywords WHERE id='a'")
        taxonomy.delete_category(self.db, leaf)
        taxonomy.delete_category(self.db, root)

    def test_reject_bad_names_depth_duplicates_and_unknown_ids(self):
        root = taxonomy.create_category(self.db, "平台")
        leaf = taxonomy.create_category(self.db, "同名", root)
        taxonomy.create_category(self.db, "其他", root)
        for fn,args in [
            (taxonomy.create_category,("平台",)), (taxonomy.create_category,("同名",root)),
            (taxonomy.create_category,("第三层",leaf)), (taxonomy.create_category,("A","unknown")),
            (taxonomy.create_category,("  ",)), (taxonomy.rename_category,(leaf,"其他")),
            (taxonomy.rename_category,(leaf,"X"*121)), (taxonomy.delete_category,("bad",))
        ]:
            with self.subTest(fn=fn.__name__,args=args), self.assertRaises(ValueError):
                fn(self.db, *args)
        self.assertEqual(len(taxonomy.list_categories(self.db)),3)

    def test_writes_obey_outer_transaction(self):
        self.keyword("a", "行情", "笔记")
        taxonomy.bootstrap(self.db)
        self.db.commit()
        root = next(r["id"] for r in taxonomy.list_categories(self.db) if r["parent_id"] is None)
        self.db.execute("BEGIN IMMEDIATE")
        taxonomy.rename_category(self.db, root, "趋势")
        self.assertEqual(self.read("a")["category"], "趋势")
        self.db.rollback()
        self.assertEqual(self.read("a")["category"], "行情")
        self.assertEqual(next(r["name"] for r in taxonomy.list_categories(self.db) if r["id"]==root), "行情")
