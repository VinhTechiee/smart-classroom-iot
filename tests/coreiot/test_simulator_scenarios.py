"""Synthetic scenarios added for Person C's CoreIOT acceptance (Phase 3).

Every reading here is synthetic. These tests prove the simulator produces the
inputs the dashboard, RuleChain and notification tests need; they do not prove
anything about the physical board.
"""

import json
import os
import subprocess
import sys
import unittest

from coreiot.simulator.classroom import AI_MODEL_LABEL, SCENARIOS, Simulator, synthetic_ai_event
from shared.coreiot import RPC_REQUEST_PREFIX, RPC_RESPONSE_PREFIX, TELEMETRY_TOPIC, RpcBridge

DEVICE = "classroom-01-sim"
WALL = 1_800_000_000_000


def request(method: str, value: object) -> bytes:
    return json.dumps({"method": method, "params": value}).encode()


def periodic_samples(simulator: Simulator, count: int, interval: float = 5.0) -> list[dict]:
    values = []
    for index in range(count):
        now = index * interval
        for message in simulator.step(now, WALL + int(now * 1000)):
            if message.topic == TELEMETRY_TOPIC:
                values.append(message.body["values"])
    return values


class HumidityScenarioTests(unittest.TestCase):
    def test_threshold_cycle_steps_one_value_per_sample_and_holds_the_last(self):
        sequence = SCENARIOS["threshold-cycle"]
        simulator = Simulator(RpcBridge(DEVICE, 1), minimal=True, humidity_sequence=sequence)
        simulator.connected(0)
        humidity = [values["humidity"] for values in periodic_samples(simulator, len(sequence) + 2)]
        self.assertEqual(humidity, [*sequence, sequence[-1], sequence[-1]])
        self.assertIn(80.0, humidity)  # crosses the demo high threshold
        self.assertLessEqual(min(humidity[humidity.index(85.0):]), 75.0)  # and recovers

    def test_loop_repeats_the_sequence(self):
        simulator = Simulator(RpcBridge(DEVICE, 1), minimal=True, humidity_sequence=(70.0, 80.0), loop_sequence=True)
        simulator.connected(0)
        self.assertEqual([v["humidity"] for v in periodic_samples(simulator, 5)], [70.0, 80.0, 70.0, 80.0, 70.0])

    def test_command_triggered_samples_do_not_advance_the_sequence(self):
        simulator = Simulator(RpcBridge(DEVICE, 5), minimal=True, ack_delay=0, humidity_sequence=(70.0, 90.0))
        simulator.connected(0)
        first, = simulator.step(0, WALL)
        simulator.receive_rpc(RPC_REQUEST_PREFIX + "1", request("setLamp", True), 1)
        response, after_command = simulator.step(1, WALL + 1000)
        self.assertTrue(response.body["ok"])
        self.assertEqual((first.body["values"]["humidity"], after_command.body["values"]["humidity"]), (70.0, 70.0))

    def test_invalid_sequences_are_rejected(self):
        for sequence in ((), (101.0,), (float("nan"),), (-1.0,)):
            with self.subTest(sequence=sequence), self.assertRaises(ValueError):
                Simulator(RpcBridge(DEVICE, 1), minimal=True, humidity_sequence=sequence)


class FailureTests(unittest.TestCase):
    def test_failed_ack_keeps_state_and_publishes_no_new_state(self):
        simulator = Simulator(RpcBridge(DEVICE, 2), minimal=True, ack_delay=0, fail_ack="control_failed")
        simulator.connected(0)
        simulator.step(0, WALL)
        simulator.receive_rpc(RPC_REQUEST_PREFIX + "7", request("setLamp", True), 1)
        response, = simulator.step(1, WALL + 1000)
        self.assertEqual(response.topic, RPC_RESPONSE_PREFIX + "7")
        self.assertEqual((response.body["ok"], response.body["actualState"], response.body["error"]),
                         (False, False, "control_failed"))
        self.assertIs(simulator.sample(WALL + 2000).body["values"]["lamp"], False)

    def test_timeout_when_the_board_never_answers(self):
        simulator = Simulator(RpcBridge(DEVICE, 1), minimal=True, device_online=False)
        simulator.connected(0)
        simulator.receive_rpc(RPC_REQUEST_PREFIX + "9", request("setLamp", True), 0.1)
        timeout, = simulator.step(1.2, WALL + 1200)
        self.assertEqual((timeout.body["ok"], timeout.body["error"], timeout.body["actualState"]),
                         (False, "device_timeout", None))

    def test_fail_ack_code_is_validated(self):
        for code in ("", " ", "x" * 65):
            with self.assertRaises(ValueError):
                Simulator(RpcBridge(DEVICE, 1), fail_ack=code)


