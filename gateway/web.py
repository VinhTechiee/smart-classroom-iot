"""Serve the classroom dashboard and route local commands over MQTT."""

import argparse
import json
import logging
import socket
import sqlite3
from contextlib import ExitStack, closing
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from time import monotonic, time_ns
from uuid import uuid4

from ai.humidity import HumidityModel
from ai.sensors import ANALYSIS_SOURCES, SensorAnalysis
from coreiot.simulator.__main__ import read_environment
from coreiot.simulator.gateway import Publication, cloud_telemetry, failure, json_object, valid_ack
from gateway.bridge import COMMAND_TIMEOUT, with_command_deadline
from gateway.coreiot_dashboard import CoreIotDashboard
from gateway.events import EventHistory
from gateway.mqtt_link import BrokerSettings, MqttLink, local_broker_settings


TELEMETRY_TIMEOUT = 15
COMMANDS = {"/led": "setLamp", "/door": "setDoor", "/door-auto": "setDoorAuto"}
LOCAL_ACTUATORS = {"setLamp": "lamp", "setDoor": "door", "setDoorAuto": "doorAuto"}
DISPLAY_FIELDS = (
    "temperature", "humidity", "light", "distance", "motion", "lamp", "door", "doorAuto",
    "fwVersion", "mockMode", *ANALYSIS_SOURCES,
)
DEFAULT_EVENTS_DB = Path(__file__).resolve().parents[1] / "build" / "gateway" / "events.sqlite3"
DEFAULT_AI_MODEL = Path(__file__).resolve().parents[1] / "ai" / "humidity_model.json"
LOGGER = logging.getLogger(__name__)


class LocalDashboard:
    """Keep the most recent reported readings and wait for one local ACK at a time."""

    def __init__(
        self, device_id: str, broker: BrokerSettings, events: EventHistory | None = None,
        analysis: SensorAnalysis | None = None,
    ):
        if not device_id.strip() or any(char in device_id for char in "/+#\0"):
            raise ValueError("Device ID must be a single MQTT topic segment")
        self.device_id = device_id
        self.telemetry_topic = f"classroom/{device_id}/telemetry"
        self.ack_topic = f"classroom/{device_id}/ack"
        self.command_topic = f"classroom/{device_id}/cmd"
        self.readings = {}
        self.received_at = None
        self.last_seen = None
        self.events = events
        self.analysis = analysis
        self.confirmed_states: dict[str, bool] = {}
        self.pending_command: Publication | None = None
        self.ack = None
        self.mqtt = MqttLink(
            "Local MQTT", broker, (self.telemetry_topic, self.ack_topic), self.on_message, self.on_disconnect,
        )

    def on_disconnect(self):
        self.last_seen = None
        self.confirmed_states.clear()

    def device_online(self) -> bool:
        return self.mqtt.ready and self.last_seen is not None and monotonic() - self.last_seen < TELEMETRY_TIMEOUT

    def on_message(self, message):
        if message.retain:
            return
        try:
            body = json_object(message.payload)
            if message.topic == self.telemetry_topic:
                self.update_readings(body)
            elif message.topic == self.ack_topic:
                self.receive_ack(body)
        except ValueError as exc:
            LOGGER.warning("Ignored %s: %s", message.topic, exc)
        except sqlite3.Error as exc:
            LOGGER.warning("Could not store dashboard events: %s", exc)

    def update_readings(self, body: dict):
        received_at = time_ns() // 1_000_000
        sample = cloud_telemetry(self.telemetry_topic, body, self.device_id, received_at, allow_missing=True)
        self.readings = sample.body["values"]
        if self.analysis is not None:
            self.readings.update(self.analysis.observe(self.readings, sample.body["ts"]))
        for field in ("doorAuto", "mockMode"):
            if type(body.get(field)) is bool:
                self.readings[field] = body[field]
        self.received_at = received_at
        self.last_seen = monotonic()

        # Fresh readings replace the temporary state shown after an ACK.
        for field in self.confirmed_states.keys() & self.readings.keys():
            self.confirmed_states.pop(field)
        if self.events is not None:
            self.events.observe(self.readings, received_at)

    def receive_ack(self, body: dict):
        if self.pending_command is None or self.ack is not None:
            return
        command = self.pending_command.body
        if body.get("id") != command["id"] or not valid_ack(body):
            return

        self.ack = body
        if not body["ok"] or body["actualState"] is not command["value"]:
            return
        field = LOCAL_ACTUATORS[command["method"]]
        self.confirmed_states[field] = body["actualState"]
        if field == "door" and "doorAuto" in self.readings:
            self.confirmed_states["doorAuto"] = False

    def sensors(self) -> dict:
        history = None
        if self.events is not None:
            try:
                history = self.events.recent()
            except sqlite3.Error as exc:
                LOGGER.warning("Could not read dashboard events: %s", exc)
        return {
            "deviceId": self.device_id,
            **{field: self.readings.get(field) for field in DISPLAY_FIELDS},
            "confirmedLamp": self.confirmed_states.get("lamp"),
            "confirmedDoor": self.confirmed_states.get("door"),
            "confirmedDoorAuto": self.confirmed_states.get("doorAuto"),
            "receivedAt": self.received_at,
            "brokerConnected": self.mqtt.ready,
            "deviceOnline": self.device_online(),
            "analysisEnabled": self.analysis is not None,
            "events": history,
        }

    def set_actuator(self, method: str, value: bool) -> tuple[HTTPStatus, dict]:
        command_id = f"web-{uuid4().hex}"
        actuator = LOCAL_ACTUATORS[method]
        if not self.mqtt.ready:
            return HTTPStatus.SERVICE_UNAVAILABLE, failure(command_id, "local_broker_unavailable")
        if not self.device_online():
            return HTTPStatus.SERVICE_UNAVAILABLE, failure(command_id, "device_telemetry_stale")
        if actuator not in self.readings:
            return HTTPStatus.CONFLICT, failure(command_id, "device_unavailable")
        command = with_command_deadline(Publication(self.command_topic, {
            "id": command_id, "method": method, "value": value, "source": "gateway",
        }))
        self.pending_command = command
        self.ack = None
        try:
            if not self.mqtt.publish(command):
                return HTTPStatus.SERVICE_UNAVAILABLE, failure(command_id, "local_broker_unavailable")

            deadline = monotonic() + COMMAND_TIMEOUT
            while self.mqtt.ready and self.ack is None and monotonic() < deadline:
                self.mqtt.pump()
            if self.ack is None:
                if not self.mqtt.ready:
                    return HTTPStatus.SERVICE_UNAVAILABLE, failure(command_id, "local_broker_unavailable")
                return HTTPStatus.GATEWAY_TIMEOUT, failure(command_id, "device_timeout")

            if not self.ack["ok"]:
                return HTTPStatus.BAD_GATEWAY, self.ack
            if self.ack["actualState"] is not value:
                return HTTPStatus.BAD_GATEWAY, {**self.ack, "ok": False, "error": "unexpected_state"}
            return HTTPStatus.OK, self.ack
        finally:
            self.pending_command = None
            self.ack = None


