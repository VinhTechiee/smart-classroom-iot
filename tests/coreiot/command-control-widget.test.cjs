// T11 command-state widget: PENDING -> CONFIRMED / FAILED, executed from the exact
// controllerScript stored in the importable widget JSON.
const assert = require("node:assert/strict");
const {execFileSync} = require("node:child_process");
const {readFileSync} = require("node:fs");
const {join} = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const root = join(__dirname, "../..");
const widgetPath = join(root, "coreiot/widgets/smart-classroom-command-control.widget.json");
const widget = require(widgetPath);

function load(settings, now = () => 1_800_000_000_000) {
    const context = vm.createContext({self: {}, Date});
    vm.runInContext(widget.descriptor.controllerScript, context, {filename: "controller.js"});
    const calls = [];
    const ctx = {
        settings,
        controlApi: {
            sendTwoWayCommand(method, params, timeout) {
                const call = {method, params, timeout};
                calls.push(call);
                return {subscribe(next, error) { call.next = next; call.error = error; }};
            }
        }
    };
    const element = {innerHTML: "", onclick: null};
    const controller = context.scCreateController(ctx, element, now);
    controller.render();
    return {context, controller, calls, element};
}

const ALL = {commands: [
    {label: "LED ON", method: "setLamp", params: true}, {label: "LED OFF", method: "setLamp", params: false},
    {label: "OPEN", method: "setDoor", params: true}, {label: "CLOSE", method: "setDoor", params: false}
]};

test("widget JSON is reproducible from its sources and is a CoreIOT 4.2 rpc widget type", () => {
    const built = execFileSync(process.execPath, [join(root, "coreiot/widgets/build-command-control.cjs")], {encoding: "utf8"});
    assert.equal(built, readFileSync(widgetPath, "utf8").replace(/\r\n/g, "\n"));
    assert.equal(widget.descriptor.type, "rpc");
    for (const field of ["fqn", "name", "deprecated", "descriptor", "tags"]) assert.ok(field in widget, field);
    const defaults = JSON.parse(widget.descriptor.defaultConfig);
    assert.equal(defaults.settings.requestTimeout, 10000);
});

test("a submitted request stays PENDING until the device ACK arrives", () => {
    const {controller, calls, element} = load(ALL);
    const entry = controller.send(0);
    assert.equal(entry.state, "PENDING");
    assert.deepEqual([calls[0].method, calls[0].params, calls[0].timeout], ["setLamp", true, 10000]);
    assert.match(element.innerHTML, /sc-pending">PENDING/);
    assert.match(element.innerHTML, /data-command="0" disabled/);   // same actuator locked
    assert.doesNotMatch(element.innerHTML, /data-command="2" disabled/);  // door still usable
});

test("matching ok:true ACK becomes CONFIRMED with the command id", () => {
    const {controller, calls, element} = load(ALL);
    const entry = controller.send(1);
    calls[0].next({id: "cmd-abc", ok: true, actualState: false, ts: null});
    assert.equal(entry.state, "CONFIRMED");
    assert.equal(entry.commandId, "cmd-abc");
    assert.match(element.innerHTML, /sc-confirmed">CONFIRMED/);
    assert.equal(Object.keys(controller.pending).length, 0);
});

test("device failures, mismatches, malformed bodies and platform errors are FAILED", () => {
    const cases = [
        [{id: "c1", ok: false, actualState: null, ts: null, error: "device_timeout"}, null, "device_timeout"],
        [{id: "c2", ok: false, actualState: false, ts: null, error: "control_failed"}, null, "control_failed"],
        [{id: "c3", ok: false, actualState: null, ts: null}, null, "device_rejected"],
        [{id: "c4", ok: true, actualState: false, ts: null}, null, "unexpected_state"],
        [{id: "c5", ok: true, actualState: null, ts: null}, null, "invalid_response"],
        ["not json", null, "invalid_response"],
        [null, null, "invalid_response"],
        [undefined, {status: 504}, "rpc_timeout"],
        [undefined, {status: 408}, "rpc_timeout"],
        [undefined, {status: 409}, "device_offline"],
        [undefined, {status: 403}, "not_authorized"],
        [undefined, {status: 500}, "http_500"],
        [undefined, new Error("network"), "transport_error"]
    ];
    for (const [response, error, reason] of cases) {
        const {controller, calls} = load(ALL);
        const entry = controller.send(0);
        if (error) calls[0].error(error); else calls[0].next(response);
        assert.equal(entry.state, "FAILED", reason);
        assert.equal(entry.reason, reason);
    }
});

test("JSON string bodies are parsed and late results after completion are ignored", () => {
    const {controller, calls} = load(ALL);
    const entry = controller.send(0);
    calls[0].next(JSON.stringify({id: "c9", ok: true, actualState: true, ts: null}));
    assert.equal(entry.state, "CONFIRMED");
    calls[0].error({status: 504});
    assert.equal(entry.state, "CONFIRMED");
});

test("only setLamp/setDoor with Boolean params are ever sent", () => {
    const {controller, calls} = load({commands: [
        {label: "x", method: "reboot", params: true}, {label: "y", method: "setLamp", params: "true"},
        {label: "z", method: "setDoor", params: 1}, {label: "ok", method: "setDoor", params: false}
    ]});
    // Arrays from the widget's VM realm have another prototype: compare plain JSON.
    assert.deepEqual(JSON.parse(JSON.stringify(controller.commands.map(c => [c.method, c.params]))), [["setDoor", false]]);
    controller.send(0);
    controller.send(5);
    assert.deepEqual(calls.map(c => c.method), ["setDoor"]);
});

test("device-supplied text is escaped and history is bounded", () => {
    const {controller, calls, element} = load(ALL);
    for (let i = 0; i < 8; i++) {
        controller.send(0);
        calls[i].next({id: `<img src=x onerror=alert(${i})>`, ok: false, actualState: null, ts: null, error: "<b>bad</b>"});
    }
    assert.equal(controller.history.length, 6);
    assert.doesNotMatch(element.innerHTML, /<img|<b>/);
    assert.match(element.innerHTML, /&lt;b&gt;bad&lt;\/b&gt;/);
});

test("button clicks use event delegation and a destroyed widget stops updating", () => {
    const {controller, calls, element} = load(ALL);
    element.onclick({target: {closest: () => ({disabled: false, getAttribute: () => "2"})}});
    assert.deepEqual([calls[0].method, calls[0].params], ["setDoor", true]);
    const before = element.innerHTML;
    controller.destroy();
    calls[0].next({id: "late", ok: true, actualState: true, ts: null});
    assert.equal(element.innerHTML, before);
    assert.equal(element.onclick, null);
});

test("a too-short timeout setting falls back to the 10 s dashboard default", () => {
    assert.equal(load({...ALL, requestTimeout: 50}).controller.timeout, 10000);
    assert.equal(load({...ALL, requestTimeout: 8000}).controller.timeout, 8000);
});
