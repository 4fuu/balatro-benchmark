#!/usr/bin/env bash
# Quick start: pick a client, hand it its own configuration, run a benchmark.
#
#   CLIENT_CONFIG=./my-pi-config ./run-bench.sh            any client's config
#   ./run-bench.sh --client scripted --seed ALPHA          no config needed
#   MODEL=my-model BASE_URL=https://host/v1 API_KEY=sk-... ./run-bench.sh
#                                                          pi convenience mode
#   ./run-bench.sh --seeds A,B,C --local                   several seeds, no docker
#   ./run-bench.sh --help
#
# In convenience mode (pi, no config) the key is read from the environment or
# prompted for without echo. It is never written to a file and never passed on
# a command line.
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$repo_root"

# ---------------------------------------------------------------- your values
CLIENT="${CLIENT:-pi}"
CLIENT_CONFIG="${CLIENT_CONFIG:-}"

# pi convenience mode only; ignored when CLIENT_CONFIG is set.
MODEL="${MODEL:-}"
BASE_URL="${BASE_URL:-}"
API_KEY="${API_KEY:-}"
PROVIDER="${PROVIDER:-bench}"
API="${API:-openai-completions}"
THINKING="${THINKING:-max}"

# ------------------------------------------------------------------ benchmark
SEED="${SEED:-BENCHMRK}"
SEEDS="${SEEDS:-}"
DECK="${DECK:-b_red}"
STAKE="${STAKE:-1}"
MAX_STEPS="${MAX_STEPS:-5000}"
WIKI="${WIKI:-1}"
MODE="docker"

usage() {
  sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'
  cat <<'EOF'

Environment (or flags):
  CLIENT         client adapter name                default: pi
  CLIENT_CONFIG  the client's own config directory  passed through untouched
  SEED/SEEDS DECK STAKE MAX_STEPS WIKI              benchmark settings

pi convenience mode (CLIENT=pi, no CLIENT_CONFIG):
  MODEL      model id sent to the API            required
  BASE_URL   API base URL, e.g. https://host/v1  for a custom endpoint
  API_KEY    one-off key; prompted for if unset  required
  PROVIDER   provider id used inside pi          default: bench
  API        API shape                           default: openai-completions
  THINKING   off|minimal|low|medium|high|xhigh|max   default: max

Examples:
  CLIENT_CONFIG=./my-pi-config ./run-bench.sh --seed ALPHA
  MODEL=my-model BASE_URL=https://api.example.com/v1 API_KEY=sk-... ./run-bench.sh
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --client) CLIENT="$2"; shift 2 ;;
    --client-config) CLIENT_CONFIG="$2"; shift 2 ;;
    --seed) SEED="$2"; SEEDS=""; shift 2 ;;
    --seeds) SEEDS="$2"; shift 2 ;;
    --deck) DECK="$2"; shift 2 ;;
    --stake) STAKE="$2"; shift 2 ;;
    --max-steps) MAX_STEPS="$2"; shift 2 ;;
    --no-wiki) WIKI="0"; shift ;;
    --local) MODE="local"; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done

if [ -n "$CLIENT_CONFIG" ]; then
  if [ ! -d "$CLIENT_CONFIG" ]; then
    echo "client config directory not found: $CLIENT_CONFIG" >&2
    exit 2
  fi
  CLIENT_CONFIG="$(cd "$CLIENT_CONFIG" && pwd)"
fi

# pi and uat without a config fall back to convenience mode; every other
# client that needs configuration must bring its own.
quick=0
if { [ "$CLIENT" = "pi" ] || [ "$CLIENT" = "uat" ]; } && [ -z "$CLIENT_CONFIG" ]; then
  quick=1
elif [ "$CLIENT" != "pi" ] && [ "$CLIENT" != "uat" ] && [ "$CLIENT" != "scripted" ] && [ -z "$CLIENT_CONFIG" ]; then
  echo "client '$CLIENT' needs its own configuration: set CLIENT_CONFIG or pass --client-config" >&2
  exit 2
fi

if [ "$quick" = "1" ]; then
  if [ -z "$MODEL" ]; then
    echo "a model id is required: set MODEL, or pass a pi config with CLIENT_CONFIG" >&2
    exit 2
  fi
  if [ -z "$API_KEY" ]; then
    # Only prompt when a person is at the terminal. A non-interactive caller with
    # no key is a configuration error, not a question to ask.
    if [ -t 0 ]; then
      read -r -s -p "API key (not echoed): " API_KEY
      echo
    fi
  fi
  if [ -z "$API_KEY" ]; then
    echo "an API key is required: set API_KEY in the environment" >&2
    exit 2
  fi
fi

if [ -n "$SEEDS" ]; then
  seed_args=(--seeds "$SEEDS")
else
  seed_args=(--seed "$SEED")
fi

