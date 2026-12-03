import tempfile
import unittest
from pathlib import Path

from intelligence import jobs, hotspots
from intelligence.store import Store, stamp


class ClassifierGateTests(unittest.TestCase):
    def test_a_changed_to_e_after_approval_stops_before_model_or_cost(self):
        with tempfile.TemporaryDirectory() as root:
            store = Store(Path(root) / "test.sqlite")
            vid = "BV1fmKc6DEWk"
            url = "https://www.bilibili.com/video/" + vid + "/"
            start = stamp() - 30
            def observed(title, at):
                payload = {"platform":"bilibili", "source_url":url, "provenance":"隔离测试",
                           "records":[{"bvid":vid,"title":title}], "observed_at":at}
                with store.tx() as c:
                    task = jobs.create(c,"import",payload)
                self.assertEqual(jobs.run_one(store),task)
            observed("Codex 零基础编程教程",start)
            with store.tx() as c:
                cid = c.execute("select id from raw_content").fetchone()[0]
                inputs = {"content_id":cid,"input_version":"1","business_id":"test"}
                task = jobs.create(c,"script",inputs,due=stamp()+600)
                jobs.review(c, task, True)
            observed("足球联赛公布比分",start+10)
            with store.tx() as c:
                self.assertEqual(hotspots.for_content(c,cid)["category"],"E")
                with self.assertRaises(ValueError):
                    jobs.creation_pipeline(c,dict(inputs,input_version="2"))
                c.execute("update tasks set due=? where id=?",(stamp(),task))
            def bill(prompt):
                self.fail("准入改变后的任务不应发起模型请求")
            self.assertEqual(jobs.run_one(store,generate=bill),task)
            with store.connect() as c:
                self.assertEqual(c.execute("select state from tasks where id=?",(task,)).fetchone()[0],"blocked")
                self.assertEqual(c.execute("select count(*) from cost_ledger").fetchone()[0],0)
