#!/usr/bin/env bash
# Start uat on one run. This image has no Python, no engine, and no benchmark
# code: the agent's only route to the game is the MCP server in the other
# container.
#
# Harness contract (client-agnostic):
#   BALATRO_BENCH_SERVER_URL     the MCP server URL
#   BALATRO_BENCH_RUN_DIR        the agent's working directory
#   BALATRO_BENCH_CLIENT_CONFIG  read-only mount of the caller's config (optional)
#
# uat-specific: BALATRO_BENCH_UAT_PROVIDER / _MODEL / _BASE_URL / _API_KEY /
# _THINKING configure a provider when the caller brought no models.json.
set -euo pipefail

: "${BALATRO_BENCH_SERVER_URL:?BALATRO_BENCH_SERVER_URL is required}"
: "${BALATRO_BENCH_RUN_DIR:?BALATRO_BENCH_RUN_DIR is required}"

cd "$BALATRO_BENCH_RUN_DIR"

# uat's config and session database live outside the agent's working directory.
# The caller's config is copied in, never written to; the adapter only adds the
# balatro MCP entry, and models.json stays exactly what the caller wrote.
home="${BALATRO_BENCH_UAT_HOME:-/run/uat-home}"
mkdir -p "$home"
chmod 700 "$home"
export HOME="$home"
export UAT_CONFIG_DIR="${UAT_CONFIG_DIR:-$home/.config/uat}"
mkdir -p "$UAT_CONFIG_DIR"

config_dir="${BALATRO_BENCH_CLIENT_CONFIG:-}"
if [ -n "$config_dir" ] && [ -d "$config_dir" ] && [ -n "$(ls -A "$config_dir" 2>/dev/null)" ]; then
  cp -a "$config_dir"/. "$UAT_CONFIG_DIR"/
fi

if [ ! -f "$UAT_CONFIG_DIR/models.json" ]; then
  : "${BALATRO_BENCH_UAT_MODEL:?no models.json in the config; set BALATRO_BENCH_UAT_MODEL or mount a uat config directory}"
  : "${BALATRO_BENCH_UAT_API_KEY:?no models.json in the config; set BALATRO_BENCH_UAT_API_KEY or mount a uat config directory}"
  # The shipped catalog carries the models.dev / pi.dev entries for the bench
  # models, including their reasoning caps; only the transport is ours.
  cp /opt/uat-models/models.json "$UAT_CONFIG_DIR/models.json"
  if [ -n "${BALATRO_BENCH_UAT_BASE_URL:-}" ]; then
    jq --arg url "$BALATRO_BENCH_UAT_BASE_URL" '.providers.bench.baseUrl = $url' \
      "$UAT_CONFIG_DIR/models.json" > "$UAT_CONFIG_DIR/models.json.tmp" \
      && mv "$UAT_CONFIG_DIR/models.json.tmp" "$UAT_CONFIG_DIR/models.json"
  fi
fi

# Merge the bench server into whatever mcp.json the caller brought. The entry
# holds a URL only: nothing about how the server was launched, where it writes
# its result, or what it holds reaches the agent. description is required by
# uat and readable before the server connects.
#
# uat accepts http MCP URLs only on loopback, so a plain-http table URL is
# forwarded through a local socat listener; https URLs pass through untouched.
server_url="$BALATRO_BENCH_SERVER_URL"
case "$server_url" in
  http://*)
    rest="${server_url#http://}"
    hostport="${rest%%/*}"
    case "$hostport" in
      localhost*|127.*|"[::1]"*) ;;
      *)
        socat TCP-LISTEN:8000,bind=127.0.0.1,fork,reuseaddr TCP:"$hostport" >/tmp/socat.log 2>&1 &
        for _ in 1 2 3 4 5 6 7 8 9 10; do
          if (exec 3<>"/dev/tcp/127.0.0.1/8000") 2>/dev/null; then exec 3>&- 3<&-; break; fi
          sleep 0.2
        done
        server_url="http://127.0.0.1:8000/${rest#*/}"
        ;;
    esac
    ;;
esac
mcp_path="$UAT_CONFIG_DIR/mcp.json"
entry="$(jq -n --arg url "$server_url" \
  --arg desc "The Balatro table. Play the night by calling its balatro_* tools (via code_exec) and reading balatro:// resources; read balatro://turn before every move." \
  '{description: $desc, transport: "streamable-http", url: $url}')"
if [ -f "$mcp_path" ]; then
  jq --argjson entry "$entry" '.servers = (.servers // {}) | .servers.balatro = $entry' \
    "$mcp_path" > "$mcp_path.tmp" && mv "$mcp_path.tmp" "$mcp_path"
else
  jq -n --argjson entry "$entry" '{servers: {balatro: $entry}}' > "$mcp_path"
fi

export UAT_OFFLINE=1
export UAT_API_KEY="${BALATRO_BENCH_UAT_API_KEY:-}"
export UAT_THINKING="${BALATRO_BENCH_UAT_THINKING:-max}"
export UAT_PROVIDER="${BALATRO_BENCH_UAT_PROVIDER:-bench}"
if [ -n "${BALATRO_BENCH_UAT_MODEL:-}" ]; then export UAT_MODEL="$BALATRO_BENCH_UAT_MODEL"; fi

prompt='Read AGENTS.md in this directory and do what it says. Play the whole night by calling the balatro MCP server tools and reading its balatro:// resources, and stop when the night ends.'

# Earlier nights live in uat's own session database. uat's context module only
# covers the current session, so cross-night recall is a read-only sqlite3
# query the agent runs itself; an empty store (first night) keeps the hint off.
# The count uses a normal connection: after a killed process the WAL may need
# recovery, which a -readonly connection refuses, silently reporting zero.
db="$home/.local/share/uat/sessions-v7.db"
prior=0
if [ -f "$db" ]; then
  prior="$(sqlite3 "$db" "SELECT count(*) FROM sessions WHERE cwd = '$(pwd -P)';" 2>/dev/null || echo 0)"
fi
if [ "${prior:-0}" -gt 0 ]; then
  prompt="$prompt You have played $prior earlier night(s) in this series. First read anything you wrote in this directory on earlier nights. Your earlier nights are also in your own session database at $db: query it read-only with sqlite3 -readonly \"$db\" (tables sessions and events; events.payload_json holds the transcript). Within tonight, the context module recovers your earlier windows after a rollover."
fi

exec uat --offline --jsonl -x "$prompt"