if [ "$MODE" = "local" ]; then
  # One process, no containers: the client talks to the server over stdio.
  # Convenient for a quick look, but the agent can reach the engine's files.
  if [ ! -x .venv/bin/balatro-bench ]; then
    echo "run .agents/setup first, or drop --local to use containers" >&2
    exit 2
  fi
  wiki_dir="data/wiki"
  [ "${GUIDANCE:-0}" = "1" ] && wiki_dir="data/wiki-guided"
  if [ "$WIKI" = "1" ] && [ ! -f "$wiki_dir/manifest.json" ]; then
    .venv/bin/python tools/fetch_wiki.py --out "$wiki_dir" --sleep 0.2
  fi
  wiki_args=()
  [ "$WIKI" = "1" ] && wiki_args=(--wiki-dir "$wiki_dir")
  steps_args=()
  [ -n "$MAX_STEPS" ] && steps_args=(--max-steps "$MAX_STEPS")
  config_args=()
  [ -n "$CLIENT_CONFIG" ] && config_args=(--client-config "$CLIENT_CONFIG")

  if [ "$quick" = "1" ]; then
    if [ "$CLIENT" = "uat" ]; then
      export BALATRO_BENCH_UAT_PROVIDER="$PROVIDER"
      export BALATRO_BENCH_UAT_MODEL="$MODEL"
      export BALATRO_BENCH_UAT_BASE_URL="$BASE_URL"
      export BALATRO_BENCH_UAT_API_KEY="$API_KEY"
      export BALATRO_BENCH_UAT_THINKING="$THINKING"
    else
      export BALATRO_BENCH_PI_PROVIDER="$PROVIDER"
      export BALATRO_BENCH_PI_MODEL="$MODEL"
      export BALATRO_BENCH_PI_API="$API"
      export BALATRO_BENCH_PI_BASE_URL="$BASE_URL"
      export BALATRO_BENCH_PI_API_KEY="$API_KEY"
      export BALATRO_BENCH_PI_THINKING="$THINKING"
    fi
  fi

  exec .venv/bin/balatro-bench run --client "$CLIENT" \
    "${seed_args[@]}" --deck "$DECK" --stake "$STAKE" \
    "${steps_args[@]}" "${wiki_args[@]}" "${config_args[@]}" --runs-dir runs
fi

# ------------------------------------------------------------------- containers
if ! command -v docker >/dev/null 2>&1; then
  echo "docker is not installed; use --local to run without containers" >&2
  exit 2
fi
if [ ! -f "docker/clients/$CLIENT/Dockerfile" ]; then
  echo "no container image for client '$CLIENT': expected docker/clients/$CLIENT/Dockerfile" >&2
  echo "available: $(ls docker/clients); the scripted reference client runs with --local" >&2
  exit 2
fi

compose_files=(-f docker-compose.yml)
if [ -f "docker/clients/$CLIENT/compose.yaml" ]; then
  compose_files+=(-f "docker/clients/$CLIENT/compose.yaml")
fi
if [ "${HISTORY:-0}" = "1" ] && [ -f "docker/clients/$CLIENT/history.compose.yaml" ]; then
  compose_files+=(-f "docker/clients/$CLIENT/history.compose.yaml")
fi
compose=(docker compose "${compose_files[@]}")

export CLIENT
export CLIENT_CONFIG="${CLIENT_CONFIG:-$repo_root/docker/empty-config}"
export WIKI_DIR="/app/data/wiki"
[ "${GUIDANCE:-0}" = "1" ] && export WIKI_DIR="/app/data/wiki-guided"
export BALATRO_BENCH_SEED="$SEED"
export BALATRO_BENCH_DECK="$DECK"
export BALATRO_BENCH_STAKE="$STAKE"
export BALATRO_BENCH_MAX_STEPS="$MAX_STEPS"
if [ "$quick" = "1" ]; then
  if [ "$CLIENT" = "uat" ]; then
    export BALATRO_BENCH_UAT_PROVIDER="$PROVIDER"
    export BALATRO_BENCH_UAT_MODEL="$MODEL"
    export BALATRO_BENCH_UAT_BASE_URL="$BASE_URL"
    export BALATRO_BENCH_UAT_API_KEY="$API_KEY"
    export BALATRO_BENCH_UAT_THINKING="$THINKING"
  else
    export BALATRO_BENCH_PI_PROVIDER="$PROVIDER"
    export BALATRO_BENCH_PI_MODEL="$MODEL"
    export BALATRO_BENCH_PI_API="$API"
    export BALATRO_BENCH_PI_BASE_URL="$BASE_URL"
    export BALATRO_BENCH_PI_API_KEY="$API_KEY"
    export BALATRO_BENCH_PI_THINKING="$THINKING"
  fi
fi

echo "building the images (first run takes a few minutes)"
# A series reuses its workspace on purpose (notes carry between nights); set
# RESET_VOLUMES=1 to start from an empty table instead. Separate models must use
# separate COMPOSE_PROJECT_NAME so their volumes never mix.
if [ "${RESET_VOLUMES:-0}" = "1" ]; then
  "${compose[@]}" down -v --remove-orphans >/dev/null 2>&1 || true
