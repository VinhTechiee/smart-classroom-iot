// Person C documentation stays in step with the assets it describes.
const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {join} = require("node:path");
const test = require("node:test");

const root = join(__dirname, "../..");
const {text: diagram} = require(join(root, "coreiot/tools/rulechain-mermaid.cjs"));
const read = path => readFileSync(join(root, path), "utf8").replace(/\r\n/g, "\n");

test("the RuleChain diagram in docs/COREIOT_RULECHAIN.md is generated from the exported chain", () => {
    assert.ok(read("docs/COREIOT_RULECHAIN.md").includes(diagram), "regenerate with node coreiot/tools/rulechain-mermaid.cjs");
});

test("documented thresholds and safe defaults match the server attribute example", () => {
    const settings = require(join(root, "coreiot/minimal/server-attributes.example.json"));
    const doc = read("docs/COREIOT_RULECHAIN.md");
    assert.match(doc, new RegExp(`default \\*\\*${settings.classroomHumidityHigh} % RH\\*\\*`));
    assert.match(doc, new RegExp(`default \\*\\*${settings.classroomHumidityRecovery} % RH\\*\\*`));
    assert.equal(settings.classroomAutomationEnabled, false);
    assert.equal(settings.classroomManualOverride, true);
});