class DashboardHandler(BaseHTTPRequestHandler):
    """Route browser requests to the page, readings, or a board command."""

    timeout = 5

    def do_GET(self):
        if self.path == "/":
            self.handle_root()
        elif self.path == "/sensors":
            self.handle_sensors()
        else:
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})

    def do_POST(self):
        method = COMMANDS.get(self.path)
        if method is None:
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})
            return
        self.handle_command(method)

    def handle_root(self):
        self.send_body(HTTPStatus.OK, "text/html; charset=utf-8", self.server.page)

    def handle_sensors(self):
        self.send_json(HTTPStatus.OK, self.server.dashboard.sensors())

    def handle_command(self, method: str):
        if self.headers.get_content_type() != "application/json":
            self.send_json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "expected_json"})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 1 <= size <= 128:
                raise ValueError("Invalid request size")
            body = json_object(self.rfile.read(size))
            value = body.get("value")
            if type(value) is not bool:
                raise ValueError("Actuator value must be a JSON boolean")
        except ValueError:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid_value"})
            return
        status, ack = self.server.dashboard.set_actuator(method, value)
        self.send_json(status, ack)

    def send_json(self, status, body):
        self.send_body(status, "application/json", json.dumps(body).encode("utf-8"))

    def send_body(self, status, content_type, body):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_request(self, code="-", size="-"):
        if self.command != "GET" or self.path != "/sensors" or code != HTTPStatus.OK:
            super().log_request(code, size)


class DashboardServer(HTTPServer):
    timeout = 0.05
    allow_reuse_port = False
    allow_reuse_address = not hasattr(socket, "SO_EXCLUSIVEADDRUSE")

    def __init__(self, port: int, dashboard: LocalDashboard | CoreIotDashboard):
        self.dashboard = dashboard
        self.page = Path(__file__).with_name("index.html").read_bytes()
        super().__init__(("127.0.0.1", port), DashboardHandler)

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8080, help="Local HTTP port")
    parser.add_argument("--env-file", type=Path, help="Load local MQTT or CoreIOT REST settings")
    parser.add_argument("--device-id", help="Classroom to monitor and control")
    parser.add_argument("--events-db", type=Path, default=DEFAULT_EVENTS_DB, help="Local SQLite event history")
    parser.add_argument("--coreiot", action="store_true", help="Read the device's Latest telemetry from CoreIOT")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if not 0 <= args.port <= 65535:
        parser.error("--port must be between 0 and 65535")
    try:
        with ExitStack() as stack:
            values = read_environment(args.env_file)
            device_id = args.device_id or values.get("GATEWAY_COREIOT_DEVICE_ID") or values.get("COREIOT_DEVICE_ID") or "classroom-01"
            if args.coreiot:
                dashboard = CoreIotDashboard(device_id, values, DISPLAY_FIELDS)
            else:
                events = stack.enter_context(closing(EventHistory(args.events_db, device_id)))
                analysis = SensorAnalysis(HumidityModel.load(DEFAULT_AI_MODEL), extended=True, keep_latest=True)
                dashboard = LocalDashboard(device_id, local_broker_settings(values), events, analysis)
                stack.callback(dashboard.mqtt.close)
            server = stack.enter_context(DashboardServer(args.port, dashboard))
            print(f"Dashboard: http://127.0.0.1:{server.server_port}", flush=True)
            if isinstance(dashboard, CoreIotDashboard):
                server.serve_forever()
                return 0
            while True:
                dashboard.mqtt.pump()
                server.handle_request()
    except KeyboardInterrupt:
        return 0
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
