// Smart Classroom command control widget (T11), CoreIOT / ThingsBoard 4.2 "rpc" widget.
//
// Each button sends one two-way, non-persistent RPC to the widget's target
// device and shows the outcome as exactly one of three states:
//   PENDING   - request sent, waiting for the device ACK relayed by the gateway
//   CONFIRMED - ACK has ok:true and a Boolean actualState equal to the request
//   FAILED    - ACK ok:false, mismatched/invalid ACK, RPC timeout or transport error
// A submitted request is never shown as successful. The actuator state shown in
// the dashboard tables still comes from telemetry (lamp, door), not from here.
//
// Source of truth for coreiot/widgets/smart-classroom-command-control.widget.json
// (regenerate with: node coreiot/widgets/build-command-control.cjs).

var SC_ALLOWED_METHODS = {setLamp: "lamp", setDoor: "door"};
var SC_DEFAULT_COMMANDS = [
    {label: "LED ON", method: "setLamp", params: true},
    {label: "LED OFF", method: "setLamp", params: false},
    {label: "DOOR OPEN", method: "setDoor", params: true},
    {label: "DOOR CLOSE", method: "setDoor", params: false}
];
var SC_HISTORY = 6;

function scEscape(value) {
    return String(value).replace(/[&<>"']/g, function (c) {
        return {"&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;"}[c];
    });
}

// Only setLamp/setDoor with a JSON Boolean are accepted, whatever the settings say.
function scCommands(settings) {
    var source = settings && Array.isArray(settings.commands) && settings.commands.length ?
        settings.commands : SC_DEFAULT_COMMANDS;
    var commands = [];
    for (var i = 0; i < source.length; i++) {
        var c = source[i];
        if (c && SC_ALLOWED_METHODS.hasOwnProperty(c.method) && typeof c.params === "boolean") {
            commands.push({
                label: typeof c.label === "string" && c.label ? c.label : c.method + "(" + c.params + ")",
                method: c.method, params: c.params, group: SC_ALLOWED_METHODS[c.method]
            });
        }
    }
    return commands;
}

// Device ACK relayed by the gateway as the RPC response body (shared/PROTOCOL.md).
function scClassifyResponse(response, requested) {
    if (typeof response === "string") {
        try { response = JSON.parse(response); } catch (e) { response = null; }
    }
    if (!response || typeof response !== "object") {
        return {state: "FAILED", reason: "invalid_response"};
    }
    var commandId = typeof response.id === "string" ? response.id : null;
    if (response.ok === true) {
        if (typeof response.actualState !== "boolean") {
            return {state: "FAILED", reason: "invalid_response", commandId: commandId};
        }
        if (response.actualState !== requested) {
            return {state: "FAILED", reason: "unexpected_state", commandId: commandId};
        }
        return {state: "CONFIRMED", reason: "actualState=" + response.actualState, commandId: commandId};
    }
    var error = typeof response.error === "string" && response.error ? response.error : "device_rejected";
    return {state: "FAILED", reason: error, commandId: commandId};
}

// Errors raised by the platform RPC call itself (no ACK body available).
function scClassifyError(error) {
    var status = error && typeof error.status === "number" ? error.status : null;
    if (status === 408 || status === 504) return {state: "FAILED", reason: "rpc_timeout"};
    if (status === 409) return {state: "FAILED", reason: "device_offline"};
    if (status === 401 || status === 403) return {state: "FAILED", reason: "not_authorized"};
    if (status) return {state: "FAILED", reason: "http_" + status};
    return {state: "FAILED", reason: "transport_error"};
}

function scCreateController(ctx, root, now) {
    var settings = (ctx && ctx.settings) || {};
    var commands = scCommands(settings);
    var timeout = Number(settings.requestTimeout) >= 1000 ? Number(settings.requestTimeout) : 10000;
    var pending = {};
    var history = [];
    var destroyed = false;
    var clock = now || Date.now;

    function time(ms) {
        var d = new Date(ms);
        return ("0" + d.getHours()).slice(-2) + ":" + ("0" + d.getMinutes()).slice(-2) + ":" +
            ("0" + d.getSeconds()).slice(-2);
    }

    function render() {
        if (destroyed) return;
        var html = "<div class=\"sc-buttons\">";
        for (var i = 0; i < commands.length; i++) {
            var c = commands[i];
            html += "<button type=\"button\" data-command=\"" + i + "\"" + (pending[c.group] ? " disabled" : "") + ">" +
                scEscape(c.label) + "</button>";
        }
        html += "</div>";
        if (!commands.length) html += "<p class=\"sc-empty\">No valid commands configured.</p>";
        html += "<table class=\"sc-log\"><thead><tr><th>Sent</th><th>Command</th><th>State</th><th>Detail</th></tr></thead><tbody>";
        if (!history.length) html += "<tr><td colspan=\"4\">No command sent from this view yet.</td></tr>";
        for (var j = 0; j < history.length; j++) {
            var e = history[j];
            html += "<tr><td>" + time(e.sentAt) + "</td><td>" + scEscape(e.method + "(" + e.params + ")") +
                "</td><td><span class=\"sc-state sc-" + e.state.toLowerCase() + "\">" + e.state + "</span></td><td>" +
                scEscape(e.reason) + (e.commandId ? " · " + scEscape(e.commandId) : "") +
                (e.doneAt ? " · " + ((e.doneAt - e.sentAt) / 1000).toFixed(1) + " s" : "") + "</td></tr>";
        }
        html += "</tbody></table>";
        root.innerHTML = html;
    }

    function finish(entry, result) {
        if (destroyed || entry.state !== "PENDING") return;  // late result after timeout or destroy
        entry.state = result.state;
        entry.reason = result.reason;
        entry.commandId = result.commandId || null;
        entry.doneAt = clock();
        delete pending[entry.group];
        render();
    }

    function send(index) {
        var command = commands[index];
        if (destroyed || !command || pending[command.group]) return null;
        var entry = {
            method: command.method, params: command.params, group: command.group,
            state: "PENDING", reason: "awaiting device ACK", commandId: null, sentAt: clock(), doneAt: null
        };
        pending[command.group] = entry;
        history.unshift(entry);
        if (history.length > SC_HISTORY) history.length = SC_HISTORY;
        render();
        try {
            ctx.controlApi.sendTwoWayCommand(command.method, command.params, timeout).subscribe(
                function (response) { finish(entry, scClassifyResponse(response, command.params)); },
                function (error) { finish(entry, scClassifyError(error)); }
            );
        } catch (e) {
            finish(entry, {state: "FAILED", reason: "transport_error"});
        }
        return entry;
    }

    root.onclick = function (event) {
        var target = event && event.target;
        var button = target && target.closest ? target.closest("button[data-command]") : null;
        if (button && !button.disabled) send(Number(button.getAttribute("data-command")));
    };

    return {
        send: send,
        render: render,
        commands: commands,
        history: history,
        pending: pending,
        timeout: timeout,
        destroy: function () { destroyed = true; root.onclick = null; }
    };
}

self.onInit = function () {
    var container = self.ctx.$container[0];
    var root = container.querySelector(".sc-command-control") || container;
    self.scController = scCreateController(self.ctx, root, Date.now);
    self.scController.render();
};

self.onDestroy = function () {
    if (self.scController) self.scController.destroy();
};
