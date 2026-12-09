import unittest
from intelligence import operations, ops_fusion, video_structures, dashboard_production
from tests import test_dashboard_production


class FusionTest(unittest.TestCase):
    def test_05_history_and_gate(self):
        p=test_dashboard_production.ProductionTest()
        p.setUp()
        self.addCleanup(p.doCleanups)
        t=p.apply("generate_topics")["topics"][0]
        with p.store.connect() as c:
            operations.initialize(c)
            c.executescript(video_structures.SCHEMA)
        with p.store.tx() as c:
            request=dict(action="compose",event_id=p.event,topic_id=t["id"],version=1,idea="自制 FAQ 的检索对照")
            save=lambda d:ops_fusion.write(c,"fusion",d,"editor")
            with self.assertRaises(ValueError):
                save(dict(request,motion_id="missing"))
            row=save(request)
            self.assertEqual(row,save(request))
            docs=ops_fusion.read(c,"fusion",{},"viewer")
            self.assertEqual(docs["total"],1)
            self.assertIn(request["idea"],docs["items"][0]["brief"])
            for _ in range(2):
                self.assertEqual(save(dict(action="apply",**row))["version"],2)
            new=dashboard_production.event_state(c,p.event)["topics"][0]
            self.assertEqual((new["version"],new["state"]),(2,"pending"))
            self.assertTrue(new["history"])
            with self.assertRaises(ValueError):
                save(request)
