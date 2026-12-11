# Running the benchmark

One run is one night of Balatro. A `game` container holds the engine, the wiki
snapshot, and the seed, and serves MCP over HTTP. An `agent` container holds one
client CLI and reaches the game only through that server. The server writes the
authoritative result and a per-call event log; anything the agent claims counts
for nothing.

## Prerequisites

- A container engine. Docker works. Rootless Podman works without sudo after
  pointing Compose at its socket:

  ```bash
  export DOCKER_HOST=unix://${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/podman/podman.sock
  ```

- Python 3.12 or newer for local runs, the scoring tools, and the test suite.
- The wiki snapshot is committed under `data/wiki/`, so the game container needs
  no network access and no wiki fetch.

## Credentials

Keep the API key in a private file, never in a config file, a shell history
entry, or a thread:

```bash
mkdir -p ~/.config/balatro-bench
printf %s 'BENCH_API_KEY=YOUR_API_KEY' > ~/.config/balatro-bench/env
chmod 600 ~/.config/balatro-bench/env
```

Load it for a series:

```bash
set -a; . ~/.config/balatro-bench/env; set +a
```

Use a scoped, temporary key and rotate it afterwards. Inside the agent container
the key is reachable through the process environment, so treat every key used
for a run as exposed.

## Clients and adapters

| Adapter | Runtime | Configuration |
|---|---|---|
| `scripted` | built-in MCP client | none; deterministic reference run |
| `pi` | pi coding agent | a directory with `models.json`, or convenience environment |
| `dima` | dimcode stable | provider environment, optionally with a mounted config |
| `uat` | uat (uri-agent) | a directory with `models.json`, or convenience environment |

Every adapter implements the same protocol from `src/balatro_bench/clients.py`:

```python
run(server_command, env, cwd, prompt, client_config=None) -> Transcript
```

`Transcript` carries the final text, the tool calls the client reported, its raw
events, token usage, and any error. The benchmark core never names a client;
adapters register by name in that module.

### scripted

The reference implementation speaks MCP over stdio with no agent CLI and plays a
deterministic greedy run. Use it as the end-to-end check of a checkout:

```bash
.venv/bin/balatro-bench run --client scripted --seed BENCHMRK --runs-dir runs
```

### pi

The `pi` adapter runs the pi CLI. `--client-config` points at a directory holding
`models.json`; the adapter copies it and adds the game's MCP entry itself. The
caller's file is mounted read-only and is never modified. See
`pi-config.example/` for a minimal catalog.

Without a config directory, pi runs in convenience mode driven by
`BALATRO_BENCH_PI_PROVIDER`, `_MODEL`, `_API`, `_BASE_URL`, `_API_KEY`, and
`_THINKING`. `run-bench.sh` maps `MODEL`, `BASE_URL`, `API_KEY`, `PROVIDER`,
`API`, and `THINKING` onto those variables.

### dima

The `dima` adapter runs dimcode stable (`dimcode@0.5.38`), whose v2 session store
lives at `$HOME/.dimcode/v2/dimcode.sqlite`. `BALATRO_BENCH_DIMA_MODEL`,
`_BASE_URL`, and `_API_KEY` register a provider with `dim provider add`; the key
stays inside the agent container. The adapter adds the game's MCP entry and
enables it before the run.

`BALATRO_BENCH_DIMA_EFFORT` is passed only when set, because some providers reject
an explicit reasoning effort and already default to their maximum. Leave it unset
there; set it when a provider's default is lower than the effort you want.

### uat

The `uat` adapter runs the uat CLI. MCP servers become native modules inside its
`code_exec` tool, so the game is reached as `balatro.<tool>(args)` and
`balatro.resources.get`. `BALATRO_BENCH_UAT_MODEL`, `_BASE_URL`, `_API_KEY`, and
`_THINKING` configure a custom provider; the key travels through `UAT_API_KEY` in
the process environment, never a file.

The convenience catalog at `docker/clients/uat/models.json` carries model
metadata copied from models.dev and pi.dev. Its default endpoint is the
placeholder `https://api.example.com/v1`; `BALATRO_BENCH_UAT_BASE_URL` overrides
it at runtime. `reasoning: true` is essential: without it uat skips the thinking
parameters entirely, whatever `UAT_THINKING` says. A requested `max` is clamped
to each model's highest supported effort.

## Container runs

