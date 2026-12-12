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

# MODEL selects the model pi runs. With CLIENT_CONFIG it names an entry in the
# caller's private catalog; without one it enables convenience mode. PROVIDER
# and THINKING travel with MODEL; BASE_URL, API_KEY and API are convenience-only.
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

pi model selection (CLIENT=pi):
  MODEL      model id passed to pi as --model; with CLIENT_CONFIG it must
             name an entry in that catalog; without one it enables convenience mode
  PROVIDER   provider id passed as --provider     default: bench
  THINKING   off|minimal|low|medium|high|xhigh|max   default: max

pi convenience mode (CLIENT=pi, no CLIENT_CONFIG, MODEL set):
  BASE_URL   API base URL, e.g. https://host/v1  for a custom endpoint
  API_KEY    one-off key; prompted for if unset  required
  API        API shape                           default: openai-completions

Examples:
  CLIENT_CONFIG=./my-pi-config ./run-bench.sh --seed ALPHA
  MODEL=my-alias PROVIDER=my-provider THINKING=high \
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

# pi without a config falls back to convenience mode; every other client that
# needs configuration must bring its own.
quick=0
if [ "$CLIENT" = "pi" ] && [ -z "$CLIENT_CONFIG" ]; then
  quick=1
elif [ "$CLIENT" != "pi" ] && [ "$CLIENT" != "scripted" ] && [ -z "$CLIENT_CONFIG" ]; then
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

  if [ -n "$MODEL" ]; then
    export BALATRO_BENCH_PI_PROVIDER="$PROVIDER"
    export BALATRO_BENCH_PI_MODEL="$MODEL"
    export BALATRO_BENCH_PI_THINKING="$THINKING"
  fi
  if [ "$quick" = "1" ]; then
    export BALATRO_BENCH_PI_API="$API"
    export BALATRO_BENCH_PI_BASE_URL="$BASE_URL"
    export BALATRO_BENCH_PI_API_KEY="$API_KEY"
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

# pi's history volume keeps its session store across agent containers. Only that
# pairing can restart the agent on the game already in progress.
recovery_enabled=0
if [ "$CLIENT" = "pi" ] && [ "${HISTORY:-0}" = "1" ]; then
  recovery_enabled=1
fi

export CLIENT
export CLIENT_CONFIG="${CLIENT_CONFIG:-$repo_root/docker/empty-config}"
export WIKI_DIR="/app/data/wiki"
[ "${GUIDANCE:-0}" = "1" ] && export WIKI_DIR="/app/data/wiki-guided"
export BALATRO_BENCH_SEED="$SEED"
export BALATRO_BENCH_DECK="$DECK"
export BALATRO_BENCH_STAKE="$STAKE"
export BALATRO_BENCH_MAX_STEPS="$MAX_STEPS"
run_token="$(.venv/bin/python -c 'import secrets; print(secrets.token_hex(16))' 2>/dev/null || true)"
[ -n "$run_token" ] || run_token="$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')"
control_token="$(.venv/bin/python -c 'import secrets; print(secrets.token_hex(32))' 2>/dev/null || true)"
[ -n "$control_token" ] || control_token="$(od -An -N32 -tx1 /dev/urandom | tr -d ' \n')"
export BALATRO_BENCH_RUN_TOKEN="$run_token"
export BALATRO_BENCH_CONTROL_TOKEN="$control_token"
if [ -n "$MODEL" ]; then
  export BALATRO_BENCH_PI_PROVIDER="$PROVIDER"
  export BALATRO_BENCH_PI_MODEL="$MODEL"
  export BALATRO_BENCH_PI_THINKING="$THINKING"
fi
if [ "$quick" = "1" ]; then
  export BALATRO_BENCH_PI_API="$API"
  export BALATRO_BENCH_PI_BASE_URL="$BASE_URL"
  export BALATRO_BENCH_PI_API_KEY="$API_KEY"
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
briefing_flags="--workspace /run/agent --seed $SEED --deck $DECK --stake $STAKE"
[ "$WIKI" = "1" ] && briefing_flags="$briefing_flags --wiki"
[ -n "$MAX_STEPS" ] && briefing_flags="$briefing_flags --max-steps $MAX_STEPS"
"${compose[@]}" run --rm --no-deps --entrypoint /bin/sh game \
  -c "python -m balatro_bench.briefing $briefing_flags" >/dev/null

