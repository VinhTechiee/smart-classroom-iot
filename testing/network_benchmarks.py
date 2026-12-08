"""Correlated telemetry and RPC scenarios through the actual gateway bridge."""

import json
import math
import ssl
from collections import Counter
from contextlib import ExitStack, contextmanager
from time import monotonic, perf_counter_ns, sleep, time_ns
from urllib.error import HTTPError
from urllib.parse import urlencode
from uuid import UUID, uuid4

from coreiot.simulator.classroom import DEFAULT_READINGS
from gateway.bridge import BrokerSettings, ClassroomGateway, local_broker_settings
from gateway.simulator import SimulatedDevice
from shared.cloud_config import parse_connection
from shared.coreiot import ACTUATORS, RPC_REQUEST_PREFIX, RPC_RESPONSE_PREFIX, TELEMETRY_TOPIC, TOPIC_SEGMENT
from tests.coreiot.platform_smoke import SandboxAPI, is_current

from .latency_analyzer import Result, elapsed
from .transport import Observations, peer, publish, wait_ready, worker


SIMULATOR_SCOPE = "simulator / same host"
HARDWARE_SCOPE = "hardware / lab CoreIOT tenant"
RECEIPT_KEY = "benchmarkReceipt"


def telemetry_summary(result, trials, minimum):
    result.criterion = f"Each of the {trials} requested trials yields a correlated receipt (at least {minimum} valid)."
    result.row_distribution("latency_ms", "ms", trials)
    result.details.update(outcomes=dict(Counter(row["status"] for row in result.rows)),
                          attempted_trials=trials, unobserved_trials=trials - len(result.rows))
    result.require_trials("latency_ms", minimum)
    if result.metrics["latency_ms"]["valid"] != trials:
        result.fail("Some requested trials did not produce a valid correlated receipt.")
    return result


def rpc_row(events, trial, request, desired, reply, *, source_ns, completion_ns, error=None, clock_error=None, simulated=False):
    command_id = reply.get("id") if reply else None
    correlated = {}
    if isinstance(command_id, str) and command_id:
        for stage in ("rpc_received", "command_published", "ack_received"):
            matches = events.matching(stage, lambda e: e.body.get("id") == command_id)
            if matches:
                correlated[stage] = matches[0]
    rpc = correlated.get("rpc_received")
    command = correlated.get("command_published")
    ack = correlated.get("ack_received")
    ack_fields = ack.body if ack else {}
    status = "failed"
    if error == "timeout" or (reply and reply.get("error") == "device_timeout"):
        status = "timeout"
    elif reply and reply.get("ok") is True and reply.get("actualState") is desired and rpc and command and ack:
        status = "ok"

    device_rx = ack_fields.get("commandReceivedAt")
    device_tx = ack_fields.get("ackSentAt")
    published_ms = command.wall_ns // 1_000_000 if command else None
    ack_ms = ack.wall_ns // 1_000_000 if ack else None
    row = {
        "trial": trial, "request_id": rpc.topic.removeprefix(RPC_REQUEST_PREFIX) if rpc else request,
        "command_id": command_id, "method": rpc.body.get("method") if rpc else None,
        "desired_state": desired, "status": status,
        "error": None if status == "ok" else error or (reply or {}).get("error") or "invalid_or_uncorrelated_ack",
        "rpc_client_sent_ns": source_ns, "rpc_client_received_ns": completion_ns,
        "rpc_gateway_received_ns": rpc.monotonic_ns if rpc else None,
        "command_published_ns": command.monotonic_ns if command else None,
        "command_published_utc_ms": published_ms, "device_command_received_utc_ms": device_rx,
        "device_ack_sent_utc_ms": device_tx,
        "ack_gateway_received_ns": ack.monotonic_ns if ack else None, "ack_gateway_received_utc_ms": ack_ms,
    }
    if not simulated and all(type(value) is int for value in (published_ms, device_rx, device_tx, ack_ms)):
        # NTP-style estimate of the board clock minus the gateway clock. The true offset lies
        # within +/- bound of the estimate, where bound is half the network part of the exchange.
        row["clock_offset_estimate_ms"] = ((device_rx - published_ms) + (device_tx - ack_ms)) / 2
        row["clock_offset_bound_ms"] = ((ack_ms - published_ms) - (device_tx - device_rx)) / 2
    if status == "ok":
        row["rpc_to_ack_ms"] = elapsed(rpc.monotonic_ns, ack.monotonic_ns, 1_000_000)
        row["client_round_trip_ms"] = elapsed(source_ns, completion_ns, 1_000_000)
        row["gateway_processing_ms"] = elapsed(rpc.monotonic_ns, command.monotonic_ns, 1_000_000)
        if simulated:
            rx = row["device_command_received_ns"] = ack_fields.get("simCommandReceivedNs")
            tx = row["device_ack_sent_ns"] = ack_fields.get("simAckSentNs")
            row["gateway_to_device_ms"] = elapsed(command.monotonic_ns, rx, 1_000_000)
            row["device_processing_ms"] = elapsed(rx, tx, 1_000_000)
            row["device_to_gateway_ack_ms"] = elapsed(tx, ack.monotonic_ns, 1_000_000)
        else:
            row["device_processing_ms"] = elapsed(device_rx, device_tx)
        if not simulated and clock_error is not None:
            row["gateway_to_device_ms"] = elapsed(published_ms, device_rx)
            row["device_to_gateway_ack_ms"] = elapsed(device_tx, ack_ms)
    return row


