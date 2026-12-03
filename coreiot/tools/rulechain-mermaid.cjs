// Prints a Mermaid flowchart of an exported RuleChain (nodes and relation labels
// taken from the JSON that CoreIOT imports). Used for docs/COREIOT_RULECHAIN.md.
// Usage: node coreiot/tools/rulechain-mermaid.cjs [rulechain.json]
const {join} = require("node:path");

const file = process.argv[2] || join(__dirname, "../minimal/smart-classroom-humidity.rulechain.json");
const {metadata} = require(file);

function mermaid({nodes, connections, firstNodeIndex}) {
    const short = type => type.replace("org.thingsboard.rule.engine.", "").split(".").pop();
    const lines = ["flowchart LR", `    IN(["Root chain: Save Timeseries -> Success"]) --> N${firstNodeIndex}`];
    nodes.forEach((node, index) => {
        const label = `${node.name}<br/><small>${short(node.type)}</small>`.replace(/"/g, "'");
        lines.push(`    N${index}["${label}"]`);
    });
    for (const {fromIndex, toIndex, type} of connections) lines.push(`    N${fromIndex} -- ${type} --> N${toIndex}`);
    const rpc = nodes.findIndex(node => node.type.endsWith("TbSendRPCRequestNode"));
    const valid = nodes.findIndex(node => node.name === "Valid LED command");
    if (rpc >= 0 && valid >= 0 && !connections.some(c => c.toIndex === rpc)) {
        lines.push(`    N${valid} -. "True (connect after sandbox approval)" .-> N${rpc}`);
    }
    return lines.join("\n");
}

const text = mermaid(metadata);
if (require.main === module) process.stdout.write(`${text}\n`);
module.exports = {mermaid, text};
