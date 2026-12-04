"""Exercise the gateway and the device simulator on MQTT 3.1.1 TCP connections."""

import json
import os
import socket
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep, time_ns
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from ai.humidity import HumidityModel
from ai.sensors import SensorAnalysis
from gateway.bridge import BrokerSettings
from gateway.events import EventHistory
from gateway.web import DEFAULT_AI_MODEL, DashboardServer, LocalDashboard
from tests.coreiot.test_mqtt_loopback import read_packet, send_packet, take_field, wire_field


DEVICE = "classroom-01-sim"
LOCAL = f"classroom/{DEVICE}/"
RPC_REQUEST = "v1/devices/me/rpc/request/"
RPC_RESPONSE = "v1/devices/me/rpc/response/"
CLOUD_TELEMETRY = "v1/devices/me/telemetry"


class GatewayLoopbackTests(unittest.TestCase):
    def broker(self):
        listener = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(listener.close)
        listener.settimeout(8)
        return listener

    def launch(self, arguments, **environment):
        process = subprocess.Popen(
            [sys.executable, "-B", *arguments], env={**os.environ, **environment},
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )

        def finish():
            exited = process.poll() is not None
            if not exited:
                process.terminate()
            output, _ = process.communicate(timeout=5)
            if exited:
                self.fail(f"{arguments} exited unexpectedly ({process.returncode}):\n{output}")

        self.addCleanup(finish)
        return process

    def connect(self, broker, topics, *, username=None):
        connection, _ = broker.accept()
        self.addCleanup(connection.close)
        connection.settimeout(7)
        header, body = read_packet(connection)
        self.assertEqual(header, 0x10)
        self.assertEqual(body[:7], b"\x00\x04MQTT\x04")
        client_id, credentials = take_field(body[10:])
        if username is not None:
            self.assertEqual(take_field(credentials), (username.encode(), b""))
        send_packet(connection, 0x20, b"\x00\x00")
        header, body = read_packet(connection)
        self.assertEqual(header, 0x82)
        self.assertEqual(body[2:], b"".join(wire_field(topic) + b"\x01" for topic in topics))
        send_packet(connection, 0x90, body[:2] + b"\x01" * len(topics))
        return connection, client_id

    def publish(self, connection, topic, body, *, retained=False):
        send_packet(connection, 0x32 | retained, wire_field(topic) + b"\x00\x01" + json.dumps(body).encode())

    def receive(self, connection):
        while True:
            header, body = read_packet(connection)
            if header != 0x40:  # The client can ACK our inbound publications separately.
                break
        self.assertEqual(header, 0x32)
        topic, remaining = take_field(body)
        send_packet(connection, 0x40, remaining[:2])
        return topic.decode(), json.loads(remaining[2:])

    def assert_timed_command(self, command, method, value, source):
        expires_at = command["expiresAt"]
        self.assertIs(type(expires_at), int)
        now = time_ns() // 1_000_000
        self.assertLess(now, expires_at)
        self.assertLessEqual(expires_at, now + 3500)
        self.assertEqual(command, {
            "id": command["id"], "method": method, "value": value, "source": source, "expiresAt": expires_at,
        })

    def start_gateway(self, *options):
        local = self.broker()
        cloud = self.broker()
        self.launch(
            ["-m", "gateway.bridge", *options], COREIOT_DEVICE_ID=DEVICE,
            COREIOT_MQTT_URL=f"mqtt://127.0.0.1:{cloud.getsockname()[1]}", COREIOT_DEVICE_TOKEN="gateway-test-token",
            COREIOT_MQTT_CA_FILE="", GATEWAY_MQTT_HOST="127.0.0.1", GATEWAY_MQTT_PORT=str(local.getsockname()[1]),
            GATEWAY_MQTT_USERNAME="", GATEWAY_MQTT_PASSWORD="",
        )
        local_peer, _ = self.connect(local, (LOCAL + "telemetry", LOCAL + "ack"))
        cloud_peer, client_id = self.connect(cloud, (RPC_REQUEST + "+",), username="gateway-test-token")
        return local_peer, cloud_peer, cloud, client_id

    def test_minimal_telemetry_led_round_trip_and_timeout(self):
        local, cloud, _, _ = self.start_gateway()
        sample = {"deviceId": DEVICE, "humidity": 65, "lamp": False, "fwVersion": "1.0.0", "ts": None}
        earliest_ms = time_ns() // 1_000_000
        self.publish(local, LOCAL + "telemetry", sample)
        topic, telemetry = self.receive(cloud)
        self.assertEqual(topic, CLOUD_TELEMETRY)
        self.assertGreaterEqual(telemetry["ts"], earliest_ms)
        self.assertEqual(telemetry["values"], {key: value for key, value in sample.items() if key != "ts"})

        for request, state in (("on", True), ("off", False)):
            rpc = {"method": "setLamp", "params": state}
            self.publish(cloud, RPC_REQUEST + "retained", rpc, retained=True)
            self.publish(cloud, RPC_REQUEST + request, rpc)
            topic, command = self.receive(local)
            self.assertEqual(topic, LOCAL + "cmd")
            self.assert_timed_command(command, "setLamp", state, "coreiot")
            self.publish(cloud, RPC_REQUEST + request, rpc)
            ack = {"id": command["id"], "ok": True, "actualState": state, "ts": None}
            self.publish(local, LOCAL + "ack", {**ack, "id": "unrelated"})
            self.publish(local, LOCAL + "ack", ack)
            self.assertEqual(self.receive(cloud), (RPC_RESPONSE + request, ack))
            self.publish(local, LOCAL + "telemetry", {**sample, "lamp": state})
            topic, telemetry = self.receive(cloud)
            self.assertEqual(topic, CLOUD_TELEMETRY)
            self.assertIs(telemetry["values"]["lamp"], state)
            self.publish(cloud, RPC_REQUEST + request, rpc)
            self.assertEqual(self.receive(cloud), (RPC_RESPONSE + request, ack))

        self.publish(cloud, RPC_REQUEST + "invalid", {"method": "setFan", "params": True})
        topic, rejection = self.receive(cloud)
        self.assertEqual(topic, RPC_RESPONSE + "invalid")
        self.assertEqual(rejection["error"], "unsupported_method")
        self.publish(cloud, RPC_REQUEST + "missing", {"method": "setLamp", "params": True})
        _, command = self.receive(local)
        topic, timeout = self.receive(cloud)
        self.assertEqual(topic, RPC_RESPONSE + "missing")
        self.assertEqual((timeout["id"], timeout["error"]), (command["id"], "device_timeout"))

    def test_gateway_publishes_ai_event_after_six_fresh_samples(self):
        local, cloud, _, _ = self.start_gateway("--ai-model", "ai/humidity_model.json")
        sample = {"deviceId": DEVICE, "lamp": False, "fwVersion": "1.0.0"}
        start_ms = time_ns() // 1_000_000

        def forward(humidity, offset_ms):
            self.publish(local, LOCAL + "telemetry", {**sample, "humidity": humidity, "ts": start_ms + offset_ms})
            topic, telemetry = self.receive(cloud)
            self.assertEqual(topic, CLOUD_TELEMETRY)
            return telemetry["values"]

        self.assertNotIn("aiEvent", forward(70, 0))
        self.assertNotIn("aiEvent", forward(70, 5_000))
        # A long interruption resets the window. A near-duplicate is still forwarded as telemetry.
        self.assertNotIn("aiEvent", forward(48, 25_000))
        self.assertNotIn("aiEvent", forward(48, 25_100))
        for index, humidity in enumerate((51, 54, 57, 60), start=1):
            self.assertNotIn("aiEvent", forward(humidity, 25_000 + index * 5_000))
        values = forward(63, 50_000)
        self.assertEqual(values["aiEvent"], "humidity_rising")
        self.assertEqual(values["aiModel"], "humidity-centroid-v1")
        self.assertEqual(values["humidity"], 63)

        self.assertNotIn("aiEvent", forward(None, 55_000))
        self.assertNotIn("aiEvent", forward(64, 60_000))

    def test_extended_ai_publishes_each_sensor_label_and_resets_missing_windows(self):
        local, cloud, _, _ = self.start_gateway("--extended", "--ai-model", "ai/humidity_model.json")
        start_ms = time_ns() // 1_000_000

        def forward(index, **overrides):
            sample = {
                "deviceId": DEVICE, "fwVersion": "1.0.0", "ts": start_ms + index * 5000,
                "humidity": 65, "temperature": 25 + index, "light": 850 - index * 100,
                "distance": 32, "motion": index % 2 == 0,
                **overrides,
            }
            self.publish(local, LOCAL + "telemetry", sample)
            topic, telemetry = self.receive(cloud)
            self.assertEqual(topic, CLOUD_TELEMETRY)
            return telemetry["values"]

        expected = {
            "aiEvent": "stable",
            "aiTemperatureEvent": "rising",
            "aiLightEvent": "falling",
            "aiDistanceEvent": "stable",
            "aiSensorModel": "scaled-centroid-v1",
            "pirActivity": "intermittent_motion",
        }
        for index in range(5):
            self.assertFalse(expected.keys() & forward(index).keys())
        result = forward(5)
        self.assertEqual({key: result[key] for key in expected}, expected)

        missing = forward(6, light=None, motion=None)
        self.assertNotIn("aiLightEvent", missing)
        self.assertNotIn("pirActivity", missing)
        self.assertEqual(missing["aiTemperatureEvent"], "rising")
        self.assertEqual(missing["aiDistanceEvent"], "stable")
        recovered = forward(7, light=100, motion=False)
        self.assertNotIn("aiLightEvent", recovered)
        self.assertNotIn("pirActivity", recovered)

    def test_extended_bridge_forwards_available_sensors_and_routes_door(self):
        local, cloud, _, _ = self.start_gateway("--extended")
        sample = {
            "deviceId": DEVICE, "ts": None, "temperature": 25, "humidity": None,
            "light": 320, "motion": False, "distance": 42, "door": False, "fwVersion": "1.0.0",
        }
        self.publish(local, LOCAL + "telemetry", sample)
        topic, forwarded = self.receive(cloud)
        self.assertEqual(topic, CLOUD_TELEMETRY)
        self.assertEqual(forwarded["values"], {key: value for key, value in sample.items() if value is not None})

        self.publish(cloud, RPC_REQUEST + "open", {"method": "setDoor", "params": True})
        topic, command = self.receive(local)
        self.assertEqual(topic, LOCAL + "cmd")
        self.assert_timed_command(command, "setDoor", True, "coreiot")
        ack = {"id": command["id"], "ok": True, "actualState": True, "ts": None}
        self.publish(local, LOCAL + "ack", ack)
        self.assertEqual(self.receive(cloud), (RPC_RESPONSE + "open", ack))

    def test_cloud_reconnect_drops_previous_session_mappings(self):
        local, cloud, listener, client_id = self.start_gateway()
        rpc = {"method": "setLamp", "params": True}
        self.publish(cloud, RPC_REQUEST + "1", rpc)
        _, old_command = self.receive(local)
        cloud.shutdown(socket.SHUT_RDWR)
        cloud.close()

        cloud, new_client_id = self.connect(listener, (RPC_REQUEST + "+",), username="gateway-test-token")
        self.assertNotEqual(client_id, new_client_id)
        self.publish(cloud, RPC_REQUEST + "1", rpc)
        _, new_command = self.receive(local)
        self.assertNotEqual(old_command["id"], new_command["id"])
        ack = {"ok": True, "actualState": True, "ts": None}
        self.publish(local, LOCAL + "ack", {**ack, "id": old_command["id"]})
        self.publish(local, LOCAL + "ack", {**ack, "id": new_command["id"]})
        self.assertEqual(self.receive(cloud), (RPC_RESPONSE + "1", {**ack, "id": new_command["id"]}))

    def test_minimal_device_simulator_publishes_new_lamp_state(self):
        broker = self.broker()
        self.launch(
            ["gateway/simulator.py", "--minimal", "--device-id", DEVICE, "--port", str(broker.getsockname()[1])],
            GATEWAY_MQTT_USERNAME="", GATEWAY_MQTT_PASSWORD="",
        )
        device, _ = self.connect(broker, (LOCAL + "cmd",))
        topic, sample = self.receive(device)
        self.assertEqual(topic, LOCAL + "telemetry")
        self.assertEqual(sample, {"deviceId": DEVICE, "ts": None, "humidity": 65, "lamp": False, "fwVersion": "1.0.0"})
        self.publish(device, LOCAL + "cmd", {"id": "lamp-on", "method": "setLamp", "value": True})
        self.assertEqual(self.receive(device), (LOCAL + "ack", {"id": "lamp-on", "ok": True, "actualState": True, "ts": None}))
        self.assertEqual(self.receive(device), (LOCAL + "telemetry", {**sample, "lamp": True}))

    def test_web_reads_hardware_telemetry_and_waits_for_matching_ack(self):
        broker = self.broker()
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        events_db = Path(directory.name) / "events.sqlite3"
        process = self.launch(
            ["-m", "gateway.web", "--port", "0", "--events-db", str(events_db)], GATEWAY_MQTT_HOST="127.0.0.1",
            GATEWAY_MQTT_PORT=str(broker.getsockname()[1]), GATEWAY_MQTT_USERNAME="", GATEWAY_MQTT_PASSWORD="",
            GATEWAY_COREIOT_DEVICE_ID=DEVICE,
        )
        startup = process.stdout.readline().strip()
        self.assertTrue(startup.startswith("Dashboard: http://127.0.0.1:"), startup)
        url = startup.removeprefix("Dashboard: ")
        peer, _ = self.connect(broker, (LOCAL + "telemetry", LOCAL + "ack"))
        with urlopen(url, timeout=5) as response:
            page = response.read()
            self.assertIn(b'<html lang="en">', page)
            self.assertIn(b'fetch("/sensors"', page)
            self.assertNotIn(b'data-field="fan"', page)

        def request(path, value=None):
            data = json.dumps({"value": value}).encode() if value is not None else None
            request = Request(url + path, data=data, headers={"Content-Type": "application/json"})
            try:
                with urlopen(request, timeout=6) as response:
                    return response.status, json.load(response)
            except HTTPError as error:
                with error:
                    return error.code, json.load(error)

        def wait_for_lamp(expected):
            deadline = monotonic() + 4
            while monotonic() < deadline:
                status, body = request("/sensors")
                if body["lamp"] is expected:
                    self.assertEqual(status, 200)
                    return body
                sleep(0.05)
            self.fail(f"Dashboard did not show lamp={expected}")

        status, body = request("/led", True)
        self.assertEqual((status, body["error"]), (503, "device_telemetry_stale"))

        sample = {
            "deviceId": DEVICE, "ts": None, "humidity": 65, "lamp": False, "fwVersion": "1.0.0",
            "light": 0, "motion": False, "distance": 42, "door": False, "doorAuto": True, "mockMode": False,
            "fan": False,
        }
        self.publish(peer, LOCAL + "telemetry", sample)
        readings = wait_for_lamp(False)
        self.assertEqual(readings["humidity"], 65)
        self.assertIsNone(readings["temperature"])
        self.assertEqual(readings["light"], 0)
        self.assertIs(readings["motion"], False)
        self.assertEqual(readings["distance"], 42)
        self.assertIs(readings["door"], False)
        self.assertIs(readings["doorAuto"], True)
        self.assertIs(readings["mockMode"], False)
        self.assertEqual(readings["fwVersion"], "1.0.0")
        self.assertTrue(readings["deviceOnline"])
        self.assertEqual(readings["events"], [])
        self.assertIsNotNone(readings["receivedAt"])
        self.assertEqual(request("/led", 1), (400, {"error": "invalid_value"}))
        self.assertNotIn("fan", readings)
        self.assertNotIn("confirmedFan", readings)
        self.assertEqual(request("/fan", True), (404, {"error": "not_found"}))

        with ThreadPoolExecutor() as executor:
            result = executor.submit(request, "/led", True)
            topic, command = self.receive(peer)
            self.assertEqual(topic, LOCAL + "cmd")
            self.assert_timed_command(command, "setLamp", True, "gateway")
            ack = {"id": command["id"], "ok": True, "actualState": True, "ts": None}
            self.publish(peer, LOCAL + "ack", {**ack, "id": "different-command"})
            self.publish(peer, LOCAL + "ack", ack)
            self.assertEqual(result.result(timeout=6), (200, ack))
            readings = request("/sensors")[1]
            self.assertIs(readings["lamp"], False)
            self.assertIs(readings["confirmedLamp"], True)

            self.publish(peer, LOCAL + "telemetry", {**sample, "lamp": True})
            self.assertIsNone(wait_for_lamp(True)["confirmedLamp"])
            result = executor.submit(request, "/led", False)
            _, command = self.receive(peer)
            status, timeout = result.result(timeout=6)
            self.assertEqual(status, 504)
            self.assertEqual((timeout["id"], timeout["error"]), (command["id"], "device_timeout"))
            self.assertIsNone(request("/sensors")[1]["confirmedLamp"])

            for state in (True, False):
                result = executor.submit(request, "/door", state)
                topic, command = self.receive(peer)
                self.assertEqual(topic, LOCAL + "cmd")
                self.assert_timed_command(command, "setDoor", state, "gateway")
                ack = {"id": command["id"], "ok": True, "actualState": state, "ts": None}
                self.publish(peer, LOCAL + "ack", ack)
                self.assertEqual(result.result(timeout=6), (200, ack))
                readings = request("/sensors")[1]
                self.assertIs(readings["door"], not state)
                self.assertIs(readings["confirmedDoor"], state)
                self.assertIs(readings["confirmedDoorAuto"], False)
                self.assertIsNone(readings["confirmedLamp"])
                self.publish(peer, LOCAL + "telemetry", {**sample, "lamp": True, "door": state, "doorAuto": False})
                deadline = monotonic() + 4
                while request("/sensors")[1]["door"] is not state:
                    self.assertLess(monotonic(), deadline, "Servo telemetry did not arrive")
                    sleep(0.05)
                self.assertIsNone(request("/sensors")[1]["confirmedDoor"])

            result = executor.submit(request, "/door-auto", True)
            topic, command = self.receive(peer)
            self.assertEqual(topic, LOCAL + "cmd")
            self.assert_timed_command(command, "setDoorAuto", True, "gateway")
            ack = {"id": command["id"], "ok": True, "actualState": True, "ts": None}
            self.publish(peer, LOCAL + "ack", ack)
            self.assertEqual(result.result(timeout=6), (200, ack))
            self.assertIs(request("/sensors")[1]["confirmedDoorAuto"], True)
            for _ in range(2):
                self.publish(peer, LOCAL + "telemetry", {**sample, "lamp": True, "motion": True})
            deadline = monotonic() + 4
            while not (readings := request("/sensors")[1])["motion"]:
                self.assertLess(monotonic(), deadline)
                sleep(0.05)
            self.assertIsNone(readings["confirmedDoorAuto"])
            events = [(event["field"], event["state"]) for event in readings["events"]]
            self.assertIn(("doorAuto", True), events)
            self.assertIn(("door", False), events)
            self.assertEqual(events.count(("motion", True)), 1)

    def test_events_persist_and_are_filtered_by_device(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "events.sqlite3"
            original = EventHistory(path, DEVICE)
            try:
                original.observe({"motion": False, "lamp": False}, 1)
                original.observe({"motion": None, "lamp": True}, 2)
                original.observe({"motion": True, "lamp": True}, 3)
                original.observe({"motion": True}, 4)
                with original.db:
                    original.db.execute(
                        "INSERT INTO events (device, timestamp, field, state) VALUES (?, ?, ?, ?)",
                        (DEVICE, 5, "fan", True),
                    )
            finally:
                original.close()
            reopened = EventHistory(path, DEVICE)
            other = EventHistory(path, "other-device")
            try:
                self.assertEqual(reopened.recent(), [
                    {"timestamp": 3, "field": "motion", "state": True},
                    {"timestamp": 2, "field": "lamp", "state": True},
                ])
                self.assertEqual(other.recent(), [])
            finally:
                reopened.close()
                other.close()

    def test_web_keeps_analysis_between_fresh_windows(self):
        analysis = SensorAnalysis(HumidityModel.load(DEFAULT_AI_MODEL), extended=True, keep_latest=True)
        dashboard = LocalDashboard(DEVICE, BrokerSettings("127.0.0.1", 1883), analysis=analysis)
        sample = {
            "deviceId": DEVICE, "fwVersion": "1.0.0", "humidity": 65,
            "temperature": 25, "light": 420, "distance": 42, "motion": False,
        }
        start_ms = time_ns() // 1_000_000
        for index in range(6):
            dashboard.update_readings({**sample, "ts": start_ms + index * 5000})
        self.assertTrue(dashboard.sensors()["analysisEnabled"])
        self.assertEqual(dashboard.sensors()["aiLightEvent"], "stable")
        self.assertEqual(dashboard.sensors()["pirActivity"], "no_motion")

        dashboard.update_readings({**sample, "ts": start_ms + 25_100, "light": 2000})
        self.assertEqual(dashboard.sensors()["aiLightEvent"], "stable")
        dashboard.update_readings({**sample, "ts": start_ms + 30_000, "light": None})
        self.assertIsNone(dashboard.sensors()["aiLightEvent"])
        self.assertEqual(dashboard.sensors()["aiTemperatureEvent"], "stable")

    def test_web_port_has_one_listener(self):
        dashboard = LocalDashboard(DEVICE, BrokerSettings("127.0.0.1", 1883))
        with DashboardServer(0, dashboard) as server, socket.socket() as second:
            second.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            with self.assertRaises(OSError):
                second.bind(server.server_address)


if __name__ == "__main__":
    unittest.main()
