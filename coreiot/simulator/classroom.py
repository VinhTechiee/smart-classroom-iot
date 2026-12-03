"""Synthetic local device and timing for the cloud-facing gateway."""

import json
import logging
import math
from collections import deque
from datetime import datetime, timezone

from shared.coreiot import ACTUATORS, Publication, RpcBridge, cloud_telemetry

LOGGER = logging.getLogger("coreiot.simulator")
LOGGER.addHandler(logging.NullHandler())

DEFAULT_READINGS = {
    "temperature": 28.5,
    "humidity": 65.0,
    "light": 320,
    "motion": True,
    "distance": 42.0,
    "lamp": False,
    "door": False,
    "fwVersion": "1.0.0",
}
MINIMAL_READINGS = {
    "humidity": DEFAULT_READINGS["humidity"],
    "temperature": None,
    "lamp": DEFAULT_READINGS["lamp"],
    "fwVersion": DEFAULT_READINGS["fwVersion"],
}

# Named humidity sequences (% RH, one value per periodic telemetry sample).
# threshold-cycle follows the T12/T13 acceptance order with the demo thresholds
# 80 % (high) and 75 % (recovery): normal, crossing, held in band, recovered,
# second crossing and second recovery.
SCENARIOS = {
    "threshold-cycle": (70.0, 79.0, 80.0, 85.0, 77.0, 75.0, 72.0, 80.0, 83.0, 75.0, 70.0),
    "rising": tuple(60.0 + 1.5 * step for step in range(16)),
    "falling": tuple(84.0 - 1.5 * step for step in range(16)),
    "fluctuating": tuple(65.0 + (3.0 if step % 2 else -3.0) for step in range(16)),
}
AI_WINDOW = 6
AI_MODEL_LABEL = "simulator-rule (synthetic, not the gateway model)"


def synthetic_ai_event(window: list[float]) -> str:
    """Trend label for synthetic dashboard tests; the real classifier runs in Person B's gateway."""
    steps = [b - a for a, b in zip(window, window[1:])]
    net = window[-1] - window[0]
    mean_abs_step = sum(abs(step) for step in steps) / len(steps)
    signs = [1 if step > 0.5 else -1 if step < -0.5 else 0 for step in steps]
    moving = [sign for sign in signs if sign]
    reversals = sum(1 for a, b in zip(moving, moving[1:]) if a != b)
    if reversals >= 2 and mean_abs_step >= 1.5:
        return "humidity_fluctuating"
    if net >= 2.0:
        return "humidity_rising"
    if net <= -2.0:
        return "humidity_falling"
    return "stable"


def log_event(event: str, *, level: int = logging.INFO, **fields: object) -> None:
    LOGGER.log(level, "%s", json.dumps({
        "time": datetime.now(timezone.utc).isoformat(),
        "level": logging.getLevelName(level),
        "event": event,
        "synthetic": True,
        **fields,
    }))


