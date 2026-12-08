#!/usr/bin/env bash
# Quick start: fill in the model, the endpoint and the key, then run a benchmark.
#
#   ./run-bench.sh                       uses the values below
#   ./run-bench.sh --seed ALPHA          another seed
#   ./run-bench.sh --seeds A,B,C         several seeds, one summary table
#   ./run-bench.sh --local               run here instead of in containers
#   ./run-bench.sh --help
#
# The key is read from the environment or prompted for without echo. It is never
# written to a file and never passed on a command line.
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$repo_root"

# ---------------------------------------------------------------- your values
MODEL="${MODEL:-}"
BASE_URL="${BASE_URL:-}"
API_KEY="${API_KEY:-}"
PROVIDER="${PROVIDER:-bench}"
API="${API:-openai-completions}"
THINKING="${THINKING:-high}"

# ------------------------------------------------------------------ benchmark
SEED="${SEED:-BENCHMRK}"
SEEDS="${SEEDS:-}"
DECK="${DECK:-b_red}"
STAKE="${STAKE:-1}"
MAX_STEPS="${MAX_STEPS:-}"
WIKI="${WIKI:-1}"
MODE="docker"

usage() {
  sed -n '3,11p' "$0" | sed 's/^# \{0,1\}//'
  cat <<'EOF'

Environment (or edit the top of this script):
  MODEL      model id sent to the API            required
  BASE_URL   API base URL, e.g. https://host/v1  for a custom endpoint
  API_KEY    one-off key; prompted for if unset  required
  PROVIDER   provider id used inside pi          default: bench
  API        API shape                           default: openai-completions
  THINKING   off|minimal|low|medium|high|xhigh|max   default: high
  SEED/SEEDS DECK STAKE MAX_STEPS WIKI           benchmark settings

Example:
  MODEL=my-model BASE_URL=https://api.example.com/v1 API_KEY=sk-... ./run-bench.sh
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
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

if [ -z "$MODEL" ]; then
  echo "a model id is required: set MODEL or pass it as the first argument" >&2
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

if [ -n "$SEEDS" ]; then
  seed_args=(--seeds "$SEEDS")
else
  seed_args=(--seed "$SEED")
fi

if [ "$MODE" = "local" ]; then
  # One process, no containers: pi talks to the server over stdio. Convenient
  # for a quick look, but the agent can reach the engine's files.
  if [ ! -x .venv/bin/balatro-bench ]; then
    echo "run .agents/setup first, or drop --local to use containers" >&2
    exit 2
  fi
  if [ "$WIKI" = "1" ] && [ ! -f data/wiki/manifest.json ]; then
    .venv/bin/python tools/fetch_wiki.py --out data/wiki --sleep 0.2
  fi
  wiki_args=()
  [ "$WIKI" = "1" ] && wiki_args=(--wiki-dir data/wiki)
  steps_args=()
  [ -n "$MAX_STEPS" ] && steps_args=(--max-steps "$MAX_STEPS")

  export BALATRO_BENCH_PI_PROVIDER="$PROVIDER"
  export BALATRO_BENCH_PI_MODEL="$MODEL"
  export BALATRO_BENCH_PI_API="$API"
  export BALATRO_BENCH_PI_BASE_URL="$BASE_URL"
  export BALATRO_BENCH_PI_API_KEY="$API_KEY"
  export BALATRO_BENCH_PI_THINKING="$THINKING"

  exec .venv/bin/balatro-bench run --client pi \
    "${seed_args[@]}" --deck "$DECK" --stake "$STAKE" \
    "${steps_args[@]}" "${wiki_args[@]}" --runs-dir runs
fi

# ------------------------------------------------------------------- containers
if ! command -v docker >/dev/null 2>&1; then
  echo "docker is not installed; use --local to run without containers" >&2
  exit 2
fi

export BALATRO_BENCH_SEED="$SEED"
export BALATRO_BENCH_DECK="$DECK"
export BALATRO_BENCH_STAKE="$STAKE"
export BALATRO_BENCH_MAX_STEPS="$MAX_STEPS"
export BALATRO_BENCH_PI_PROVIDER="$PROVIDER"
export BALATRO_BENCH_PI_MODEL="$MODEL"
export BALATRO_BENCH_PI_API="$API"
export BALATRO_BENCH_PI_BASE_URL="$BASE_URL"
export BALATRO_BENCH_PI_API_KEY="$API_KEY"
export BALATRO_BENCH_PI_THINKING="$THINKING"

echo "building the image (first run takes a few minutes)"
docker compose build --quiet

# The briefing belongs in the agent's workspace before pi starts. The game
# container writes it, because the agent container has no benchmark code.
briefing_flags="--workspace /run/agent --seed $SEED --deck $DECK --stake $STAKE"
[ "$WIKI" = "1" ] && briefing_flags="$briefing_flags --wiki"
[ -n "$MAX_STEPS" ] && briefing_flags="$briefing_flags --max-steps $MAX_STEPS"
docker compose run --rm --no-deps --entrypoint /bin/sh game \
  -c "python -m balatro_bench.briefing $briefing_flags" >/dev/null

echo
echo "running: model=$MODEL provider=$PROVIDER seed=$SEED deck=$DECK stake=$STAKE"
docker compose up --abort-on-container-exit --exit-code-from agent
status=$?

echo
echo "result:"
docker compose run --rm --no-deps --entrypoint /bin/sh game \
  -c 'cat /run/result/server-result.json 2>/dev/null' || echo "(the game server wrote no result)"
exit "$status"
