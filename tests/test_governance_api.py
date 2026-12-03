import json
import secrets
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from intelligence import jobs, service
from intelligence.store import Store


class GovernanceAPITests(unittest.TestCase):
    def test_admin_review_readonly_history_and_raw_dedup(self):
        with tempfile.TemporaryDirectory() as root:
            store = Store(Path(root) / "old-and-new.sqlite")
            url = "https://www.douyin.com/video/81"
            for at, count in (("2025-01-01T00:00:00Z", 20), ("2025-01-01T01:00:00Z", 30)):
                payload = {"platform": "douyin", "source_url": url, "observed_at": at,
                           "provenance": "隔离契约测试", "records": [
                               {"aweme_id":"81","desc":"Codex 自制历史数据","likes":count},
                               {"aweme_id":"82","desc":"独立测试来源","likes":5}]}
                with store.tx() as c:
                    task = jobs.create(c, "import", payload)
                    self.assertEqual(jobs.create(c, "import", payload), task)
                self.assertEqual(jobs.run_one(store), task)
            with store.connect() as c:
                ids = [row[0] for row in c.execute("select id from raw_content order by external_id")]
                self.assertEqual(len(ids), 2)
                self.assertEqual(c.execute("select count(*) from metric_snapshot").fetchone()[0], 4)
            keys = {r:secrets.token_hex() for r in service.ROLES}
            server = service.LocalServer(("127.0.0.1", 0), store, keys)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            def call(path, data=None, role="viewer"):
                req = Request(f"http://127.0.0.1:{server.server_port}/api/governance/"+path,
                              headers={"Authorization":"Bearer "+keys[role],"Content-Type":"application/json"},
                              data=json.dumps(data).encode() if data is not None else None)
                with urlopen(req) as resp:
                    return json.load(resp)
            try:
                h = call("content/"+ids[0]+"?at=1735693200")
                self.assertEqual(h["windows"]["1h"]["change"]["likes"], 10)
                self.assertIn("last_success_at", h["quality"])
                self.assertIn("version", h["percentile"])
                data={"action":"merge","left":ids[0],"right":ids[1]}
                with self.assertRaises(HTTPError) as denied:
                    call("events/decision",data,role="editor")
                self.assertEqual(denied.exception.code,403)
                call("events/decision",data,role="admin")
                self.assertEqual(len(call("events")["events"]),1)
                data["action"]="split"
                call("events/decision",data,role="admin")
                self.assertEqual(len(call("events")["events"]),2)
                self.assertEqual(len(call("records/content_item")),2)
            finally:
                server.shutdown()
                server.server_close()
