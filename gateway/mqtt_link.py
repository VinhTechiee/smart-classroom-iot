"""MQTT connection shared by the Gateway and the local dashboard."""

import json
import logging
import ssl
from dataclasses import dataclass, field
from time import monotonic
from typing import Callable
from uuid import uuid4

import paho.mqtt.client as mqtt

from coreiot.simulator.gateway import MAX_MQTT_PAYLOAD_BYTES, Publication


LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class BrokerSettings:
    host: str
    port: int
    username: str | None = field(default=None, repr=False)
    password: str | None = field(default=None, repr=False)
    tls: ssl.SSLContext | None = None


def local_broker_settings(values: dict[str, str]) -> BrokerSettings:
    port = int(values.get("GATEWAY_MQTT_PORT", "1883"))
    if not 1 <= port <= 65535:
        raise ValueError("GATEWAY_MQTT_PORT must be between 1 and 65535")
    return BrokerSettings(
        values.get("GATEWAY_MQTT_HOST", "127.0.0.1"), port,
        values.get("GATEWAY_MQTT_USERNAME") or None, values.get("GATEWAY_MQTT_PASSWORD") or None,
    )


class MqttLink:
    """Poll a broker and create a fresh client after each disconnection."""

    def __init__(
        self, name: str, settings: BrokerSettings, topics: tuple[str, ...],
        on_message: Callable[[mqtt.MQTTMessage], None], on_close: Callable[[], None] | None = None,
    ):
        self.name = name
        self.settings = settings
        self.topics = topics
        self.handle_message = on_message
        self.on_close = on_close
        self.ready = False
        self.client = None
        self.failed = False
        self.subscribe_mid = None
        self.deadline = 0.0
        self.retry_at = 0.0
        self.retry_delay = 1.0
        self.before_suback = []

    def _connect(self):
        client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2, client_id=f"sc-b-{uuid4().hex[:17]}", reconnect_on_failure=False,
        )
        client.connect_timeout = 1.5
        client.max_queued_messages_set(128)
        if self.settings.username is not None:
            client.username_pw_set(self.settings.username, self.settings.password)
        if self.settings.tls is not None:
            client.tls_set_context(self.settings.tls)
        client.on_connect = self._on_connect
        client.on_subscribe = self._on_subscribe
        client.on_message = self._on_message
        self.client = client
        self.failed = False
        self.deadline = monotonic() + 5
        return client.connect(self.settings.host, self.settings.port, keepalive=30)

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            LOGGER.warning("%s rejected connection: %s", self.name, reason_code)
            self.failed = True
            return
        result, self.subscribe_mid = client.subscribe([(topic, 1) for topic in self.topics])
        self.failed = result != mqtt.MQTT_ERR_SUCCESS

    def _on_subscribe(self, client, userdata, mid, reason_codes, properties):
        if mid != self.subscribe_mid or len(reason_codes) != len(self.topics) or any(
            reason.is_failure for reason in reason_codes
        ):
            LOGGER.warning("%s rejected subscription", self.name)
            self.failed = True
            return
        self.ready = True
        self.retry_delay = 1.0
        LOGGER.info("%s ready at %s:%s", self.name, self.settings.host, self.settings.port)
        for message in self.before_suback:
            self.handle_message(message)
        self.before_suback.clear()

    def _on_message(self, client, userdata, message):
        if self.ready:
            self.handle_message(message)
        elif self.subscribe_mid is not None and len(self.before_suback) < 64:
            # MQTT publications may arrive after SUBSCRIBE but before SUBACK.
            if len(message.payload) <= MAX_MQTT_PAYLOAD_BYTES:
                self.before_suback.append(message)

    def pump(self):
        """Handle available MQTT traffic or retry a disconnected broker."""
        if self.client is None and monotonic() < self.retry_at:
            return

        try:
            if self.client is None:
                result = self._connect()
            else:
                result = self.client.loop(timeout=0.025)
            if result != mqtt.MQTT_ERR_SUCCESS:
                LOGGER.warning("%s: %s", self.name, mqtt.error_string(result))
            elif not self.failed and (self.ready or monotonic() < self.deadline):
                return
        except OSError as exc:
            LOGGER.warning("%s connection error: %s", self.name, exc)
        self.close()
        self.retry_at = monotonic() + self.retry_delay
        self.retry_delay = min(2 * self.retry_delay, 8)

    def publish(self, publication: Publication) -> bool:
        if not self.ready:
            return False
        info = self.client.publish(publication.topic, json.dumps(publication.body, allow_nan=False), qos=1)
        if info.rc == mqtt.MQTT_ERR_SUCCESS:
            return True
        LOGGER.warning("%s could not publish %s: %s", self.name, publication.topic, mqtt.error_string(info.rc))
        return False

    def close(self):
        self.ready = False
        self.subscribe_mid = None
        self.before_suback.clear()
        if self.client is not None:
            self.client.disconnect()
            if sock := self.client.socket():
                sock.close()
            self.client = None
        if self.on_close is not None:
            self.on_close()
