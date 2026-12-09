#!/usr/bin/env bash
# Start dima on one run. This image has no Python, no engine, and no benchmark
# code: the agent's only route to the game is the MCP server in the other
# container.
#
# Harness contract (client-agnostic):
#   BALATRO_BENCH_SERVER_URL     the MCP server URL
#   BALATRO_BENCH_RUN_DIR        the agent's working directory
#   BALATRO_BENCH_CLIENT_CONFIG  read-only mount of the caller's config (optional)
#
# dima-specific: the model connection is its environment-driven development
# profile, so the key never lands in a config file or on a command line.
set -euo pipefail

: "${BALATRO_BENCH_SERVER_URL:?BALATRO_BENCH_SERVER_URL is required}"
: "${BALATRO_BENCH_RUN_DIR:?BALATRO_BENCH_RUN_DIR is required}"

cd "$BALATRO_BENCH_RUN_DIR"

home="${BALATRO_BENCH_DIMA_HOME:-/run/dima-home}"
mkdir -p "$home"
chmod 700 "$home"

config_dir="${BALATRO_BENCH_CLIENT_CONFIG:-}"
if [ -n "$config_dir" ] && [ -d "$config_dir" ] && [ -n "$(ls -A "$config_dir" 2>/dev/null)" ]; then
  cp -a "$config_dir"/. "$home"/
fi

: "${BALATRO_BENCH_DIMA_MODEL:?set BALATRO_BENCH_DIMA_MODEL or mount a dima config directory}"
: "${BALATRO_BENCH_DIMA_BASE_URL:?set BALATRO_BENCH_DIMA_BASE_URL or mount a dima config directory}"
: "${BALATRO_BENCH_DIMA_API_KEY:?set BALATRO_BENCH_DIMA_API_KEY or mount a dima config directory}"
export DIM_MODEL="$BALATRO_BENCH_DIMA_MODEL"
export DIM_BASE_URL="$BALATRO_BENCH_DIMA_BASE_URL"
export DIM_API_KEY="$BALATRO_BENCH_DIMA_API_KEY"
export DIM_API_FORMAT="${BALATRO_BENCH_DIMA_API_FORMAT:-openai-chat}"
if [ -n "${BALATRO_BENCH_DIMA_EFFORT:-}" ]; then
  export DIM_EFFORT_LEVEL="$BALATRO_BENCH_DIMA_EFFORT"
fi

document="$home/balatro-mcp.json"
printf '%s\n' "{\"mcpServers\":{\"balatro-bench\":{\"type\":\"http\",\"url\":\"$BALATRO_BENCH_SERVER_URL\"}}}" > "$document"
dima --home "$home" mcp import "$document" --yes --source user
# Imported entries start disabled; the benchmark needs this one live.
dima --home "$home" mcp enable balatro-bench --source user
export DIM_MAX_CONTEXT_TOKENS="${BALATRO_BENCH_DIMA_MAX_CONTEXT_TOKENS:-131072}"
export DIM_MAX_OUTPUT_TOKENS="${BALATRO_BENCH_DIMA_MAX_OUTPUT_TOKENS:-16384}"

prompt='Read AGENTS.md in this directory and do what it says. Play the whole night by calling the balatro MCP server tools and reading its balatro:// resources, and stop when the night ends.'

exec dima --home "$home" --json exec -p "$prompt" --permission full-access
