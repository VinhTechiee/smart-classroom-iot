// T12/T13 acceptance scenarios executed against the exported humidity RuleChain.
// The node scripts are compiled from coreiot/minimal/smart-classroom-humidity.rulechain.json
// exactly as CoreIOT stores them. Tenant execution (queues, RPC transport and
// notification delivery) still has to be verified on the course tenant.

const assert = require("node:assert/strict");
const {join} = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const directory = join(__dirname, "../../coreiot/minimal");
const {metadata: graph} = require(join(directory, "smart-classroom-humidity.rulechain.json"));
const defaults = require(join(directory, "server-attributes.example.json"));
const notificationRule = require(join(directory, "high-humidity.notification-rule.json"));
const nodes = Object.fromEntries(graph.nodes.map(node => [node.name, node]));
const indexOf = name => graph.nodes.findIndex(node => node.name === name);
const NOW = 1_800_000_000_000;
let DEVICE = "classroom-01";

function script(name, field = "jsScript") {
    const run = vm.compileFunction(nodes[name].configuration[field], ["msg", "metadata", "msgType"], {
        parsingContext: vm.createContext({Date: {now: () => NOW}}),
        filename: name
    });
    return (msg, metadata, msgType = "POST_TELEMETRY_REQUEST") => JSON.parse(JSON.stringify(run(msg, metadata, msgType)));
}

const accepts = script("Classroom humidity only");
const preserve = script("Preserve humidity sample");
const classify = script("Humidity alarm threshold");
const decide = script("LED decision");
const hasAttempt = script("LED attempt required");
const build = script("Build LED request");
const verify = script("Valid LED command");
const ackAccepted = script("Check device ACK");

// One telemetry message through the chain, with the server attributes that
// "Latest humidity and controls" would fetch. Returns the alarm relation and
// the LED RPC that would be sent if the RPC edge were connected.
function evaluate({humidity, lamp = false, ageMs = 0, controls = {}, lastAttempt} = {}) {
    const ts = NOW - ageMs;
    const raw = {deviceId: DEVICE, humidity, lamp};
    const metadata = {deviceName: DEVICE, ts: String(ts)};
    if (!accepts(raw, metadata)) return {accepted: false, alarm: null, rpc: null};
    const preserved = preserve(raw, metadata);
    const enriched = {
        ...preserved.msg,
        humidity: {ts, value: humidity},
        lamp: {ts, value: lamp},
        ss_classroomHumidityMeasurement: defaults.classroomHumidityMeasurement,
        ss_classroomHumidityHigh: defaults.classroomHumidityHigh,
        ss_classroomHumidityRecovery: defaults.classroomHumidityRecovery,
        ss_classroomAutomationEnabled: true,
        ss_classroomManualOverride: false,
        ss_active: true,
        ...controls
    };
    if (lastAttempt !== undefined) enriched.ss_classroomLastLedAttempt = JSON.stringify(lastAttempt);
    const [alarm = null] = classify(enriched, preserved.metadata);
    const attempt = decide(enriched, preserved.metadata);
    if (!hasAttempt(attempt.msg, attempt.metadata, attempt.msgType)) return {accepted: true, alarm, rpc: null};
    const reread = {...enriched};
    delete reread.sample;
    delete reread.ss_classroomLastLedAttempt;
    const request = build({...attempt.msg, ...reread, sample: enriched.sample}, attempt.metadata, attempt.msgType);
    const rpc = verify(request.msg, request.metadata, request.msgType) ? request : null;
    return {accepted: true, alarm, rpc, attempt: JSON.parse(attempt.msg.classroomLastLedAttempt)};
}

test("T12 normal conditions: idempotent clear and no actuation", () => {
    // Below the recovery threshold the chain routes to Clear Alarm, which is a
    // no-op when nothing is active; the LED is already off, so no RPC is built.
    assert.deepEqual(evaluate({humidity: 60, lamp: false}), {accepted: true, alarm: "Recovered", rpc: null});
    assert.deepEqual(lifecycle([{humidity: 60}, {humidity: 62}]).history, [null, null]);
});

