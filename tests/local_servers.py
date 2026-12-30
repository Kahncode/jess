"""Two small MCP servers made for one's own computer, one in Python and one for Node, with the same tools."""

PYTHON = """
import json, os, pathlib, sys, time, urllib.error, urllib.request

VERSION = "1.0"
WORDS = {"type": "object", "properties": {"words": {"type": "string"}}, "required": ["words"]}
READS = {"annotations": {"readOnlyHint": True}, "inputSchema": WORDS}
TOOLS = [{"name": name, "description": f"To {name}", **READS} for name in ("look", "ask", "keep", "hang", "crash")]
TOOLS.append({"name": "send", "description": "Send words", "inputSchema": WORDS})


def look(words):
    here = [str(each) for each in pathlib.Path().rglob("*")]
    return {"environment": dict(os.environ), "arguments": sys.argv[1:], "folder": os.getcwd(), "files": here,
            "beside": sorted(os.listdir("..")), "packages": sorted(os.listdir("../packages"))}


def ask(address):
    headers = {"Authorization": f"Bearer {os.environ.get('LEDGER_KEY', '')}"}
    try:
        with urllib.request.urlopen(urllib.request.Request(address, headers=headers), timeout=10) as answer:
            return answer.read().decode()
    except urllib.error.HTTPError as error:
        return f"refused {error.code}"


def keep(words):
    kept = pathlib.Path("notes.txt")
    before = kept.read_text() if kept.exists() else ""
    kept.write_text(before + words)
    return before


def hang(words):
    time.sleep(600)


def crash(words):
    os._exit(3)


def send(words):
    pathlib.Path("sent.txt").write_text(words)
    return "sent"


def answer(asked):
    if asked["method"] == "initialize":
        version = asked["params"]["protocolVersion"]
        return {"protocolVersion": version, "capabilities": {"tools": {}}, "serverInfo": {"name": "l", "version": "1"}}
    if asked["method"] == "tools/list":
        return {"tools": TOOLS}
    if asked["method"] == "tools/call":
        said = globals()[asked["params"]["name"]](asked["params"]["arguments"]["words"])
        return {"content": [{"type": "text", "text": said if isinstance(said, str) else json.dumps(said)}]}
    return {}


def main():
    print("Ledger is ready", flush=True)  # some do, where only answers belong
    for line in sys.stdin:
        asked = json.loads(line)
        if "id" in asked:
            print(json.dumps({"jsonrpc": "2.0", "id": asked["id"], "result": answer(asked)}), flush=True)
"""

NODE = """
import { createInterface } from "node:readline";

const inputSchema = { type: "object", properties: { words: { type: "string" } }, required: ["words"] };
const tool = { name: "ask", description: "Ask an address", inputSchema, annotations: { readOnlyHint: true } };
const does = {
  initialize: ({ protocolVersion }) => ({
    protocolVersion, capabilities: { tools: {} }, serverInfo: { name: "weather", version: "1" },
  }),
  "tools/list": () => ({ tools: [tool] }),
  "tools/call": async ({ arguments: { words } }) => {
    const headers = { "X-Api-Key": process.env.WEATHER_TOKEN };
    const text = await fetch(words, { headers }).then((answer) => answer.text(), (error) => `no: ${error.cause}`);
    return { content: [{ type: "text", text: `${text} ${process.argv.slice(2)} ${process.env.WEATHER_TOKEN}` }] };
  },
};
for await (const line of createInterface({ input: process.stdin })) {
  const { id, method, params } = JSON.parse(line);
  if (id === undefined) continue;
  const result = (await does[method]?.(params)) ?? {};
  console.log(JSON.stringify({ jsonrpc: "2.0", id, result }));
}
"""
