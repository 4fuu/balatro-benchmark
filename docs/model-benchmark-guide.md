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

### Official v2 panel campaign

The official v2 campaign is four models, each playing five independent 20-game sequences, for 100 games per model and 400 in total. `tools/run_panel.py` locks the batch seeds, drives `run-bench.sh`, and records accepted runs per model. It does not call a model itself. Use a checkout whose pi image is pinned to `1.10.0` and whose runtime reports a confirmed voluntary exit as `ended: "agent_exit"`; the runtime owner maintains that path.

Do not reuse the v1 manifest seeds for v2. Create a new batch panel once, before any model starts:

```bash
export BATCH_ID=YOUR-BATCH-ID
export PANEL="runs/$BATCH_ID/panel.json"
.venv/bin/python tools/run_panel.py init --batch-id "$BATCH_ID"
```

`init` writes `runs/$BATCH_ID/panel.json` with exactly `batch_id`, five arrays of 20 seeds, the four model keys, `pi_version: "1.10.0"`, `thinking: "max"`, and `max_steps: null`. It refuses to overwrite an existing panel. Seeds are six-character uppercase game seeds, distinct across all 100, and excluded from every seed already in `results/v1`, every other local `runs/*/panel.json`, and every local run result. The seed order is locked for the whole batch.

Run one model's five sequences in order with the private `MODEL`, connection variables, and optional `CLIENT_CONFIG` already present in the environment. Start with one game as a live check:

```bash
.venv/bin/python tools/run_panel.py run --panel "$PANEL" --key deepseek-flash --limit 1
```

Inspect the accepted run before spending the rest of the budget:

```bash
RUN_ID=$(jq -r '.[0]' "runs/$BATCH_ID/deepseek-flash.json")
jq '{seed, ended, max_ante, tool_calls, invalid_tool_calls}' "runs/$RUN_ID/server-result.json"
jq -r '.usage | (.input + .output + .cacheRead + .cacheWrite)' "runs/$RUN_ID/transcript.json"
.venv/bin/python -c 'from pathlib import Path; from balatro_bench.events import verified_events; import sys; print(bool(verified_events(Path(sys.argv[1]))))' "runs/$RUN_ID"
```

The result seed must equal the first seed of sequence 1 in `panel.json`, token usage must be greater than zero, and the verification check must print `True`. Then resume without `--limit`:

```bash
.venv/bin/python tools/run_panel.py run --panel "$PANEL" --key deepseek-flash
```

The state file `runs/$BATCH_ID/deepseek-flash.json` is a JSON array of accepted run directory basenames under `runs/`, in panel order. A plain resume skips every accepted game, so the one-game live check is continued without relaunching it. Run the other three keys as separate processes, each in its own terminal:

```bash
.venv/bin/python tools/run_panel.py run --panel "$PANEL" --key hy-flash
.venv/bin/python tools/run_panel.py run --panel "$PANEL" --key muse-ember
.venv/bin/python tools/run_panel.py run --panel "$PANEL" --key step-5
```

Each key has its own lock, state, project map, and Compose projects, so the four processes can run concurrently. Never start a second process for the same key.

The runner passes `CLIENT=pi`, `HISTORY=1`, `THINKING=max`, `DECK=b_red`, `STAKE=1`, `WIKI=1`, `GUIDANCE=0`, `RESET_VOLUMES=0`, `LABEL=$BATCH_ID-$KEY`, and an empty step budget to `run-bench.sh`. It leaves `MODEL`, `BASE_URL`, `API_KEY`, `PROVIDER`, `API`, `CLIENT_CONFIG`, and the rest of the private environment untouched. Every sequence gets a distinct Compose project; all 20 games in one sequence reuse it so notes and sessions persist, and the next sequence starts with a fresh project. Volumes are never deleted.

