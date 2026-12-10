#!/usr/bin/env bash
# Start dimcode on one run. This image has no Python, no engine, and no benchmark
# code: the agent's only route to the game is the MCP server in the other
# container.
#
# Harness contract (client-agnostic):
#   BALATRO_BENCH_SERVER_URL     the MCP server URL
#   BALATRO_BENCH_RUN_DIR        the agent's working directory
#   BALATRO_BENCH_CLIENT_CONFIG  read-only mount of the caller's config (optional)
#
# dima-specific: BALATRO_BENCH_DIMA_MODEL / _BASE_URL / _API_KEY configure a
# provider; _EFFORT is passed only when set, because some providers reject an
# explicit reasoning effort and already default to their maximum.
set -euo pipefail

: "${BALATRO_BENCH_SERVER_URL:?BALATRO_BENCH_SERVER_URL is required}"
: "${BALATRO_BENCH_RUN_DIR:?BALATRO_BENCH_RUN_DIR is required}"

cd "$BALATRO_BENCH_RUN_DIR"

home="${BALATRO_BENCH_DIMA_HOME:-/run/dima-home}"
mkdir -p "$home"
chmod 700 "$home"
export HOME="$home"

config_dir="${BALATRO_BENCH_CLIENT_CONFIG:-}"
if [ -n "$config_dir" ] && [ -d "$config_dir" ] && [ -n "$(ls -A "$config_dir" 2>/dev/null)" ]; then
  cp -a "$config_dir"/. "$home"/
fi

: "${BALATRO_BENCH_DIMA_MODEL:?set BALATRO_BENCH_DIMA_MODEL or mount a dima config directory}"
: "${BALATRO_BENCH_DIMA_BASE_URL:?set BALATRO_BENCH_DIMA_BASE_URL or mount a dima config directory}"
: "${BALATRO_BENCH_DIMA_API_KEY:?set BALATRO_BENCH_DIMA_API_KEY or mount a dima config directory}"

dim provider add bench \
  --api-key "$BALATRO_BENCH_DIMA_API_KEY" \
  --base-url "$BALATRO_BENCH_DIMA_BASE_URL" \
  --model "$BALATRO_BENCH_DIMA_MODEL" \
  --adapter openai >/dev/null 2>&1 || true
dim provider enable bench >/dev/null 2>&1 || true
dim mcp add-json balatro "{\"type\":\"http\",\"url\":\"$BALATRO_BENCH_SERVER_URL\"}" >/dev/null 2>&1 || true
dim mcp toggle balatro --enabled true >/dev/null 2>&1 || true

# Earlier nights live in the v2 session store; cairn reads it read-only. An
# empty store (first night) is reported as skipped, so the hint below stays off.
hist="$home/.dimcode/v2"

prior=0
if [ -f "$hist/dimcode.sqlite" ]; then
  prior="$(cairn --db /tmp/cairn-count.sqlite --root dimagent="$hist" sessions --limit 50 --json 2>/dev/null | node -e '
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

prompt='Read AGENTS.md in this directory and do what it says. Play the whole night by calling the balatro MCP server tools and reading its balatro:// resources, and stop when the night ends.'
if [ "${prior:-0}" -gt 0 ]; then
  prompt="$prompt You have played $prior earlier night(s) in this series. First read anything you wrote in this directory on earlier nights, then read /opt/skills/cairn-session-search/SKILL.md and search your earlier sessions with cairn --root dimagent=$hist before re-deriving what you already learned."
fi

effort=()
if [ -n "${BALATRO_BENCH_DIMA_EFFORT:-}" ]; then
  effort=(--effort "$BALATRO_BENCH_DIMA_EFFORT")
fi

exec dim exec \
  --provider bench \
  --model "$BALATRO_BENCH_DIMA_MODEL" \
  --permission full-access \
  --json \
  "${effort[@]}" \
  "$prompt"