fi
"${compose[@]}" build --quiet

# The briefing belongs in the agent's workspace before the client starts. The
# game container writes it, because the agent container has no benchmark code.
briefing_flags="--workspace /run/agent --seed $SEED --deck $DECK --stake $STAKE --client $CLIENT"
[ "$WIKI" = "1" ] && briefing_flags="$briefing_flags --wiki"
[ -n "$MAX_STEPS" ] && briefing_flags="$briefing_flags --max-steps $MAX_STEPS"
"${compose[@]}" run --rm --no-deps --entrypoint /bin/sh game \
  -c "python -m balatro_bench.briefing $briefing_flags" >/dev/null

echo
echo "running: client=$CLIENT seed=$SEED deck=$DECK stake=$STAKE"
run_dir="runs/$(date -u +%Y%m%d-%H%M%S)Z-${LABEL:-$CLIENT}-$(printf '%s' "$SEED" | tr -c 'A-Za-z0-9._-' '-')"
mkdir -p "$run_dir/workspace"
# The agent's exit code is the run's outcome, but the artifacts are worth
# keeping even when it fails. podman's compose provider aborts on ANY container
# exit on the socket, so parallel projects would kill each other; start detached
# and wait on this project's agent only.
# The result volume survives between runs; clear it so a run whose agent quits
# before the engine finishes can never inherit the previous run's result.
"${compose[@]}" run --rm --no-deps --entrypoint /bin/sh game \
  -c 'rm -f /run/result/server-result.json /run/result/events.jsonl' >/dev/null 2>&1 || true
"${compose[@]}" up -d 2>&1 | tee "$run_dir/compose.log"
agent_id="$("${compose[@]}" ps -q -a agent)"
# Follow only this project's agent: podman's compose logs -f streams every
# container on the socket, which mixes other models' tokens into this log.
docker logs -f "$agent_id" >> "$run_dir/compose.log" 2>&1 &
logs_pid=$!
status=1
while :; do
  state="$(docker inspect --format '{{.State.Status}}' "$agent_id" 2>/dev/null || echo gone)"
  if [ "$state" != "running" ]; then
    status="$(docker inspect --format '{{.State.ExitCode}}' "$agent_id" 2>/dev/null || echo 1)"
    break
  fi
  sleep 5
done
kill "$logs_pid" 2>/dev/null || true
wait "$logs_pid" 2>/dev/null || true

# The run only exists in the volumes; copy it out so the host can export it.
# The agent never mounts the result volume, so this stays off its reach.
game_id="$("${compose[@]}" ps -q -a game)"
agent_id="$("${compose[@]}" ps -q -a agent)"
if [ -n "$game_id" ]; then
  docker cp "$game_id:/run/result/." "$run_dir/" \
    || echo "warning: could not copy the result volume" >&2
fi
if [ -n "$agent_id" ]; then
  docker cp "$agent_id:/run/agent/." "$run_dir/workspace/" \
    || echo "warning: could not copy the agent workspace" >&2
fi
# Agent-side record: the session database (usage, reasoning, tool calls) and a
# transcript rebuilt from the captured stdout, so a container run exports the
# same shape as a local one. The agent container has exited by now, so exec is
# unavailable: copy the database with its WAL and checkpoint on the host.
if [ "$CLIENT" = "uat" ] && [ -n "$agent_id" ]; then
  snap_tmp="$(mktemp -d)"
  if docker cp "$agent_id:/run/uat-home/.local/share/uat/sessions-v7.db" "$snap_tmp/sessions-v7.db" >/dev/null 2>&1; then
    for f in sessions-v7.db-wal sessions-v7.db-shm; do
      docker cp "$agent_id:/run/uat-home/.local/share/uat/$f" "$snap_tmp/$f" >/dev/null 2>&1 || true
    done
    sqlite3 "$snap_tmp/sessions-v7.db" ".backup '$run_dir/agent-sessions.sqlite'" >/dev/null 2>&1 \
      || echo "warning: could not checkpoint the agent session database" >&2
  else
    echo "warning: could not copy the agent session database" >&2
  fi
  rm -rf "$snap_tmp"
fi
if [ "$CLIENT" = "uat" ] && [ -x .venv/bin/python ] && [ -f "$run_dir/compose.log" ]; then
  .venv/bin/python -m balatro_bench.agent_transcript \
    --log "$run_dir/compose.log" --out "$run_dir/transcript.json" --client "$CLIENT" \
    >/dev/null 2>&1 || echo "warning: could not rebuild the transcript" >&2
fi
# Stop this project's containers but keep its volumes: a series reuses the
# workspace on purpose.
"${compose[@]}" down --remove-orphans >/dev/null 2>&1 || true

echo
echo "result:"
cat "$run_dir/server-result.json" 2>/dev/null || echo "(the game server wrote no result)"
echo
echo "run artifacts: $run_dir"
echo "export them with: balatro-bench export --runs-dir runs --out export"
exit "$status"
