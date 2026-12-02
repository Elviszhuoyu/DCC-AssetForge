from email.parser import BytesHeaderParser
from io import BytesIO
import json
from pathlib import Path
from queue import Queue
from threading import Event, Thread
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from asset_forge.unreal.web_workbench_host import WORKBENCH_DIRECTORY, _WorkbenchHost, _WorkbenchRequest


class WebWorkbenchHostTest(unittest.TestCase):
    def setUp(self):
        resources = Path(__file__).resolve().parents[1] / "Plugins" / "AssetForge" / WORKBENCH_DIRECTORY
        self.host = _WorkbenchHost.__new__(_WorkbenchHost)
        self.host.ue = Mock()
        self.host.resource_dir = resources
        self.host.authority = "127.0.0.1:43210"
        self.host.origin = "http://" + self.host.authority
        self.host.token = "test-session-token"
        self.host.requests = Queue()
        self.host.bind_elapsed = 0

    def request(self, path, method="GET", headers=None, payload=None):
        body = payload or b""
        headers = {"Host": self.host.authority, "Content-Length": str(len(body)), **(headers or {})}
        wire = ["{} {} HTTP/1.0".format(method, path)]
        wire.extend("{}: {}".format(key, value) for key, value in headers.items())
        request = "\r\n".join(wire).encode("ascii") + b"\r\n\r\n" + body
        connection = Mock()
        connection.makefile.return_value = BytesIO(request)
        response = BytesIO()
        connection.sendall.side_effect = response.write
        _WorkbenchRequest(connection, ("127.0.0.1", 12345), SimpleNamespace(workbench=self.host))
        head, data = response.getvalue().split(b"\r\n\r\n", 1)
        status, raw_headers = head.split(b"\r\n", 1)
        return int(status.split()[1]), BytesHeaderParser().parsebytes(raw_headers), data

    def test_local_page_uses_restricted_fixed_routes(self):
        status, headers, body = self.request("/")
        self.assertEqual(status, 200)
        self.assertIn(b"DCC AssetForge", body)
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertNotIn(self.host.token.encode("ascii"), body)
        self.assertEqual(self.request("/../../README.md")[0], 404)
        icon_status, icon_headers, icon_body = self.request("/assetforge.png")
        self.assertEqual(icon_status, 200)
        self.assertEqual(icon_headers["Content-Type"], "image/png")
        self.assertTrue(icon_body.startswith(b"\x89PNG\r\n\x1a\n"))

    def test_ui_meta_and_open_url_allowlist(self):
        from asset_forge.unreal import web_workbench

        meta_resp = web_workbench.dispatch("ui.meta", {}, unreal_module=None)
        self.assertIn("meta", meta_resp)
        self.assertTrue(meta_resp["meta"]["version"])
        bad_url = web_workbench.dispatch("ui.open_url", {"target": "https://evil.invalid"}, unreal_module=None)
        self.assertFalse(bad_url["ok"])

    def test_missing_session_and_external_origin_do_not_reach_ue(self):
        self.assertEqual(self.request("/api/state")[0], 403)
        headers = {"X-AssetForge-Token": self.host.token, "Origin": "https://other.invalid",
                   "Content-Type": "application/json"}
        response = self.request("/api/action", "POST", headers, b'{"action":"state"}')
        self.assertEqual(response[0], 403)
        self.assertTrue(self.host.requests.empty())

    def test_authorized_action_is_only_handled_on_slate_tick(self):
        headers = {"X-AssetForge-Token": self.host.token, "Origin": self.host.origin,
                   "Content-Type": "application/json"}
        queued = Event()
        put_nowait = self.host.requests.put_nowait
        response = []

        def put(item):
            put_nowait(item)
            queued.set()

        def post():
            response.append(self.request("/api/action", "POST", headers, b'{"action":"disk.clear"}'))

        self.host.requests.put_nowait = put
        worker = Thread(target=post)
        worker.start()
        self.addCleanup(worker.join, 3)
        # Installer tests can replace the imported package; patch the instance's dispatch binding.
        dispatch = Mock(return_value={"disk": {}})
        with patch.dict(self.host.on_tick.__func__.__globals__, {"_dispatch": dispatch}):
            self.assertTrue(queued.wait(2))
            dispatch.assert_not_called()
            self.host.on_tick(0)
            dispatch.assert_called_once_with("disk.clear", {}, self.host.ue)
        worker.join(2)
        self.assertEqual((response[0][0], json.loads(response[0][2])), (200, {"disk": {}}))

    def test_ui_prefs_and_minimize_actions(self):
        import tempfile
        from types import SimpleNamespace
        from asset_forge.unreal import web_workbench

        with tempfile.TemporaryDirectory() as tmp:
            saved_dir = Path(tmp) / "Saved"
            saved_dir.mkdir(exist_ok=True)
            fake_ue = SimpleNamespace(
                Paths=SimpleNamespace(
                    project_saved_dir=lambda: str(saved_dir),
                    convert_relative_path_to_full=lambda p: p,
                )
            )
            self.assertTrue(web_workbench.should_auto_minimize_on_lookdev(fake_ue))
            res = web_workbench.dispatch("ui.set_prefs", {"lookdev_auto_minimize": False}, unreal_module=fake_ue)
            self.assertTrue(res["ok"])
            self.assertFalse(res["meta"]["prefs"]["lookdev_auto_minimize"])
            self.assertFalse(web_workbench.should_auto_minimize_on_lookdev(fake_ue))

            with patch("asset_forge.unreal.web_workbench_host.minimize_floating_workbench", return_value=True) as mock_min:
                min_res = web_workbench.dispatch("ui.minimize", {}, unreal_module=fake_ue)
                mock_min.assert_called_once()
            self.assertTrue(min_res["ok"])
            self.assertTrue(min_res["minimized"])


if __name__ == "__main__":
    unittest.main()