echo
echo "running: client=$CLIENT seed=$SEED deck=$DECK stake=$STAKE"
run_seed="$(printf '%s' "$SEED" | tr -c 'A-Za-z0-9._-' '-')"
mkdir -p "$repo_root/runs"
# mkdir is the lock: a run never reuses or clears a directory that another run
# already owns. Keep the standard <timestamp>Z-<label>-<seed> id, which the panel
# matches exactly, and take a new real timestamp on a same-second collision.
run_attempt=0
while :; do
  run_stamp="$(date -u +%Y%m%d-%H%M%S)"
  run_dir="$repo_root/runs/${run_stamp}Z-${LABEL:-$CLIENT}-$run_seed"
  if mkdir "$run_dir" 2>/dev/null; then
    break
  fi
  if [ ! -e "$run_dir" ]; then
    echo "cannot create run directory: $run_dir" >&2
    exit 2
  fi
  run_attempt=$((run_attempt + 1))
  if [ "$run_attempt" -ge 5 ]; then
    echo "cannot create a unique run directory for $run_seed" >&2
    exit 2
  fi
  echo "run directory already exists: $run_dir; retrying with a new timestamp" >&2
  sleep 1
done
mkdir "$run_dir/workspace"
# The agent's exit code is the run's outcome, but the artifacts are worth
# keeping even when it fails. podman's compose provider aborts on ANY container
# exit on the socket, so parallel projects would kill each other; start detached
# and wait on this project's agent only.
# The result volume survives between runs; clear it so a run whose agent quits
# before the engine finishes can never inherit the previous run's result.
"${compose[@]}" run --rm --no-deps --entrypoint /bin/sh game \
  -c 'rm -f /run/result/server-result.json /run/result/events.jsonl' >/dev/null 2>&1 || true
# Fresh containers keep docker logs free of a previous run's stdout.
"${compose[@]}" up -d --force-recreate 2>&1 | tee "$run_dir/compose.log"
game_id="$("${compose[@]}" ps -q -a game)"
agent_id="$("${compose[@]}" ps -q -a agent)"
# Follow only this project's agent: podman's compose logs -f streams every
# container on the socket, which mixes other models' tokens into this log.
docker logs -f "$agent_id" >> "$run_dir/compose.log" 2>&1 &
logs_pid=$!
status=1
while :; do
  state="$(docker inspect --format '{{.State.Status}}' "$agent_id" 2>/dev/null || echo gone)"
  if [ "$state" = "created" ] || [ "$state" = "running" ] || [ "$state" = "restarting" ]; then
    sleep 5
    continue
  fi
  status="$(docker inspect --format '{{.State.ExitCode}}' "$agent_id" 2>/dev/null || echo 1)"
  case "$status" in
    ''|*[!0-9]*) status=1 ;;
  esac
  break
done
kill "$logs_pid" 2>/dev/null || true
wait "$logs_pid" 2>/dev/null || true
# The follower can be killed before its last lines reach the file. Read the
# complete log once after exit and classify from that instead.
docker logs "$agent_id" >"$run_dir/agent.log" 2>&1 || true
printf '%s\n' "$status" >"$run_dir/agent.log.exit"

