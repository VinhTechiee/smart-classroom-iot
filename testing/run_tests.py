"""Run the Smart Classroom Chapter 4 measurement scenarios."""

import argparse
import csv
import json
import logging
import math
import platform
import subprocess
import time
from contextlib import ExitStack
from dataclasses import asdict
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from uuid import uuid4

import yaml

from gateway.bridge import local_broker_settings
from shared.cloud_config import read_environment

from . import ai_benchmark, mqtt_benchmark, network_benchmarks as network, notification_benchmark, ota_benchmark
from .latency_analyzer import Result
from .report_generator import generate
from .transport import loopback_broker


ROOT = Path(__file__).resolve().parent
TESTS = ("telemetry", "rpc", "mqtt", "ai", "notification", "ota")


def write_csv(path, rows):
    columns = list(dict.fromkeys(field for row in rows for field in row))
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


# Settings that name files. Each is resolved against the folder of the YAML file that sets it.
# Keyword values such as "synthetic" and "held_out" are left as they are.
PATH_SETTINGS = {
    ("ai", "module_dir"): (), ("ai", "training_data"): ("synthetic",), ("ai", "evaluation_data"): ("held_out",),
    ("notification", "evidence_csv"): (), ("ota", "evidence_csv"): (),
}


def resolve_paths(config, base, keys):
    for section, key in keys:
        raw = config[section][key]
        if raw and raw not in PATH_SETTINGS[section, key]:
            config[section][key] = str((base / raw).resolve())


def load_config(path):
    defaults = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    resolve_paths(defaults, ROOT, PATH_SETTINGS)
    if path == ROOT / "config.yaml":
        return defaults
    overrides = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(overrides, dict):
        raise ValueError("Benchmark configuration must be a YAML mapping")
    for section, values in overrides.items():
        if section not in defaults:
            raise ValueError(f"Unknown configuration section: {section}")
        if isinstance(defaults[section], dict):
            if not isinstance(values, dict) or values.keys() - defaults[section].keys():
                raise ValueError(f"Invalid settings for {section}")
            defaults[section].update(values)
        else:
            defaults[section] = values
    overridden = [(section, key) for section, key in PATH_SETTINGS if key in (overrides.get(section) or {})]
    resolve_paths(defaults, path.parent, overridden)
    return defaults


def revision():
    try:
        def git(*args):
            return subprocess.check_output(["git", *args], cwd=ROOT.parent, text=True, stderr=subprocess.DEVNULL).strip()

        commit = git("rev-parse", "--short", "HEAD")
        return f"{commit} with working tree changes" if git("status", "--porcelain") else commit
    except (OSError, subprocess.CalledProcessError):
        return "unavailable"


def execute(args, config, trials, minimum):
    pending = set(args.test or TESTS)
    hardware = args.mode == "hardware"
    hardware_config = config["hardware"]
    timeout = float(config["simulator"]["timeout_s"])
    if not math.isfinite(timeout) or timeout <= 3.5:
        raise ValueError("Readiness/response timeout must exceed the gateway's 3.5-second device deadline")
    bound = hardware_config["max_clock_error_ms"]
    clock_error = None
    if hardware_config["clock_evidence"] and type(bound) in (int, float) and math.isfinite(bound) and bound >= 0:
        clock_error = bound

    def safe(name, scope, description, start):
        try:
            return start()
        except (OSError, ValueError, TypeError, RuntimeError, AttributeError, KeyError, ImportError) as error:
            result = Result(name, scope, description)
            # Key errors here identify missing setting names. Connection errors can contain private URLs.
            detail = type(error).__name__ if isinstance(error, OSError) else str(error)
            result.fail(f"{type(error).__name__}: {detail}" if detail != type(error).__name__ else detail)
            return result

    results = {}
    scope = network.HARDWARE_SCOPE if hardware else network.SIMULATOR_SCOPE
    network_tests = pending & {"telemetry", "rpc", "mqtt"}
    with ExitStack() as stack:
        if network_tests:
            if hardware and hardware_config["enabled"] is not True:
                for name in network_tests:
                    results[name] = Result(name, scope, "Dedicated lab network scenario.", "SKIPPED",
                                           ["Set hardware.enabled and configure the lab environment to run this scenario."])
            else:
                try:
                    values = read_environment(args.env_file) if hardware else {}
                    local = local_broker_settings(values) if hardware else stack.enter_context(loopback_broker())
                except (OSError, RuntimeError, ValueError) as exc:
                    for name in network_tests:
                        results[name] = Result(name, scope, "MQTT benchmark setup.", "FAIL",
                                               [f"Could not start the benchmark transport ({type(exc).__name__})."])
                else:
                    scenarios = network_tests & {"telemetry", "rpc"}
                    if scenarios:
                        try:
                            with (network.hardware_session(hardware_config, values, timeout) if hardware else
                                  network.simulator(local, timeout)) as session:
                                if "telemetry" in scenarios:
                                    results["telemetry"] = safe("telemetry", scope, "Correlated telemetry trials.", lambda: (
                                        network.hardware_telemetry(session, hardware_config, trials, minimum, timeout, clock_error)
                                        if hardware else network.simulator_telemetry(session, trials, minimum, timeout)
                                    ))
                                if "rpc" in scenarios:
                                    results["rpc"] = safe("rpc", scope, "Correlated control trials.", lambda: (
                                        network.hardware_rpc(session, hardware_config, trials, minimum, timeout,
                                                             clock_error, args.confirm_lab_rpc)
                                        if hardware else network.simulator_rpc(session, trials, minimum, timeout)
                                    ))
                        except (KeyError, OSError, RuntimeError, ValueError) as exc:
                            for name in scenarios:
                                info = str(exc) if isinstance(exc, (KeyError, ValueError)) else type(exc).__name__
                                outcome = results.setdefault(name, Result(name, scope, "Gateway scenario."))
                                outcome.fail(f"Gateway session setup or shutdown failed ({info}).")
                    if "mqtt" in network_tests:
                        mqtt_scope = "lab broker / PC endpoints" if hardware else "same-host MQTT loopback"
                        results["mqtt"] = safe("mqtt", mqtt_scope, "Broker delivery trials.", lambda: mqtt_benchmark.run(
                            local, config["mqtt"], trials, minimum, scope=mqtt_scope, timeout=timeout,
                        ))
    for name, action in (
        ("ai", lambda: ai_benchmark.run(config["ai"], minimum)),
        ("notification", lambda: notification_benchmark.run(config["notification"], minimum, args.env_file)),
        ("ota", lambda: ota_benchmark.run(config["ota"], hardware=hardware)),
    ):
        if name in pending:
            results[name] = safe(name, "unavailable evidence", "Benchmark input validation.", action)
    return [results[name] for name in TESTS if name in results]


