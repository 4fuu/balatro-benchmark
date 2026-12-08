#!/usr/bin/env bash
# Start pi on one run. This container has the agent's working directory and a
# network route to the game server, and nothing else: no engine, no wiki, no
# server process, no result file.
set -euo pipefail

: "${BALATRO_BENCH_SERVER_URL:?BALATRO_BENCH_SERVER_URL is required}"
: "${BALATRO_BENCH_RUN_DIR:?BALATRO_BENCH_RUN_DIR is required}"
: "${BALATRO_BENCH_PI_PROVIDER:?BALATRO_BENCH_PI_PROVIDER is required}"
: "${BALATRO_BENCH_PI_MODEL:?BALATRO_BENCH_PI_MODEL is required}"

cd "$BALATRO_BENCH_RUN_DIR"

# pi's private config directory lives outside the agent's working directory, so
# the agent cannot read how the server was started.
agent_dir="${BALATRO_BENCH_PI_AGENT_DIR:-/run/pi-agent}"
mkdir -p "$agent_dir"

python - "$agent_dir" "$BALATRO_BENCH_SERVER_URL" "${BALATRO_BENCH_PI_PROVIDER}" \
  "${BALATRO_BENCH_PI_MODEL}" "${BALATRO_BENCH_PI_API:-openai-completions}" \
  "${BALATRO_BENCH_PI_BASE_URL:-}" <<'PY'
import json, sys
from pathlib import Path

agent_dir, server_url, provider, model, api, base_url = sys.argv[1:7]
agent = Path(agent_dir)

# The server is reached by URL only. Nothing about how it was launched, where it
# writes its result, or which seed it holds is in this file.
mcp = {"mcpServers": {"balatro-bench": {"url": server_url}}}
(agent / "mcp.json").write_text(json.dumps(mcp, indent=2) + "\n", encoding="utf-8")

entry = {
    "api": api,
    "apiKey": "$BALATRO_BENCH_PI_API_KEY",
    "models": [{"id": model, "name": model}],
}
if base_url:
    entry["baseUrl"] = base_url
models = {"$schema": "pi.dev/schemas/models.schema.json", "providers": {provider: entry}}
(agent / "models.json").write_text(json.dumps(models, indent=2) + "\n", encoding="utf-8")
PY

prompt='Read AGENTS.md in this directory and do what it says. Play the whole night through the balatro MCP tools and the balatro:// resources, and stop when the night ends.'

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
