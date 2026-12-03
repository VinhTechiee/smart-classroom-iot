"""Run the CoreIOT simulator against a dedicated sandbox device token."""

import argparse
import logging
import signal
from pathlib import Path
from threading import Event

from .classroom import DEFAULT_READINGS, SCENARIOS, Simulator
from shared.cloud_config import parse_connection, read_environment
from shared.coreiot import RpcBridge


def parse_bool(value: str) -> bool:
    if value not in ("true", "false"):
        raise argparse.ArgumentTypeError("expected true or false")
    return value == "true"


def parse_sequence(value: str) -> tuple[float, ...]:
    try:
        values = tuple(float(item) for item in value.split(",") if item.strip())
    except ValueError:
        raise argparse.ArgumentTypeError("expected comma-separated numbers, e.g. 70,80,85,77,75") from None
    if not values:
        raise argparse.ArgumentTypeError("expected at least one humidity value")
    return values


def parse_cycle(value: str) -> tuple[float, float]:
    try:
        online, offline = (float(item) for item in value.split(":"))
    except ValueError:
        raise argparse.ArgumentTypeError("expected ONLINE_S:OFFLINE_S, e.g. 30:20") from None
    return online, offline


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--device-id", help="override COREIOT_DEVICE_ID for the chosen token")
    parser.add_argument("--minimal", action="store_true", help="use humidity and LED telemetry with optional temperature")
    parser.add_argument("--omit-humidity", action="store_true", help="simulate a missing humidity reading (minimal mode)")
    parser.add_argument("--no-led", action="store_true", help="simulate a board without LED support (minimal mode)")
    parser.add_argument("--interval-ms", type=int, default=5000)
    parser.add_argument("--ack-delay-ms", type=int, default=50, help="delay simulated local execution and ACK")
    parser.add_argument("--timeout-ms", type=int, default=3500, help="deadline for a matching device ACK")
    parser.add_argument("--unsynchronized", action="store_true", help="use null timestamps on local device messages")
    fault = parser.add_mutually_exclusive_group()
    fault.add_argument("--drop-ack", action="store_true", help="execute commands and suppress device ACKs")
    fault.add_argument("--offline-device", action="store_true", help="simulate an unreachable local device")
    fault.add_argument("--missing-device", action="store_true", help="reject commands for an unregistered target")
    fault.add_argument("--fail-ack", metavar="ERROR",
                       help="answer every command with ok:false and this firmware error code, e.g. control_failed")
    humidity = parser.add_mutually_exclusive_group()
    humidity.add_argument("--scenario", choices=sorted(SCENARIOS),
                          help="step humidity through a named synthetic sequence, one value per sample")
    humidity.add_argument("--humidity-sequence", type=parse_sequence, metavar="H1,H2,...",
                          help="step humidity through these values (%% RH), one per sample")
    parser.add_argument("--loop", action="store_true", help="repeat the humidity sequence instead of holding the last value")
    parser.add_argument("--offline-cycle", type=parse_cycle, metavar="ONLINE_S:OFFLINE_S",
                        help="alternate the simulated board online/offline behind a connected gateway")
    parser.add_argument("--ai-events", action="store_true",
                        help="add synthetic aiEvent/aiModel keys (labelled simulator-rule) after six samples")
    for name, default in DEFAULT_READINGS.items():
        option = "fw-version" if name == "fwVersion" else name
        value_type = {"fwVersion": str, "light": int}.get(name, parse_bool if type(default) is bool else float)
        parser.add_argument(f"--{option}", dest=name, type=value_type, default=argparse.SUPPRESS)
    args = parser.parse_args()
    if not (1 <= args.interval_ms <= 3_600_000 and 1 <= args.timeout_ms <= 60_000 and 0 <= args.ack_delay_ms <= 60_000):
        parser.error("interval must be 1–3600000 ms, timeout 1–60000 ms, and ACK delay 0–60000 ms")
    readings = {name: getattr(args, name) for name in DEFAULT_READINGS if hasattr(args, name)}
    sequence = SCENARIOS[args.scenario] if args.scenario else args.humidity_sequence
    if sequence is not None and ("humidity" in readings or args.omit_humidity):
        parser.error("--scenario/--humidity-sequence replace --humidity and cannot be combined with --omit-humidity")
    for omit, key in ((args.omit_humidity, "humidity"), (args.no_led, "lamp")):
        if omit:
            if not args.minimal or key in readings:
                parser.error(f"omitting {key} requires --minimal and no explicit --{key}")
            readings[key] = None

    try:
        from .mqtt_client import MqttSettings, run
    except ModuleNotFoundError as exc:
        if exc.name != "paho":
            raise
        parser.error("Install MQTT support using python -m pip install -r coreiot/simulator/requirements.txt")

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    stop = Event()
    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, lambda _signal, _frame: stop.set())
    try:
        values = read_environment(args.env_file)
        connection = MqttSettings(*parse_connection(values))
        device_id = args.device_id or values.get("COREIOT_DEVICE_ID") or "classroom-01-sim"
        if device_id != "classroom-01-sim":
            raise ValueError("Use the dedicated classroom-01-sim sandbox device with this simulator")
        simulator = Simulator(
            RpcBridge(device_id, args.timeout_ms / 1000),
            readings=readings, minimal=args.minimal,
            interval=args.interval_ms / 1000, ack_delay=args.ack_delay_ms / 1000,
            synchronized=not args.unsynchronized, device_present=not args.missing_device,
            device_online=not args.offline_device, drop_ack=args.drop_ack,
            humidity_sequence=sequence, loop_sequence=args.loop, fail_ack=args.fail_ack,
            offline_cycle=args.offline_cycle, ai_events=args.ai_events,
        )
        run(connection, simulator, stop)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
