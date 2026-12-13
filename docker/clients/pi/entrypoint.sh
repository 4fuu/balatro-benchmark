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
# pi-specific convenience: with no models.json in the config, the shipped
# catalog is installed and its base URL is replaced from
# BALATRO_BENCH_PI_BASE_URL. The catalog carries each model's reasoning flag
# and thinking-level map, without which pi sends no thinking parameter at all.
set -euo pipefail

: "${BALATRO_BENCH_SERVER_URL:?BALATRO_BENCH_SERVER_URL is required}"
: "${BALATRO_BENCH_RUN_DIR:?BALATRO_BENCH_RUN_DIR is required}"

resume_session="${BALATRO_BENCH_PI_RESUME_SESSION:-}"

cd "$BALATRO_BENCH_RUN_DIR"

# pi's private config directory lives outside the agent's working directory.
# The caller's config is copied in, never written to; the adapter only merges
# the balatro MCP entry and the retry budget into its own copy, and a
# caller-supplied models.json stays as written.
agent_dir="${BALATRO_BENCH_PI_AGENT_DIR:-/run/pi-agent}"
mkdir -p "$agent_dir"

config_dir="${BALATRO_BENCH_CLIENT_CONFIG:-}"
if [ -n "$config_dir" ] && [ -d "$config_dir" ] && [ -n "$(ls -A "$config_dir" 2>/dev/null)" ]; then
  cp -a "$config_dir"/. "$agent_dir"/
fi

# pi retries transient model failures at the agent layer. The benchmark uses
# thirty retries instead of the default three; every other setting in the
# caller's settings.json is preserved.
node -e '
const fs = require("fs");
const path = require("path");
const [agentDir] = process.argv.slice(1);
const settingsPath = path.join(agentDir, "settings.json");
let settings = {};
if (fs.existsSync(settingsPath)) {
  settings = JSON.parse(fs.readFileSync(settingsPath, "utf8"));
  if (typeof settings !== "object" || settings === null || Array.isArray(settings)) {
    throw new Error("settings.json must contain a JSON object");
  }
}
const retry =
  typeof settings.retry === "object" && settings.retry !== null && !Array.isArray(settings.retry)
    ? settings.retry
    : {};
settings.retry = { ...retry, enabled: true, maxRetries: 30 };
fs.writeFileSync(settingsPath, JSON.stringify(settings, null, 2) + "\n");
' "$agent_dir"

if [ ! -f "$agent_dir/models.json" ]; then
  : "${BALATRO_BENCH_PI_MODEL:?no models.json in the config; set BALATRO_BENCH_PI_MODEL or mount a pi config directory}"
  : "${BALATRO_BENCH_PI_API_KEY:?no models.json in the config; set BALATRO_BENCH_PI_API_KEY or mount a pi config directory}"
  cp /opt/pi-models/models.json "$agent_dir/models.json"
  if [ -n "${BALATRO_BENCH_PI_BASE_URL:-}" ]; then
    node -e '
const fs = require("fs");
const [path, url] = process.argv.slice(1);
const catalog = JSON.parse(fs.readFileSync(path, "utf8"));
catalog.providers.bench.baseUrl = url;
fs.writeFileSync(path, JSON.stringify(catalog, null, 2) + "\n");
' "$agent_dir/models.json" "$BALATRO_BENCH_PI_BASE_URL"
  fi
fi

node -e '
const fs = require("fs");
const path = require("path");
const [agentDir, serverUrl] = process.argv.slice(1);

// Merge the bench server into whatever mcp.json the caller brought. The entry
// holds a URL only: nothing about how the server was launched, where it writes
// its result, or what it holds reaches the agent. The server keeps the
// default codemode exposure, so its long mcp__balatro__* names are never
// declared to the model; the table extension is what the model calls.
const mcpPath = path.join(agentDir, "mcp.json");
let mcp = {};
if (fs.existsSync(mcpPath)) mcp = JSON.parse(fs.readFileSync(mcpPath, "utf8"));
mcp.mcpServers = mcp.mcpServers || {};
mcp.mcpServers["balatro"] = {
  url: serverUrl,
  description: "The Balatro table.",
};
fs.writeFileSync(mcpPath, JSON.stringify(mcp, null, 2) + "\n");
' "$agent_dir" "$BALATRO_BENCH_SERVER_URL"

