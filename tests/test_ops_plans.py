import unittest
from unittest.mock import patch
from intelligence import ops_plans as plans, dashboard_production
from tests import test_dashboard_production


class PlansTest(unittest.TestCase):
    def setUp(self):
        self.p = test_dashboard_production.ProductionTest()
        self.p.setUp()
        self.addCleanup(self.p.doCleanups)
        self.p.script(17)
        with self.p.store.connect() as c:
            c.executescript(plans.SCHEMA)
        self.inputs = dict(action="generate",script_id=self.p.sid,version=1)

    def test_plans_require_exact_version_and_valid_timeline(self):
        with self.p.store.tx() as c:
            with self.assertRaises(PermissionError):
                plans.write(c,"editPlan",self.inputs,"viewer")
            with self.assertRaises(ValueError):
                plans.write(c,"shootPlan",self.inputs,"editor")
        self.p.approve()
        with self.p.store.tx() as c:
            with self.assertRaises(ValueError):
                plans.write(c,"editPlan",dict(self.inputs,version=2),"editor")
            data=dashboard_production.queue(c)
            data["scripts"][0]["shots"][1]["start_ms"] += 100
            with patch.object(dashboard_production,"queue",return_value=data):
                self.assertEqual(plans.read(c,"editPlan",{},"viewer")["scripts"],[])
                with self.assertRaises(ValueError):
                    plans.write(c,"editPlan",self.inputs,"editor")

    def test_both_plans_store_evidence_track_changes_and_never_charge(self):
        self.p.approve()
        with self.p.store.tx() as c:
            for page in plans.PAGES:
                for inserted in (True,False):
                    self.assertEqual(plans.write(c,page,self.inputs,"editor")["inserted"],inserted)
                row,=plans.read(c,page,{"q":"RAG"},"viewer")["items"]
                self.assertEqual(row["source_url"],self.p.url)
                self.assertTrue(row["current"])
                for word in (plans.PAGES[page],"00:00.000","00:17.000","证据编号","后期字幕","配音或口播","素材"):
                    self.assertIn(word,row["document"])
                self.assertEqual(plans.read(c,page,{"q":"不存在的方案"},"viewer")["total"],0)
            self.assertEqual(c.execute("SELECT count(*) FROM cost_ledger").fetchone()[0],0)
        self.p.apply("edit_topic",topic_id=self.p.topic,title="另一个原创标题")
        with self.p.store.tx() as c:
            for page in plans.PAGES:
                self.assertFalse(plans.read(c,page,{},"viewer")["items"][0]["current"])
                with self.assertRaises(ValueError):
                    plans.write(c,page,self.inputs,"admin")
