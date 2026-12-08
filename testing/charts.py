"""Report figures for Chapter 4, drawn only from the observations a run collected.

Each function returns a list of (filename, caption) pairs. A scenario without valid observations
gets no figure, so a chart can never stand in for a missing measurement.
"""

import textwrap
from statistics import fmean

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.lines import Line2D
from matplotlib.ticker import MaxNLocator, PercentFormatter


INK, MUTED, GRID = "#191919", "#666666", "#e7e7e7"
# Categorical slots 1-3 of the validated reference palette (all-pairs CVD-safe on white).
SERIES = ("#257de0", "#f47230", "#00b894")
# Status color for failed or missing trials. Always paired with an x marker and a legend label.
CRITICAL = "#dc3c3d"
BLUES = LinearSegmentedColormap.from_list(
    "chapter4_blues", ["#ffffff", "#cce3fd", "#84b9f3", "#338ced", "#1b64be", "#0e3d7e"])
STYLE = {
    "font.size": 9.5, "axes.titlesize": 10, "axes.labelsize": 9.5, "axes.edgecolor": MUTED,
    "axes.labelcolor": INK, "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
    "axes.axisbelow": True, "grid.color": GRID, "grid.linewidth": 0.8, "grid.linestyle": "-",
    "xtick.color": MUTED, "ytick.color": MUTED, "legend.frameon": False, "legend.fontsize": 8.5,
    "figure.facecolor": "white", "savefig.facecolor": "white",
}
RPC_STAGES = (
    ("gateway_processing_ms", "Gateway processing\nRPC received to command published"),
    ("gateway_to_device_ms", "Command delivery\ngateway to device"),
    ("device_processing_ms", "Device processing\ncommand received to ACK sent"),
    ("device_to_gateway_ack_ms", "ACK delivery\ndevice to gateway"),
    ("rpc_to_ack_ms", "Gateway round trip\nRPC received to ACK received"),
    ("client_round_trip_ms", "Client round trip\nRPC request to RPC response"),
)


def number(raw):
    if raw in (None, ""):
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def fmt(value):
    return f"{value:.4g}"


def figure(title, subtitle, *, size=(8.6, 4.2), nrows=1, ncols=1, **options):
    """Create a figure with a left-aligned title and a muted subtitle above the plots."""
    lines = textwrap.wrap(subtitle, width=int(15 * size[0]))
    reserve = 0.42 + 0.16 * len(lines)
    fig, axes = plt.subplots(nrows, ncols, figsize=size, layout="constrained", squeeze=False, **options)
    fig.get_layout_engine().set(rect=(0, 0, 1, 1 - reserve / size[1]))
    fig.text(0.012, 1 - 0.1 / size[1], title, ha="left", va="top", fontsize=12, fontweight="semibold", color=INK)
    fig.text(0.012, 1 - 0.36 / size[1], "\n".join(lines), ha="left", va="top", fontsize=8.5, color=MUTED,
             linespacing=1.35)
    return fig, axes


def save(fig, context, key):
    filename = f"{context['run_id']}-{key}.png"
    fig.savefig(context["directory"] / filename, dpi=200)
    plt.close(fig)
    return filename


def subtitle(context, *parts):
    scenario = context["scenario"]
    return " · ".join([scenario["evidence"], *[part for part in parts if part], f"run {context['run_id']}"])


def reference_lines(axis, marks, unit):
    """Draw labeled horizontal statistic lines, nudging labels apart when the values are close."""
    low, high = axis.get_ylim()
    placed = []
    for value, name, color in sorted(marks):
        offset = 0
        for other in placed:
            if abs(other - value) < 0.05 * (high - low):
                offset += 9
        placed.append(value)
        axis.axhline(value, color=color, linewidth=1, zorder=1)
        axis.annotate(f"{name} {fmt(value)} {unit}", xy=(1, value), xycoords=("axes fraction", "data"),
                      xytext=(4, offset), textcoords="offset points", va="center", fontsize=8, color=INK)


