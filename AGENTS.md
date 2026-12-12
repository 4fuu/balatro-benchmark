# Repository Guidance

- Keep `runs/` private and uncommitted. It holds raw engine logs, `transcript.json`, `agent-sessions.sqlite`, `compose.log`, and agent workspaces.
- Keep `results/v1/` as the only published benchmark data. Never edit files in `results/v1/` or curated tables in `data/` by hand; regenerate them with `tools/publish_results.py` and `tools/curate_mechanics.py`.
- Never delete raw `runs/<run-id>/` archives after publishing. Preserving `server-result.json`, `events.jsonl`, `transcript.json`, `agent-sessions.sqlite`, and any legacy `events.enriched.jsonl` allows re-running publishing, and legacy backfill, with zero model calls when scoring or replay schemas change. New runs capture authoritative state live in `events.jsonl`; `balatro_bench.replay` is legacy backfill and short-circuits live-captured directories.
- Compute total token usage as `input + output + cache_read + cache_write`. `input` already excludes cached tokens and `reasoning` is already inside `output`; never add `reasoning` on top of `output` and never trust vendor `total` fields blindly.
- Never commit API keys, private gateway URLs, session databases, raw agent transcripts, or `balatro-bench export` outputs.
- For running a new model batch, handling retries or replay mismatches, preserving raw artifacts, and publishing to `results/v1/`, follow [docs/model-benchmark-guide.md](docs/model-benchmark-guide.md).
- Run these checks before committing or pushing changes:
  - `.venv/bin/python -m pytest -q`
  - `.venv/bin/python tools/validate_results.py --require-data`
  - `(cd site && npm ci --no-audit --no-fund && npm run build)` when `site/` or `results/v1/` changed
