"""Bridge one classroom's local MQTT traffic to its CoreIOT device session."""

import argparse
import json
import logging
import ssl
from pathlib import Path
from time import monotonic, sleep, time_ns

import paho.mqtt.client as mqtt

from ai.humidity import HumidityModel
from ai.sensors import SensorAnalysis
from coreiot.simulator.__main__ import parse_connection, read_environment
from coreiot.simulator.gateway import (
    ACTUATORS,
    RPC_REQUEST_PREFIX,
    Publication,
    RpcBridge,
    cloud_telemetry,
    json_object,
)
from gateway.mqtt_link import BrokerSettings, MqttLink, local_broker_settings


LOGGER = logging.getLogger(__name__)
COMMAND_TIMEOUT = 3.5


def with_command_deadline(command: Publication) -> Publication:
    expires_at = time_ns() // 1_000_000 + int(COMMAND_TIMEOUT * 1000)
    return Publication(command.topic, {**command.body, "expiresAt": expires_at})


class ClassroomGateway:
    """Receive readings from the board and send CoreIOT commands back to it."""

    def __init__(
        self, device_id: str, local: BrokerSettings, cloud: BrokerSettings, *,
        minimal: bool = True, analysis: SensorAnalysis | None = None,
    ):
        self.rpc = RpcBridge(device_id, timeout=COMMAND_TIMEOUT)
        self.telemetry_topic = f"classroom/{device_id}/telemetry"
        self.minimal = minimal
        self.analysis = analysis
        self.methods = ("setLamp",) if minimal else tuple(ACTUATORS)
        self.latest_sample = None
        self.local = MqttLink(
            "Local MQTT", local, (self.telemetry_topic, self.rpc.ack_topic), self.on_local_message,
        )
        self.cloud = MqttLink(
            "CoreIOT", cloud, (RPC_REQUEST_PREFIX + "+",), self.on_rpc, self.rpc.clear_session,
        )

    def on_local_message(self, message: mqtt.MQTTMessage):
        """A message from the board is a sensor sample or a command ACK."""
        if message.retain:
            return
        try:
            body = json_object(message.payload)
            if message.topic == self.telemetry_topic:
                self.receive_sample(body)
            elif self.cloud.ready:
                response = self.rpc.accept_ack(message.topic, body, monotonic())
                if response is not None:
                    self.reply(response)
        except ValueError as exc:
            LOGGER.warning("Ignored %s: %s", message.topic, exc)

    def receive_sample(self, body: dict):
        """Prepare the latest readings and optional sensor events for CoreIOT."""
        received_ms = time_ns() // 1_000_000
        sample = cloud_telemetry(
            self.telemetry_topic, body, self.rpc.device_id, received_ms,
            minimal=self.minimal, allow_missing=True,
        )
        if self.analysis is not None:
            values = sample.body["values"]
            values.update(self.analysis.observe(values, sample.body["ts"]))
        self.latest_sample = sample

    def on_rpc(self, message: mqtt.MQTTMessage):
        """Translate a CoreIOT request into a command for the board."""
        publication = self.rpc.accept_rpc(
            message.topic, message.payload, monotonic(), retained=message.retain, supported_methods=self.methods,
        )
        if publication is None:
            return
        if publication.topic != self.rpc.command_topic:
            # Invalid or repeated requests can already have a reply.
            self.reply(publication)
            return

        command = with_command_deadline(publication)
        command_id = command.body["id"]
        if self.local.publish(command):
            LOGGER.info("RPC %s -> %s (%s)", message.topic, command.body["method"], command_id)
            return
        self.reply(self.rpc.reject_command(command_id, "local_broker_unavailable"))

    def reply(self, response: Publication):
        if self.cloud.publish(response):
            LOGGER.info("ACK %s %s", response.topic, json.dumps(response.body))

    def run(self):
        """Poll both MQTT clients, resolve timeouts, and forward the latest sample."""
        try:
            while True:
                self.cloud.pump()
                self.local.pump()
                for response in self.rpc.expire(monotonic()):
                    self.reply(response)
                sample = self.latest_sample
                if sample is not None and self.cloud.publish(sample):
                    LOGGER.info("Telemetry %s", json.dumps(sample.body))
                    self.latest_sample = None
                sleep(0.01)
        finally:
            self.local.close()
            self.cloud.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, help="Load connection settings from this file")
    parser.add_argument("--device-id", help="Override the classroom ID for the selected token")
    parser.add_argument("--extended", action="store_true", help="Use the full kit telemetry and actuator profile")
    parser.add_argument("--ai-model", type=Path, help="Enable sensor event analysis using this trained trend model")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        values = read_environment(args.env_file)
        local = local_broker_settings(values)
        if values.get("GATEWAY_COREIOT_DEVICE_TOKEN"):
            values["COREIOT_DEVICE_TOKEN"] = values["GATEWAY_COREIOT_DEVICE_TOKEN"]
        host, port, token, use_tls, ca_file = parse_connection(values)
        tls = ssl.create_default_context(cafile=ca_file) if use_tls else None
        cloud = BrokerSettings(host, port, username=token, tls=tls)
        device_id = args.device_id or values.get("GATEWAY_COREIOT_DEVICE_ID") or values.get("COREIOT_DEVICE_ID") or "classroom-01"
        analysis = SensorAnalysis(HumidityModel.load(args.ai_model), extended=args.extended) if args.ai_model else None
        ClassroomGateway(device_id, local, cloud, minimal=not args.extended, analysis=analysis).run()
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    except KeyboardInterrupt:
        LOGGER.info("Gateway stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
