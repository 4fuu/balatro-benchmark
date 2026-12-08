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
```

`result.json` is the server's `balatro-bench/result/1` object plus the harness
fields `client`, `run_dir`, `wall_time_seconds`, `transcript_path`, and
`agent_files`. The runner validates the server result and fails without writing
`result.json` if it is missing or malformed.

## Clients

`ClientAdapter` is a small protocol in `balatro_bench/clients.py`:

```python
run(server_command, env, cwd, prompt) -> Transcript
```

`Transcript` carries the final text, the tool calls, and any error. Adapters
register by name in the same module. The built-in `scripted` adapter is the
reference implementation: it speaks MCP over stdio with no agent CLI and plays a
deterministic greedy run, and it is the end-to-end check of the pipeline.

## Tests

```bash
.venv/bin/python -m pytest -q
```

The test suite uses `tests/stub_server.py` as a stand-in for the production MCP
server. The stub reads the same environment, speaks MCP over stdio, wraps the
real engine, and writes the contracted result file.

## Offline wiki snapshot

The MCP server reads game facts from a local, guidance-free copy of the
Balatro Wiki. Build it with:

```bash
python tools/fetch_wiki.py --out data/wiki
```

The script writes one curated Markdown file per non-redirect namespace-0
article plus a `manifest.json` that pins every revision. Re-running with an
existing manifest fetches the pinned revisions again; `--refresh` starts a new
snapshot from the current wiki. The fetched snapshot is not committed; see
`.gitignore` and `NOTICE.md`.

The reader is offline:

```python
from pathlib import Path
from balatro_bench.wiki import Wiki

wiki = Wiki(Path("data/wiki"))
hits = wiki.search("Blueprint")
page = wiki.page("The Wall")
```
