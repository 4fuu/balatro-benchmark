# Model Benchmark & Data Preservation Guide

This guide tells an AI agent or operator how to run a comparable model batch, which raw files must be kept locally, how to handle failures, and how to publish verified results to `results/v1/`.

## 1. Match the active panel before running

- Read `results/v1/manifest.json` first and match its `seeds`, `deck`, `stake`, and `client`. Do not invent new seeds or mix settings when adding a model to an existing leaderboard.
- Pull the latest `origin/main` and rebuild the Docker images (`docker compose -f docker-compose.yml -f docker/clients/pi/compose.yaml build`) whenever server or client code changed so new runs capture live state in `events.jsonl`.
- Run a zero-cost smoke check first (`balatro-bench run --client scripted --seed BENCHMRK --runs-dir runs`), then run one single-seed probe on the target model before launching the full seed panel from `manifest.json`. Verify that `server-result.json` has a normal `ending` (`victory` or `game_over`), live `replay` snapshots in `events.jsonl`, and non-zero token usage before spending budget on the remaining seeds.
- Run each attempt in a fresh timestamped directory under `runs/`. Never overwrite or reuse a run directory on retry.
- Run the seed panel sequentially with persistent notes and history enabled (`HISTORY=1`). This is the benchmark protocol, not a convenience: the workspace volume carries notes across seeds and the client session store lets a model query earlier nights, which is what the cross-run `learning` diagnostic measures. Start a series from an empty table only when you intend a clean baseline, keep the setting identical across models in a comparison, and never share a project name between models.
- Keep `MODEL`, `BASE_URL`, `API_KEY`, and private endpoint configs in environment variables or untracked local config directories outside Git.

## 2. Raw data you must preserve locally

`runs/` is gitignored and stays on the benchmark host. Never delete raw run directories after publishing; archive completed batches off-repo as a tarball (for example `balatro-runs-YYYYMMDD.tar.gz`) so future scoring or replay-format updates can re-export `results/v1/` with zero model calls.

Keep these files inside every completed `runs/<run-id>/`:

- `server-result.json`: authoritative engine outcome (`seed`, `deck`, `stake`, `won`, `ending`, `max_ante`, `best_hand`, `tool_calls`, `invalid_tool_calls`).
- `events.jsonl`: ordered tool and resource call log. New runs carry the authoritative `replay` snapshot on every successful game tool event, including the pre-action `played_labels` and `debuffed_labels` for plays and discards, so scoring and publishing read this file directly.
- `transcript.json`: normalized per-run token usage. Legacy replay also uses its `raw_events` card-ID listings to map ephemeral card IDs back to physical cards.
- `agent-sessions.sqlite` (when created by the client): fallback source for single-run `reasoning` tokens. Keep it intact and do not merge sessions across unrelated runs; `publish.py` reads only the latest session by `updated_at desc, rowid desc`. The pi client writes JSONL sessions instead, so this file is absent for pi runs and `reasoning` comes from `transcript.json`.
- `events.enriched.jsonl`: legacy backfill written by `balatro_bench.replay` for runs recorded before live capture. Holds per-step cards in hand, played and discarded cards, blinds, score breakdowns, jokers, consumables, and shop offers. New runs do not need it.
- `replay-report.json` (when replay ran): verification summary. Live-captured runs record `source: live-capture`; legacy runs record step count, mismatches, and final-state agreement.

If disk space is tight, `workspace/` (agent scratch files) and `compose.log` may be pruned only after the authoritative event stream and any `replay-report.json` are verified. Never prune the files above.

## 3. Handling crashes, partial runs, and verification mismatches

- Inspect `server-result.json` across every seed in the panel before scoring. Separate infrastructure crashes (container error, auth failure, network timeout, zero tool calls) from legitimate game outcomes (`victory` or `game_over`).
- Move withdrawn crash directories out of the selected range (or exclude them with `--since`, `--pattern`, or `--seeds`), rerun only the missing seeds in fresh directories, and verify you have exactly one clean attempt per seed in the panel.
- New runs are verified while they play, so no offline step is required after the batch finishes. Run the backfill only for legacy runs recorded before live capture, or with `--force` to re-check a live run through the engine:

```bash
.venv/bin/python -m balatro_bench.replay --runs-dir runs --labels YOUR_LABEL --since YYYYMMDD
```

