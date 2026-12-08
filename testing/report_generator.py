"""Regenerate the Chapter 4 Markdown report and charts from the saved summary and raw CSVs."""

import argparse
import csv
import json
from pathlib import Path

from . import charts


ROOT = Path(__file__).resolve().parent
TITLES = {
    "telemetry": "Sensor-to-cloud telemetry latency", "rpc": "RPC control latency", "mqtt": "MQTT delivery rate",
    "ai": "Gateway AI classification", "notification": "Humidity notification response time",
    "ota": "OTA update duration",
}
PENDING = ("SKIPPED", "MANUAL REQUIRED")
HEADLINES = {
    "telemetry": ("latency_ms",), "rpc": ("gateway_to_device_ms", "rpc_to_ack_ms", "client_round_trip_ms"),
    "mqtt": ("throughput_msg_s",), "ai": ("inference_ms",),
    "notification": ("threshold_to_alarm_s", "alarm_to_inbox_s", "threshold_to_inbox_s"),
    "ota": ("update_duration_s",),
}
RATES = {
    "rpc": ("timeout_rate", "command_failure_rate"), "mqtt": ("delivery_rate",),
    "ai": ("accuracy", "macro_precision", "macro_recall", "macro_f1"),
    "notification": ("confirmed_delivery_rate",), "ota": ("update_success_rate",),
}
STILL_REQUIRED = {
    "telemetry": "Lab board with the measurement firmware, CoreIOT receipt RuleChain node, documented clock sync.",
    "rpc": "Lab board with the measurement firmware, CoreIOT REST access and `--confirm-lab-rpc`.",
    "mqtt": "Hardware-mode run through the lab broker over the classroom network.",
    "ai": "Labeled real classroom humidity recordings (`session,label,rh1..rh6`).",
    "notification": "CoreIOT tenant with the humidity rule and approved-recipient inbox evidence.",
    "ota": "Isolated OTA lab board, reviewed 1.0.0 and 1.1.0 images, operator evidence CSV.",
}
HARDWARE_KEYS = ("hardware", "device", "device_id", "profile", "network", "broker", "cloud", "tenant_version",
                 "clock_evidence", "max_clock_error_ms")


def label(name):
    return name.replace("_", " ")


def metric_label(name):
    for suffix in ("_msg_s", "_pct", "_ms", "_s"):
        if name.endswith(suffix):
            name = name.removesuffix(suffix)
            break
    return label(name).replace("rpc", "RPC").replace("ack", "ACK")


def value(item):
    if item is None:
        return "—"
    if isinstance(item, bool):
        return "yes" if item else "no"
    if isinstance(item, float):
        return f"{item:.4g}"
    return str(item).replace("|", "\\|").replace("\n", " ")


def evidence(scenario):
    if not scenario["raw_rows"]:
        return "Not measured"
    if scenario["status"] in PENDING:
        return f"{scenario['evidence']} (incomplete)"
    return scenario["evidence"]


def hardware_verified(scenario):
    return scenario["status"] == "PASS" and scenario["evidence"].startswith("HARDWARE")


def read_rows(output, scenario):
    if not scenario["raw_file"]:
        return []
    with (output / scenario["raw_file"]).open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def valid(metrics, key):
    metric = metrics.get(key)
    return metric if metric and metric.get("valid") else None


