#!/usr/bin/env bash
# Start pi on one run. This image has no Python, no engine, and no benchmark
# code: the agent's only route to the game is the MCP server in the other
# container.
#
# Harness contract (client-agnostic):
#   BALATRO_BENCH_SERVER_URL     the MCP server URL
#   BALATRO_BENCH_RUN_DIR        the agent's working directory
#   BALATRO_BENCH_CLIENT_CONFIG  read-only mount of the caller's pi config
#                                directory (optional; may be empty)
#
# pi-specific convenience: with no models.json in the config, one is generated
# from BALATRO_BENCH_PI_PROVIDER / _MODEL / _API / _BASE_URL / _API_KEY.
set -euo pipefail

: "${BALATRO_BENCH_SERVER_URL:?BALATRO_BENCH_SERVER_URL is required}"
: "${BALATRO_BENCH_RUN_DIR:?BALATRO_BENCH_RUN_DIR is required}"

cd "$BALATRO_BENCH_RUN_DIR"

# pi's private config directory lives outside the agent's working directory.
# The caller's config is copied in, never written to; the adapter only adds the
# balatro MCP entry, and models.json stays exactly what the caller wrote.
agent_dir="${BALATRO_BENCH_PI_AGENT_DIR:-/run/pi-agent}"
mkdir -p "$agent_dir"

config_dir="${BALATRO_BENCH_CLIENT_CONFIG:-}"
if [ -n "$config_dir" ] && [ -d "$config_dir" ] && [ -n "$(ls -A "$config_dir" 2>/dev/null)" ]; then
  cp -a "$config_dir"/. "$agent_dir"/
fi

if [ ! -f "$agent_dir/models.json" ]; then
  : "${BALATRO_BENCH_PI_PROVIDER:?no models.json in the config; set BALATRO_BENCH_PI_PROVIDER or mount a pi config directory}"
  : "${BALATRO_BENCH_PI_MODEL:?no models.json in the config; set BALATRO_BENCH_PI_MODEL or mount a pi config directory}"
  : "${BALATRO_BENCH_PI_API_KEY:?no models.json in the config; set BALATRO_BENCH_PI_API_KEY or mount a pi config directory}"
fi

node -e '
const fs = require("fs");
const path = require("path");
const [agentDir, serverUrl] = process.argv.slice(1);

// Merge the bench server into whatever mcp.json the caller brought. The entry
// holds a URL only: nothing about how the server was launched, where it writes
// its result, or what it holds reaches the agent.
const mcpPath = path.join(agentDir, "mcp.json");
let mcp = {};
if (fs.existsSync(mcpPath)) mcp = JSON.parse(fs.readFileSync(mcpPath, "utf8"));
mcp.mcpServers = mcp.mcpServers || {};
// description is readable before the server connects, so the pi system prompt
// can list the server and how to reach its tools on the very first request.
mcp.mcpServers["balatro"] = {
  url: serverUrl,
  description:
    "The Balatro table. Play the night by calling its balatro_* tools (via codemode) and reading balatro:// resources; read balatro://turn before every move.",
};
fs.writeFileSync(mcpPath, JSON.stringify(mcp, null, 2) + "\n");

// Convenience mode only: a catalog generated from the environment. The key is
// referenced by variable name, never written here.
const modelsPath = path.join(agentDir, "models.json");
if (!fs.existsSync(modelsPath)) {
  const provider = process.env.BALATRO_BENCH_PI_PROVIDER;
  const model = process.env.BALATRO_BENCH_PI_MODEL;
  const entry = {
    api: process.env.BALATRO_BENCH_PI_API || "openai-completions",
    apiKey: "$BALATRO_BENCH_PI_API_KEY",
    models: [{ id: model, name: model }],
  };
  if (process.env.BALATRO_BENCH_PI_BASE_URL) entry.baseUrl = process.env.BALATRO_BENCH_PI_BASE_URL;
  fs.writeFileSync(
    modelsPath,
    JSON.stringify(
      { $schema: "pi.dev/schemas/models.schema.json", providers: { [provider]: entry } },
      null,
      2,
    ) + "\n",
  );
}
' "$agent_dir" "$BALATRO_BENCH_SERVER_URL"

# With a caller-supplied catalog pi picks the model itself, unless the caller
# names one explicitly through the environment.
model_flags=()
if [ -n "${BALATRO_BENCH_PI_PROVIDER:-}" ] && [ -n "${BALATRO_BENCH_PI_MODEL:-}" ]; then
  model_flags=(--provider "$BALATRO_BENCH_PI_PROVIDER" --model "$BALATRO_BENCH_PI_MODEL")
fi

prompt='Read AGENTS.md in this directory and do what it says. Play the whole night by calling the balatro MCP server tools and reading its balatro:// resources, and stop when the night ends.'

# Earlier nights live in pi's own session store under the agent dir; cairn's pi
# adapter reads it read-only. An empty store (first night) keeps the hint off.
hist="$agent_dir/sessions"
prior=0
if [ -d "$hist" ]; then
  prior="$(cairn --db /tmp/cairn-count.sqlite --root pi="$hist" sessions --limit 50 --json 2>/dev/null | node -e '
let s = "";
process.stdin.on("data", (d) => (s += d)).on("end", () => {
  try {
    const d = JSON.parse(s);
    const a = Array.isArray(d) ? d : d.sessions || [];
    console.log(a.length);
  } catch {
    console.log(0);
  }
});
' 2>/dev/null || echo 0)"
fi
if [ "${prior:-0}" -gt 0 ]; then
  prompt="$prompt You have played $prior earlier night(s) in this series. First read anything you wrote in this directory on earlier nights, then read /opt/skills/cairn-session-search/SKILL.md and search your earlier sessions with cairn --root pi=$hist before re-deriving what you already learned."
fi

# Sessions persist so later nights in the series can search them with cairn.
# --no-skills turns off pi's default skill discovery; --skill loads exactly
# the cairn skill and nothing else. The remaining --no-* flags only skip pi's
# bundled prompt templates and themes, keeping the environment comparable
# across clients; they take no capability away from the table.
exec pi \
  --print \
  --mode json \
  --agent-dir "$agent_dir" \
  "${model_flags[@]}" \
  --thinking "${BALATRO_BENCH_PI_THINKING:-high}" \
  --no-skills \
  --skill /opt/skills/cairn-session-search \
  --no-prompt-templates \
  --no-themes \
  --approve \
  "$prompt"
