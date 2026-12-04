"""Verify that the PC dashboard reads CoreIOT telemetry without device writes."""

import json
import unittest
from io import BytesIO
from threading import Thread
from time import time_ns
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, urlopen

from gateway.coreiot_dashboard import CoreIotDashboard
from gateway.web import DISPLAY_FIELDS, DashboardServer


class CoreIotDashboardTests(unittest.TestCase):
    def setUp(self):
        self.uuid = "013fbbb1-5f00-4caa-a44e-99384f40e255"
        self.dashboard = CoreIotDashboard("classroom-01", {
            "COREIOT_DEVICE_UUID": self.uuid,
            "COREIOT_REST_AUTH": "Bearer test-session",
        }, DISPLAY_FIELDS)

    def test_dashboard_reads_device_telemetry_and_disables_commands(self):
        timestamp = time_ns() // 1_000_000
        values = {
            "humidity": "65.4", "light": "0", "motion": "false", "door": "true", "fwVersion": "1.2.0",
            "aiEvent": "stable", "aiLightEvent": "falling", "aiDistanceEvent": "rising", "pirActivity": "no_motion",
        }
        body = {key: [{"value": value, "ts": timestamp}] for key, value in values.items()}
        body["aiLightEvent"][0]["ts"] = timestamp - 20_000
        with (
            patch("gateway.coreiot_dashboard.urlopen", return_value=BytesIO(json.dumps(body).encode())) as upstream,
            DashboardServer(0, self.dashboard) as server,
        ):
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            root = f"http://127.0.0.1:{server.server_port}"
            try:
                with urlopen(root + "/sensors", timeout=4) as response:
                    payload = json.load(response)
                self.assertEqual(payload["source"], "coreiot")
                self.assertTrue(payload["connected"])
                self.assertFalse(payload["controlsEnabled"])
                self.assertEqual(payload["receivedAt"], timestamp)
                self.assertEqual(payload["humidity"], 65.4)
                self.assertEqual(payload["light"], 0)
                self.assertIs(payload["motion"], False)
                self.assertIs(payload["door"], True)
                self.assertEqual(payload["fwVersion"], "1.2.0")
                self.assertIsNone(payload["distance"])
                self.assertEqual(payload["aiEvent"], "stable")
                self.assertEqual(payload["pirActivity"], "no_motion")
                self.assertIsNone(payload["aiLightEvent"])
                self.assertIsNone(payload["aiDistanceEvent"])
                self.assertNotIn("test-session", json.dumps(payload))

                command = Request(root + "/door", data=b'{"value":false}', headers={"Content-Type": "application/json"})
                with self.assertRaises(HTTPError) as rejected:
                    urlopen(command, timeout=4)
                with rejected.exception as response:
                    self.assertEqual(response.code, 403)
                    self.assertEqual(json.load(response)["error"], "read_only")
            finally:
                server.shutdown()
                worker.join(timeout=4)

            upstream.assert_called_once()
            query = upstream.call_args.args[0]
            parts = urlsplit(query.full_url)
            self.assertEqual(query.get_method(), "GET")
            self.assertEqual(parts.path, f"/api/plugins/telemetry/DEVICE/{self.uuid}/values/timeseries")
            self.assertEqual(parse_qs(parts.query)["keys"], [",".join(DISPLAY_FIELDS)])
            self.assertEqual(query.unredirected_hdrs["X-authorization"], "Bearer test-session")

    def test_expired_coreiot_session_is_reported(self):
        with patch("gateway.coreiot_dashboard.urlopen", side_effect=HTTPError("https://example.test", 401, "", {}, BytesIO())):
            payload = self.dashboard.sensors()
        self.assertFalse(payload["connected"])
        self.assertEqual(payload["connectionError"], "unauthorized")
        self.assertIsNone(payload["receivedAt"])
