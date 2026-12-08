"""Regression tests for exclusions, evidence gates, reports and charts in the Chapter 4 tools."""

import csv
import json
import shutil
import subprocess
import sys
import unittest
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

from . import ai_benchmark, charts, example_report, notification_benchmark, ota_benchmark
from .latency_analyzer import Result
from .network_benchmarks import rpc_row
from .report_generator import generate
from .run_tests import ROOT, load_config
from .transport import Observations


UTC = 1_760_000_000_000
REPOSITORY = ROOT.parent
# The gateway AI package lives in this checkout once origin/main is merged, or in an extracted copy.
AI_SOURCES = [path for path in (REPOSITORY, REPOSITORY / "build" / "ai-origin-main")
              if (path / "ai" / "humidity.py").is_file()]


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.config = load_config(ROOT / "config.yaml")

    def csv(self, rows, name="input.csv"):
        path = self.folder / name
        with path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
        return str(path)

    def test_distribution_excludes_failed_rows_and_interpolates_percentile(self):
        result = Result("case", "unit test fixture", "Contains one missing observation.")
        result.rows = [{"latency": 10}, {"latency": None}, {"latency": 20}]
        result.row_distribution("latency", "ms")
        self.assertEqual(result.metrics["latency"], {
            "unit": "ms", "trials": 3, "valid": 2, "excluded": 1, "mean": 15,
            "min": 10, "max": 20, "median": 15, "stddev": 2 ** 0.5 * 5, "p95": 19.5,
        })

    def test_rpc_timeout_and_unsynchronized_stages(self):
        events = Observations()
        events.append("rpc_received", "v1/devices/me/rpc/request/52", {"id": "cmd-a"}, 1_000_000, UTC * 1_000_000)
        events.append("command_published", "classroom/unit/cmd", {"id": "cmd-a"}, 2_000_000, (UTC + 1) * 1_000_000)
        failed = rpc_row(events, 1, "52", True, {"id": "cmd-a", "error": "device_timeout"},
                         source_ns=1, completion_ns=3_000_000)
        self.assertEqual(failed["status"], "timeout")
        self.assertNotIn("rpc_to_ack_ms", failed)
        ack = {"id": "cmd-a", "ok": True, "actualState": True, "commandReceivedAt": UTC + 1, "ackSentAt": UTC + 2}
        events.append("ack_received", "classroom/unit/ack", ack, 4_000_000, (UTC + 3) * 1_000_000)
        observed = rpc_row(events, 2, "52", True, ack, source_ns=1, completion_ns=5_000_000)
        self.assertEqual(observed["rpc_to_ack_ms"], 3)
        self.assertNotIn("gateway_to_device_ms", observed)

    def test_rpc_clock_offset_estimate_and_bound(self):
        # Board clock runs 100 ms ahead. Command takes 4 ms out, ACK 6 ms back, 2 ms on the board.
        events = Observations()
        events.append("rpc_received", "v1/devices/me/rpc/request/9", {"id": "cmd-b"}, 1_000_000, UTC * 1_000_000)
        events.append("command_published", "classroom/unit/cmd", {"id": "cmd-b"}, 2_000_000, UTC * 1_000_000)
        ack = {"id": "cmd-b", "ok": True, "actualState": True, "commandReceivedAt": UTC + 104, "ackSentAt": UTC + 106}
        events.append("ack_received", "classroom/unit/ack", ack, 3_000_000, (UTC + 12) * 1_000_000)
        row = rpc_row(events, 1, "9", True, ack, source_ns=1, completion_ns=4_000_000)
        self.assertEqual(row["clock_offset_estimate_ms"], 99)
        self.assertEqual(row["clock_offset_bound_ms"], 5)
        self.assertLessEqual(abs(100 - row["clock_offset_estimate_ms"]), row["clock_offset_bound_ms"])

    def ai_config(self, source, **changes):
        return {**self.config["ai"], "module_dir": str(source), **changes}

    def test_ai_skips_without_the_gateway_model(self):
        result = ai_benchmark.run(self.ai_config(self.folder), 30)
        self.assertEqual(result.status, "SKIPPED")
        self.assertFalse(result.rows)

    @unittest.skipUnless(AI_SOURCES, "gateway AI package not available")
    def test_ai_reuses_team_model_on_verified_held_out_sessions(self):
        result = ai_benchmark.run(self.ai_config(AI_SOURCES[0]), 30)
        self.assertEqual(result.status, "PASS")
        self.assertTrue(result.details["held_out_verified"])
        self.assertEqual(result.details["samples"], 128)
        self.assertEqual(result.details["training_overlap"], 0)
        # Same model and split as ai.train, so the result must match its stored evaluation.
        self.assertTrue(result.details["matches_training_report"])
        self.assertEqual(result.metrics["inference_ms"]["valid"], 128)
        self.assertIn("not TinyML", result.details["execution"])

    @unittest.skipUnless(AI_SOURCES, "gateway AI package not available")
    def test_ai_fails_when_model_was_not_fit_on_training_partition(self):
        copy = self.folder / "copy"
        shutil.copytree(AI_SOURCES[0] / "ai", copy / "ai", ignore=shutil.ignore_patterns("__pycache__"))
        model = json.loads((copy / "ai" / "humidity_model.json").read_text(encoding="utf-8"))
        model["centroids"]["stable"][0] += 0.5
        (copy / "ai" / "humidity_model.json").write_text(json.dumps(model), encoding="utf-8")
        result = ai_benchmark.run(self.ai_config(copy), 30)
        self.assertEqual(result.status, "FAIL")
        self.assertFalse(result.details["held_out_verified"])

    @unittest.skipUnless(AI_SOURCES, "gateway AI package not available")
    def test_ai_rejects_synthetic_sessions_labeled_as_real_sensor_data(self):
        with self.assertRaises(ValueError):
            ai_benchmark.run(self.ai_config(AI_SOURCES[0], data_origin="real_sensor"), 30)

    @unittest.skipUnless(AI_SOURCES, "gateway AI package not available")
    def test_ai_flags_evaluation_windows_seen_in_training(self):
        _, train = ai_benchmark.load_modules(AI_SOURCES[0])
        training, _ = train.split_sessions(train.synthetic_windows(261), 261)
        leaked = training[0]
        path = self.csv([{"session": "recorded-1", "label": leaked.label,
                          **{f"rh{index}": value for index, value in enumerate(leaked.humidity, 1)}}])
        result = ai_benchmark.run(self.ai_config(AI_SOURCES[0], evaluation_data=path, data_origin="real_sensor"), 1)
        self.assertEqual(result.status, "FAIL")
        self.assertEqual(result.details["training_overlap"], 1)

    def test_alarm_without_inbox_cannot_confirm_delivery(self):
        row = {"trial_id": 1, "device_id": "lab", "crossed_utc_ms": UTC, "alarm_id": "alarm-1",
               "alarm_created_utc_ms": UTC + 1000, "alarm_sample_utc_ms": UTC, "notification_id": "",
               "received_utc_ms": "", "receipt_basis": "", "outcome": "unconfirmed", "evidence_ref": "fixture"}
        observed = {**row, "trial_id": 2, "alarm_id": "alarm-2", "notification_id": "note-2", "receipt_basis": "first_observed",
                    "received_utc_ms": UTC + 5000, "outcome": "received"}
        config = {**self.config["notification"], "data_origin": "synthetic_tenant", "evidence_csv": self.csv([row, observed])}
        result = notification_benchmark.run(config, 2)
        self.assertEqual(result.status, "MANUAL REQUIRED")
        self.assertEqual(result.metrics["threshold_to_alarm_s"]["valid"], 2)
        self.assertEqual(result.metrics["threshold_to_inbox_s"]["valid"], 0)
        self.assertEqual(result.metrics["threshold_to_first_inbox_observation_s"]["valid"], 1)

    def test_ota_requires_target_version_reboot_and_reconnection(self):
        row = {"trial_id": 1, "device_id": "lab", "started_utc_ms": UTC, "completed_utc_ms": UTC + 5000,
               "before_version": "1.0.0", "expected_version": "1.1.0", "after_version": "1.1.0",
               "reboot_confirmed": "yes", "reconnected": "yes", "outcome": "success", "evidence_ref": "fixture"}
        config = {**self.config["ota"], "lab_device_id": "lab",
                  "evidence_csv": self.csv([row, {**row, "trial_id": 2, "after_version": "1.0.0"}])}
        result = ota_benchmark.run(config, hardware=True)
        self.assertEqual(result.status, "FAIL")
        self.assertEqual(result.metrics["update_duration_s"]["valid"], 1)
        self.assertEqual(result.details["invalid_trials"], 1)

    def test_charts_are_not_drawn_without_valid_observations(self):
        result = Result("telemetry", "fixture", "All trials failed.", evidence="SIMULATED - same host")
        result.rows = [{"trial": 1, "latency_ms": None, "status": "timeout"}]
        result.row_distribution("latency_ms", "ms")
        scenario = asdict(result)
        rows = [{"trial": "1", "latency_ms": "", "status": "timeout"}]
        self.assertEqual(charts.render(scenario, rows, self.folder, "fixture"), [])
        self.assertEqual(list(self.folder.glob("*.png")), [])

    def test_report_never_marks_simulated_results_as_hardware_verified(self):
        result = Result("telemetry", "simulator / same host", "Fixture.", evidence="SIMULATED - same host")
        result.rows = [{"trial": index, "latency_ms": 10.0 + index, "status": "ok"} for index in range(1, 4)]
        result.row_distribution("latency_ms", "ms")
        raw = self.folder / "results" / "raw"
        raw.mkdir(parents=True)
        self.csv(result.rows, "results/raw/fixture-telemetry.csv")
        record = {**asdict(result), "raw_rows": 3, "raw_file": "results/raw/fixture-telemetry.csv"}
        record.pop("rows")
        bundle = {"run_id": "fixture", "environment": {"started_utc": "fixture", "mode": "simulator", "OS": "test"},
                  "requested_trials": 3, "configured_minimum_valid_trials": 3, "effective_minimum_valid_trials": 3,
                  "scenarios": [record]}
        (self.folder / "results" / "summary.json").write_text(json.dumps(bundle), encoding="utf-8")
        generate(self.folder)
        report = (self.folder / "TEST_REPORT.md").read_text(encoding="utf-8")
        self.assertIn("No result in this report is hardware-verified", report)
        self.assertIn("| PASS | SIMULATED - same host | No |", report)
        self.assertTrue((self.folder / "charts" / "fixture-telemetry-latency.png").is_file())

    def test_example_report_is_labeled_as_example_data(self):
        report = example_report.build(self.folder / "example").read_text(encoding="utf-8")
        self.assertIn("EXAMPLE DATA. Illustrative only, not measurements.", report)
        self.assertNotIn("SIMULATED", report)
        self.assertNotIn("| Yes |", report)
        self.assertEqual(len(list((self.folder / "example" / "charts").glob("*.png"))), 2)


class SimulatorSmokeTest(unittest.TestCase):
    def test_network_scenarios_run_end_to_end_on_loopback(self):
        with TemporaryDirectory() as folder:
            command = [sys.executable, "-m", "testing.run_tests", "--trials", "2", "--test", "telemetry",
                       "--test", "rpc", "--test", "mqtt", "--output-dir", folder]
            completed = subprocess.run(command, cwd=REPOSITORY, capture_output=True, text=True, timeout=120)
            self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
            bundle = json.loads((Path(folder) / "results" / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual({item["name"]: item["status"] for item in bundle["scenarios"]},
                             {"telemetry": "PASS", "rpc": "PASS", "mqtt": "PASS"})
            self.assertTrue(all(item["evidence"].startswith("SIMULATED") for item in bundle["scenarios"]))
            self.assertTrue(list((Path(folder) / "charts").glob("*.png")))


if __name__ == "__main__":
    unittest.main()