def rpc_summary(result, minimum, cross_clock):
    result.criterion = (f"Every command returns a correlated successful ACK with the requested state, no timeouts, "
                        f"and at least {minimum} valid latency trials.")
    offsets = [row["clock_offset_estimate_ms"] for row in result.rows if "clock_offset_estimate_ms" in row]
    if offsets:
        result.details.update(
            board_clock_offset_median_ms=sorted(offsets)[len(offsets) // 2],
            board_clock_offset_max_bound_ms=max(row["clock_offset_bound_ms"] for row in result.rows
                                               if "clock_offset_bound_ms" in row))
    for metric in ("gateway_processing_ms", "gateway_to_device_ms", "device_processing_ms",
                   "device_to_gateway_ack_ms", "rpc_to_ack_ms", "client_round_trip_ms"):
        result.row_distribution(metric, "ms")
        if cross_clock or metric not in ("gateway_to_device_ms", "device_to_gateway_ack_ms"):
            result.require_trials(metric, minimum)
    counts = Counter(row["status"] for row in result.rows)
    result.details.update(attempted_trials=len(result.rows), successful_commands=counts["ok"],
                          failed_commands=counts["failed"] + counts["timeout"], timed_out_commands=counts["timeout"])
    result.percentage("timeout_rate", counts["timeout"], len(result.rows))
    result.percentage("command_failure_rate", counts["failed"] + counts["timeout"], len(result.rows))
    if counts["failed"] or counts["timeout"]:
        result.fail("Some commands failed or timed out.")
    return result


@contextmanager
def simulator(settings, timeout):
    device_id = "chapter4-sim"
    local_topic = f"classroom/{device_id}"
    events = Observations()
    gateway = ClassroomGateway(device_id, settings, settings, observe=events.append)
    board = SimulatedDevice(device_id, readings=DEFAULT_READINGS)
    cloud_topics = (TELEMETRY_TOPIC, RPC_RESPONSE_PREFIX + "+")

    def cloud_message(event):
        events.append("cloud_received", event.topic, event.body, event.monotonic_ns, event.wall_ns)

    def device_message(event):
        ack, _ = board.handle_command(json.dumps(event.body))
        ack = {**ack, "commandReceivedAt": event.wall_ns // 1_000_000, "ackSentAt": time_ns() // 1_000_000,
               "simCommandReceivedNs": event.monotonic_ns, "simAckSentNs": perf_counter_ns()}
        publish(device, local_topic + "/ack", ack)

    with ExitStack() as stack:
        device = stack.enter_context(peer(settings, (local_topic + "/cmd",), device_message, timeout))
        cloud = stack.enter_context(peer(settings, cloud_topics, cloud_message, timeout))
        stack.enter_context(worker(gateway.run))
        wait_ready(gateway.local, gateway.cloud, timeout=timeout)
        yield device_id, board, device, cloud, events


def simulator_telemetry(session, trials, minimum, timeout):
    device_id, board, device, _, events = session
    result = Result("telemetry", SIMULATOR_SCOPE, "Synthetic reading through local MQTT, gateway and MQTT receiver.")
    result.evidence = "SIMULATED - same host"
    result.notes.append("The receiver stands in for CoreIOT. This measures the same host with a monotonic clock.")
    for trial in range(1, trials + 1):
        message_id = uuid4().hex
        utc = time_ns() // 1_000_000
        sent = perf_counter_ns()
        accepted = publish(device, f"classroom/{device_id}/telemetry",
                           {**board.sample, "ts": utc, "messageId": message_id, "mockMode": True})
        response = events.wait("cloud_received", lambda e: e.topic == TELEMETRY_TOPIC and
                               e.body["values"].get("deviceId") == device_id and
                               e.body["values"].get("benchmarkMessageId") == message_id, timeout) if accepted else None
        result.rows.append({
            "trial": trial, "device_id": device_id, "message_id": message_id,
            "published_utc_ms": utc, "published_monotonic_ns": sent,
            "received_utc_ms": response.wall_ns // 1_000_000 if response else None,
            "received_monotonic_ns": response.monotonic_ns if response else None,
            "latency_ms": elapsed(sent, response.monotonic_ns, 1_000_000) if response else None,
            "status": "ok" if response else "timeout" if accepted else "publish_failed",
        })
    return telemetry_summary(result, trials, minimum)


def simulator_rpc(session, trials, minimum, timeout):
    device_id, _, _, cloud, events = session
    result = Result("rpc", SIMULATOR_SCOPE, "Same-host CoreIOT MQTT peer sends two-way lamp RPC to the simulated device.")
    result.evidence = "SIMULATED - same host"
    result.notes.append("All latency stages use the same-host monotonic performance counter.")
    result.notes.append("The gateway run loop polls the cloud and local MQTT clients in turn (each loop(timeout=0.025)) "
                        "and sleeps 10 ms per pass, so a message can wait for the other client's poll to end.")
    for trial in range(1, trials + 1):
        request, desired = uuid4().hex, bool(trial % 2)
        sent = perf_counter_ns()
        accepted = publish(cloud, RPC_REQUEST_PREFIX + request, {"method": "setLamp", "params": desired})
        response = events.wait("cloud_received", lambda e: e.topic == RPC_RESPONSE_PREFIX + request, timeout) if accepted else None
        result.rows.append(rpc_row(
            events, trial, request, desired, response.body if response else None, source_ns=sent,
            completion_ns=response.monotonic_ns if response else None,
            error=None if response else "timeout" if accepted else "publish_failed", simulated=True,
        ))
    result.details["device_id"] = device_id
    return rpc_summary(result, minimum, True)


def hardware_device(config):
    device_id = config["device_id"]
    if not device_id or not TOPIC_SEGMENT.fullmatch(device_id) or device_id.endswith("-sim") or device_id == "classroom-ota-virtual":
        raise ValueError("Configure hardware.device_id with the dedicated physical lab device ID")
    return device_id


@contextmanager
def hardware_session(config, values, timeout):
    device_id = hardware_device(config)
    host, port, token, tls, ca = parse_connection(values, "GATEWAY_COREIOT_DEVICE_TOKEN")
    if not tls or token == values.get("COREIOT_DEVICE_TOKEN"):
        raise ValueError("Use mqtts:// and a distinct lab gateway device token")
    api = SandboxAPI(values["COREIOT_TENANT_URL"], values["COREIOT_REST_AUTH"], UUID(values["BENCHMARK_COREIOT_ENTITY_ID"]))
    events = Observations()
    cloud = BrokerSettings(host, port, username=token, tls=ssl.create_default_context(cafile=ca))
    gateway = ClassroomGateway(device_id, local_broker_settings(values), cloud,
                               minimal=config["minimal"], observe=events.append)
    with worker(gateway.run):
        wait_ready(gateway.local, gateway.cloud, timeout=timeout)
        yield api, device_id, events


def receive_receipts(api, start, end, limit):
    query = urlencode({
        "keys": RECEIPT_KEY, "startTs": start, "endTs": end, "limit": limit, "agg": "NONE", "orderBy": "ASC",
    })
    response = api.request(f"/api/plugins/telemetry/DEVICE/{api.entity_id}/values/timeseries?{query}")
    receipts = {}
    for point in response.get(RECEIPT_KEY, []):
        raw = point.get("value")
        try:
            value = json.loads(raw) if isinstance(raw, str) else raw
        except ValueError:
            continue
        if isinstance(value, dict) and type(value.get("receivedAt")) is int:
            key = (value.get("deviceId"), value.get("messageId"))
            if all(isinstance(part, str) for part in key):
                receipts[key] = min(value["receivedAt"], receipts.get(key, value["receivedAt"]))
    return receipts


def hardware_telemetry(session, config, trials, minimum, timeout, clock_error):
    api, device_id, events = session
    result = Result("telemetry", HARDWARE_SCOPE, "Physical telemetry publish to the CoreIOT receipt RuleChain node.")
    result.evidence = "HARDWARE - lab board and CoreIOT tenant"
    result.notes.append("The cloud timestamp is captured at rule entry. Sensor conversion and REST polling are outside this latency.")
    if clock_error is None:
        result.status = "SKIPPED"
        result.notes.append("Cross-machine telemetry requires documented synchronized clocks and an error bound.")
        return result
    began = time_ns() // 1_000_000
    collection_time = float(config["telemetry_timeout_s"])
    if not math.isfinite(collection_time) or collection_time <= 0:
        raise ValueError("hardware.telemetry_timeout_s must be positive and finite")
    deadline = monotonic() + collection_time
    observations = {}
    while monotonic() < deadline:
        for event in events.matching("telemetry_received"):
            body = event.body
            key = body.get("messageId")
            if (event.wall_ns // 1_000_000 >= began and body.get("deviceId") == device_id and
                    body.get("mockMode") is False and isinstance(key, str) and TOPIC_SEGMENT.fullmatch(key) and
                    any(body.get(field) is not None for field in ("humidity", "temperature", "light", "distance", "motion"))):
                observations.setdefault(key, event)
        if len(observations) >= trials:
            break
        sleep(0.1)
    observations = dict(list(observations.items())[:trials])
    receipts = {}
    if observations:
        starts = [event.body.get("ts") for event in observations.values() if type(event.body.get("ts")) is int]
        from_ms = min([began, *starts]) - 1
        until = monotonic() + timeout
        while True:
            try:
                receipts = receive_receipts(api, from_ms, time_ns() // 1_000_000 + 5000, max(100, trials * 2))
            except (OSError, ValueError) as error:
                result.fail(f"Could not read CoreIOT receipt history ({type(error).__name__}).")
                break
            if all((device_id, key) in receipts for key in observations) or monotonic() >= until:
                break
            sleep(0.5)
    for trial, (message_id, event) in enumerate(observations.items(), 1):
        published = event.body["ts"]
        received = receipts.get((device_id, message_id))
        duration = elapsed(published, received)
        result.rows.append({
            "trial": trial, "device_id": device_id, "message_id": message_id, "published_utc_ms": published,
            "gateway_received_utc_ms": event.wall_ns // 1_000_000, "received_utc_ms": received, "latency_ms": duration,
            "firmware_version": event.body["fwVersion"],
            "status": "ok" if duration is not None else "invalid_clock_or_order" if received is not None else "missing_receipt",
        })
    result.details["firmware_versions"] = ", ".join(sorted({row["firmware_version"] for row in result.rows}))
    result.notes.append(f"Cross-machine UTC differences have a documented clock uncertainty of up to {clock_error:g} ms, plus timestamp quantization.")
    return telemetry_summary(result, trials, minimum)


def hardware_rpc(session, config, trials, minimum, timeout, clock_error, authorized):
    api, device_id, events = session
    result = Result("rpc", HARDWARE_SCOPE, "CoreIOT REST two-way actuator RPC through the gateway to lab firmware.")
    result.evidence = "HARDWARE - lab board and CoreIOT tenant"
    method = config["rpc_method"]
    if not method or not authorized:
        result.status = "SKIPPED"
        result.notes.append("Set rpc_method and pass --confirm-lab-rpc for the isolated board.")
        return result
    if method not in ACTUATORS or (config["minimal"] and method != "setLamp"):
        raise ValueError("Select setLamp or setDoor with a compatible gateway profile")
    actuator = ACTUATORS[method]
    live = events.wait("telemetry_received", lambda e: e.body.get("deviceId") == device_id and
                       e.body.get("mockMode") is False and type(e.body.get(actuator)) is bool and
                       (method != "setDoor" or e.body.get("doorAuto") is False), timeout + 5)
    tenant = api.latest(("deviceId",)).get("deviceId", {})
    if (not live or tenant.get("value") != device_id or
            not is_current(tenant.get("ts"), time_ns() // 1_000_000)):
        result.fail("RPC requires fresh physical actuator telemetry, manual door mode for setDoor and a matching CoreIOT entity.")
        return result
    result.details.update(method=method, firmware_version=live.body["fwVersion"])
    original = live.body[actuator]
    try:
        for trial in range(1, trials + 1):
            desired = not original if trial % 2 else original
            begin = perf_counter_ns()
            reply = None
            error = None
            try:
                reply = api.rpc(method, desired)
            except (OSError, ValueError) as exc:
                error = "timeout" if isinstance(exc, TimeoutError) or (
                    isinstance(exc, HTTPError) and exc.code in (408, 504)
                ) or isinstance(getattr(exc, "reason", None), TimeoutError) else type(exc).__name__
            result.rows.append(rpc_row(events, trial, None, desired, reply, source_ns=begin,
                                       completion_ns=perf_counter_ns(), error=error, clock_error=clock_error))
            # The firmware retains at most 32 unexpired command IDs.
            sleep(0.15)
    finally:
        try:
            restoration = api.rpc(method, original)
            if restoration.get("ok") is not True or restoration.get("actualState") is not original:
                result.fail("Actuator state restoration needs confirmation on the lab board.")
        except (OSError, ValueError):
            result.fail("Actuator state restoration needs confirmation on the lab board.")
    if clock_error is None:
        result.notes.append("Cross-machine one-way latencies require documented synchronized clocks. Gateway RTT is available.")
    else:
        result.notes.append(f"One-way UTC differences have a documented clock uncertainty of up to {clock_error:g} ms, plus timestamp quantization.")
    return rpc_summary(result, minimum, clock_error is not None)