- A live-captured run short-circuits with `source: live-capture` in `replay-report.json` and writes no `events.enriched.jsonl`. A legacy matching run produces `events.enriched.jsonl` and becomes `replay_verified: true, scored: true`.
- If a legacy run diverges during replay (`mismatches` is non-empty), do not patch `events.enriched.jsonl` or force `scored: true`. Report the diverging `seq` and error from `replay-report.json`, and leave the run as `replay_verified: false, scored: false` (or fix the underlying replay bug and re-run `balatro_bench.replay`).

## 4. What goes into `results/v1/` vs. what stays private

Only `tools/publish_results.py` writes public data under `results/v1/`:

- Public v1 archive (committed): the root `results/v1/manifest.json`, `leaderboard.json`, `models/<key>.json`, and `runs/<run-id>.json`.
- Public v2 batch (committed): `results/v1/batches/<batch-id>/` with its own `manifest.json`, `leaderboard.json`, `models/<key>.json`, and `runs/<run-id>.json`. Each batch is complete and independent; each run record is capped at `512 KB`.
- Private (never committed): `runs/`, including `runs/<batch-id>/panel.json` and the accepted-run rosters; `workspace/`, `compose.log`, `agent-sessions.sqlite`, `transcript.json`, `raw_events.jsonl`, agent notes, raw reasoning text, API keys, private gateway hostnames, temporary live `MODEL`/`PROVIDER` invocation IDs, and `balatro-bench export` files.
- Token accounting invariant: total tokens equal `input + output + cache_read + cache_write`. `input` excludes cached tokens and `reasoning` is already included in `output`.

A v2 batch never merges into the root, and a v2 publish never rewrites the v1 archive. The publisher also refuses an existing batch directory instead of overwriting it. Withdrawn attempts stay in `runs/`; they are preserved but ignored unless a roster names them.

## 5. Publishing a new batch

Create a clean data branch from the latest `origin/main` so the batch commit contains only published JSON:

```bash
git fetch origin
git checkout -B data/YYYY-MM-DD-batch origin/main
```

### 5.1 Official v2 batch

Use the existing `runs/ID/panel.json` and its sibling accepted-run rosters from the run workflow. `panel.models` is a JSON array of public leaderboard keys; the run workflow's `init --models` takes those keys as one comma-separated argument. These are leaderboard keys, not the temporary live `MODEL`/`PROVIDER` settings used during play. Public keys may be outside the built-in catalog. Do not initialize a new panel or launch games during publication.

Set `TESTED_SHA` to the commit that actually ran the games, then publish:

```bash
.venv/bin/python tools/publish_results.py \
  --panel runs/ID/panel.json \
  --source-commit "${TESTED_SHA:?}" \
  --out results/v1/batches/ID
```

Add `--model-meta runs/ID/model-meta.json` when a panel key has no catalog entry; the flag is required for every unknown key and can also override catalog display metadata. The file maps each public panel key to its public display fields:

```json
{
  "my-public-key": {
    "name": "My Model Name",
    "provider": "Provider",
    "model_id": "provider/model-id"
  }
}
```

Catalog keys inherit `name`, `provider`, and `model_id` from `MODEL_CATALOG`. Use the public provider model ID, never the temporary live `MODEL`/`PROVIDER` values or gateway configuration. Those invocation settings stay private and are never published.

`--runs-dir` defaults to `runs`, and `--out` defaults to `results/v1/batches/ID`. Do not pass `--merge`, and do not point `--out` at the v1 root or an existing batch.

The publisher validates before writing and fails on any of these conditions:

- the panel does not contain five ordered blocks of 20 distinct seeds;
- any roster is missing, unsafe, duplicated, or does not contain exactly 100 accepted runs in panel order;
- a run label or seed does not match its model and panel slot;
- a run lacks a complete authoritative event stream, or `replay_verified` and `scored` are not both true;
- token usage is missing or zero, the deck is not `b_red`, the stake is not `1`, or the client is not `pi`;
- an ending is not `won`, `game_over`, `agent_exit`, or `step_budget`.

Every model must publish 100 of 100 runs. `agent_exit` and `step_budget` are accepted endings and score the verified progress reached; they are not skipped. Only an engine-confirmed win sets `outcome.won`. Seeds must be fresh: the runner excludes seeds from the v1 root and other local panels, and the validator rejects a seed that already appears in the root or another published batch. Raw attempts not named in a roster are preserved in `runs/` and ignored, not rejected.

If a run is missing or unverified, or has a verified corrupted record, follow the recovery rules in §3. Only verified infrastructure failures and verified corrupted records may be rerun; never replace a completed game or choose the best attempt.

