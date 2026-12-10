# balatro-benchmark

A reproducible benchmark of LLM agents playing Balatro through an MCP server, on a
headless engine. Each run gets a fresh directory containing a self-contained
`AGENTS.md`; the agent plays one seeded run through `balatro_` tools and
`balatro://` resources, and the engine records the result.

## Setup

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e '.[dev]'
```

The runner starts the MCP server as `python -m balatro_bench.server`.

## Run

For a clean-start checklist (credentials, one reasoning effort for all models,
parallel projects, workspace reuse, export) see [RUNNING.md](RUNNING.md).

```bash
balatro-bench list-clients
balatro-bench run --client scripted --seed BENCHMRK
balatro-bench run --client scripted --seeds BENCHMRK,ALPHA,BETA --runs-dir runs
```

`--deck` (default `b_red`), `--stake` (default `1`), `--max-steps`, and
`--wiki-dir` configure the server. `--seeds` runs each seed and prints one
summary table with the ending, max ante, rounds, best hand, tool calls, invalid
calls, and wall time.

## Output

Each run gets a unique directory under `runs/` (gitignored):

```text
runs/<run-id>/
  workspace/          # the agent's directory, including AGENTS.md
  transcript.json     # final text, tool calls, and any client error
  result.json         # self-contained result
  server-result.json  # the server's raw result, kept for audit
  events.jsonl        # one authoritative record per tool and resource call
```

`result.json` is the server's `balatro-bench/result/1` object plus the harness
fields `client`, `run_dir`, `wall_time_seconds`, `transcript_path`,
`events_path`, `usage`, and `agent_files`. The runner validates the server
result and fails without writing `result.json` if it is missing or malformed.

`events.jsonl` is written by the server, outside the agent's directory, and is
the game's own account of the run: every call in order with its arguments,
whether it succeeded, the error when it did not, how long it took, and the
engine state afterwards (ante, round, phase, dollars, blind, the last hand's
score breakdown, and `state_hash`). Container runs write it into the result
volume, which the agent never mounts.

## Export

`balatro-bench export` copies every recorded run into one directory for analysis
outside the harness. It aggregates nothing: no scores, no averages, no ranking,
no filtering. Each entity is one JSON object per line, with `run_id` on every
row so they can be joined.

```bash
balatro-bench export --runs-dir runs --out export
```

```text
export/
  runs.jsonl        # one row per run: the full result, usage, and final text
  events.jsonl      # one row per server-side call, with its state snapshot
  calls.jsonl       # one row per tool call the client reported
  raw_events.jsonl  # the client's own event stream, verbatim
  notes.jsonl       # every file the agent wrote, plus compose.log
  runs.csv          # the two flat entities again, for spreadsheets
  events.csv
  manifest.json     # counts, source directory, and the prompt used