def discussion(scenario):
    """Plain statements computed from the recorded metrics. No interpretation beyond the numbers."""
    if not scenario["raw_rows"]:
        return []
    name, metrics, details = scenario["name"], scenario["metrics"], scenario["details"]
    lines = []
    if name == "telemetry" and (latency := valid(metrics, "latency_ms")):
        lines.append(f"Median latency was {value(latency['median'])} ms (mean {value(latency['mean'])} ms, "
                     f"P95 {value(latency['p95'])} ms, maximum {value(latency['max'])} ms) over "
                     f"{latency['valid']} of {latency['trials']} trials.")
        if latency["max"] > 2 * latency["p95"]:
            lines.append("The maximum exceeds twice the P95, so isolated outliers raise the mean. "
                         "The median better represents a typical reading.")
    if name == "rpc":
        components = [(key, valid(metrics, key)) for key in (
            "gateway_processing_ms", "gateway_to_device_ms", "device_processing_ms", "device_to_gateway_ack_ms")]
        components = [(key, metric) for key, metric in components if metric]
        total = valid(metrics, "rpc_to_ack_ms")
        if components and total:
            key, largest = max(components, key=lambda item: item[1]["median"])
            lines.append(f"The largest median stage was {metric_label(key)} at {value(largest['median'])} ms "
                         f"(range {value(largest['min'])}–{value(largest['max'])} ms) of the "
                         f"{value(total['median'])} ms median gateway round trip.")
        lines.append(f"{details.get('timed_out_commands', 0)} of {details.get('attempted_trials', 0)} commands timed out "
                     f"and {details.get('failed_commands', 0)} failed in total.")
        if "board_clock_offset_median_ms" in details:
            lines.append(f"The NTP-style board clock offset estimate had a median of "
                         f"{value(details['board_clock_offset_median_ms'])} ms with a worst-case bound of "
                         f"±{value(details['board_clock_offset_max_bound_ms'])} ms.")
    if name == "mqtt" and "totals" in details:
        totals, rate = details["totals"], metrics["delivery_rate"]["percentage"]
        lines.append(f"{totals['unique_received']} of {totals['published']} accepted publications arrived "
                     f"({value(rate)} %), with {totals['missing']} missing, {totals['duplicates']} duplicates and "
                     f"{totals['publish_failures']} publish failures.")
        if throughput := valid(metrics, "throughput_msg_s"):
            lines.append(f"Throughput averaged {value(throughput['mean'])} messages/s "
                         f"(range {value(throughput['min'])}–{value(throughput['max'])}).")
    if name == "ai" and "confusion_matrix" in details:
        labels, rows = details["confusion_matrix"]["labels"], details["confusion_matrix"]["rows"]
        lines.append(f"Accuracy was {value(metrics['accuracy']['percentage'])} % "
                     f"({metrics['accuracy']['numerator']}/{metrics['accuracy']['denominator']} windows) and macro-F1 "
                     f"{value(metrics['macro_f1']['percentage'])} %.")
        scores = {item: metrics[f"f1[{item}]"]["percentage"] or 0 for item in labels}
        weakest = min(scores, key=scores.get)
        lines.append(f"The weakest class was `{weakest}` (F1 {value(scores[weakest])} %, recall "
                     f"{value(metrics[f'recall[{weakest}]']['percentage'])} %).")
        errors = [(rows[a][p], labels[a], labels[p]) for a in range(len(labels)) for p in range(len(labels))
                  if a != p and rows[a][p]]
        if errors:
            count, actual, predicted = max(errors)
            lines.append(f"The most frequent error was `{actual}` classified as `{predicted}` ({count} windows).")
        if inference := valid(metrics, "inference_ms"):
            lines.append(f"Median inference took {value(inference['median'])} ms "
                         f"({value(inference['median'] * 1000)} µs), P95 {value(inference['p95'])} ms.")
    if name == "notification":
        lines.append(f"{details.get('confirmed_deliveries', 0)} deliveries were confirmed in the recipient inbox, "
                     f"{details.get('confirmed_missing', 0)} were confirmed missing and "
                     f"{details.get('invalid_or_unconfirmed', 0)} trial(s) lack valid confirmation.")
        for key in ("threshold_to_alarm_s", "threshold_to_inbox_s"):
            if metric := valid(metrics, key):
                lines.append(f"{metric_label(key).capitalize()} had a median of {value(metric['median'])} s "
                             f"(maximum {value(metric['max'])} s).")
    if name == "ota" and (duration := valid(metrics, "update_duration_s")):
        lines.append(f"{details['successful_updates']} updates were verified after reboot. Median duration was "
                     f"{value(duration['median'])} s (range {value(duration['min'])}–{value(duration['max'])} s).")
    return lines