`tools/validate_results.py --require-data` checks the v1 root and every published batch by default. Validate everything, then review and commit only the new batch directory:

```bash
.venv/bin/python tools/validate_results.py --require-data
.venv/bin/python -m pytest -q
(cd site && npm ci --no-audit --no-fund && npm run build)

git status --short
git diff --stat results/v1/
git add results/v1/batches/ID
git commit -m "Publish the ID v2 batch"
git push -u origin data/YYYY-MM-DD-batch
```

Never edit a public record by hand or point the publisher at a different raw directory.

### 5.2 Legacy v1 root

The root keeps the v1 merge workflow. Prepare an untracked JSON file (for example `/tmp/model-meta.json`) mapping each run label to its public metadata. Set an optional `"key"` to strip a series prefix and map onto a canonical leaderboard key (known canonical keys inherit `name`, `provider`, and `model_id` from `MODEL_CATALOG` in `src/balatro_bench/publish.py`):

```json
{
  "s6-my-model": {
    "key": "my-model",
    "name": "My Model Name",
    "provider": "Provider",
    "model_id": "provider/model-id"
  }
}
```

Publish with `--merge` so existing models stay on the leaderboard (omit `--merge` only when intentionally replacing the entire seed panel or client across all models), and record the exact `origin/main` commit and client:

```bash
.venv/bin/python tools/publish_results.py \
  --runs-dir runs \
  --labels s6-my-model \
  --since YYYYMMDD \
  --model-meta /tmp/model-meta.json \
  --batch-id YYYY-MM-DD-batch \
  --source-commit "$(git rev-parse origin/main)" \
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

Review `git status --short` and `git diff --stat results/v1/` to confirm only files under `results/v1/` changed (no `runs/`, no `model-meta.json`, no secrets). Commit only `results/v1/` with a concise English message and push `git push -u origin data/YYYY-MM-DD-batch` rather than pushing directly to `main`; once merged to `main`, GitHub Actions validates the bundle and deploys GitHub Pages.

## 6. Re-exporting existing batches at zero token cost

When `publish.py`, the scoring formula, or the public replay schema changes on `main`, re-export preserved local batches without re-running any model.

### Legacy v1 root

1. Pull the latest `main` on the host holding `runs/`.
2. Confirm `events.jsonl` and `agent-sessions.sqlite` (or `transcript.json`) are present in each run directory. Live-captured runs need no replay. Re-run `balatro_bench.replay` only for legacy runs that lack `events.enriched.jsonl`, or with `--force` when replay itself changed and you want to re-check a live run through the engine.
3. Re-run `tools/publish_results.py` across the preserved labels with `--source-commit "$(git rev-parse HEAD)"` (use `--merge` when updating a subset of models, or omit `--merge` when regenerating the entire bundle from all raw batches).
4. Run `tools/validate_results.py --require-data`, `pytest -q`, and `cd site && npm run build`, then commit and push `results/v1/`.

### v2 batch

The publisher never overwrites a published batch. Re-export into a fresh ignored staging path, inspect the result, and replace the committed directory only if the change is intentional.

1. Pull the latest `main` on the host holding `runs/`, and confirm `runs/<batch-id>/panel.json` plus every sibling accepted-run roster still exist.
2. Confirm every run directory still has `events.jsonl`, `server-result.json`, and `transcript.json`. Live-captured v2 runs need no replay.
3. Set `TESTED_SHA` to the batch's original `source_commit` from `results/v1/batches/ID/manifest.json`. Do not use the re-export commit. Re-run the publisher with the same panel, no `--merge`, and an empty path ending in `results/v1/batches/ID`, for example `runs/staging/results/v1/batches/ID`:

```bash
.venv/bin/python tools/publish_results.py \
  --panel runs/ID/panel.json \
  --source-commit "${TESTED_SHA:?}" \
  --out runs/staging/results/v1/batches/ID
```

4. Validate the staged bundle on its own, then validate the complete root and all batches:

```bash
.venv/bin/python tools/validate_results.py --results-dir runs/staging/results/v1/batches/ID --require-data
.venv/bin/python tools/validate_results.py --require-data
```

5. Compare the staged bundle with the committed one. If scores, diagnostics, or schema changed as expected, replace `results/v1/batches/ID/` with the staged bundle in a separate reviewed commit. Do not edit JSON by hand.
6. Run `pytest -q` and rebuild the site, then commit and push `results/v1/`.
