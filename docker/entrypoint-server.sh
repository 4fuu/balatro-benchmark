#!/usr/bin/env bash
# Start the game server for one run. Only this container sees the engine and the
# wiki; the agent container reaches it over HTTP and never gets these paths.
set -euo pipefail

: "${BALATRO_BENCH_SEED:?BALATRO_BENCH_SEED is required}"
: "${BALATRO_BENCH_RUN_DIR:?BALATRO_BENCH_RUN_DIR is required}"

export BALATRO_BENCH_DECK="${BALATRO_BENCH_DECK:-b_red}"
export BALATRO_BENCH_STAKE="${BALATRO_BENCH_STAKE:-1}"

mkdir -p "$BALATRO_BENCH_RUN_DIR"

# The result path is fixed inside the shared run volume so the harness on the
# host can read it without the agent ever learning where it is.
export BALATRO_BENCH_RESULT_PATH="${BALATRO_BENCH_RESULT_PATH:-/run/result/server-result.json}"
mkdir -p "$(dirname "$BALATRO_BENCH_RESULT_PATH")"

if [ -n "${BALATRO_BENCH_WIKI_DIR:-}" ] && [ ! -f "$BALATRO_BENCH_WIKI_DIR/manifest.json" ]; then
  echo "fetching the offline wiki snapshot into $BALATRO_BENCH_WIKI_DIR"
  python /app/tools/fetch_wiki.py --out "$BALATRO_BENCH_WIKI_DIR" --sleep 0.2
fi

echo "game server: seed=$BALATRO_BENCH_SEED deck=$BALATRO_BENCH_DECK stake=$BALATRO_BENCH_STAKE"
exec python -m balatro_bench.server \
  --transport streamable-http \
  --host 0.0.0.0 \
  --port "${BALATRO_BENCH_PORT:-8000}"
