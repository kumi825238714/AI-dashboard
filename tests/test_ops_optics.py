import base64
import json
import unittest

from intelligence import ops_optics as optics
from tests import test_dashboard14


def sample(ms, values):
    return {"ms":ms,"gray":base64.b64encode(bytes(values)*(576//len(values))).decode()}


class OpticsTest(unittest.TestCase):
    def setUp(self):
        fixture=test_dashboard14.DashboardTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.c=fixture.c
        for sql in optics.SCHEMA.strip().split(";"):
            if sql.strip():
                self.c.execute(sql)
        fixture.observe([dict(fixture.post("88","授权视频"),duration_seconds=8),
                         dict(fixture.post("89","非视频"),content_type="image")],fixture.at)
        videos=optics.read(self.c,"motion",{},"viewer")["videos"]
        self.assertEqual([v["title"] for v in videos],["授权视频"])
        self.data=dict(action="measure",content_id=videos[0]["id"],source="授权凭证 AB001",
                       frames=[sample(0,[0]),sample(250,[0,200]),sample(500,[100])])

    def test_measured_motion_and_light_share_one_immutable_report(self):
        result=optics.write(self.c,"motion",self.data,"editor")
        self.assertTrue(result["inserted"])
        retry=optics.write(self.c,"lighting",dict(self.data,source="修改说明"),"admin")
        self.assertEqual(retry,dict(id=result["id"],inserted=False))
        motion,=optics.read(self.c,"motion",{"q":"授权"},"viewer")["items"]
        self.assertEqual([x["value"] for x in motion["timeline"]],[100,100])
        self.assertIsNone(motion["source"])
        self.assertNotIn("AB001",json.dumps(motion))
        light,=optics.read(self.c,"lighting",{},"editor")["items"]
        self.assertEqual(light["source"],self.data["source"])
        self.assertEqual([x["value"] for x in light["timeline"]],[0,100,100])
        self.assertEqual(light["metrics"][-1]["value"],33.33)
        self.assertEqual(light["id"],motion["id"])
        self.assertEqual(optics.read(self.c,"motion",{"q":"无关"},"admin")["total"],0)
        self.assertNotIn(self.data["frames"][1]["gray"],str(tuple(self.c.execute("SELECT * FROM ops_optics").fetchone())))

    def test_refuse_invalid_sources_and_samples(self):
        with self.assertRaises(PermissionError):
            optics.write(self.c,"motion",self.data,"viewer")
        for change in [{"source":" "},{"content_id":"unknown"},{"action":"play"},{"file":"file:///tmp"}]:
            with self.assertRaises(ValueError):
                optics.write(self.c,"motion",dict(self.data,**change),"editor")
        first=sample(100,[0])
        for frames in [[first],[first]*121,[first,first],[first,sample(119,[255])],
                       [first,sample(5101,[0])],[first,sample(False,[0])],[sample(8000,[0]),sample(8250,[0])],
                       [first,{"ms":200,"gray":"!"*768}],[first,{"ms":200,"gray":"AAA="}]]:
            with self.assertRaises(ValueError):
                optics.write(self.c,"motion",dict(self.data,frames=frames),"editor")
        self.assertEqual(self.c.execute("SELECT count(*) FROM ops_optics").fetchone()[0],0)