class OnlineOfflineTests(unittest.TestCase):
    def test_offline_cycle_stops_telemetry_and_times_out_commands_then_recovers(self):
        simulator = Simulator(RpcBridge(DEVICE, 1), minimal=True, ack_delay=0, interval=1, offline_cycle=(3, 2))
        simulator.connected(0)
        online = {}
        for second in range(0, 10):
            topics = [m.topic for m in simulator.step(second, WALL + second * 1000)]
            online[second] = TELEMETRY_TOPIC in topics
        self.assertEqual([s for s, sent in online.items() if sent], [0, 1, 2, 5, 6, 7])
        simulator.receive_rpc(RPC_REQUEST_PREFIX + "off", request("setLamp", True), 3.5)
        timeout = [m for m in simulator.step(4.6, WALL + 4600) if m.topic.startswith(RPC_RESPONSE_PREFIX)]
        self.assertEqual(timeout[0].body["error"], "device_timeout")
        self.assertIs(simulator.sample(WALL).body["values"]["lamp"], False)  # never executed

    def test_offline_cycle_validation(self):
        for cycle in ((0, 1), (1, -1), (float("inf"), 1)):
            with self.assertRaises(ValueError):
                Simulator(RpcBridge(DEVICE, 1), offline_cycle=cycle)


class AiEventTests(unittest.TestCase):
    def test_rule_labels(self):
        self.assertEqual(synthetic_ai_event([65.0] * 6), "stable")
        self.assertEqual(synthetic_ai_event([60, 61, 62, 63, 64, 65]), "humidity_rising")
        self.assertEqual(synthetic_ai_event([70, 69, 68, 67, 66, 65]), "humidity_falling")
        self.assertEqual(synthetic_ai_event([62, 68, 62, 68, 62, 64]), "humidity_fluctuating")

    def test_ai_keys_follow_person_b_schema_and_are_labelled_synthetic(self):
        simulator = Simulator(RpcBridge(DEVICE, 1), minimal=True, humidity_sequence=SCENARIOS["rising"],
                              ai_events=True)
        simulator.connected(0)
        samples = periodic_samples(simulator, 8)
        self.assertTrue(all("aiEvent" not in values for values in samples[:5]))  # window not full yet
        for values in samples[5:]:
            self.assertEqual(values["aiEvent"], "humidity_rising")
            self.assertEqual(values["aiModel"], AI_MODEL_LABEL)
            self.assertIn("synthetic", values["aiModel"])

    def test_ai_keys_absent_by_default(self):
        simulator = Simulator(RpcBridge(DEVICE, 1), minimal=True)
        simulator.connected(0)
        self.assertTrue(all("aiEvent" not in values for values in periodic_samples(simulator, 8)))


class CliTests(unittest.TestCase):
    def run_cli(self, *arguments):
        return subprocess.run([sys.executable, "-B", "-m", "coreiot.simulator", *arguments],
                              capture_output=True, text=True, timeout=30,
                              env={**os.environ, "COREIOT_MQTT_URL": "", "COREIOT_DEVICE_TOKEN": ""})

    def test_scenario_flags_are_validated_before_connecting(self):
        for arguments, message in (
            (("--scenario", "threshold-cycle", "--humidity", "70"), "replace --humidity"),
            (("--humidity-sequence", "70,abc"), "comma-separated numbers"),
            (("--offline-cycle", "30"), "ONLINE_S:OFFLINE_S"),
            (("--scenario", "threshold-cycle", "--humidity-sequence", "1"), "not allowed with"),
        ):
            result = self.run_cli("--minimal", *arguments)
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertIn(message, result.stderr)

    def test_valid_scenario_reaches_the_connection_check(self):
        result = self.run_cli("--minimal", "--scenario", "threshold-cycle", "--ai-events", "--fail-ack", "control_failed")
        self.assertEqual(result.returncode, 2)
        self.assertIn("COREIOT_MQTT_URL", result.stderr)  # no credentials: stops before any network access


if __name__ == "__main__":
    unittest.main()
