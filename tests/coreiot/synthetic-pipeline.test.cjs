// Synthetic end-to-end check of Person C's CoreIOT pieces against each other:
// coreiot.simulator output -> humidity RuleChain scripts (alarm lifecycle) and
// simulator RPC responses -> command widget states. All data is synthetic; this
// proves the formats agree, not that the tenant or the board behaves this way.
const assert = require("node:assert/strict");
const {execFileSync} = require("node:child_process");
const {join} = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const root = join(__dirname, "../..");
const {metadata: graph} = require(join(root, "coreiot/minimal/smart-classroom-humidity.rulechain.json"));
const settings = require(join(root, "coreiot/minimal/server-attributes.example.json"));
const widget = require(join(root, "coreiot/widgets/smart-classroom-command-control.widget.json"));
const nodes = Object.fromEntries(graph.nodes.map(node => [node.name, node]));

const SIMULATION = String.raw`
import json
from coreiot.simulator.classroom import SCENARIOS, Simulator
from shared.coreiot import RPC_REQUEST_PREFIX, RpcBridge

WALL = 1_800_000_000_000
sim = Simulator(RpcBridge("classroom-01-sim", 3.5), minimal=True, humidity_sequence=SCENARIOS["threshold-cycle"])
sim.connected(0)
telemetry = [m.body for i in range(len(SCENARIOS["threshold-cycle"])) for m in sim.step(i * 5.0, WALL + i * 5000)]

def respond(**fault):
    s = Simulator(RpcBridge("classroom-01-sim", 3.5), minimal=True, ack_delay=0, **fault)
    s.connected(0)
    s.step(0, WALL)
    s.receive_rpc(RPC_REQUEST_PREFIX + "1", json.dumps({"method": "setLamp", "params": True}).encode(), 0.1)
    for t in (0.2, 4.0):
        for m in s.step(t, WALL + int(t * 1000)):
            if m.topic.endswith("/response/1"):
                return m.body

print(json.dumps({"telemetry": telemetry, "responses": {
    "applied": respond(), "failed": respond(fail_ack="control_failed"), "offline": respond(device_online=False),
}}))
`;

function simulate() {
    const python = process.env.PYTHON || (process.platform === "win32" ? "python" : "python3");
    return JSON.parse(execFileSync(python, ["-B", "-c", SIMULATION], {cwd: root, encoding: "utf8"}));
}

function chainScript(name, now) {
    return vm.compileFunction(nodes[name].configuration.jsScript, ["msg", "metadata", "msgType"], {
        parsingContext: vm.createContext({Date: {now: () => now}})
    });
}

test("simulator threshold-cycle telemetry drives two alarm lifecycles through the RuleChain", () => {
    const {telemetry} = simulate();
    let active = false;
    const events = [];
    for (const body of telemetry) {
        const metadata = {deviceName: body.values.deviceId, ts: String(body.ts)};
        const accepted = chainScript("Classroom humidity only", body.ts)(body.values, metadata, "POST_TELEMETRY_REQUEST");
        assert.equal(accepted, true, JSON.stringify(body));
        const sample = {humidity: body.values.humidity, lamp: body.values.lamp};
        const enriched = {
            sample, humidity: {ts: body.ts, value: sample.humidity}, lamp: {ts: body.ts, value: sample.lamp},
            ss_classroomHumidityMeasurement: settings.classroomHumidityMeasurement,
            ss_classroomHumidityHigh: settings.classroomHumidityHigh,
            ss_classroomHumidityRecovery: settings.classroomHumidityRecovery
        };
        const [relation] = chainScript("Humidity alarm threshold", body.ts)(enriched, metadata, "POST_TELEMETRY_REQUEST");
        if (relation === "High" && !active) { active = true; events.push(`created@${sample.humidity}`); }
        if (relation === "Recovered" && active) { active = false; events.push(`cleared@${sample.humidity}`); }
    }
    assert.deepEqual(events, ["created@80", "cleared@75", "created@80", "cleared@75"]);
});

test("simulator RPC responses map to CONFIRMED, FAILED(control_failed) and FAILED(device_timeout)", () => {
    const {responses} = simulate();
    const context = vm.createContext({self: {}, Date});
    vm.runInContext(widget.descriptor.controllerScript, context);
    const state = response => JSON.parse(JSON.stringify(context.scClassifyResponse(response, true)));
    assert.equal(state(responses.applied).state, "CONFIRMED");
    assert.deepEqual([state(responses.failed).state, state(responses.failed).reason], ["FAILED", "control_failed"]);
    assert.deepEqual([state(responses.offline).state, state(responses.offline).reason], ["FAILED", "device_timeout"]);
});