def limitations(bundle):
    scenarios = {scenario["name"]: scenario for scenario in bundle["scenarios"]}
    environment = bundle["environment"]
    items = []
    if any(evidence(item).startswith("SIMULATED") for item in scenarios.values()):
        items.append("Simulated scenarios run every component on one PC over loopback MQTT, with an MQTT client "
                     "standing in for CoreIOT. They measure the gateway software path. They exclude Wi-Fi, the "
                     "Internet link, CoreIOT processing, ESP32 sensor sampling and actuator motion, so they are not "
                     "end-to-end hardware latency.")
    if (mqtt := scenarios.get("mqtt")) and evidence(mqtt).startswith("SIMULATED"):
        items.append("The loopback aMQTT broker differs from the lab Mosquitto broker, and loopback TCP has no "
                     "wireless loss. The delivery rate is an upper bound for the classroom network.")
    if (ai := scenarios.get("ai")) and ai["status"] not in PENDING:
        details = ai["details"]
        if details.get("data_origin") == "synthetic":
            items.append("The classifier was evaluated on synthetic sessions from `ai.train`. Its accuracy on real "
                         "classroom humidity recordings was not measured.")
        if details.get("module_source") not in (None, "this checkout"):
            items.append(f"The AI package was loaded from a copy of revision `{details['module_source']}` "
                         "because this branch does not contain `ai/`. The gateway bridge on this branch does not "
                         "call the model.")
        inference = valid(ai["metrics"], "inference_ms")
        if details.get("timer_resolution_ns") and inference and inference["median"]:
            share = details["timer_resolution_ns"] / (inference["median"] * 1e6) * 100
            items.append(f"Each inference time carries up to {details['timer_resolution_ns']} ns of timer "
                         f"quantization, about {share:.1f} % of the median. Single-window timings also include "
                         "interpreter and scheduler noise, which the occasional slow outlier reflects.")
    if bundle["environment"]["mode"] == "hardware":
        items.append(f"Cross-machine one-way latencies depend on the documented clock error bound "
                     f"({value(environment.get('max_clock_error_ms'))} ms) plus millisecond timestamp quantization.")
    for name in ("telemetry", "rpc", "notification", "ota"):
        if (scenario := scenarios.get(name)) and scenario["status"] in PENDING:
            state = "is incomplete" if scenario["raw_rows"] else "was not measured"
            items.append(f"{TITLES[name]} {state} in this run ({scenario['status']}). "
                         f"Requires: {STILL_REQUIRED[name]}")
    items.append(f"Each figure comes from one run on one host ({environment.get('OS', 'unknown OS')}). "
                 "Background load and operating system scheduling add jitter that a repeat run will not reproduce.")
    return items