One model over several seeds, configured through the dima provider environment:

```bash
set -a; . ~/.config/balatro-bench/env; set +a
# Rootless Podman only; omit this line for Docker.
export DOCKER_HOST=unix://${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/podman/podman.sock

export CLIENT=dima CLIENT_CONFIG=./docker/empty-config
export BALATRO_BENCH_DIMA_MODEL=YOUR_MODEL
export BALATRO_BENCH_DIMA_BASE_URL=https://api.example.com/v1
export BALATRO_BENCH_DIMA_API_KEY="$BENCH_API_KEY"
export COMPOSE_PROJECT_NAME=bench-YOUR-MODEL LABEL=YOUR-MODEL

for seed in SEED1 SEED2 SEED3; do
  ./run-bench.sh --seed "$seed"
done
```

The pi and uat clients also run without a config directory, through the
`run-bench.sh` convenience variables:

```bash
CLIENT=uat COMPOSE_PROJECT_NAME=bench-uat MODEL=YOUR_MODEL \
  BASE_URL=https://api.example.com/v1 API_KEY="$BENCH_API_KEY" HISTORY=1 \
  ./run-bench.sh --seed SEED1
```

Generate the seed list once and give the identical list to every model.

Provider defaults differ, so set one effective reasoning effort across models
rather than assuming that an unset variable means the same behavior everywhere.
pi and uat use `BALATRO_BENCH_PI_THINKING` and `BALATRO_BENCH_UAT_THINKING`; dima
uses `BALATRO_BENCH_DIMA_EFFORT` where the provider accepts an explicit effort.
Leave an effort variable unset when its provider rejects one or already defaults
to the maximum, and check each provider's default before comparing models.

`run-bench.sh` assembles `docker compose -f docker-compose.yml -f
docker/clients/<client>/compose.yaml`, builds the images, writes the briefing
into the agent workspace, runs the night, and copies the result out.

To run without containers, for development only:

```bash
./run-bench.sh --client scripted --local --seed BENCHMRK
```

Local mode has no isolation: the agent process can reach the engine's files.

The move budget (`MAX_STEPS`, default `5000`) is a server-side safety net against
endless loops. It is never written into the briefing or the prompt, because
disclosing a budget makes an agent play conservatively and biases the comparison.

## Workspace semantics

- Within one `COMPOSE_PROJECT_NAME`, the agent workspace volume persists across
  seeds, so notes and helper scripts carry from night to night. That is intended
  for a series.
- Across models, use different project names. Never let two models share a
  workspace volume.
- To start a series from an empty table, run the first seed with
  `RESET_VOLUMES=1`, or run `docker compose -p <project> down -v` beforehand.

## Parallel series

Run one loop per model, each with its own `COMPOSE_PROJECT_NAME`, concurrently.
`run-bench.sh` starts the containers detached and waits only on its own agent.

Do not switch it to `up --abort-on-container-exit`: Podman's Compose provider
aborts on any container exit on the socket, so two parallel projects kill each
other's agents mid-game and the games never write a result.

## Session history

With `HISTORY=1`, the client's session home becomes a per-project volume. The
entrypoint mentions earlier nights only when the store actually holds sessions;
no notes are written into the workspace or the briefing on the agent's behalf.

- pi writes JSONL sessions under `<agent-dir>/sessions`. Its image ships cairn and
  the `cairn-session-search` skill at `/opt/skills/cairn-session-search/`.
- dima writes `$HOME/.dimcode/v2/dimcode.sqlite`. Its image ships cairn, and the
  entrypoint points at the skill file when earlier sessions exist.
- uat writes `$HOME/.local/share/uat/sessions-v7.db`. It needs no cairn: earlier
  nights are a read-only `sqlite3` query the agent runs itself.

`RESET_VOLUMES=1` clears the history along with the rest of the table.

## Output and export

Each container run copies its artifacts into `runs/<stamp>-<label>-<seed>/`:

```text
runs/<run-id>/
  server-result.json      # the server's authoritative result
  events.jsonl            # one record per tool and resource call
  workspace/              # the agent's directory, including AGENTS.md
  compose.log             # container output
  transcript.json         # client transcript, when one can be built
  agent-sessions.sqlite   # uat only: copied session database
```

Everything under `runs/` is private and gitignored. `events.jsonl` is the game's
own account of the run: every call in order with its arguments, outcome,
duration, and the engine state afterwards, including `state_hash`.

