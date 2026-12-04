"""Run the local dashboard with a separate Mosquitto broker and simulated board."""

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from urllib.request import Request, urlopen

from ai.sensors import ANALYSIS_SOURCES


ROOT = Path(__file__).resolve().parents[1]
DEVICE_ID = "classroom-web-demo"


def find_mosquitto() -> str:
    if executable := shutil.which("mosquitto"):
        return executable
    program_files = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
    executable = program_files / "mosquitto" / "mosquitto.exe"
    if executable.is_file():
        return str(executable)
    raise RuntimeError("Install Mosquitto or add its executable to PATH.")


def stop_process(process: subprocess.Popen):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=4)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def start_process(stack: ExitStack, command: list[str], environment=None) -> subprocess.Popen:
    process = subprocess.Popen(command, cwd=ROOT, env=environment)
    stack.callback(stop_process, process)
    return process


def start_broker(stack: ExitStack, directory: Path, executable: str) -> tuple[subprocess.Popen, int]:
    with socket.create_server(("127.0.0.1", 0)) as listener:
        port = listener.getsockname()[1]
    config = directory / "mosquitto.conf"
    config.write_text(f"listener {port} 127.0.0.1\nallow_anonymous true\npersistence false\n", encoding="ascii")
    broker = start_process(stack, [executable, "-c", str(config)])

    deadline = monotonic() + 5
    while broker.poll() is None and monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                return broker, port
        except OSError:
            sleep(0.1)
    raise RuntimeError("Mosquitto did not start. Check its output above.")


def request_json(url: str, value: bool | None = None) -> dict:
    if value is None:
        request = Request(url)
    else:
        body = json.dumps({"value": value}).encode("utf-8")
        request = Request(url, data=body, headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=5) as response:
        return json.load(response)


def wait_for_readings(url: str, condition, *, timeout: float = 12) -> dict:
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        try:
            data = request_json(url + "/sensors")
            if data.get("deviceId") == DEVICE_ID and data.get("mockMode") is True and data.get("deviceOnline"):
                if condition(data):
                    return data
        except OSError:
            pass
        sleep(0.15)
    raise RuntimeError(f"Timed out waiting for the expected simulated readings at {url}/sensors.")


def check_dashboard(url: str):
    with urlopen(url + "/", timeout=5) as response:
        if b"Smart Classroom" not in response.read():
            raise RuntimeError("The dashboard did not serve its HTML page.")

    fields = ("temperature", "humidity", "light", "distance")
    wait_for_readings(url, lambda data: (
        all(type(data.get(field)) in (int, float) for field in fields)
        and type(data.get("motion")) is bool and bool(data.get("fwVersion"))
    ))
    print("PASS  Dashboard and sensor readings", flush=True)

    for route, field, value in (
        ("/led", "lamp", True), ("/led", "lamp", False),
        ("/door", "door", False), ("/door", "door", True), ("/door", "door", False),
        ("/door-auto", "doorAuto", True),
    ):
        ack = request_json(url + route, value)
        if ack.get("ok") is not True or ack.get("actualState") is not value:
            raise RuntimeError(f"Unexpected ACK for {route} with value {value}.")
        wait_for_readings(url, lambda data: data.get(field) is value)
        print(f"PASS  {route} {str(value).lower()} with ACK and telemetry", flush=True)

    wait_for_readings(url, lambda data: data["doorAuto"] and data["door"] and data["distance"] <= 15, timeout=18)
    data = wait_for_readings(
        url, lambda data: data["doorAuto"] and not data["door"] and data["distance"] >= 25, timeout=18,
    )
    print("PASS  Automatic door responds to distance", flush=True)
    event_fields = {event["field"] for event in data.get("events") or []}
    if not {"motion", "lamp", "door", "doorAuto"} <= event_fields:
        raise RuntimeError("The event log is missing one or more simulated events.")
    print("PASS  Event log records PIR, LED and door changes", flush=True)

    data = wait_for_readings(url, lambda data: all(data.get(field) for field in ANALYSIS_SOURCES), timeout=22)
    labels = {sensor: data[field] for field, sensor in ANALYSIS_SOURCES.items()}
    print(f"PASS  Sensor analysis {json.dumps(labels)}", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8081, help="Dashboard HTTP port (default: 8081)")
    parser.add_argument("--check", action="store_true", help="Exercise all web controls and then stop the demo")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")

    url = f"http://127.0.0.1:{args.port}"
    try:
        # Check the web port before launching any background processes.
        with socket.create_server(("127.0.0.1", args.port)):
            pass
    except OSError:
        parser.error(f"Web port {args.port} is in use. Choose another one with --port.")

    try:
        with ExitStack() as stack:
            directory = Path(stack.enter_context(TemporaryDirectory(prefix="classroom-web-demo-")))
            broker, mqtt_port = start_broker(stack, directory, find_mosquitto())
            environment = {
                **os.environ, "GATEWAY_MQTT_HOST": "127.0.0.1", "GATEWAY_MQTT_PORT": str(mqtt_port),
                "GATEWAY_MQTT_USERNAME": "", "GATEWAY_MQTT_PASSWORD": "",
            }
            events_db = directory / "events.sqlite3" if args.check else ROOT / "build" / "gateway" / f"demo-{args.port}.sqlite3"
            web = start_process(stack, [
                sys.executable, "-m", "gateway.web", "--device-id", DEVICE_ID,
                "--port", str(args.port), "--events-db", str(events_db),
            ], environment)
            simulator = start_process(stack, [
                sys.executable, "gateway/simulator.py", "--port", str(mqtt_port),
                "--device-id", DEVICE_ID, "--demo", "--interval", "3",
            ], environment)

            wait_for_readings(url, lambda data: True)
            if args.check:
                check_dashboard(url)
                return 0

            print(f"Open the demo at {url}. Press Ctrl+C here to stop it.", flush=True)
            while all(process.poll() is None for process in (broker, simulator, web)):
                sleep(0.25)
            raise RuntimeError("A demo process stopped. Check its output above.")
    except KeyboardInterrupt:
        return 0
    except (OSError, RuntimeError) as error:
        print(f"Demo could not finish: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