# pi can end on a provider error, even with exit code 0, while the game is still
# waiting for its next move. The host module decides from the live event stream
# and the exact session whether another launch is safe. The game container is
# never recreated; a recovery launch starts the agent service alone against the
# volumes and network already in use, and keeps its own raw log and exit code.
if [ "$recovery_enabled" = "1" ]; then
  resume=0
  while [ "$resume" -lt 3 ]; do
    if [ -z "${game_id:-}" ]; then
      echo "warning: no game container to resume against" >&2
      break
    fi
    current_game_id="$("${compose[@]}" ps -q game 2>/dev/null || true)"
    if [ "$current_game_id" != "$game_id" ]; then
      echo "warning: the game container changed; not resuming the agent" >&2
      break
    fi
    game_running="$(docker inspect --format '{{.State.Running}}' "$game_id" 2>/dev/null || echo false)"
    if [ "$game_running" != "true" ]; then
      echo "warning: the game is no longer running; not resuming the agent" >&2
      break
    fi

    # Give the host module the game's current event stream. A failed or empty
    # copy stops recovery: an earlier snapshot must never stand in for this one.
    events_snapshot="$run_dir/events.jsonl"
    events_tmp="$run_dir/events.jsonl.tmp"
    rm -f "$events_snapshot" "$events_tmp"
    if ! docker cp "$game_id:/run/result/events.jsonl" "$events_tmp" 2>/dev/null; then
      rm -f "$events_tmp"
      echo "warning: could not read the live event stream; not resuming" >&2
      break
    fi
    if [ ! -s "$events_tmp" ]; then
      rm -f "$events_tmp"
      echo "warning: the live event stream is empty; not resuming" >&2
      break
    fi
    mv "$events_tmp" "$events_snapshot"
    if [ -e "$run_dir/server-result.json" ]; then
      echo "warning: the run directory already has a game result; not resuming" >&2
      break
    fi
    live_result="$(docker exec "$game_id" sh -c 'if [ -e /run/result/server-result.json ]; then echo present; else echo absent; fi' 2>/dev/null)" || live_result=""
    case "$live_result" in
      absent) ;;
      present)
        echo "warning: the game already wrote its result; not resuming" >&2
        break
        ;;
      *)
        echo "warning: could not check the live game result; not resuming" >&2
        break
        ;;
    esac
    session=""
    if ! session="$(.venv/bin/python -m balatro_bench.pi_recovery --run-dir "$run_dir" 2>>"$run_dir/pi-recovery.err")"; then
      echo "note: the host found no safe pi recovery; wrapping up" >&2
      break
    fi
    if ! [[ "$session" =~ ^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$ ]]; then
      echo "warning: pi recovery returned no exact session id; not resuming" >&2
      break
    fi

    resume=$((resume + 1))
    resume_log="$run_dir/agent.resume-$resume.log"
    status=0
    "${compose[@]}" run -T --no-deps --rm \
      -e "BALATRO_BENCH_PI_RESUME_SESSION=$session" \
      agent >"$resume_log" 2>&1 || status=$?
    printf '%s\n' "$status" >"$resume_log.exit"
    echo "resumed pi in session $session (attempt $resume of 3), exit $status"
  done
fi

transcript_log="$run_dir/agent.log"
if [ "$recovery_enabled" != "1" ]; then
  [ -s "$transcript_log" ] || transcript_log="$run_dir/compose.log"
fi

# pi exits 0 for a provider error, so the container status alone is not enough.
# Rebuild the transcript first and require a confirmed voluntary stop; only then
# let the game server write the current state as an agent exit.
agent_exit_ok=1
if [ -x .venv/bin/python ] && [ -f "$transcript_log" ]; then
  if .venv/bin/python -m balatro_bench.agent_transcript \
      --log "$transcript_log" --out "$run_dir/transcript.json" \
      --exit-code "$status" --require-agent-exit >/dev/null 2>"$run_dir/agent-exit.err"; then
    agent_exit_ok=0
  else
    echo "warning: agent exit was not confirmed" >&2
  fi
else
  echo "warning: cannot rebuild the transcript or classify the agent exit" >&2
fi

if [ "$status" -eq 0 ] && [ "$agent_exit_ok" -eq 0 ]; then
  if "${compose[@]}" exec -T game python -m balatro_bench.agent_exit \
      >"$run_dir/agent-exit.json" 2>>"$run_dir/agent-exit.err"; then
    echo "agent exit recorded by the game server"
  else
    echo "warning: the game server did not record the agent exit" >&2
    status=1
  fi
fi

# The run only exists in the volumes; copy it out so the host can export it.
# The agent never mounts the result volume, so this stays off its reach. Keep the
# container IDs captured at startup: a recovery launch must not change which
# game or workspace is archived.
[ -n "${game_id:-}" ] || game_id="$("${compose[@]}" ps -q -a game)"
[ -n "${agent_id:-}" ] || agent_id="$("${compose[@]}" ps -q -a agent)"
if [ -n "$game_id" ]; then
  docker cp "$game_id:/run/result/." "$run_dir/" \
    || echo "warning: could not copy the result volume" >&2
fi
if [ -n "$agent_id" ]; then
  docker cp "$agent_id:/run/agent/." "$run_dir/workspace/" \
    || echo "warning: could not copy the agent workspace" >&2
fi

# A result is only usable when it belongs to this run's event stream and that
# stream is complete. Stale files, crashes and truncated logs fail here.
if [ -f "$run_dir/server-result.json" ]; then
  if [ -x .venv/bin/python ]; then
    if ! .venv/bin/python -m balatro_bench.agent_exit \
        --run-dir "$run_dir" --run-token "$run_token" --require-live; then
      echo "warning: the server result is not replay-verified" >&2
      [ "$status" -eq 0 ] && status=1
    fi
  else
    echo "warning: skipping replay verification; no .venv interpreter" >&2
    [ "$status" -eq 0 ] && status=1
  fi
else
  [ "$status" -eq 0 ] && status=1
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
