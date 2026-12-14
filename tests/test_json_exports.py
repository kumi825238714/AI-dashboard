import http.client
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from intelligence import json_exports
from intelligence.service import LocalServer, load_keys
from intelligence.store import Store


class JsonExportsTest(unittest.TestCase):
    def test_default_export_dir_is_desktop_json_downloads(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop(json_exports.ENV_EXPORT_DIR, None)
            self.assertEqual(
                json_exports.export_dir(),
                (Path.home() / "Desktop" / "json下载").resolve(),
            )

    def test_sanitize_filename_rejects_traversal_and_normalizes(self):
        self.assertEqual(json_exports.sanitize_filename("热点数据-overview.json"), "热点数据-overview.json")
        self.assertEqual(json_exports.sanitize_filename("热点数据-overview"), "热点数据-overview.json")
        for bad in ("", "   ", "../evil.json", "sub/file.json", "sub\\file.json", "..json", 123):
            with self.assertRaises(ValueError):
                json_exports.sanitize_filename(bad)

    def test_save_creates_directory_and_avoids_overwriting(self):
        with tempfile.TemporaryDirectory() as tmp:
            target_dir = Path(tmp) / "json下载"
            with patch.dict(os.environ, {json_exports.ENV_EXPORT_DIR: str(target_dir)}):
                first = json_exports.save({"filename": "热点数据-overview.json", "payload": {"items": [1]}})
                second = json_exports.save({"filename": "热点数据-overview.json", "payload": {"items": [2]}})
            self.assertTrue(first["saved"])
            self.assertEqual(first["filename"], "热点数据-overview.json")
            self.assertEqual(second["filename"], "热点数据-overview (1).json")
            self.assertEqual(json.loads(Path(first["path"]).read_text(encoding="utf-8")), {"items": [1]})
            self.assertEqual(json.loads(Path(second["path"]).read_text(encoding="utf-8")), {"items": [2]})

    def test_http_endpoint_saves_json_and_audits(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            export_root = root / "json下载"
            store = Store(root / "test.sqlite")
            keys = load_keys(root / "access.json")
            server = LocalServer(("127.0.0.1", 0), store, keys, local_role="admin")
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with patch.dict(os.environ, {json_exports.ENV_EXPORT_DIR: str(export_root)}):
                    conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                    body = json.dumps({
                        "filename": "热点数据-overview.json",
                        "payload": {"view": "overview", "items": [{"id": "ev-1"}]},
                    })
                    conn.request(
                        "POST",
                        "/api/exports/json",
                        body=body,
                        headers={
                            "Content-Type": "application/json",
                            "X-Local-Dashboard": "view",
                            "Origin": f"http://127.0.0.1:{server.server_port}",
                        },
                    )
                    resp = conn.getresponse()
                    raw = resp.read()
                    conn.close()
                self.assertEqual(resp.status, 200, raw.decode("utf-8", "replace"))
                result = json.loads(raw)
                saved_path = Path(result["path"])
                self.assertEqual(saved_path.parent, export_root.resolve())
                self.assertEqual(saved_path.name, "热点数据-overview.json")
                self.assertEqual(
                    json.loads(saved_path.read_text(encoding="utf-8")),
                    {"view": "overview", "items": [{"id": "ev-1"}]},
                )
                with store.connect() as c:
                    audit = c.execute(
                        "SELECT action, resource FROM audit WHERE resource='/api/exports/json'"
                    ).fetchone()
                self.assertIsNotNone(audit)
                self.assertEqual(tuple(audit), ("POST", "/api/exports/json"))
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