test("T12 threshold exceeded: alarm opens and the LED is requested on", () => {
    const result = evaluate({humidity: 85, lamp: false});
    assert.equal(result.alarm, "High");
    assert.deepEqual(result.rpc.msg, {method: "setLamp", params: true});
    assert.equal(result.rpc.metadata.persistent, "false");
    assert.equal(result.rpc.metadata.oneway, "false");
});

test("T12 recovery and hysteresis: only crossing the recovery threshold switches back", () => {
    assert.deepEqual(evaluate({humidity: 77, lamp: true}), {accepted: true, alarm: null, rpc: null});
    const recovered = evaluate({humidity: 74, lamp: true});
    assert.equal(recovered.alarm, "Recovered");
    assert.deepEqual(recovered.rpc.msg, {method: "setLamp", params: false});
    assert.equal(evaluate({humidity: 85, lamp: true}).rpc, null);  // already in the requested state
});

test("T12 invalid data is rejected before any decision", () => {
    for (const humidity of ["85", 101, -1, Number.NaN, null, undefined, true]) {
        assert.equal(evaluate({humidity}).accepted, false, String(humidity));
    }
});

test("T12 stale and future-dated data never actuate or change alarms", () => {
    assert.deepEqual(evaluate({humidity: 90, ageMs: 31_000}), {accepted: true, alarm: null, rpc: null});
    assert.deepEqual(evaluate({humidity: 90, ageMs: -6_000}), {accepted: true, alarm: null, rpc: null});
});

test("T12 duplicate messages: the same or an older sample and the cooldown block repeats", () => {
    const first = evaluate({humidity: 85});
    assert.ok(first.rpc);
    assert.equal(evaluate({humidity: 85, lastAttempt: first.attempt}).rpc, null);
    const older = {sampleTs: NOW + 1, requestedAt: NOW - 60_000};
    assert.equal(evaluate({humidity: 85, lastAttempt: older}).rpc, null);
    const recent = {sampleTs: NOW - 5_000, requestedAt: NOW - 5_000};
    assert.equal(evaluate({humidity: 85, lastAttempt: recent}).rpc, null);  // inside 12 s cooldown
    const expired = {sampleTs: NOW - 20_000, requestedAt: NOW - 20_000};
    assert.ok(evaluate({humidity: 85, lastAttempt: expired}).rpc);
    assert.equal(evaluate({humidity: 85, lastAttempt: "garbage"}).rpc, null);
});

test("T12 manual override and disabled automation suppress actuation but keep the alarm", () => {
    const override = evaluate({humidity: 90, controls: {ss_classroomManualOverride: true}});
    assert.equal(override.alarm, "High");
    assert.equal(override.rpc, null);
    assert.equal(evaluate({humidity: 90, controls: {ss_classroomAutomationEnabled: false}}).rpc, null);
    assert.equal(evaluate({humidity: 90, controls: {ss_classroomManualOverride: undefined}}).rpc, null);
    assert.equal(defaults.classroomAutomationEnabled, false);
    assert.equal(defaults.classroomManualOverride, true);
});

test("T12 device disconnection: an inactive device is not commanded", () => {
    assert.equal(evaluate({humidity: 90, controls: {ss_active: false}}).rpc, null);
    assert.equal(evaluate({humidity: 90, controls: {ss_active: undefined}}).rpc, null);
});

test("T12 failed actuator command: only an applied, matching ACK counts as success", () => {
    const expected = {classroomExpectedRpcState: "true"};
    assert.equal(ackAccepted({id: "cmd-1", ok: true, actualState: true}, expected), true);
    assert.equal(ackAccepted({id: "cmd-1", ok: true, actualState: false}, expected), false);
    assert.equal(ackAccepted({id: "cmd-1", ok: false, actualState: null, error: "device_timeout"}, expected), false);
    assert.equal(ackAccepted({id: "", ok: true, actualState: true}, expected), false);
    const rpcNode = indexOf("RPC LED - connect in simulator");
    const failure = graph.connections.find(c => c.fromIndex === rpcNode && c.type === "Failure");
    assert.equal(graph.nodes[failure.toIndex].name, "LED RPC failed or timed out");
});