def save(output, results, bundle):
    """Write raw CSVs, both summaries and the report for one run."""
    run_id = bundle["run_id"]
    raw = output / "results" / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    scenarios, summary = [], []
    for result in results:
        record = asdict(result)
        record.pop("rows")
        record["raw_rows"] = len(result.rows)
        record["raw_file"] = None
        if result.rows:
            path = raw / f"{run_id}-{result.name}.csv"
            write_csv(path, result.rows)
            record["raw_file"] = path.relative_to(output).as_posix()
        scenarios.append(record)
        print(f"{result.name}: {result.status} ({result.evidence})")
        for name, metrics in result.metrics.items():
            summary.append({"scenario": result.name, "evidence": result.evidence, "scope": result.scope,
                            "status": result.status, "raw_rows": len(result.rows), "metric": name, **metrics})
        if not result.metrics:
            summary.append({"scenario": result.name, "evidence": result.evidence, "scope": result.scope,
                            "status": result.status, "raw_rows": len(result.rows), "metric": None})
    bundle = {**bundle, "scenarios": scenarios}
    write_csv(output / "results" / "summary.csv", summary)
    (output / "results" / "summary.json").write_text(json.dumps(bundle, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    generate(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("simulator", "hardware"), default="simulator")
    parser.add_argument("--trials", type=int, help="Telemetry/RPC attempts and MQTT batches")
    parser.add_argument("--test", choices=TESTS, action="append", help="Run only this scenario. Repeat to select multiple.")
    parser.add_argument("--config", type=Path, default=ROOT / "config.yaml")
    parser.add_argument("--env-file", type=Path, help="Local MQTT and CoreIOT connection settings for hardware")
    parser.add_argument("--output-dir", type=Path, default=ROOT)
    parser.add_argument("--confirm-lab-rpc", action="store_true", help="Authorize switching the selected lab actuator")
    args = parser.parse_args()
    logging.basicConfig(level=logging.ERROR)
    try:
        config = load_config(args.config.resolve())
        trials = config["trials"] if args.trials is None else args.trials
        configured_minimum = config["minimum_valid_trials"]
        if type(trials) is not int or trials < 1 or type(configured_minimum) is not int or configured_minimum < 1:
            raise ValueError("Trial counts must be positive integers")
        minimum = min(trials, configured_minimum)
        run_time = datetime.now(timezone.utc)
        results = execute(args, config, trials, minimum)
    except (OSError, ValueError, yaml.YAMLError) as error:
        parser.error(str(error))

    run_id = run_time.strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8]
    environment = {
        "started_utc": run_time.isoformat(), "mode": args.mode, "OS": platform.platform(),
        "CPU": platform.processor() or platform.machine(), "Python": platform.python_version(),
        "source_revision": revision(), "paho-mqtt": version("paho-mqtt"), "matplotlib": version("matplotlib"),
        "PyYAML": version("PyYAML"),
        "timer": f"time.perf_counter, resolution {time.get_clock_info('perf_counter').resolution * 1e9:.0f} ns",
        "config": args.config.resolve().relative_to(ROOT.parent).as_posix()
        if ROOT.parent in args.config.resolve().parents else args.config.name,
    }
    if args.mode == "simulator":
        environment.update(
            hardware="None. All components on one PC", broker=f"aMQTT {version('amqtt')} on 127.0.0.1 (loopback)",
            device="gateway.simulator.SimulatedDevice (synthetic readings and ACKs)",
            cloud="MQTT client on the loopback broker standing in for CoreIOT",
        )
    else:
        lab = config["hardware"]
        environment.update(hardware=lab["board"] or "unspecified", device_id=lab["device_id"] or "unspecified",
                           network=lab["network"] or "unspecified", clock_evidence=lab["clock_evidence"] or "none",
                           tenant_version=lab["tenant_version"] or "unspecified",
                           max_clock_error_ms=lab["max_clock_error_ms"], profile="minimal" if lab["minimal"] else "extended")
    output = args.output_dir.resolve()
    save(output, results, {"run_id": run_id, "environment": environment, "requested_trials": trials,
                           "configured_minimum_valid_trials": configured_minimum,
                           "effective_minimum_valid_trials": minimum})
    print(output / "TEST_REPORT.md")
    return int(any(result.status == "FAIL" for result in results))


if __name__ == "__main__":
    raise SystemExit(main())
