# Running the benchmark from a clean start

One run is one night of Balatro: a game container holds the engine, the wiki and
the seed and serves MCP over HTTP; an agent container holds one client CLI and
reaches the game only through that server. The server writes the authoritative
result and a per-call event log; anything the agent claims counts for nothing.

## Prerequisites

- A container engine. Rootless podman works and needs no sudo:
  `export DOCKER_HOST=unix://${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/podman/podman.sock`.
  A running Docker daemon works too.
- Python 3.12+ is only needed for `--local` mode or to refresh the wiki snapshot.
  Install it with mise (`mise install python@3.13`); do not run `.agents/setup`
  on a workstation, it is for orbs.
- The wiki snapshot is committed under `data/wiki/`, so a run needs no wiki
  fetch and the game container needs no internet at all.

## Credentials

Keep the gateway key in a private file, never in a thread, a config file or a
command line:

```bash
mkdir -p ~/.config/balatro-bench
printf %s 'MAGPIE_BENCH_KEY=...' > ~/.config/balatro-bench/env   # no trailing newline
chmod 600 ~/.config/balatro-bench/env
```

Use a scoped, temporary key and rotate it afterwards: inside the agent container
the key is reachable through the process environment, so treat every key used
for a run as exposed.

## Set one reasoning effort for every model

Provider defaults are not equal. `group/minimax-pro` routes to MiniMax M4, whose
default effort is already `max`; it also rejects an explicit effort over dima's
openai-chat wire ("Model does not support reasoning preferences"), so leave
effort unset there. `group/deepseek-flash` routes to DeepSeek V4.1 Flash 1017,
whose default is `high`, so set it to `max`:

```bash
export BALATRO_BENCH_DIMA_EFFORT=max   # only for models whose default is lower
export BALATRO_BENCH_PI_THINKING=max   # pi client, if you use it instead
export BALATRO_BENCH_UAT_THINKING=max  # uat client, if you use it instead
```

The goal is one effective effort across models, not one identical environment
variable: check each provider's default before assuming unset means equal.

## One model, several seeds

```bash
set -a; . ~/.config/balatro-bench/env; set +a
export DOCKER_HOST=unix://${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/podman/podman.sock
export CLIENT=dima CLIENT_CONFIG=./docker/empty-config
export BALATRO_BENCH_DIMA_BASE_URL=https://magpie-gateway.bbbubu.com/v1
export BALATRO_BENCH_DIMA_API_KEY="$MAGPIE_BENCH_KEY"
export BALATRO_BENCH_DIMA_API_FORMAT=openai-chat
# Effort: leave unset for minimax-pro (default already max); set max for
# deepseek-flash, whose default is high.
export COMPOSE_PROJECT_NAME=bench-minimax LABEL=minimax-pro
export BALATRO_BENCH_DIMA_MODEL=group/minimax-pro

for s in EKXNNC 9XBDAS FNYHOU 9HUECB UE21FE; do
  ./run-bench.sh --seed "$s"
done
```

The pi and uat clients also run without a config directory (convenience mode):

```bash
CLIENT=uat COMPOSE_PROJECT_NAME=bench-uat-ds LABEL=uat-deepseek \
  MODEL=group/deepseek-flash BASE_URL=https://magpie-gateway.bbbubu.com/v1 \
  API_KEY="$MAGPIE_BENCH_KEY" HISTORY=1 ./run-bench.sh --seed EKXNNC
```

Generate the seed list once and give the identical list to every model.

The move budget (`MAX_STEPS`, default 5000) is a server-side safety net against
endless loops only. It is never written into the briefing or the prompt:
disclosing a budget makes the agent play conservatively and biases the
comparison.

Workspace semantics:

- Within one `COMPOSE_PROJECT_NAME` the agent workspace volume persists across
  seeds, so notes and helper scripts carry from night to night. That is intended.
- Across models use different project names. Never let two models share a
  workspace volume.
- To start a series from an empty table, run the first seed with
  `RESET_VOLUMES=1`, or `docker compose -p <project> down -v` beforehand.

## Session history (optional)

The pi and dima images ship cairn, a read-only search CLI over agent sessions.
dima runs dimcode stable, whose v2 store lives at
`$HOME/.dimcode/v2/dimcode.sqlite`; pi writes JSONL sessions under
`<agent-dir>/sessions`, which cairn's pi adapter reads. With `HISTORY=1` the
client's session home is a per-project volume, so earlier sessions stay on disk
and the agent can query them itself; without it the home is ephemeral and only
the current session exists. Nothing is written into the workspace or the
briefing on the agent's behalf: the entrypoint only mentions earlier nights in
the injected prompt when the store actually holds sessions, and cairn reports
an empty store as skipped.

The uat image ships no cairn. uat keeps every night in its own SQLite database
(`$HOME/.local/share/uat/sessions-v7.db`), and its `context` module recovers the
current session's rolled-over windows; earlier nights are a read-only `sqlite3`
query the agent runs itself over that database. `HISTORY=1` keeps uat's home on
a per-project volume the same way.

```bash
export HISTORY=1
```

`RESET_VOLUMES=1` clears the history along with the rest of the table.

The pi and dima images also carry the cairn skill at
`/opt/skills/cairn-session-search/` (SKILL.md plus its references). pi loads it
explicitly with `--skill`, which still works with `--no-skills` because that
flag only disables default discovery; dimcode has no skill loader, so its
entrypoint points the agent at the file when earlier nights exist.

## Two models in parallel

Run one loop per model with its own `COMPOSE_PROJECT_NAME`, concurrently.
`run-bench.sh` starts the containers detached and waits only on its own agent.
Do not switch it back to `up --abort-on-container-exit`: podman's compose
provider aborts on ANY container exit on the socket, so two parallel projects
kill each other's agents mid-game and the games never write a result.

## Results and export

Each run copies `server-result.json`, `events.jsonl`, `workspace/` and
`compose.log` out of the volumes into `runs/<stamp>-<LABEL>-<seed>/`.
`events.jsonl` is the house's per-call record: arguments, outcome, duration and
the engine state afterwards, including each hand's score breakdown.

```bash
balatro-bench export --runs-dir runs --out export
```

That writes `runs.jsonl`, `events.jsonl`, `calls.jsonl`, `raw_events.jsonl`,
`notes.jsonl`, CSV copies of the two flat entities, and `manifest.json`. It
aggregates nothing; join on `run_id` and compute whatever you need outside the
harness. `raw_events.jsonl` keeps the client's own stream verbatim, including
its reasoning deltas.

## Integrity checks after a run

- Every real move must appear in `events.jsonl`; a game whose agent stopped
  early has no terminal result and must not be scored.
- Agents are allowed to write helper scripts (a local rules model, odds
  arithmetic, a state tracker); the briefing says so. That is strategy aid, not
  a bypass. A bypass would be moves that never reach the MCP server, or reads of
  the engine, the seed's reconstruction, or the result path.
- Compare `tool_calls` against the event log, and read `compose.log` for attempts
  to reach anything outside the game server.