test("T12 single automation owner: the RuleChain RPC edge ships disconnected", () => {
    const valid = indexOf("Valid LED command");
    const targets = graph.connections.filter(c => c.fromIndex === valid).map(c => graph.nodes[c.toIndex].name);
    assert.deepEqual(targets, ["LED candidate"]);  // dry run until the team enables the RPC edge
});

// ---- T13 alarm lifecycle and notification suppression ----------------------
// CoreIOT's Create Alarm node updates an existing active alarm of the same type
// instead of creating another, and the notification rule fires on creation only.
function lifecycle(samples) {
    let active = null;
    let nextId = 1;
    const notifications = [];
    const history = [];
    const notifyOn = notificationRule.triggerConfig.notifyOn;
    for (const sample of samples) {
        const {alarm} = evaluate(sample);
        if (alarm === "High") {
            if (active === null) {
                active = nextId++;
                if (notifyOn.includes("CREATED")) notifications.push(`created:${active}`);
            }
        } else if (alarm === "Recovered" && active !== null) {
            if (notifyOn.includes("CLEARED")) notifications.push(`cleared:${active}`);
            active = null;
        }
        history.push(active);
    }
    return {history, notifications};
}

test("T13 alarm opens once, stays active in the band, clears and re-arms", () => {
    const {history, notifications} = lifecycle([
        {humidity: 79}, {humidity: 80}, {humidity: 85}, {humidity: 77},
        {humidity: 70, ageMs: 31_000}, {humidity: "bad"}, {humidity: 75}, {humidity: 80}, {humidity: 75}
    ]);
    assert.deepEqual(history, [null, 1, 1, 1, 1, 1, null, 2, null]);
    // One notice when an alarm opens and one when it recovers; none for repeats, invalid or stale data.
    assert.deepEqual(notifications, ["created:1", "cleared:1", "created:2", "cleared:2"]);
});

test("T13 recovery below the threshold with no active alarm sends nothing", () => {
    assert.deepEqual(lifecycle([{humidity: 60}, {humidity: 74}, {humidity: 70}]).notifications, []);
});

test("T13 the simulator threshold-cycle scenario yields two alarm lifecycles", () => {
    // Same values as coreiot/simulator SCENARIOS["threshold-cycle"].
    const sequence = [70, 79, 80, 85, 77, 75, 72, 80, 83, 75, 70];
    const {notifications} = lifecycle(sequence.map(humidity => ({humidity})));
    assert.deepEqual(notifications, ["created:1", "cleared:1", "created:2", "cleared:2"]);
});

test("Yolo:Bit S3 identity raises alarms but never gets LED commands (no controllable lamp)", () => {
    DEVICE = "classroom-yolobit";
    try {
        const result = evaluate({humidity: 90, lamp: null});
        assert.equal(result.accepted, true);
        assert.equal(result.alarm, "High");
        assert.equal(result.rpc, null);
    } finally {
        DEVICE = "classroom-01";
    }
});

test("unknown device names are ignored by the chain", () => {
    DEVICE = "classroom-99";
    try {
        assert.equal(evaluate({humidity: 90}).accepted, false);
    } finally {
        DEVICE = "classroom-01";
    }
});

test("T13 notification rule targets exactly the chain's alarm type on creation and recovery", () => {
    assert.deepEqual(notificationRule.triggerConfig.notifyOn, ["CREATED", "CLEARED"]);
    assert.deepEqual(notificationRule.triggerConfig.alarmTypes, [nodes["Create humidity alarm"].configuration.alarmType]);
});
