// Writes a self-contained LOCAL PREVIEW page of the command widget showing one
// CONFIRMED, one FAILED and one PENDING command. It runs the real controllerScript
// from the widget JSON with a scripted fake controlApi. It is NOT a CoreIOT
// screenshot and contains no tenant data.
// Usage: node coreiot/widgets/command-control/preview.cjs out.html
const {writeFileSync} = require("node:fs");
const {join} = require("node:path");

const widget = require(join(__dirname, "..", "smart-classroom-command-control.widget.json"));
const d = widget.descriptor;
const html = `<!doctype html><html><head><meta charset="utf-8"><title>Command widget local preview</title>
<style>body{font-family:Segoe UI,system-ui,sans-serif;margin:16px;background:#eef2f6}
.banner{background:#fff2d9;color:#80530e;padding:8px 12px;border-radius:6px;font-weight:600;margin-bottom:12px}
.card{background:#fff;border-radius:8px;padding:12px;box-shadow:0 1px 4px #0002;width:760px}
h3{margin:0 0 10px;font-size:15px;color:#26354a}${d.templateCss}</style></head><body>
<div class="banner">LOCAL PREVIEW of coreiot/widgets/smart-classroom-command-control.widget.json, simulated responses, not a CoreIOT screenshot</div>
<div class="card"><h3>Remote control (ACK-confirmed)</h3><div id="container">${d.templateHtml}</div></div>
<script>
var self = {};
${d.controllerScript}
var replies = [
  function (next) { next({id: "cmd-5f1c2e", ok: true, actualState: true, ts: null}); },
  function (next) { next({id: "cmd-91ab07", ok: false, actualState: false, ts: null, error: "control_failed"}); },
  function () { /* never answers: stays PENDING */ }
];
var call = 0, clock = Date.parse("2026-12-03T09:15:00Z");
self.ctx = {
  $container: [document.getElementById("container")],
  settings: JSON.parse(${JSON.stringify(d.defaultConfig)}).settings,
  controlApi: {sendTwoWayCommand: function () {
    var reply = replies[call++];
    return {subscribe: function (next, error) { clock += 1300; reply(next, error); }};
  }}
};
self.ctx.settings.commands = [
  {label: "LED ON", method: "setLamp", params: true}, {label: "LED OFF", method: "setLamp", params: false},
  {label: "DOOR OPEN", method: "setDoor", params: true}, {label: "DOOR CLOSE", method: "setDoor", params: false}
];
self.onInit();
var c = self.scController;
// Fixed clock so the preview is reproducible.
c.send(0); c.send(3); c.send(2);
</script></body></html>`;
writeFileSync(process.argv[2] || "command-widget-preview.html", html, "utf8");
