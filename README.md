# balatro-benchmark

Balatro Bench evaluates **applied intelligence and long-horizon reasoning** in LLM agents through full games of Balatro. Should an agent buy a Joker to survive the next round or save the money to earn interest and afford a stronger build later?

**Live leaderboard:** [4fuu.github.io/balatro-benchmark](https://4fuu.github.io/balatro-benchmark/)

Agents play on a headless engine over MCP using `balatro_*` tools and `balatro://` resources. The server records every move and determines the outcome. [Scoring Standard v2](docs/scoring.md) uses the progress a model and its harness achieve across many games as indirect evidence of these abilities. The result is not a standardized IQ score.

In each official v2 batch, each model plays 100 games in five independent sequences of 20. Notes and sessions persist within each sequence and reset between sequences. All games use `pi 1.10.0` at max thinking, the Red Deck, and White Stake. The complete batch score is the average of all 100 game scores. Token usage, wall time, and play style never change the score.

A model may publish a provisional v2 score at fixed checkpoints after the first 20, 40, 60, or 80 games in the batch's locked panel order. Provisional scores use the full-precision mean of the published games, carry an asterisk, and rank officially alongside complete entries. Finishing all 100 games removes the asterisk.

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
images and takes a few minutes. This single seed is a smoke test; official v2
batches follow the five-sequence protocol in
[Scoring Standard v2](docs/scoring.md). See [Running the benchmark](docs/running.md)
for credentials, other clients, parallel seed series, and exports.

## Repository Layout

```text
src/balatro_bench/   engine, MCP server, runner, replay, client adapters
data/                committed wiki snapshots and curated mechanics tables
results/v1/          public, sanitized records: v1 archive at the root;
                     v2 batches will live under batches/<id>/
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
- [Scoring Standard v2](docs/scoring.md): the progress curve, five-sequence protocol, calibration, diagnostics, and v2 batch layout.
- [Scoring Standard v1](docs/scoring-v1.md): the legacy 9-axis standard retained for the `results/v1/` archive.
- [Public data format](docs/data-format.md): the current `results/v1/` bundle
  schema, the private/public boundary, and how to publish a model batch.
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