```

Nested values stay objects in JSONL and become JSON strings in the CSV copies.
Files that are not UTF-8 are exported as base64 with an `encoding` marker, so
nothing is lost. Runs recorded by `run-bench.sh` in containers carry only
`server-result.json`; export reads those too, and takes the agent's files from
the copied `workspace/`.

## Clients

`ClientAdapter` is a small protocol in `balatro_bench/clients.py`:

```python
run(server_command, env, cwd, prompt, client_config=None) -> Transcript
```

`Transcript` carries the final text, the tool calls, and any error. Adapters
register by name in the same module. The built-in `scripted` adapter is the
reference implementation: it speaks MCP over stdio with no agent CLI and plays a
deterministic greedy run, and it is the end-to-end check of the pipeline.

The `pi` adapter runs the pi CLI. `--client-config` passes the client's own
configuration through untouched; each adapter decides what the path means. For
pi it is a directory holding `models.json` (see `pi-config.example/`); the
adapter copies it and adds the game's MCP entry itself. Without a config, pi
runs in a convenience mode driven by `BALATRO_BENCH_PI_*` environment variables.

The `dima` adapter runs dimcode stable (`dimcode@0.5.38`), whose v2 session
store (`$HOME/.dimcode/v2/dimcode.sqlite`) is what cairn's DimAgent adapter
reads. `BALATRO_BENCH_DIMA_MODEL`, `_BASE_URL` and `_API_KEY` become a provider
added with `dim provider add`; the key stays inside the agent container. The
adapter adds the game's MCP entry with `dim mcp add-json` and enables it with
`dim mcp toggle`. Both images ship cairn for querying earlier sessions; with
`HISTORY=1` the client's session home (dima's product home, pi's agent dir)
persists per project, see [RUNNING.md](RUNNING.md).

The `uat` adapter runs the uat CLI (4fuu/uri-agent, UAT runtime). MCP servers
become native modules inside its `code_exec` tool, so the game is reached as
`balatro.<tool>(args)` and `balatro.resources.get`. `BALATRO_BENCH_UAT_MODEL`,
`_BASE_URL` and `_API_KEY` configure a custom provider; the key travels through
`UAT_API_KEY` in the process environment, never a file. uat keeps its own
session database and needs no cairn: earlier nights are a read-only sqlite3
query the agent runs itself.

The convenience catalog at `docker/clients/uat/models.json` carries entries
copied from models.dev / pi.dev; only the gateway base URL and transport are
bench-specific. `reasoning: true` is essential: without it uat skips the
thinking parameters entirely, whatever `UAT_THINKING` says. A requested `max`
is clamped to each model's highest supported effort (qwen4-max's catalog
ceiling is `xhigh`).

### Adding a client

The benchmark core never names a client. To add one:

1. Write `src/balatro_bench/<name>_client.py` implementing `ClientAdapter` and
   call `register_adapter("<name>", ...)`. Wiring the client to the MCP server
   (its config format, its flags) is the adapter's job.
2. For container runs, add `docker/clients/<name>/` with a `Dockerfile` and an
   entrypoint. The image must contain only the client CLI, never Python, the
   engine, or benchmark code. The entrypoint receives the whole harness
   contract through the environment:

   ```text
   BALATRO_BENCH_SERVER_URL     the game's MCP URL
   BALATRO_BENCH_RUN_DIR        the agent's working directory (cwd)
   BALATRO_BENCH_CLIENT_CONFIG  read-only mount of the caller's config, may be empty
   ```

   An optional `docker/clients/<name>/compose.yaml` layers client-specific
   environment over the generic `docker-compose.yml`.

Nothing else changes: `docker-compose.yml` builds
`docker/clients/${CLIENT}/Dockerfile`, and `run-bench.sh` takes `--client` and
`--client-config` for any adapter.

## Containers

One run is two containers: `game` holds the engine, the wiki, and the seed and
is the only writer of the result; `agent` holds one client CLI and reaches the
game by URL over an internal network, with a second network for the model API
only. The wiki snapshot ships inside the game image, so `game` needs no network
access at all.

```sh
# any client, with its own configuration directory
CLIENT=pi CLIENT_CONFIG=./my-pi-config ./run-bench.sh --seed ALPHA

# pi convenience mode: fill in the model, endpoint and key
MODEL=my-model BASE_URL=https://api.example.com/v1 API_KEY=sk-... ./run-bench.sh

# no containers (no isolation; for development)
./run-bench.sh --client scripted --local
```

`run-bench.sh` assembles `docker compose -f docker-compose.yml -f
docker/clients/<name>/compose.yaml` and prints the server's result at the end.

## Tests

```bash
.venv/bin/python -m pytest -q
```

The test suite uses `tests/stub_server.py` as a stand-in for the production MCP
server. The stub reads the same environment, speaks MCP over stdio, wraps the
real engine, and writes the contracted result file.

## Offline wiki snapshot

The MCP server reads game facts from a local, guidance-free copy of the
Balatro Wiki, committed under `data/wiki/`. Refresh it with:

```bash
python tools/fetch_wiki.py --out data/wiki
```

The script writes one curated Markdown file per non-redirect namespace-0
article plus a `manifest.json` that pins every revision. Re-running with an
existing manifest fetches the pinned revisions again; `--refresh` starts a new
snapshot from the current wiki. The snapshot is committed, so a checkout and
the game image both carry it without network access; see `NOTICE.md` for
attribution and licensing.

A second snapshot variant keeps gameplay-level guidance: `tools/fetch_wiki.py
--guidance --out data/wiki-guided` retains the strategy guides' big directions
(interest discipline, hand focus, scaling principles) while dropping loadout
recipes, specific card/tag/blind lines and worked examples. Runs select it with
`GUIDANCE=1` (container: `WIKI_DIR=/app/data/wiki-guided`); the default snapshot
stays guidance-free, so the two variants can be A/B compared.

The reader is offline:

```python
from pathlib import Path
from balatro_bench.wiki import Wiki

wiki = Wiki(Path("data/wiki"))
hits = wiki.search("Blueprint")
page = wiki.page("The Wall")
```
