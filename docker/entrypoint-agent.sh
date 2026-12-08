#!/usr/bin/env bash
# Start pi on one run. This image has no Python, no engine, and no benchmark
# code: the agent's only route to the game is the MCP server in the other
# container.
set -euo pipefail

: "${BALATRO_BENCH_SERVER_URL:?BALATRO_BENCH_SERVER_URL is required}"
: "${BALATRO_BENCH_RUN_DIR:?BALATRO_BENCH_RUN_DIR is required}"
: "${BALATRO_BENCH_PI_PROVIDER:?BALATRO_BENCH_PI_PROVIDER is required}"
: "${BALATRO_BENCH_PI_MODEL:?BALATRO_BENCH_PI_MODEL is required}"

cd "$BALATRO_BENCH_RUN_DIR"

# pi's private config directory lives outside the agent's working directory, so
# the agent cannot read how the server was reached.
agent_dir="${BALATRO_BENCH_PI_AGENT_DIR:-/run/pi-agent}"
mkdir -p "$agent_dir"

node -e '
const fs = require("fs");
const path = require("path");
const [agentDir, serverUrl, provider, model, api, baseUrl] = process.argv.slice(1);

// The server is reached by URL only. Nothing about how it was launched, where
// it writes its result, or what it holds is in this file.
fs.writeFileSync(
  path.join(agentDir, "mcp.json"),
  JSON.stringify({ mcpServers: { "balatro-bench": { url: serverUrl } } }, null, 2) + "\n",
);

const entry = {
  api,
  apiKey: "$BALATRO_BENCH_PI_API_KEY",
  models: [{ id: model, name: model }],
};
if (baseUrl) entry.baseUrl = baseUrl;
fs.writeFileSync(
  path.join(agentDir, "models.json"),
  JSON.stringify(
    { $schema: "pi.dev/schemas/models.schema.json", providers: { [provider]: entry } },
    null,
    2,
  ) + "\n",
);
' "$agent_dir" "$BALATRO_BENCH_SERVER_URL" "$BALATRO_BENCH_PI_PROVIDER" \
  "$BALATRO_BENCH_PI_MODEL" "${BALATRO_BENCH_PI_API:-openai-completions}" \
  "${BALATRO_BENCH_PI_BASE_URL:-}"

prompt='Read AGENTS.md in this directory and do what it says. Play the whole night by calling the balatro MCP server tools and reading its balatro:// resources, and stop when the night ends.'

exec pi \
  --print \
  --mode json \
  --no-session \
  --agent-dir "$agent_dir" \
  --provider "$BALATRO_BENCH_PI_PROVIDER" \
  --model "$BALATRO_BENCH_PI_MODEL" \
  --thinking "${BALATRO_BENCH_PI_THINKING:-high}" \
  --no-skills \
  --no-prompt-templates \
  --no-themes \
  --no-extensions \
  --approve \
  "$prompt"