Local runs write the same server artifacts plus `result.json`: the server result
with the harness fields `client`, `run_dir`, `wall_time_seconds`,
`transcript_path`, `events_path`, `usage`, and `agent_files`. The runner
validates the server result and fails without writing `result.json` if it is
missing or malformed.

To analyze runs outside the harness, export them:

```bash
balatro-bench export --runs-dir runs --out export
```

```text
export/
  runs.jsonl        # one row per run: result, usage, final text
  events.jsonl      # one row per server-side call, with its state snapshot
  calls.jsonl       # one row per tool call the client reported
  raw_events.jsonl  # the client's own event stream, verbatim
  notes.jsonl       # every file the agent wrote, plus compose.log
  runs.csv          # the two flat entities again, for spreadsheets
  events.csv
  manifest.json     # counts, source directory, and the prompt
```

Export aggregates nothing: no scores, averages, ranking, or filtering. Every row
carries `run_id` so the entities can be joined. Nested values stay objects in
JSONL and become JSON strings in the CSV copies. Files that are not UTF-8 are
exported as base64 with an `encoding` marker. Export reads both local and
container runs; any artifact a client did not produce is simply absent.

`raw_events.jsonl` keeps the client's own stream verbatim, including reasoning
deltas. It stays local; the public bundle is described in
[the data format](data-format.md).

## Integrity checks

- Every real move must appear in `events.jsonl`. A game whose agent stopped early
  has no terminal result and must not be scored.
- Agents may write helper scripts: a local rules model, odds arithmetic, a state
  tracker. The briefing says so. That is strategy aid, not a bypass. A bypass
  would be moves that never reach the MCP server, or reads of the engine, the
  seed's reconstruction, or the result path.
- Compare `tool_calls` against the event log, and read `compose.log` for attempts
  to reach anything outside the game server.
- Before scoring, replay each run offline and check every step against the
  recorded state hash. See [Scoring Standard v1](scoring.md) for the replay gate.

## Adding a client

The benchmark core never names a client. To add one:

1. Write `src/balatro_bench/<name>_client.py` implementing the `ClientAdapter`
   protocol, and call `register_adapter("<name>", ...)`. Wiring the client to the
   MCP server is the adapter's job.
2. For container runs, add `docker/clients/<name>/` with a `Dockerfile` and an
   entrypoint. The image must contain only the client CLI, never Python, the
   engine, or benchmark code. The entrypoint receives:

   ```text
   BALATRO_BENCH_SERVER_URL     the game's MCP URL
   BALATRO_BENCH_RUN_DIR        the agent's working directory (cwd)
   BALATRO_BENCH_CLIENT_CONFIG  read-only mount of the caller's config, may be empty
   ```

3. Optionally add `docker/clients/<name>/compose.yaml` to layer client-specific
   environment over the generic `docker-compose.yml`.

Nothing else changes: `docker-compose.yml` builds
`docker/clients/${CLIENT}/Dockerfile`, and `run-bench.sh` accepts `--client` and
`--client-config` for any adapter.

## Offline wiki snapshot

The MCP server reads game facts from a guidance-free copy of the Balatro Wiki,
committed under `data/wiki/`. Refresh it with:

```bash
.venv/bin/python tools/fetch_wiki.py --out data/wiki
```

The script writes one curated Markdown file per non-redirect namespace-0 article
plus a `manifest.json` that pins every revision. Re-running with an existing
manifest fetches the pinned revisions again; `--refresh` starts a new snapshot
from the current wiki. `--verify` checks a snapshot without fetching.

A second variant keeps gameplay-level guidance:

```bash
.venv/bin/python tools/fetch_wiki.py --guidance --out data/wiki-guided
```

It retains strategy guides' broad directions while dropping loadout recipes,
specific card lines, and worked examples. Runs select it with `GUIDANCE=1`
(container: `WIKI_DIR=/app/data/wiki-guided`). The default snapshot stays
guidance-free, so the two variants can be compared.

The server reads the snapshot directly:

```python
from pathlib import Path
from balatro_bench.wiki import Wiki

wiki = Wiki(Path("data/wiki"))
hits = wiki.search("Blueprint")
page = wiki.page("The Wall")
```

See [NOTICE.md](../NOTICE.md) for attribution and licensing.