A run is accepted only when its `server-result.json` schema, seed, deck, and stake match the schedule; its ending is one of `won`, `game_over`, `agent_exit`, or `step_budget`; `events.jsonl` is a verified live capture whose successful table calls equal `tool_calls - invalid_tool_calls` and whose final state hash matches the result; and `transcript.json` reports non-zero usage under `input + output + cache_read + cache_write`. A loss, a confirmed voluntary exit, or an exhausted step budget is a valid outcome. Missing files, malformed JSON, a mismatched seed, an unknown ending, a missing replay snapshot, a truncated event log, zero usage, or an unaccepted attempt for the next seed are anomalies.

On an anomaly the process exits non-zero, appends nothing to the state file, and does not retry. The raw run directory and the sequence's Compose project stay in place. A later plain resume also refuses to launch a seed that already has an unaccepted run directory, which prevents reusing a workspace that may have been contaminated. Recover explicitly by restarting only that sequence:

```bash
.venv/bin/python tools/run_panel.py run --panel "$PANEL" --key deepseek-flash --recover-sequence 2
```

Recovery removes sequence 2's accepted run IDs from the state file, records the old run directories in `runs/$BATCH_ID/deepseek-flash.recovery.json`, rotates sequence 2 to a fresh Compose project, and reruns only sequence 2's 20 seeds. It does not delete the old run directories and does not rerun sequences 1 or 3 through 5; accepted runs in those sequences stay in the state and are rewritten in panel order. Add `--limit 1` to the recovery command for another one-game live check, then resume without `--recover-sequence`. Pre-recovery attempts for that sequence are ignored by later resumes, while any new failed attempt after the recovery still halts. Because the old run directories remain in `runs/` with the same label and seed, select runs for publication from the accepted `KEY.json` list, or from a manifest built from it, rather than by label alone.

`runs/$BATCH_ID/$KEY.projects.json`, `runs/$BATCH_ID/$KEY.recovery.json`, and `runs/$BATCH_ID/$KEY.lock` are private internal state. Do not edit them by hand. Never run `docker compose down -v` and never set `RESET_VOLUMES=1` for an official sequence. Recovery rotates projects instead of deleting volumes.

## 4. What goes into `results/v1/` vs. what stays private

Only `tools/publish_results.py` writes public data under `results/v1/`:

- Public (committed): `results/v1/manifest.json`, `results/v1/leaderboard.json`, `results/v1/models/<key>.json`, and `results/v1/runs/<run-id>.json` (each run capped at `512 KB`).
- Private (never committed): `runs/`, `workspace/`, `compose.log`, `agent-sessions.sqlite`, `transcript.json`, `raw_events.jsonl`, agent notes, raw reasoning text, API keys, private gateway hostnames, and `balatro-bench export` files.
- Token accounting invariant: total tokens equal `input + output + cache_read + cache_write`. `input` excludes cached tokens and `reasoning` is already included in `output`.

## 5. Publishing a new model batch

Create a clean data branch from the latest `origin/main` so `source_commit` points to a real commit on `main` and no unrelated branch changes mix in:

```bash
git fetch origin
git checkout -B data/YYYY-MM-DD-batch origin/main
```

Prepare an untracked JSON file (for example `/tmp/model-meta.json`) mapping each run label to its public metadata. Set an optional `"key"` to strip a series prefix and map onto a canonical leaderboard key (known canonical keys inherit `name`, `provider`, and `model_id` from `MODEL_CATALOG` in `src/balatro_bench/publish.py`):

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

When `publish.py`, the scoring formula, or the public replay schema changes on `main`, re-export preserved local batches without re-running any model:

1. Pull the latest `main` on the host holding `runs/`.
2. Confirm `events.jsonl` and `agent-sessions.sqlite` (or `transcript.json`) are present in each run directory. Live-captured runs need no replay. Re-run `balatro_bench.replay` only for legacy runs that lack `events.enriched.jsonl`, or with `--force` when replay itself changed and you want to re-check a live run through the engine.
3. Re-run `tools/publish_results.py` across the preserved labels with `--source-commit "$(git rev-parse HEAD)"` (use `--merge` when updating a subset of models, or omit `--merge` when regenerating the entire bundle from all raw batches).
4. Run `tools/validate_results.py --require-data`, `pytest -q`, and `cd site && npm run build`, then commit and push `results/v1/`.
