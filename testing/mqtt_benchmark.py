"""Measure application delivery over MQTT using distinct publisher/subscriber sessions."""

from collections import defaultdict
from queue import Empty, SimpleQueue
from time import perf_counter_ns, sleep
from uuid import uuid4

from .latency_analyzer import Result
from .transport import peer, publish


def run(settings, config, trials, minimum, *, scope, timeout):
    messages = config["messages_per_trial"]
    qos = config["qos"]
    if type(messages) is not int or messages < 1 or type(qos) is not int or qos not in (0, 1):
        raise ValueError("MQTT messages_per_trial must be positive and qos must be 0 or 1")
    window = float(config["delivery_window_s"])
    target = float(config["minimum_delivery_pct"])
    if not 0 < window <= 60 or not 0 <= target <= 100:
        raise ValueError("MQTT delivery window or percentage target is out of range")
    result = Result("mqtt", scope, "PC publisher to PC subscriber through the configured MQTT broker.")
    result.evidence = ("SIMULATED - same-host loopback broker" if scope.startswith("same-host")
                       else "LAB BROKER - PC publisher and subscriber (no device)")
    result.criterion = (f"Delivery rate at least {target:g}% of accepted publications with no publish failures, "
                        f"over at least {minimum} batches.")
    run_id = uuid4().hex
    topic = f"classroom-benchmark/{run_id}"
    received = SimpleQueue()

    def on_message(event):
        if event.body.get("run_id") == run_id:
            received.put(event)

    batches = []
    with peer(settings, (topic,), on_message, timeout) as subscriber:
        # A distinct topic gives the publisher a SUBACK readiness check without self-deliveries.
        with peer(settings, (topic + "/ready",), lambda _: None, timeout) as publisher:
            for trial in range(1, trials + 1):
                sent = {}
                began = perf_counter_ns()
                for sequence in range((trial - 1) * messages + 1, trial * messages + 1):
                    sent_at = perf_counter_ns()
                    accepted = publish(publisher, topic, {"run_id": run_id, "sequence": sequence}, qos)
                    sent[sequence] = (sent_at, accepted)
                finished = perf_counter_ns()
                cutoff = finished + int(window * 1e9)
                sleep(max(0, (cutoff - perf_counter_ns()) / 1e9))
                receipts = defaultdict(list)
                while True:
                    try:
                        event = received.get_nowait()
                    except Empty:
                        break
                    sequence = event.body.get("sequence")
                    if type(sequence) is int and sequence in sent and sent[sequence][0] <= event.monotonic_ns <= cutoff:
                        receipts[sequence].append(event.monotonic_ns)
                accepted_count = unique = duplicates = 0
                last_first_receipt = finished
                for sequence, (sent_at, accepted) in sent.items():
                    arrivals = receipts[sequence] if accepted else []
                    accepted_count += accepted
                    unique += bool(arrivals)
                    duplicates += max(0, len(arrivals) - 1)
                    if arrivals:
                        last_first_receipt = max(last_first_receipt, arrivals[0])
                    result.rows.append({
                        "trial": trial, "run_id": run_id, "sequence": sequence,
                        "publish_monotonic_ns": sent_at, "publish_accepted": accepted,
                        "first_receipt_monotonic_ns": arrivals[0] if arrivals else None,
                        "receipt_count": len(arrivals), "duplicates": max(0, len(arrivals) - 1),
                        "status": "received" if arrivals else "missing" if accepted else "publish_failed",
                    })
                missing = accepted_count - unique
                duration = ((cutoff if missing else last_first_receipt) - began) / 1e9
                batches.append({
                    "trial": trial, "attempted": messages, "published": accepted_count, "unique_received": unique,
                    "missing": missing, "duplicates": duplicates, "received_total": unique + duplicates,
                    "publish_failures": messages - accepted_count,
                    "delivery_pct": 100 * unique / accepted_count if accepted_count else None,
                    "throughput_msg_s": unique / duration if accepted_count and duration > 0 else None,
                    "duration_s": duration,
                })
                if not subscriber.ready:
                    result.notes.append(f"Subscriber disconnected during batch {trial}.")
    totals = {key: sum(batch[key] for batch in batches) for key in (
        "attempted", "published", "unique_received", "missing", "duplicates", "received_total", "publish_failures",
    )}
    result.details.update(qos=qos, messages_per_trial=messages, delivery_window_s=window,
                          minimum_delivery_pct=target, totals=totals, batches=batches)
    result.percentage("delivery_rate", totals["unique_received"], totals["published"])
    for name, unit in (("delivery_pct", "%"), ("throughput_msg_s", "messages/s")):
        result.distribution(name, [batch[name] for batch in batches if batch[name] is not None], unit, trials)
    result.require_trials("delivery_pct", minimum)
    if totals["publish_failures"] or result.metrics["delivery_rate"]["percentage"] is None or (
        result.metrics["delivery_rate"]["percentage"] < target
    ):
        result.fail(f"Some publications failed or delivery fell below {target:g}%.")
    return result