class Simulator:
    """Run synthetic local commands and cloud publications in a single event loop."""

    def __init__(
        self, bridge: RpcBridge, *, readings: dict | None = None, interval: float = 5,
        ack_delay: float = 0.050, synchronized: bool = True, device_present: bool = True,
        device_online: bool = True, drop_ack: bool = False, minimal: bool = False,
        humidity_sequence: tuple[float, ...] | None = None, loop_sequence: bool = False,
        fail_ack: str | None = None, offline_cycle: tuple[float, float] | None = None,
        ai_events: bool = False,
    ) -> None:
        if not math.isfinite(interval) or interval <= 0 or not math.isfinite(ack_delay) or ack_delay < 0:
            raise ValueError("Telemetry interval must be positive and ACK delay must be nonnegative")
        self.bridge = bridge
        self.interval = interval
        self.ack_delay = ack_delay
        self.synchronized = synchronized
        self.device_present = device_present
        self.device_online = device_online
        self.drop_ack = drop_ack
        self.minimal = minimal
        if humidity_sequence is not None:
            if not humidity_sequence or any(
                not math.isfinite(value) or not 0 <= value <= 100 for value in humidity_sequence
            ):
                raise ValueError("Humidity sequence values must be finite and within 0-100 % RH")
        if fail_ack is not None and (not fail_ack.strip() or len(fail_ack) > 64):
            raise ValueError("Failure ACK error must be a short nonempty code")
        if offline_cycle is not None and (
            len(offline_cycle) != 2 or not all(math.isfinite(value) and value > 0 for value in offline_cycle)
        ):
            raise ValueError("Offline cycle needs positive online and offline durations in seconds")
        self.humidity_sequence = tuple(humidity_sequence) if humidity_sequence else None
        self.loop_sequence = loop_sequence
        self.fail_ack = fail_ack
        self.offline_cycle = offline_cycle
        self.ai_events = ai_events
        self._sequence_index = 0
        self._humidity_window: deque[float] = deque(maxlen=AI_WINDOW)
        self._cycle_start: float | None = None
        self._was_online = True
        self.telemetry_topic = f"classroom/{bridge.device_id}/telemetry"
        defaults = MINIMAL_READINGS if minimal else DEFAULT_READINGS
        if minimal and readings is not None and readings.keys() - defaults.keys():
            raise ValueError("Minimal simulator readings are humidity, optional temperature, lamp and fwVersion")
        self._values = {**defaults, **(readings or {}), "deviceId": bridge.device_id}
        self._supported_methods = tuple(
            method for method, actuator in ACTUATORS.items() if self._values.get(actuator) is not None
        )
        if self.humidity_sequence is not None:
            self._values["humidity"] = self.humidity_sequence[0]
        self._commands: deque[tuple[float, Publication]] = deque()
        self._next_telemetry = 0.0
        self._last_sample_ms = -1
        self._connected = False
        self.sample(0)

    def online(self, now: float) -> bool:
        """Whether the simulated board is reachable behind the gateway at `now`."""
        if not self.device_online:
            return False
        if self.offline_cycle is None or self._cycle_start is None:
            return True
        on, off = self.offline_cycle
        return (now - self._cycle_start) % (on + off) < on

    def connected(self, now: float) -> None:
        self.disconnected()
        self._next_telemetry = now
        self._connected = True
        if self._cycle_start is None:
            self._cycle_start = now

    def disconnected(self) -> int:
        cancelled = self.bridge.pending_count
        self._connected = False
        self.bridge.clear_session()
        self._commands.clear()
        return cancelled

    def sample(self, wall_ms: int) -> Publication:
        source = {**self._values, "ts": wall_ms if self.synchronized else None}
        publication = cloud_telemetry(self.telemetry_topic, source, self.bridge.device_id, wall_ms, minimal=self.minimal)
        if self.ai_events and len(self._humidity_window) == AI_WINDOW:
            # Same keys as Person B's gateway (aiEvent, aiModel), clearly labelled synthetic.
            publication.body["values"].update(
                aiEvent=synthetic_ai_event(list(self._humidity_window)), aiModel=AI_MODEL_LABEL,
            )
        return publication

    def _advance_humidity(self) -> None:
        if self.humidity_sequence is not None:
            last = len(self.humidity_sequence) - 1
            index = self._sequence_index % len(self.humidity_sequence) if self.loop_sequence else min(
                self._sequence_index, last,
            )
            self._values["humidity"] = self.humidity_sequence[index]
            self._sequence_index += 1
        humidity = self._values.get("humidity")
        if humidity is not None:
            self._humidity_window.append(humidity)

    def receive_rpc(
        self, topic: str, payload: bytes, now: float, *, retained: bool = False, duplicate: bool = False,
    ) -> list[Publication]:
        if not self._connected:
            return []

        output = self.bridge.expire(now)
        if duplicate:
            log_event("mqtt_duplicate_received", device_id=self.bridge.device_id, topic=topic)
        outgoing = self.bridge.accept_rpc(
            topic, payload, now, device_available=self.device_present, retained=retained,
            supported_methods=self._supported_methods,
        )
        if outgoing is None:
            return output
        if outgoing.topic != self.bridge.command_topic:
            return [*output, outgoing]

        command_id = outgoing.body["id"]
        if len(self._commands) >= self.bridge.max_pending:
            return [*output, self.bridge.reject_command(command_id, "gateway_busy")]
        log_event(
            "simulated_command", device_id=self.bridge.device_id, topic=outgoing.topic,
            command_id=command_id, method=outgoing.body["method"], value=outgoing.body["value"],
        )
        if self.online(now):
            self._commands.append((now + self.ack_delay, outgoing))
        else:
            log_event("simulated_device_offline", device_id=self.bridge.device_id, command_id=command_id)
        return output

    def step(self, now: float, wall_ms: int) -> list[Publication]:
        if not self._connected:
            return []
        output = self.bridge.expire(now)
        online = self.online(now)
        if online != self._was_online:
            log_event("simulated_device_online" if online else "simulated_device_offline",
                      device_id=self.bridge.device_id)
            self._was_online = online
            if not online:
                self._commands.clear()  # an unreachable board never executes queued commands
            else:
                self._next_telemetry = now
        while self._commands and now >= self._commands[0][0]:
            _, command = self._commands.popleft()
            actuator = ACTUATORS[command.body["method"]]
            state = command.body["value"]
            command_id = command.body["id"]
            if self.fail_ack is not None:
                # Firmware-style failure: state unchanged, no fresh telemetry.
                previous = self._values.get(actuator)
                ack = {
                    "id": command_id, "ok": False,
                    "actualState": previous if type(previous) is bool else None,
                    "ts": None, "error": self.fail_ack,
                }
                log_event("simulated_ack_failed", device_id=self.bridge.device_id, command_id=command_id,
                          error=self.fail_ack)
                response = self.bridge.accept_ack(self.bridge.ack_topic, ack, now)
                if response is not None:
                    output.append(response)
                continue
            self._values[actuator] = state
            telemetry = self._fresh_sample(now, wall_ms)
            if self.drop_ack:
                log_event("simulated_ack_dropped", device_id=self.bridge.device_id, command_id=command_id)
                output.append(telemetry)
                continue
            ack = {
                "id": command_id, "ok": True, "actualState": state,
                "ts": telemetry.body["ts"] if self.synchronized else None,
            }
            response = self.bridge.accept_ack(self.bridge.ack_topic, ack, now)
            if response is None:
                log_event(
                    "late_or_unmatched_ack", level=logging.WARNING,
                    device_id=self.bridge.device_id, command_id=command_id,
                )
            else:
                output.append(response)
            output.append(telemetry)
        if self.device_present and online and now >= self._next_telemetry:
            self._advance_humidity()
            output.append(self._fresh_sample(now, wall_ms))
        return output

    def _fresh_sample(self, now: float, wall_ms: int) -> Publication:
        self._next_telemetry = now + self.interval
        # Keep distinct sample keys when several synthetic actions share a clock tick.
        self._last_sample_ms = max(wall_ms, self._last_sample_ms + 1)
        return self.sample(self._last_sample_ms)