def failures_legend(axis, count, label):
    handles = [Line2D([], [], marker="x", color=CRITICAL, linestyle="", markersize=7, label=f"{label} ({count})")]
    return handles if count else []


def telemetry(context):
    rows = context["rows"]
    valid = [(int(row["trial"]), number(row["latency_ms"])) for row in rows if number(row["latency_ms"]) is not None]
    if not valid:
        return []
    failed = [int(row["trial"]) for row in rows if number(row["latency_ms"]) is None]
    metric = context["scenario"]["metrics"]["latency_ms"]
    scope = "simulated" if context["scenario"]["evidence"].startswith("SIMULATED") else "lab hardware"
    fig, axes = figure(
        f"Sensor-to-cloud telemetry latency ({scope})",
        subtitle(context, context["scenario"]["description"],
                 f"n = {metric['valid']} valid of {metric['trials']} trials"),
        ncols=2, size=(8.6, 4.3), sharey=True, gridspec_kw={"width_ratios": (4.2, 1)},
    )
    axis, side = axes[0]
    trials, values = zip(*valid)
    axis.plot(trials, values, color=SERIES[0], linewidth=1.2, marker="o", markersize=3.5, zorder=3)
    handles = failures_legend(axis, len(failed), "No valid receipt")
    if failed:
        axis.scatter(failed, [0] * len(failed), marker="x", color=CRITICAL, s=40, zorder=4, clip_on=False)
        axis.legend(handles=handles, loc="upper left")
    axis.set_ylim(0, max(values) * 1.12)
    reference_lines(axis, [(metric["mean"], "mean", INK), (metric["p95"], "P95", MUTED)], "ms")
    axis.set(xlabel="Trial", ylabel="Latency (ms)")
    axis.xaxis.set_major_locator(MaxNLocator(integer=True))
    side.hist(values, bins=min(20, max(6, len(values) // 2)), orientation="horizontal", color=SERIES[0],
              edgecolor="white", linewidth=0.8)
    side.set_xlabel("Trials")
    side.xaxis.set_major_locator(MaxNLocator(nbins=3, integer=True))
    side.grid(axis="x", visible=False)
    return [(save(fig, context, "telemetry-latency"),
             "Telemetry latency per trial (left) and its distribution (right). Lines mark the mean and P95.")]


def rpc(context):
    scenario, rows = context["scenario"], context["rows"]
    stages = [(key, name) for key, name in RPC_STAGES if scenario["series"].get(key)]
    figures = []
    if stages:
        height = 0.72 * len(stages) + 1.6
        fig, axes = figure("RPC control latency by stage",
                           subtitle(context, scenario["description"], "boxes: quartiles, whiskers: 1.5 IQR"),
                           size=(8.6, height))
        axis = axes[0][0]
        data = [scenario["series"][key] for key, _ in stages]
        positions = list(range(len(stages), 0, -1))
        axis.boxplot(data, positions=positions, vert=False, widths=0.5, patch_artist=True, showfliers=False,
                     boxprops={"facecolor": "#cce3fd", "edgecolor": "#1b64be", "linewidth": 1},
                     medianprops={"color": INK, "linewidth": 1.4}, whiskerprops={"color": "#1b64be"},
                     capprops={"color": "#1b64be"})
        for position, values in zip(positions, data):
            jitter = [position + 0.18 * ((index * 0.618) % 1 - 0.5) for index in range(len(values))]
            axis.scatter(values, jitter, s=7, color=SERIES[0], alpha=0.55, linewidths=0, zorder=3)
            ordered = sorted(values)
            middle = ordered[len(ordered) // 2] if len(ordered) % 2 else fmean(
                ordered[len(ordered) // 2 - 1:len(ordered) // 2 + 1])
            # Direct label beside each box, right of its largest observation.
            axis.annotate(f"median {fmt(middle)} ms", xy=(ordered[-1], position), xytext=(8, 0),
                          textcoords="offset points", va="center", fontsize=8, color=INK)
        smallest = min(min(values) for values in data)
        largest = max(max(values) for values in data)
        axis.set_xlim(smallest / 1.6, largest * 12)
        axis.set_yticks(positions, [name for _, name in stages], fontsize=8.5)
        axis.set_xscale("log")
        axis.set_xlabel("Latency (ms, log scale)")
        axis.grid(axis="y", visible=False)
        figures.append((save(fig, context, "rpc-stages"),
                        "Latency of each RPC stage over the valid trials, on a logarithmic axis."))

    valid = [row for row in rows if number(row.get("rpc_to_ack_ms")) is not None]
    if valid:
        fig, axes = figure("RPC round-trip latency per trial",
                           subtitle(context, f"{len(valid)} successful of {len(rows)} commands"), size=(8.6, 4.2))
        axis = axes[0][0]
        series = [("rpc_to_ack_ms", "Gateway: RPC received to ACK received"),
                  ("client_round_trip_ms", "Client: RPC request to response")]
        for color, (key, label) in zip(SERIES, series):
            points = [(int(row["trial"]), number(row.get(key))) for row in valid if number(row.get(key)) is not None]
            if points:
                axis.plot(*zip(*points), color=color, linewidth=1.2, marker="o", markersize=3.5, label=label)
        failed = [int(row["trial"]) for row in rows if row["status"] != "ok"]
        if failed:
            axis.scatter(failed, [0] * len(failed), marker="x", color=CRITICAL, s=40, zorder=4, clip_on=False)
        handles, _ = axis.get_legend_handles_labels()
        handles += failures_legend(axis, len(failed), "Timeout or failed command")
        fig.legend(handles=handles, loc="outside lower center", ncols=len(handles))
        axis.set_ylim(bottom=0)
        axis.set(xlabel="Trial", ylabel="Latency (ms)")
        axis.xaxis.set_major_locator(MaxNLocator(integer=True))
        figures.append((save(fig, context, "rpc-trials"),
                        "Gateway and client RPC round trips per trial. Crosses on the axis mark failed commands."))
    return figures


def mqtt(context):
    details = context["scenario"]["details"]
    batches = details.get("batches") or []
    if not batches:
        return []
    totals = details["totals"]
    rate = context["scenario"]["metrics"]["delivery_rate"]["percentage"]
    fig, axes = figure(
        "MQTT message delivery rate and throughput",
        subtitle(context, f"QoS {details['qos']}, {details['messages_per_trial']} messages per batch",
                 f"{totals['unique_received']}/{totals['published']} delivered ({fmt(rate)} %)" if rate is not None else "",
                 f"{totals['duplicates']} duplicates, {totals['publish_failures']} publish failures"),
        nrows=2, size=(8.6, 5.4), sharex=True,
    )
    top, bottom = axes[0][0], axes[1][0]
    index = [batch["trial"] for batch in batches]
    delivery = [batch["delivery_pct"] or 0 for batch in batches]
    top.bar(index, delivery, width=0.8, color=SERIES[0], edgecolor="white", linewidth=1)
    top.set_ylim(0, 108)
    top.yaxis.set_major_formatter(PercentFormatter(100))
    top.set_ylabel("Delivered (%)")
    for batch in batches:
        if batch["missing"]:
            top.annotate(f"{batch['missing']} missing", xy=(batch["trial"], batch["delivery_pct"] or 0),
                         xytext=(0, 3), textcoords="offset points", ha="center", fontsize=7.5, color=INK)
    throughput = [(batch["trial"], batch["throughput_msg_s"]) for batch in batches if batch["throughput_msg_s"]]
    if throughput:
        bottom.bar(*zip(*throughput), width=0.8, color=SERIES[0], edgecolor="white", linewidth=1)
        reference_lines(bottom, [(fmean(value for _, value in throughput), "mean", INK)], "msg/s")
    bottom.set_ylabel("Throughput (messages/s)")
    bottom.set_xlabel(f"Batch ({details['messages_per_trial']} messages each)")
    bottom.xaxis.set_major_locator(MaxNLocator(integer=True))
    for axis in (top, bottom):
        axis.grid(axis="x", visible=False)
    return [(save(fig, context, "mqtt-delivery"),
             "Unique messages delivered per batch (top) and delivery throughput per batch (bottom).")]


def ai(context):
    scenario = context["scenario"]
    details = scenario["details"]
    figures = []
    matrix = details.get("confusion_matrix")
    if matrix and any(any(row) for row in matrix["rows"]):
        labels = [label.removeprefix("humidity_") for label in matrix["labels"]]
        shares = [[count / sum(row) if sum(row) else 0 for count in row] for row in matrix["rows"]]
        metrics = scenario["metrics"]
        fig, axes = figure(
            "Humidity-event classifier confusion matrix",
            subtitle(context, f"{details['samples']} windows from {details['evaluation_sessions']} held-out sessions",
                     f"accuracy {fmt(metrics['accuracy']['percentage'])} %",
                     f"macro-F1 {fmt(metrics['macro_f1']['percentage'])} %"),
            size=(6.6, 6.0),
        )
        axis = axes[0][0]
        image = axis.imshow(shares, cmap=BLUES, vmin=0, vmax=1)
        bar = fig.colorbar(image, ax=axis, shrink=0.8, format=PercentFormatter(1))
        bar.set_label("Share of the actual class")
        bar.outline.set_visible(False)
        for row_index, row in enumerate(matrix["rows"]):
            for column, count in enumerate(row):
                share = shares[row_index][column]
                axis.text(column, row_index, f"{count}\n{share:.0%}", ha="center", va="center", fontsize=9,
                          color="white" if share > 0.55 else INK)
        axis.set_xticks(range(len(labels)), labels)
        axis.set_yticks(range(len(labels)), labels)
        axis.set(xlabel="Predicted class", ylabel="Actual class")
        axis.grid(False)
        for spine in axis.spines.values():
            spine.set_visible(False)
        figures.append((save(fig, context, "ai-confusion-matrix"),
                        "Held-out confusion matrix: window counts and the share of each actual class (row)."))

    values = scenario["series"].get("inference_ms")
    if values:
        metric = scenario["metrics"]["inference_ms"]
        fig, axes = figure(
            "Gateway AI inference time distribution",
            subtitle(context, f"HumidityModel.predict on {metric['valid']} windows",
                     f"mean {fmt(metric['mean'])} ms", f"timer resolution {details.get('timer_resolution_ns')} ns",
                     details.get("execution")),
            size=(8.6, 4.2),
        )
        axis = axes[0][0]
        counts, _, _ = axis.hist(values, bins=30, color=SERIES[0], edgecolor="white", linewidth=0.8)
        top = max(counts) * 1.3
        axis.set_ylim(0, top)
        for value, name, color, row in ((metric["median"], "median", INK, 0.98), (metric["p95"], "P95", MUTED, 0.9)):
            axis.axvline(value, color=color, linewidth=1)
            axis.annotate(f"{name} {fmt(value)} ms", xy=(value, top * row), xytext=(4, 0), textcoords="offset points",
                          fontsize=8, color=INK, va="top")
        axis.set(xlabel="Inference time per window (ms)", ylabel="Windows")
        axis.yaxis.set_major_locator(MaxNLocator(integer=True))
        axis.grid(axis="x", visible=False)
        figures.append((save(fig, context, "ai-inference-time"),
                        "Distribution of single-window inference time on the gateway PC."))
    return figures


def notification(context):
    rows = context["rows"]
    measured = [row for row in rows if any(number(row.get(key)) is not None for key in (
        "threshold_to_alarm_s", "alarm_to_inbox_s", "threshold_to_inbox_s", "threshold_to_first_inbox_observation_s"))]
    if not measured:
        return []
    fig, axes = figure("Humidity notification response time",
                       subtitle(context, f"{len(rows)} trials", "threshold crossing at or above the alarm level"),
                       size=(8.6, 4.4))
    axis = axes[0][0]
    width = 0.26
    positions = range(len(rows))
    hatch_used = False
    for offset, (color, key, label) in enumerate((
        (SERIES[0], "threshold_to_alarm_s", "Threshold crossed to alarm created"),
        (SERIES[1], "alarm_to_inbox_s", "Alarm created to inbox delivery"),
        (SERIES[2], "threshold_to_inbox_s", "Threshold crossed to inbox delivery"),
    )):
        for position, row in zip(positions, rows):
            value, hatch = number(row.get(key)), None
            if value is None and key == "threshold_to_inbox_s":
                value, hatch = number(row.get("threshold_to_first_inbox_observation_s")), "////"
                hatch_used |= value is not None
            if value is not None:
                axis.bar(position + (offset - 1) * width, value, width=width, color=color, hatch=hatch,
                         edgecolor="white", linewidth=1, label=label)
    failed = [position for position, row in zip(positions, rows) if row["status"] != "received"]
    if failed:
        axis.scatter(failed, [0] * len(failed), marker="x", color=CRITICAL, s=40, zorder=4, clip_on=False)
    handles, labels = axis.get_legend_handles_labels()
    unique = dict(zip(labels, handles))
    extra = [plt.Rectangle((0, 0), 1, 1, facecolor=SERIES[2], hatch="////", edgecolor="white",
                           label="Threshold to first inbox observation (upper bound)")] if hatch_used else []
    axis.legend(handles=list(unique.values()) + extra + failures_legend(axis, len(failed), "No confirmed delivery"),
                loc="upper left", fontsize=8)
    axis.set_xticks(list(positions), [row["trial_id"] for row in rows])
    axis.set(xlabel="Trial", ylabel="Response time (s)")
    axis.set_ylim(bottom=0)
    axis.grid(axis="x", visible=False)
    return [(save(fig, context, "notification-response"),
             "Notification timing per trial. Crosses mark trials without confirmed delivery.")]


def ota(context):
    rows = context["rows"]
    if not any(number(row.get("update_duration_s")) is not None for row in rows):
        return []
    versions = sorted({f"{row['before_version']} to {row['expected_version']}" for row in rows})
    successes = sum(row["status"] == "success" for row in rows)
    fig, axes = figure("Native OTA update duration",
                       subtitle(context, ", ".join(versions), f"{successes} of {len(rows)} attempts verified"),
                       size=(7.6, 4.2))
    axis = axes[0][0]
    positions = range(len(rows))
    durations = [number(row.get("update_duration_s")) for row in rows]
    axis.bar([p for p, d in zip(positions, durations) if d is not None], [d for d in durations if d is not None],
             width=0.6, color=SERIES[0], edgecolor="white", linewidth=1)
    failed = [position for position, value in zip(positions, durations) if value is None]
    if failed:
        axis.scatter(failed, [0] * len(failed), marker="x", color=CRITICAL, s=40, zorder=4, clip_on=False)
        axis.legend(handles=failures_legend(axis, len(failed), "Failed or unverified attempt"), loc="upper left")
    valid = [value for value in durations if value is not None]
    axis.set_ylim(0, max(valid) * 1.15)
    reference_lines(axis, [(fmean(valid), "mean", INK)], "s")
    axis.set_xticks(list(positions), [row["trial_id"] for row in rows])
    axis.set(xlabel="Trial", ylabel="Update duration (s)")
    axis.grid(axis="x", visible=False)
    return [(save(fig, context, "ota-duration"),
             "Time from OTA assignment to verified post-reboot version per attempt.")]


RENDERERS = {"telemetry": telemetry, "rpc": rpc, "mqtt": mqtt, "ai": ai, "notification": notification, "ota": ota}


def render(scenario, rows, directory, run_id):
    context = {"scenario": scenario, "rows": rows, "directory": directory, "run_id": run_id}
    with plt.rc_context(STYLE):
        return RENDERERS[scenario["name"]](context)
