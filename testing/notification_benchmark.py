"""Analyze threshold, alarm and recipient inbox evidence for the humidity rule."""

import csv
from pathlib import Path
from uuid import UUID

from shared.cloud_config import read_environment
from tests.coreiot.platform_smoke import SandboxAPI
from .latency_analyzer import Result, elapsed


def evidence_rows(path, required):
    with Path(path).open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if not required.issubset(reader.fieldnames or ()):
            raise ValueError("Evidence CSV is missing columns: " + ", ".join(sorted(required - set(reader.fieldnames or ()))))
        for row in reader:
            if None in row or None in row.values():
                raise ValueError("Evidence CSV row has the wrong number of columns")
            yield {key: value.strip() for key, value in row.items()}


def timestamp(raw):
    return int(raw) if raw.isascii() and raw.isdigit() and int(raw) >= 1_704_067_200_000 else None


def coreiot_alarm(api, alarm_id):
    record = api.request(f"/api/alarm/{UUID(alarm_id)}")
    originator = record.get("originator") or {}
    details = record.get("details") or {}
    if (record.get("type") != "Classroom High Humidity" or originator.get("entityType") != "DEVICE" or
            originator.get("id") != str(api.entity_id)):
        raise ValueError("Alarm type or originator differs from the configured humidity scenario")
    return record.get("createdTime"), details.get("sampleTs")


def run(config, minimum, env_file=None):
    result = Result("notification", "manual recipient confirmation", "Time the CoreIOT humidity alarm and approved Web inbox.")
    result.criterion = (f"Every trial has recipient-inbox confirmation of delivery, no confirmed non-delivery or "
                        f"invalid evidence, and at least {minimum} confirmed deliveries.")
    result.notes.append("A recipient inbox record provides delivery evidence. Alarm creation and Sent status measure platform processing.")
    path = config["evidence_csv"]
    if not path:
        result.status = "MANUAL REQUIRED"
        result.notes.append("Follow the README inbox procedure and supply a notification evidence CSV.")
        return result
    origins = {"synthetic_tenant": "CoreIOT tenant / synthetic telemetry", "hardware_tenant": "CoreIOT tenant / physical sensor declared"}
    if config["data_origin"] not in origins:
        raise ValueError("Notification data_origin must be synthetic_tenant or hardware_tenant")
    result.scope = origins[config["data_origin"]] + " / operator evidence"
    result.evidence = ("HARDWARE - physical sensor, operator-confirmed inbox" if config["data_origin"] == "hardware_tenant"
                       else "CoreIOT TENANT - synthetic telemetry, operator-confirmed inbox")
    api = None
    if config["fetch_alarm_times"] is True:
        values = read_environment(env_file)
        api = SandboxAPI(values["COREIOT_TENANT_URL"], values["COREIOT_REST_AUTH"], UUID(values["BENCHMARK_COREIOT_ENTITY_ID"]))
        result.notes.append("Alarm creation and the triggering sample timestamp were fetched by alarm ID.")
    fields = {"trial_id", "device_id", "crossed_utc_ms", "alarm_id", "alarm_created_utc_ms", "alarm_sample_utc_ms",
              "notification_id", "received_utc_ms", "receipt_basis", "outcome", "evidence_ref"}
    seen_trials, seen_alarms, seen_notifications = set(), set(), set()
    received = failed = 0
    for row in evidence_rows(path, fields):
        if api and row["alarm_id"]:
            try:
                created, sample_ts = coreiot_alarm(api, row["alarm_id"])
            except (OSError, ValueError) as error:
                row.update(alarm_created_utc_ms="", alarm_sample_utc_ms="", alarm_lookup_error=type(error).__name__)
            else:
                row.update(alarm_created_utc_ms=str(created), alarm_sample_utc_ms=str(sample_ts))
        crossed, alarm, sample, inbox = (timestamp(row[key]) for key in
            ("crossed_utc_ms", "alarm_created_utc_ms", "alarm_sample_utc_ms", "received_utc_ms"))
        alarm_id, inbox_id, key = row["alarm_id"], row["notification_id"], (row["device_id"], row["trial_id"])
        alarm_s = delivery_s = alarm_to_inbox_s = observation_s = None
        status = "invalid"
        if all(key) and key not in seen_trials and row["evidence_ref"] and crossed is not None and (
            row["outcome"] in ("received", "not_received", "unconfirmed")
        ):
            seen_trials.add(key)
            if crossed == sample and alarm_id and alarm_id not in seen_alarms:
                alarm_s = elapsed(crossed, alarm, 1000)
                if alarm_s is not None:
                    seen_alarms.add(alarm_id)
            if (row["outcome"] in ("not_received", "unconfirmed") and
                    not (row["received_utc_ms"] or inbox_id) and (not alarm_id or alarm_s is not None)):
                status = row["outcome"]
            if (row["outcome"] == "received" and alarm_s is not None and inbox_id and inbox_id not in seen_notifications and
                    row["receipt_basis"] in ("inbox_timestamp", "first_observed")):
                since_alarm = elapsed(alarm, inbox, 1000)
                if since_alarm is not None:
                    since_crossing = elapsed(crossed, inbox, 1000)
                    if row["receipt_basis"] == "inbox_timestamp":
                        alarm_to_inbox_s = since_alarm
                        delivery_s = since_crossing
                    else:
                        observation_s = since_crossing
                    seen_notifications.add(inbox_id)
                    status = "received"
        if row.get("alarm_lookup_error"):
            status = "invalid"
        received += status == "received"
        failed += status == "not_received"
        result.rows.append({**row, "status": status, "threshold_to_alarm_s": alarm_s,
                            "alarm_to_inbox_s": alarm_to_inbox_s, "threshold_to_inbox_s": delivery_s,
                            "threshold_to_first_inbox_observation_s": observation_s})
    for metric in ("threshold_to_alarm_s", "alarm_to_inbox_s", "threshold_to_inbox_s",
                   "threshold_to_first_inbox_observation_s"):
        result.row_distribution(metric, "s")
    result.percentage("confirmed_delivery_rate", received, received + failed)
    result.details.update(confirmed_deliveries=received, confirmed_missing=failed,
                          invalid_or_unconfirmed=len(result.rows) - received - failed)
    if result.metrics["threshold_to_first_inbox_observation_s"]["valid"]:
        result.notes.append("Time to first inbox observation is a polling upper bound on delivery latency.")
    if failed or any(row["status"] == "invalid" for row in result.rows):
        result.fail("Some trials have invalid evidence or confirmed non-delivery.")
    elif received < minimum or received != len(result.rows):
        result.status = "MANUAL REQUIRED"
        result.notes.append(f"Complete inbox evidence for each attempted trial and provide at least {minimum} confirmations.")
    return result