# A recovery launch may only open the session the host certified. Resolve it
# exactly as pi does for this working directory, and refuse a missing, partial,
# or ambiguous file instead of letting --session fall back to a prefix or a new
# session. This runs against the history volume, so it survives the prior
# container.
if [ -n "$resume_session" ]; then
  node -e '
const fs = require("fs");
const path = require("path");
const [sessionId, agentDir] = process.argv.slice(1);
const fail = (message) => {
  console.error(`cannot resume pi: ${message}`);
  process.exit(1);
};
if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(sessionId)) {
  fail("the session id is not a UUID");
}
const cwd = process.cwd();
const safePath = `--${cwd.replace(/^[/\\]/, "").replace(/[/\\:]/g, "-")}--`;
const dir = path.join(agentDir, "sessions", safePath);
let names;
try {
  names = fs.readdirSync(dir);
} catch {
  fail("the session directory does not exist");
}
const matches = [];
for (const name of names) {
  if (!name.endsWith(".jsonl")) continue;
  const file = path.join(dir, name);
  let text;
  try {
    text = fs.readFileSync(file, "utf8");
  } catch {
    continue;
  }
  const lines = text.split("\n").filter((line) => line.trim());
  if (lines.length === 0) continue;
  let header;
  try {
    header = JSON.parse(lines[0]);
  } catch {
    continue;
  }
  if (!header || header.type !== "session" || header.id !== sessionId) continue;
  if (typeof header.cwd !== "string" || path.resolve(header.cwd) !== cwd) continue;
  let complete = lines.length > 1;
  for (const line of lines) {
    try {
      JSON.parse(line);
    } catch {
      complete = false;
      break;
    }
  }
  matches.push({ file, complete });
}
if (matches.length === 0) {
  fail("the exact session does not exist for this workspace");
}
if (matches.length > 1) {
  fail("more than one session file carries the exact id");
}
if (!matches[0].complete) {
  fail("the exact session file is incomplete");
}
' "$resume_session" "$agent_dir"
fi

# With a caller-supplied catalog pi picks the model itself, unless the caller
# names one explicitly through the environment.
model_flags=()
if [ -n "${BALATRO_BENCH_PI_PROVIDER:-}" ] && [ -n "${BALATRO_BENCH_PI_MODEL:-}" ]; then
  model_flags=(--provider "$BALATRO_BENCH_PI_PROVIDER" --model "$BALATRO_BENCH_PI_MODEL")
fi

if [ -n "$resume_session" ]; then
  # The same game may have moved since the failed request. Ask for a fresh table
  # read and never replay the action that may already have reached the server.
  prompt='Continue this same game. Read the current table state with the table tools before acting, then resume the night. Do not repeat your last action.'
else
  prompt='Read AGENTS.md in this directory and do what it says. Play the whole night with the table tools, and stop when the night ends.'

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
fi

session_flags=()
[ -n "$resume_session" ] && session_flags=(--session "$resume_session")

# Sessions persist so later nights in the series can search them with cairn.
# --no-skills turns off pi's default skill discovery; --skill loads exactly
# the cairn skill and nothing else. The table extension is loaded by path.
# The remaining --no-* flags only skip pi's bundled prompt templates and
# themes, keeping the environment minimal; they take no capability away.
exec pi \
  --print \
  --mode json \
  --agent-dir "$agent_dir" \
  "${model_flags[@]}" \
  --thinking "${BALATRO_BENCH_PI_THINKING:-max}" \
  --extension /opt/pi-table/src/index.ts \
  --no-skills \
  --skill /opt/skills/cairn-session-search \
  --no-prompt-templates \
  --no-themes \
  --approve \
  "${session_flags[@]}" \
  "$prompt"
