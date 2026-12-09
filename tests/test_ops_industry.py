import unittest
from tests import test_dashboard14
from intelligence import ops_industry as module


class IndustryTest(unittest.TestCase):
    def test_02_evidence_filter_and_rules(self):
        fixture=test_dashboard14.DashboardTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        c=fixture.c
        c.execute(module.SCHEMA)
        fixture.observe([fixture.post("120","医院自动驾驶案例"),fixture.post("121","其他话题")],fixture.at)
        get=lambda **q:module.read(c,"industries",q,"viewer")
        self.assertEqual(get(industry="医疗健康")["items"][0]["matches"]["制造与交通"],["自动驾驶"])
        self.assertEqual(get(industry="未分类")["total"],1)
        data=dict(action="save",name="话题分类",words=["话题"])
        with self.assertRaises(PermissionError):
            module.write(c,"industries",data,"editor")
        module.write(c,"industries",data,"admin")
        self.assertEqual(get(industry="话题分类",q="其他")["total"],1)
        self.assertEqual(get(industry="未分类")["total"],0)
        module.write(c,"industries",dict(action="reset",name="话题分类"),"admin")
        self.assertEqual(get()["total"],2)
        self.assertEqual(get(platform="bilibili")["total"],0)