def generate(output):
    bundle = json.loads((output / "results" / "summary.json").read_text(encoding="utf-8"))
    run_id, scenarios = bundle["run_id"], bundle["scenarios"]
    directory = output / "charts"
    directory.mkdir(parents=True, exist_ok=True)
    table_number = figure_number = 0

    def table(caption):
        nonlocal table_number
        table_number += 1
        return [f"**Table 4.{table_number}.** {caption}", ""]

    lines = ["# Chapter 4 · Testing and Evaluation", ""]
    if bundle.get("example"):
        lines.extend(["> **EXAMPLE DATA. Illustrative only, not measurements.** This report shows the layout of "
                      "operator-evidence sections. Do not cite any value from it.", ""])
    verified = [TITLES[item["name"]] for item in scenarios if hardware_verified(item)]
    lines.extend([
        f"Run `{run_id}`, started {bundle['environment']['started_utc']} in **{bundle['environment']['mode']}** mode. "
        "[Summary CSV](results/summary.csv) · [Summary JSON](results/summary.json)", "",
        "> **Evidence notice.** " + (f"Hardware-verified in this run: {', '.join(verified)}." if verified else
                                     "No result in this report is hardware-verified.")
        + " Each scenario states its evidence level."
        + (" SIMULATED results come from one PC and do not measure the physical classroom."
           if any(item["evidence"].startswith("SIMULATED") for item in scenarios) else ""), "",
        "## 4.1 Test Environment and Scenarios", "",
        "### 4.1.1 Hardware and software configuration", "",
    ])
    environment = bundle["environment"]
    lines.extend(table("Hardware and network configuration."))
    lines.extend(["| Item | Value |", "| --- | --- |"])
    lines.extend(f"| {label(key)} | {value(environment[key])} |" for key in HARDWARE_KEYS if key in environment)
    lines.extend([""] + table("Software configuration."))
    lines.extend(["| Item | Value |", "| --- | --- |"])
    lines.extend(f"| {label(key)} | {value(item)} |" for key, item in environment.items()
                 if key not in HARDWARE_KEYS and key not in ("started_utc", "mode"))
    lines.extend(["", "### 4.1.2 Test scenarios", ""])
    lines.extend(table("Scenarios, repetitions, pass criteria and evidence level."))
    lines.extend(["| Scenario | Method | Observations | Pass criterion | Evidence level |",
                  "| --- | --- | ---: | --- | --- |"])
    for scenario in scenarios:
        lines.append(f"| {TITLES[scenario['name']]} | {value(scenario['description'])} | {scenario['raw_rows']} | "
                     f"{value(scenario['criterion']) if scenario['criterion'] else '—'} | {evidence(scenario)} |")
    network = [TITLES[item["name"]] for item in scenarios if item["name"] in ("telemetry", "rpc", "mqtt")]
    if network:
        lines.extend(["", f"{', '.join(network)}: **{bundle['requested_trials']}** repetitions each (trials, or "
                      "batches for MQTT)."])
    lines.extend(["", f"Each latency metric needs at least **{bundle['effective_minimum_valid_trials']}** valid "
                  "trials to pass."])
    if bundle["requested_trials"] < bundle["configured_minimum_valid_trials"]:
        lines.extend(["", "This run used fewer repetitions than the configured chapter minimum of "
                      f"{bundle['configured_minimum_valid_trials']}."])
    lines.extend([
        "", "### 4.1.3 Statistics", "",
        "Each latency and duration metric reports the number of valid trials, mean, minimum, maximum, median, "
        "sample standard deviation and P95 (linear interpolation between order statistics). Failed, timed-out and "
        "invalid trials are excluded from these statistics and counted separately. They are never replaced by zero. "
        "Rates report numerator, denominator and percentage. A dash means no valid observation exists.", "",
        "## 4.2 Measurement Results", "",
    ])
    lines.extend(table("Latency and duration summary (valid trials only)."))
    lines.extend(["| Scenario | Metric | Unit | Valid / trials | Mean | Min | Max | Median | Std dev | P95 |",
                  "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"])
    for scenario in scenarios:
        for key in HEADLINES[scenario["name"]]:
            if metric := scenario["metrics"].get(key):
                numbers = " | ".join(value(metric[field]) for field in ("mean", "min", "max", "median", "stddev", "p95"))
                lines.append(f"| {TITLES[scenario['name']]} | {metric_label(key)} | {metric['unit']} | "
                             f"{metric['valid']} / {metric['trials']} | {numbers} |")
    lines.extend([""] + table("Rate summary."))
    lines.extend(["| Scenario | Metric | Numerator | Denominator | % |", "| --- | --- | ---: | ---: | ---: |"])
    for scenario in scenarios:
        for key in RATES.get(scenario["name"], ()):
            if metric := scenario["metrics"].get(key):
                lines.append(f"| {TITLES[scenario['name']]} | {label(key)} | {value(metric.get('numerator'))} | "
                             f"{value(metric.get('denominator'))} | {value(metric['percentage'])} |")
    lines.append("")

    for scenario in scenarios:
        name = scenario["name"]
        lines.extend([f"### {TITLES[name]} · {scenario['status']}", "",
                      f"Evidence level: **{evidence(scenario)}**. Raw observations: **{scenario['raw_rows']}**."
                      + (f" [Raw CSV]({scenario['raw_file']})" if scenario["raw_file"] else ""), ""])
        distributions = {key: metric for key, metric in scenario["metrics"].items() if "valid" in metric}
        if distributions:
            lines.extend(table(f"{TITLES[name]}: all measured distributions."))
            lines.extend(["| Metric | Unit | Trials | Valid | Excluded | Mean | Min | Max | Median | Std dev | P95 |",
                          "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"])
            for key, metric in distributions.items():
                numbers = " | ".join(value(metric[field]) for field in (
                    "unit", "trials", "valid", "excluded", "mean", "min", "max", "median", "stddev", "p95"))
                lines.append(f"| {metric_label(key)} | {numbers} |")
            lines.append("")
        percentages = {key: metric for key, metric in scenario["metrics"].items() if "percentage" in metric}
        if percentages:
            lines.extend(table(f"{TITLES[name]}: rates."))
            lines.extend(["| Metric | Numerator | Denominator | % |", "| --- | ---: | ---: | ---: |"])
            for key, metric in percentages.items():
                lines.append(f"| {value(label(key))} | {value(metric.get('numerator'))} | "
                             f"{value(metric.get('denominator'))} | {value(metric['percentage'])} |")
            lines.append("")
        details = scenario["details"]
        scalars = {key: item for key, item in details.items() if not isinstance(item, (dict, list))}
        scalars.update(details.get("totals", {}))
        scalars.update(details.get("outcomes", {}))
        if scalars:
            lines.extend(table(f"{TITLES[name]}: scenario details."))
            lines.extend(["| Detail | Value |", "| --- | --- |"])
            lines.extend(f"| {label(key)} | {value(item)} |" for key, item in scalars.items())
            lines.append("")
        figures = charts.render(scenario, read_rows(output, scenario), directory, run_id)
        for filename, caption in figures:
            figure_number += 1
            lines.extend([f"![{caption}](charts/{filename})", "",
                          f"**Figure 4.{figure_number}.** {caption} ({evidence(scenario)})", ""])
        if not figures:
            lines.extend(["No figure: this run collected no valid observations for this scenario.", ""])

    lines.extend(["## 4.3 Evaluation", "", "### 4.3.1 Results against the pass criteria", ""])
    lines.extend(table("Scenario outcome, evidence level and hardware verification."))
    lines.extend(["| Scenario | Status | Evidence level | Hardware-verified | Still required for hardware evidence |",
                  "| --- | --- | --- | --- | --- |"])
    for scenario in scenarios:
        done = hardware_verified(scenario)
        lines.append(f"| {TITLES[scenario['name']]} | {scenario['status']} | {evidence(scenario)} | "
                     f"{'Yes' if done else 'No'} | {'—' if done else STILL_REQUIRED[scenario['name']]} |")
    lines.extend(["", "PASS applies only to the evidence level shown. SKIPPED and MANUAL REQUIRED mean the "
                  "evidence is pending, not that the feature failed.", "", "### 4.3.2 Discussion", ""])
    for scenario in scenarios:
        statements = discussion(scenario)
        notes = scenario["notes"]
        if not statements and not notes:
            continue
        lines.append(f"**{TITLES[scenario['name']]}.** " + " ".join(statements))
        lines.extend(f"- {note}" for note in notes)
        lines.append("")
    lines.extend(["### 4.3.3 Limitations", ""])
    lines.extend(f"- {item}" for item in limitations(bundle))
    (output / "TEST_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT)
    args = parser.parse_args()
    try:
        generate(args.output_dir.resolve())
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))
    print(args.output_dir.resolve() / "TEST_REPORT.md")


if __name__ == "__main__":
    main()
