// Builds the importable CoreIOT widget type from coreiot/widgets/command-control/.
// Usage: node coreiot/widgets/build-command-control.cjs [output.json]
// Import in CoreIOT: Resources -> Widgets library -> + -> Import widget.
const {readFileSync, writeFileSync} = require("node:fs");
const {join} = require("node:path");

const source = join(__dirname, "command-control");
const read = name => readFileSync(join(source, name), "utf8").replace(/\r\n/g, "\n");
const defaultConfig = {
    showTitle: true,
    title: "Remote control (ACK-confirmed)",
    backgroundColor: "#ffffff",
    color: "rgba(0, 0, 0, 0.87)",
    padding: "8px",
    settings: {
        requestTimeout: 10000,
        commands: [
            {label: "LED ON", method: "setLamp", params: true},
            {label: "LED OFF", method: "setLamp", params: false}
        ]
    }
};

const widgetType = {
    fqn: "smart_classroom_command_control",
    name: "Smart Classroom command control",
    deprecated: false,
    image: null,
    description: "Two-way setLamp/setDoor RPC buttons that show PENDING, CONFIRMED (matching device ACK) or FAILED.",
    descriptor: {
        type: "rpc",
        sizeX: 12,
        sizeY: 5,
        resources: [],
        templateHtml: read("template.html"),
        templateCss: read("style.css"),
        controllerScript: read("controller.js"),
        settingsSchema: "",
        dataKeySettingsSchema: "",
        defaultConfig: JSON.stringify(defaultConfig)
    },
    tags: ["smart-classroom", "rpc", "command-status"]
};

const json = `${JSON.stringify(widgetType, null, 2)}\n`;
const output = process.argv[2];
if (output) writeFileSync(output, json, "utf8");
else process.stdout.write(json);
module.exports = {widgetType};
