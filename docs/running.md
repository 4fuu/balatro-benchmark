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
| `pi` | pi coding agent with the table extension | a directory with `models.json`, or convenience environment |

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

#### Retry budget

pi 1.10.0 retries transient model failures automatically at the agent layer.
Both startup paths merge the same budget into the private agent directory's
`settings.json`: `retry.enabled` is `true` and `retry.maxRetries` is `30`.
Without caller settings the file is created; an existing `settings.json` is
merged, so unrelated keys and other retry fields such as `baseDelayMs` and
`retry.provider` survive. The caller's configuration directory is copied and
never edited.

The native retry covers transient provider failures: overloaded, rate-limit,
server-unavailable, network, and timeout errors, including HTTP 429, 500, 502,
503, 504, 520, 524, and 525. Quota, billing, and usage-limit errors are not
retried, nor is context overflow. Provider-level retries are unchanged;
pi's default for `retry.provider.maxRetries` is zero. Backoff starts at
`retry.baseDelayMs` (2 s) and doubles per attempt, capped at
`retry.maxAgentDelayMs` (60 s): 2, 4, 8, 16, 32, then 60 seconds. Thirty failed
retries therefore take about 26 minutes before pi reports the provider error.

Exhaustion can still leave pi with process exit code 0; the final assistant
message carries `stopReason: error`, so the harness classifies from the event
log, not from the exit code. pi 1.10.0 does this after 31 consecutive 503
responses. With `CLIENT=pi HISTORY=1`, that state is the input to the same-game
recovery described under [Session history](#session-history): the exact session
may be started up to three more times against the game already in progress.
Without that pairing, or when recovery is unsafe, the existing provider-error
rules apply and scoring is unchanged.

#### Unlisted model aliases

A private `models.json` may define any provider and model id, including one that
is not in the shipped catalog. Set `MODEL` to the catalog entry's exact `id` and
`PROVIDER` to its provider key; `run-bench.sh` forwards both, plus `THINKING`, to
pi as `--provider`, `--model`, and `--thinking`. This works with
`CLIENT_CONFIG` and does not edit the tracked catalog. If `MODEL` is unset,
the private catalog alone chooses the model as before.

The catalog entry is the only source of model metadata. The harness does not
infer a template, reasoning flag, or API shape from the alias. Keep the entry's
`reasoning: true` and its `thinkingLevelMap` so pi still sends the requested
thinking parameter; without `reasoning: true`, `--thinking` has no effect. Use
the API shape and endpoint your provider documents.

```bash
mkdir -p ~/.config/balatro-bench/pi-lab
cat > ~/.config/balatro-bench/pi-lab/models.json <<'JSON'
{
  "providers": {
    "lab": {
      "api": "openai-completions",
      "baseUrl": "https://gateway.example/v1",
      "apiKey": "$BALATRO_BENCH_PI_API_KEY",
      "models": [
        {
          "id": "temporary-alias-01",
          "name": "Temporary alias 01",
          "api": "openai-completions",
          "reasoning": true,
          "thinkingLevelMap": {"low": "low", "high": "high", "max": "max"},
          "input": ["text"],
          "cost": {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0},
          "contextWindow": 128000,
          "maxTokens": 16384
        }
      ]
    }
  }
}
JSON
chmod 600 ~/.config/balatro-bench/pi-lab/models.json

# The agent container receives the BALATRO_BENCH_PI_* variables; name the
# catalog's apiKey variable accordingly and keep the value out of the file.
export BALATRO_BENCH_PI_API_KEY="$BENCH_API_KEY"
MODEL=temporary-alias-01 PROVIDER=lab THINKING=high \
  CLIENT_CONFIG="$HOME/.config/balatro-bench/pi-lab" \
  ./run-bench.sh --seed ALPHA
```

The container mounts the config read-only and copies it into pi's private agent
directory untouched. A local `--local` run inherits the whole host environment,
so a catalog that names another key variable works there without the export
above.

### The table extension

The pi image loads `docker/clients/pi/extension`, which registers one short-named
tool per table action (`play_hand`, `discard_hand`, `select_blind`, `buy_card`,
…) and calls the server's `mcp__balatro__balatro_*` tool underneath. The server
keeps pi's default codemode exposure, so the long MCP names are never declared to
the model. A move answers with the outcome and a compact view (state, hand,
legal moves); every third move the full table view is included, and each area
has its own `read_*` tool. `BALATRO_BENCH_FULL_EVERY` changes the interval.

The convenience catalog at `docker/clients/pi/models.json` carries model
metadata copied from models.dev and pi.dev. Its default endpoint is the
placeholder `https://api.example.com/v1`; `BALATRO_BENCH_PI_BASE_URL` overrides
it at runtime. `reasoning: true` is essential: without it pi sends no thinking
parameter at all, whatever `--thinking` says. A requested `max` is clamped to
each model's highest supported effort.

## Container runs

One model over several seeds, without a config directory, through the
`run-bench.sh` convenience variables:

```bash
set -a; . ~/.config/balatro-bench/env; set +a
# Rootless Podman only; omit this line for Docker.
export DOCKER_HOST=unix://${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/podman/podman.sock

export CLIENT=pi COMPOSE_PROJECT_NAME=bench-YOUR-MODEL LABEL=YOUR-MODEL
export MODEL=YOUR_MODEL BASE_URL=https://api.example.com/v1 API_KEY="$BENCH_API_KEY"
export HISTORY=1

for seed in SEED1 SEED2 SEED3; do
  ./run-bench.sh --seed "$seed"
done
```

A caller who mounts a pi config directory with its own `models.json` keeps full
control of the catalog; `run-bench.sh` passes it through untouched.

Generate the seed list once and give the identical list to every model.

Provider defaults differ, so set one effective reasoning effort across models
rather than assuming that an unset variable means the same behavior everywhere.
pi uses `BALATRO_BENCH_PI_THINKING` (default `max`). Leave an effort variable
unset when a provider rejects one or already defaults to the maximum, and check
each provider's default before comparing models.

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

Within one key, `tools/run_panel.py run --parallel-sequences N` uses the same
isolation: up to N independent sequences run at once, each with its own project
and history volumes. The panel runner keeps one process and one key lock, gives
each sequence at most one game in flight, and records a game in the accepted
roster before that sequence starts its next one. The default is serial. More
concurrent sequences mean more simultaneous provider requests and containers,
so confirm the provider's limits and host capacity first.

Do not switch it to `up --abort-on-container-exit`: Podman's Compose provider
aborts on any container exit on the socket, so two parallel projects kill each
other's agents mid-game and the games never write a result.

## Session history

With `HISTORY=1`, the client's session home becomes a per-project volume. The
entrypoint mentions earlier nights only when the store actually holds sessions;
no notes are written into the workspace or the briefing on the agent's behalf.

pi writes JSONL sessions under `<agent-dir>/sessions`. Its image ships cairn and
the `cairn-session-search` skill at `/opt/skills/cairn-session-search/`; the
entrypoint mentions earlier nights only when that store holds sessions.

### Live restart after a pi failure

Only `CLIENT=pi HISTORY=1` can restart an agent on the game already in progress.
After every agent segment ends, `run-bench.sh` writes that segment's log and
`.exit` file, then asks the host-side `balatro_bench.pi_recovery` module whether
continuing is safe. Before each decision it copies the game's current
`events.jsonl`; a failed or empty copy stops recovery, so an earlier snapshot is
never reused. It also checks the live game container for
`/run/result/server-result.json`; a result that is present, or a check that
cannot run, stops recovery. The module refuses unless the original game is still
running, the game has not ended, no server result exists, and the exact session
recorded by the failed segment still exists locally and is complete.

When it returns a session UUID, the harness starts the `agent` service alone with
`docker compose run -T --no-deps`. The original game container, its ID, state,
mounts, and event history stay untouched, and the opening prompt is not sent
again. pi opens that exact session with `--session`; the continuation prompt asks
it to read the current table first and not repeat its last action. A whole run
gets at most three extra agent launches. Without a safe session, after the game
ends, or after a voluntary stop, recovery stops and the normal wrap-up runs.

Every segment keeps its own raw log. The first is `agent.log`; recovery launches
use `agent.resume-1.log` through `agent.resume-3.log`. Each log's decimal process
exit code sits next to it as `agent.log.exit` or `agent.resume-N.log.exit`.
Transcript rebuilding reads `agent.log` and auto-detects the resume logs in the
same directory, and the final exit classification uses the last segment's code.
If pi itself is not running because a recovery launch failed, that failure stays
visible in its log and exit code instead of being reported as a voluntary stop.

`RESET_VOLUMES=1` clears the history along with the rest of the table.

## Output and export

Each container run copies its artifacts into `runs/<stamp>-<label>-<seed>/`:

```text
runs/<run-id>/
  server-result.json      # the server's authoritative result
  events.jsonl            # one record per tool and resource call
  workspace/              # the agent's directory, including AGENTS.md
  agent.log               # complete stdout and stderr of the first agent
  agent.log.exit          # its decimal process exit code
  agent.resume-N.log      # raw stdout and stderr of recovery launch N
  agent.resume-N.log.exit # that launch's decimal process exit code
  pi-recovery.err         # host recovery diagnostics
  compose.log             # compose and container output
  transcript.json         # client transcript, rebuilt from the agent logs
  agent-exit.json         # server response when an agent exit was recorded
  agent-exit.err          # private exit-classification diagnostics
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

- Every real move must appear in `events.jsonl`. Count a voluntary stop only when the server confirms progress and the client finished cleanly. Never infer a loss from missing results.
- Agents may write helper scripts: a local rules model, odds arithmetic, a state
  tracker. The briefing says so. That is strategy aid, not a bypass. A bypass
  would be moves that never reach the MCP server, or reads of the engine, the
  seed's reconstruction, or the result path.
- Compare `tool_calls` against the event log, and read `compose.log` for attempts
  to reach anything outside the game server.
- Before scoring, confirm each run carries a complete live state snapshot set or a hash-verified legacy replay. See [Scoring Standard v2](scoring.md) for the verification rules.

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
