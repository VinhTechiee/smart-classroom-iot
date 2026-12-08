"""Write an EXAMPLE DATA report that shows how the operator-evidence sections render.

Every value below is invented for layout review. The rows go through the real notification and OTA
analyzers, but the report carries an EXAMPLE DATA banner, every chart and table carries an EXAMPLE
DATA evidence label, and the output defaults to build/, never testing/results.
"""

import argparse
import csv
import platform
from datetime import datetime, timezone
from pathlib import Path

from . import notification_benchmark, ota_benchmark
from .run_tests import ROOT, load_config, save


EXAMPLE = "EXAMPLE DATA (invented, not a measurement)"
START = 1_767_225_600_000  # 2026-01-01T00:00:00Z, a fixed fictional origin.


def notification_rows():
    rows = []
    timings = ((1800, 640, "inbox_timestamp"), (2350, 910, "inbox_timestamp"), (1500, None, "first_observed"),
               (2100, 720, "inbox_timestamp"))
    for trial, (alarm_ms, inbox_ms, basis) in enumerate(timings, 1):
        crossed = START + trial * 600_000
        received = crossed + alarm_ms + (inbox_ms if inbox_ms is not None else 4000)
        rows.append({"trial_id": trial, "device_id": "example-device", "crossed_utc_ms": crossed,
                     "alarm_id": f"example-alarm-{trial}", "alarm_created_utc_ms": crossed + alarm_ms,
                     "alarm_sample_utc_ms": crossed, "notification_id": f"example-note-{trial}",
                     "received_utc_ms": received, "receipt_basis": basis, "outcome": "received",
                     "evidence_ref": "EXAMPLE"})
    crossed = START + 5 * 600_000
    rows.append({"trial_id": 5, "device_id": "example-device", "crossed_utc_ms": crossed,
                 "alarm_id": "example-alarm-5", "alarm_created_utc_ms": crossed + 1900, "alarm_sample_utc_ms": crossed,
                 "notification_id": "", "received_utc_ms": "", "receipt_basis": "", "outcome": "unconfirmed",
                 "evidence_ref": "EXAMPLE"})
    return rows


def ota_rows():
    rows = []
    for trial, (seconds, after, outcome) in enumerate(((74.2, "1.1.0", "success"), (81.6, "1.1.0", "success"),
                                                       (None, "1.0.0", "failed")), 1):
        began = START + trial * 3_600_000
        rows.append({"trial_id": trial, "device_id": "example-ota-board", "started_utc_ms": began,
                     "completed_utc_ms": began + int(seconds * 1000) if seconds else "",
                     "before_version": "1.0.0", "expected_version": "1.1.0", "after_version": after,
                     "reboot_confirmed": "yes", "reconnected": "yes", "outcome": outcome, "evidence_ref": "EXAMPLE"})
    return rows


def write(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    return str(path)


def build(output):
    output.mkdir(parents=True, exist_ok=True)
    config = load_config(ROOT / "config.yaml")
    notification = {**config["notification"], "data_origin": "synthetic_tenant",
                    "evidence_csv": write(output / "example-notification-evidence.csv", notification_rows())}
    ota = {**config["ota"], "lab_device_id": "example-ota-board",
           "evidence_csv": write(output / "example-ota-evidence.csv", ota_rows())}
    results = [notification_benchmark.run(notification, 3), ota_benchmark.run(ota, hardware=True)]
    for result in results:
        result.evidence = EXAMPLE
        result.notes.insert(0, "EXAMPLE DATA. These rows were invented to show the report layout.")
    now = datetime.now(timezone.utc)
    save(output, results, {
        "run_id": "EXAMPLE-" + now.strftime("%Y%m%dT%H%M%SZ"), "example": True,
        "environment": {"started_utc": now.isoformat(), "mode": "example", "OS": platform.platform(),
                        "hardware": EXAMPLE, "Python": platform.python_version()},
        "requested_trials": 3, "configured_minimum_valid_trials": 3, "effective_minimum_valid_trials": 3,
    })
    return output / "TEST_REPORT.md"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT.parent / "build" / "chapter4-example")
    args = parser.parse_args()
    output = args.output_dir.resolve()
    if output == ROOT or ROOT in output.parents:
        parser.error("Write example reports outside testing/ so they cannot replace measured results")
    print(build(output))


if __name__ == "__main__":
    main()
