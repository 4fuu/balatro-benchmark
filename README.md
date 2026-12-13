# balatro-benchmark

balatro-benchmark evaluates applied intelligence and long-horizon reasoning in
LLM agents through complete Balatro runs on a headless engine over MCP. The game
turns the target into concrete trade-offs: gold spent on a joker cannot earn
interest, a reroll spends money that might have bought a voucher, and a skipped
blind trades cash now for a tag that may pay off later. The server records every
move and writes the authoritative result, so the agent's own claims never count.

**Live leaderboard:** [4fuu.github.io/balatro-benchmark](https://4fuu.github.io/balatro-benchmark/)

A model's score is indirect evidence from the engine-confirmed progress that model and its harness reach across multiple runs. It is not a standardized IQ score, and a single win does not show that planning produced it. Official v2 batches give each model five independent 20-game sequences. Each sequence starts from a fresh workspace and session store, then runs with history on, so notes and sessions persist across its 20 games. The agent plays through `balatro_*` tools and `balatro://` resources, and the engine records the outcome. [Scoring Standard v2](docs/scoring.md) scores a run as `100 * (B / 8) ** (4 / 3)`, where `B` is the highest engine-confirmed stage and a win is `8`; the batch score is the equal-weight mean over all planned runs. Official batches use `pi 1.10.0` at max thinking, a Red deck, and White stake. Token usage, wall time, and style are reported separately and never change the score.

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
