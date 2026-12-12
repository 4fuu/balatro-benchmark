# balatro-benchmark

A reproducible benchmark and leaderboard for LLM agents playing Balatro on a
headless engine over MCP. The server records every move and writes the
authoritative result, so the agent's own claims never count.

**Live leaderboard:** [4fuu.github.io/balatro-benchmark](https://4fuu.github.io/balatro-benchmark/)

Each run gives one agent a fresh workspace, a self-contained `AGENTS.md`, and one seeded night. The agent plays through `balatro_*` tools and `balatro://` resources, and the engine records the outcome. Scores follow [Scoring Standard v1](docs/scoring.md): a 0-100 gameplay skill scale across 9 axes in 3 groups (Long-Horizon 56%, Adaptive Strategy 32%, Execution 12%), gated by authoritative state captured in the live server. Token usage is reported separately and never deducted from the skill score.

## Quick Start

Requires Python 3.12 or newer. Container runs also need Docker or rootless Podman.

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e '.[dev]'

balatro-bench run --client scripted --seed BENCHMRK --runs-dir runs
```

The `scripted` client is a deterministic end-to-end check and needs no model.
Expect a summary table with one row and a result path under `runs/`.

Run a real model in containers:

```bash
CLIENT=pi MODEL=YOUR_MODEL BASE_URL=https://api.example.com/v1 API_KEY=YOUR_API_KEY \
  ./run-bench.sh --seed BENCHMRK
```

Replace the model, endpoint, and key placeholders. The first run builds the
images and takes a few minutes. See [Running the benchmark](docs/running.md) for
credentials, other clients, parallel seed series, and exports.

## Repository Layout

```text
src/balatro_bench/   engine, MCP server, runner, replay, client adapters
data/                committed wiki snapshots and curated mechanics tables
results/v1/          public, sanitized records and the model leaderboard
site/                static GitHub Pages leaderboard (SolidJS 2.0 + Three.js)
docs/                running, scoring, and public data-format guides
tools/               wiki, mechanics, scoring, publishing, and validation tools
docker/              game image and client-specific agent images
```

`runs/` is gitignored and private: it holds raw engine logs, agent workspaces,
session databases, and failed attempts. Only sanitized batches under
`results/v1/` are published. See [the public data format](docs/data-format.md).

## Documentation

- [Model benchmark & data guide](docs/model-benchmark-guide.md): agent operator checklist for running comparable batches, preserving raw run artifacts, handling mismatches, and publishing or re-exporting `results/v1/`.
- [Running the benchmark](docs/running.md): container runs, the pi client with
  its table extension, parallel series, history, exports, and integrity checks.
- [Scoring Standard v1](docs/scoring.md): the 9 axes in 3 groups, state verification, formulas, and the commands that score and publish a batch.
- [Public data format](docs/data-format.md): the `results/v1/` schema, the
  private/public boundary, and how to publish a new model batch.
- [Balatro Wiki attribution](NOTICE.md): CC BY-NC-SA 3.0 attribution for the
  offline wiki snapshot and the trademark disclaimer.

## Testing

```bash
.venv/bin/python -m pytest -q
.venv/bin/python tools/validate_results.py --require-data
```

The test suite covers the engine, the MCP server, client adapters, live state capture, legacy replay,
scoring, and publishing; the validator checks the published `results/v1/` bundle.

## License

Released under the MIT license.
