# Model Benchmark & Data Preservation Guide

This guide tells an AI agent or operator how to run a comparable model batch, which raw files must be kept locally, how to handle failures, and how to publish verified results to `results/v1/`.

## 1. Match the active panel before running

- Read `results/v1/manifest.json` first and match its `seeds`, `deck`, `stake`, and `client`. Do not invent new seeds or mix settings when adding a model to an existing leaderboard.
- Run a zero-cost smoke check first (`balatro-bench run --client scripted --seed BENCHMRK --runs-dir runs`), then run one single-seed probe on the target model before launching the full 10-seed panel. Verify that `server-result.json` has a normal `ending` (`victory` or `game_over`) and non-zero token usage before spending budget on the remaining 9 seeds.
- Run each attempt in a fresh timestamped directory under `runs/`. Never overwrite or reuse a run directory on retry.
- Run the seed panel sequentially with persistent notes and history enabled (`HISTORY=1`). This is the benchmark protocol, not a convenience: the workspace volume carries notes across seeds and the client session store lets a model query earlier nights, which is what the cross-run `learning` diagnostic measures. Start a series from an empty table only when you intend a clean baseline, keep the setting identical across models in a comparison, and never share a project name between models.
- Keep `MODEL`, `BASE_URL`, `API_KEY`, and private endpoint configs in environment variables or untracked local config directories outside Git.

## 2. Raw data you must preserve locally

`runs/` is gitignored and stays on the benchmark host. Never delete raw run directories after publishing; archive completed batches off-repo as a tarball (for example `balatro-runs-YYYYMMDD.tar.gz`) so future scoring or replay-format updates can re-export `results/v1/` with zero model calls.

Keep these six files inside every completed `runs/<run-id>/`:

- `server-result.json`: authoritative engine outcome (`seed`, `deck`, `stake`, `won`, `ending`, `max_ante`, `best_hand`, `tool_calls`, `invalid_tool_calls`).
- `events.jsonl`: ordered tool and resource call log with per-step `state_hash` values required for offline hash verification.
- `transcript.json`: normalized per-run token usage and `raw_events` card-ID listings used by `balatro_bench.replay` to map ephemeral card IDs back to physical cards.
- `agent-sessions.sqlite` (when created by the client): fallback source for single-run `reasoning` tokens. Keep it intact and do not merge sessions across unrelated runs; `publish.py` reads only the latest session by `updated_at desc, rowid desc`. The pi client writes JSONL sessions instead, so this file is absent for pi runs and `reasoning` comes from `transcript.json`.
- `events.enriched.jsonl`: written by `balatro_bench.replay` when the hash chain matches. Holds per-step cards in hand, played and discarded cards, blinds, score breakdowns, jokers, consumables, and shop offers.
- `replay-report.json`: hash-verification summary recording step count, mismatches, and final-state agreement.

If disk space is tight, `workspace/` (agent scratch files) and `compose.log` may be pruned only after `replay-report.json` and `events.enriched.jsonl` are verified. Never prune the six files above.

## 3. Handling crashes, partial runs, and replay mismatches

- Inspect `server-result.json` across all 10 seeds before scoring. Separate infrastructure crashes (container error, auth failure, network timeout, zero tool calls) from legitimate game outcomes (`victory` or `game_over`).
- Move withdrawn crash directories out of the selected range (or exclude them with `--since`, `--pattern`, or `--seeds`), rerun only the missing seeds in fresh directories, and verify you have exactly one clean attempt per seed in the panel.
- Run offline replay verification immediately after the batch finishes:

```bash
.venv/bin/python -m balatro_bench.replay --runs-dir runs --labels YOUR_LABEL --since YYYYMMDD
```

- Every matching run produces `events.enriched.jsonl` and becomes `replay_verified: true, scored: true`.
- If a run diverges during replay (`mismatches` is non-empty), do not patch `events.enriched.jsonl` or force `scored: true`. Report the diverging `seq` and error from `replay-report.json`, and leave the run as `replay_verified: false, scored: false` (or fix the underlying replay bug and re-run `balatro_bench.replay`).

## 4. What goes into `results/v1/` vs. what stays private

Only `tools/publish_results.py` writes public data under `results/v1/`:

- Public (committed): `results/v1/manifest.json`, `results/v1/leaderboard.json`, `results/v1/models/<key>.json`, and `results/v1/runs/<run-id>.json` (each run capped at `512 KB`).
- Private (never committed): `runs/`, `workspace/`, `compose.log`, `agent-sessions.sqlite`, `transcript.json`, `raw_events.jsonl`, agent notes, raw reasoning text, API keys, private gateway hostnames, and `balatro-bench export` files.
- Token accounting invariant: total tokens equal `input + output + cache_read + cache_write`. `input` excludes cached tokens and `reasoning` is already included in `output`.

## 5. Publishing a new model batch

Prepare a JSON file mapping each new run label to its public metadata (unless the label is already in `MODEL_CATALOG` inside `src/balatro_bench/publish.py`):

```json
{
  "my-model": {
    "name": "My Model Name",
    "provider": "Provider",
    "model_id": "provider/model-id"
  }
}
```

Publish with `--merge` so existing models stay on the leaderboard, and record the exact repo commit and client:

```bash
.venv/bin/python tools/publish_results.py \
  --runs-dir runs \
  --labels my-model \
  --since YYYYMMDD \
  --model-meta /path/to/model-meta.json \
  --batch-id YYYY-MM-DD-batch \
  --source-commit "$(git rev-parse HEAD)" \
  --client pi \
  --out results/v1 \
  --merge
```

Validate everything before committing:

```bash
.venv/bin/python tools/validate_results.py --require-data
.venv/bin/python -m pytest -q
(cd site && npm ci --no-audit --no-fund && npm run build)
```

Review `git status` and `git diff --stat results/v1/` to confirm no private files or unrequested edits are staged, then commit and push.

## 6. Re-exporting existing batches at zero token cost

When `publish.py`, the scoring formula, or the public replay schema changes on `main`, re-export preserved local batches without re-running any model:

1. Pull the latest `main` on the host holding `runs/`.
2. Confirm `events.enriched.jsonl` and `agent-sessions.sqlite` (or `transcript.json`) are present in each run directory. Re-run `balatro_bench.replay` first only if `replay.py` itself changed or `events.enriched.jsonl` is missing.
3. Re-run `tools/publish_results.py` across the preserved labels with `--source-commit "$(git rev-parse HEAD)"` (use `--merge` when updating a subset of models, or omit `--merge` when regenerating the entire bundle from all raw batches).
4. Run `tools/validate_results.py --require-data`, `pytest -q`, and `cd site && npm run build`, then commit and push `results/v1/`.
