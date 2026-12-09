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
            self.assertEqual(docs["projects"],[])
            self.assertIn(request["idea"],docs["items"][0]["brief"])
            for _ in range(2):
                self.assertEqual(save(dict(action="apply",**row))["version"],2)
            new=dashboard_production.event_state(c,p.event)["topics"][0]
            self.assertEqual((new["version"],new["state"]),(2,"pending"))
            self.assertTrue(new["history"])
            with self.assertRaises(ValueError):
                save(request)

    def test_project_and_quick_brief_coexist_without_shared_versions(self):
        p=test_dashboard_production.ProductionTest()
        p.setUp()
        self.addCleanup(p.doCleanups)
        topic=p.apply("generate_topics")["topics"][0]
        with p.store.connect() as c:
            operations.initialize(c)
            c.executescript(video_structures.SCHEMA)
            operations.initialize(c)  # Migration remains idempotent.
        with p.store.tx() as c:
            save=lambda d:ops_fusion.write(c,"fusion",d,"editor")
            brief=save(dict(action="compose",event_id=p.event,topic_id=topic["id"],version=1,idea="自有对照实验"))
            project=save(dict(action="create_project",event_id=p.event,topic_id=topic["id"],title="并行原创项目",idea="另一组自有对照实验"))
            save(dict(action="compose_project",project_id=project["id"]))
            save(dict(action="save_project_script",project_id=project["id"]))
            self.assertEqual(save(dict(action="apply",**brief))["version"],2)
            response=ops_fusion.read(c,"fusion",{"project_id":project["id"]},"viewer")
            self.assertEqual(response["project"]["script_version"],1)
            self.assertEqual(response["project"]["origin"]["version"],1)
            self.assertEqual(response["items"][0]["applied_version"],2)
