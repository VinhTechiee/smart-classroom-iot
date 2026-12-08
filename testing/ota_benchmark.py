"""Analyze operator-observed native CoreIOT OTA trials without starting updates."""

from .latency_analyzer import Result, elapsed
from .notification_benchmark import evidence_rows, timestamp


def run(config, *, hardware):
    result = Result("ota", "lab OTA / operator evidence", "Native CoreIOT assignment to first verified post-reboot telemetry.")
    result.notes.append("The analyzer reads evidence only. Use the documented native OTA lab procedure and capture serial boot and reconnection evidence.")
    result.criterion = ("Every attempt reaches the expected version with confirmed reboot and reconnection, with at least "
                        f"{config['minimum_successful_trials']} successful updates.")
    if not hardware or not config["evidence_csv"]:
        result.status = "MANUAL REQUIRED"
        result.notes.append("Provide operator evidence from an isolated OTA lab board in hardware mode.")
        return result
    if not config["lab_device_id"]:
        raise ValueError("Configure ota.lab_device_id for the isolated native OTA board")
    minimum = config["minimum_successful_trials"]
    if type(minimum) is not int or minimum < 2:
        raise ValueError("OTA minimum_successful_trials must be an integer of at least two")
    result.evidence = "HARDWARE - operator-recorded lab OTA"
    fields = {"trial_id", "device_id", "started_utc_ms", "completed_utc_ms", "before_version", "expected_version",
              "after_version", "reboot_confirmed", "reconnected", "outcome", "evidence_ref"}
    seen = set()
    success_count = failed_count = 0
    for row in evidence_rows(config["evidence_csv"], fields):
        start = timestamp(row["started_utc_ms"])
        end = timestamp(row["completed_utc_ms"])
        status = "invalid"
        duration = None
        trial = row["trial_id"]
        if (row["device_id"] == config["lab_device_id"] and trial and trial not in seen and row["evidence_ref"] and
                start is not None and row["before_version"] and row["expected_version"] and
                row["before_version"] != row["expected_version"] and
                row["reboot_confirmed"] in ("yes", "no", "unknown") and row["reconnected"] in ("yes", "no", "unknown")):
            seen.add(trial)
            if row["outcome"] == "failed":
                status = "failed"
            if (row["outcome"] == "success" and row["after_version"] == row["expected_version"] and
                    row["reboot_confirmed"] == row["reconnected"] == "yes"):
                duration = elapsed(start, end, 1000, minimum=1)
                if duration is not None:
                    status = "success"
        success_count += status == "success"
        failed_count += status == "failed"
        result.rows.append({**row, "status": status, "update_duration_s": duration})
    result.row_distribution("update_duration_s", "s")
    result.percentage("update_success_rate", success_count, success_count + failed_count)
    result.details.update(successful_updates=success_count, failed_updates=failed_count,
                          invalid_trials=len(result.rows) - success_count - failed_count)
    result.require_trials("update_duration_s", minimum)
    if success_count != len(result.rows):
        result.fail("At least one attempt failed or lacks valid reboot, version or reconnection evidence.")
    return result
