# Model Benchmark & Data Preservation Guide

This guide tells an AI agent or operator how to run a comparable model batch, which raw files must be kept locally, how to handle failures, and how to publish verified results to `results/v1/`.

## 1. Choose the right panel and settings

- Two protocols exist. For a v1 reproduction, read `results/v1/manifest.json` and match its `seeds`, `deck`, `stake`, `client`, and prompt. For the official v2 campaign, use the locked `runs/<batch-id>/panel.json` for that batch; do not reuse v1 seeds or mix panels. Each batch locks its own five sequences of twenty seeds.
- Pull the latest `origin/main` and rebuild the Docker images (`docker compose -f docker-compose.yml -f docker/clients/pi/compose.yaml build`) whenever server or client code changed so new runs capture live state in `events.jsonl`.
- Run a zero-cost smoke check first (`balatro-bench run --client scripted --seed BENCHMRK --runs-dir runs`), then one live single-game check on each key before spending the full budget. Verify the scheduled seed, a supported ending (`won`, `game_over`, `agent_exit`, or `step_budget`), a verified live event stream, and non-zero token usage.
- Run each attempt in a fresh timestamped directory under `runs/`. Never overwrite or reuse a run directory on retry.
- Keep persistent history (`HISTORY=1`) within each sequence. The workspace notes and pi session store carry across the twenty games of one sequence; each sequence starts on a fresh Compose project. Do not reset volumes or switch projects mid-sequence, and never share a project or key between models. The panel runner defaults to one sequence at a time; `--parallel-sequences N` may run up to N independent sequences at once, each still serially within itself.
- Keep `MODEL`, `PROVIDER`, `BASE_URL`, `API_KEY`, `CLIENT_CONFIG`, and private endpoint configs in environment variables or untracked directories outside Git. The public panel contains only public model keys, never model IDs.

## 2. Raw data you must preserve locally

`runs/` is gitignored and stays on the benchmark host. Never delete raw run directories after publishing; archive completed batches off-repo as a tarball (for example `balatro-runs-YYYYMMDD.tar.gz`) so future scoring or replay-format updates can re-export `results/v1/` with zero model calls.

Keep these files inside every completed `runs/<run-id>/`:

- `server-result.json`: authoritative engine outcome (`seed`, `deck`, `stake`, `won`, `ended`, `max_ante`, `best_hand`, `tool_calls`, `invalid_tool_calls`).
- `events.jsonl`: ordered tool and resource call log. New runtime streams open with a lifecycle `start` frame and close with a lifecycle `result` frame whose embedded `result` is authoritative. Every successful game tool event carries a replay snapshot, including the pre-action `played_labels` and `debuffed_labels` for plays and discards. Count only table tool events; never count lifecycle frames as tool calls.
- `transcript.json`: normalized per-run token usage, plus `client: "pi"` when the runtime records it. Legacy replay also uses its `raw_events` card-ID listings to map ephemeral card IDs back to physical cards. A recovered run also carries `session_id` and a `segments` list with each log name, exit code, and ending.
- `agent.log`, `agent.resume-1.log` through `agent.resume-3.log`, and their `.exit` files: one pi invocation per file, in order. Keep every segment and exit code; the recovery verifier reads them directly and the transcript must reproduce them.
- `agent-sessions.sqlite` (when created by the client): fallback source for single-run `reasoning` tokens. Keep it intact and do not merge sessions across unrelated runs; `publish.py` reads only the latest session by `updated_at desc, rowid desc`. The pi client writes JSONL sessions instead, so this file is absent for pi runs and `reasoning` comes from `transcript.json`.
- `events.enriched.jsonl`: legacy backfill written by `balatro_bench.replay` for runs recorded before live capture. Holds per-step cards in hand, played and discarded cards, blinds, score breakdowns, jokers, consumables, and shop offers. New runs do not need it.
- `replay-report.json` (when replay ran): verification summary. Live-captured runs record `source: live-capture`; legacy runs record step count, mismatches, and final-state agreement.

If disk space is tight, `workspace/` (agent scratch files) and `compose.log` may be pruned only after the authoritative event stream and any `replay-report.json` are verified. Never prune the files above.

The v2 panel runner also keeps private, ignored state under `runs/<batch-id>/`: `<key>.json` is the accepted run-id roster; `<key>.state.json` holds a model/provider binding hash, random project names, and ignored pre-recovery attempts; `<key>.runner.log` captures runner output and may contain private provider content; `<key>.lock` serializes one process per key. With `--parallel-sequences`, output from concurrent sequences may interleave in `<key>.runner.log`. Never commit, publish, or share these files, and never edit them by hand.

## 3. Handling crashes, partial runs, and verification mismatches

- For the official v2 campaign, the panel runner stops dispatching on the first anomaly and never retries automatically. Games already in flight finish and pass the same acceptance gate; each valid one is appended to the accepted roster in panel order before the runner reports the error. Inspect the raw archive and the private runner log. A nonzero `run-bench.sh` exit is an anomaly even when the directory contains files; it may mean the runtime's freshness check failed. Do not rerun the game automatically: inspect it, then use `--adopt-orphan RUN_ID` only if the full verifier accepts the archived run. Do not manually rerun a partial sequence.
- A completed game may be captured even when the wrapper died before recording its run id. If that run verifies, adopt it explicitly with `--adopt-orphan RUN_ID`; this records the existing run without another model call. If the sequence's memory may be contaminated, its history volumes are gone, or the run does not verify, restart only that sequence with `--recover-sequence N`. Raw archives stay in place.
- A legitimate v2 outcome is `won`, `game_over`, `agent_exit`, or `step_budget`. A loss, a confirmed voluntary exit, or an exhausted budget is not a crash. Infrastructure failures (no run directory, auth or network failure, missing live capture, truncated events, zero usage) are anomalies.
- A verified win or loss is also legitimate when the only provider error is a later wrap-up request after pi received the final game result. The panel and publisher check this from ordered `transcript.raw_events`, not timestamps. The last server table action must match the last table tool call by name and arguments; its outer `tool_execution_start`, successful `tool_execution_end` with `details.ok: true`, and successful `toolResult` must form one chain by call ID and name. The terminal full or compact turn view must show no legal actions, the one failing assistant message must follow with no table call, no execution may follow the terminal result, and pi must end with `willRetry: false` and `aborted: false`. `classify_exit` must report a provider error with the transcript's reason. Hold the run when evidence is missing, contradictory, or incomplete, or when the ending is `agent_exit` or `step_budget`.
- pi 1.10.0 retries transient provider failures natively. The runtime sets `retry.enabled: true` and `retry.maxRetries: 30`, so a full exhaustion makes 31 requests and then exits 0 with a final `stopReason: error`; that is still a provider failure, not a voluntary stop. When the game is still alive, the harness may restart the same pi session on the same game instead of starting a new game. Verify the 31-request shape with a local stub provider; do not spend a paid call to test the retry path.
- A restart is allowed only after `pi_recovery` proves a safe boundary. Run it while the game server is still alive:
  ```bash
  .venv/bin/python -m balatro_bench.pi_recovery --run-dir "$RUN_DIR"
  ```
  `BALATRO_BENCH_RUN_TOKEN` must name the run. The command prints exactly one pi session UUID and exits 0 only when it is safe to continue; otherwise it prints a generic reason to stderr and exits nonzero, never provider text. On success restart pi with `--session "$SESSION_ID"` and the same working directory, so the model continues its own conversation and receives no new game.
- The recovery archive is `agent.log` for the first invocation, then contiguous `agent.resume-1.log` through `agent.resume-3.log`, each with an adjacent `.exit` file holding the process exit code. Three restarts (four segments) are the whole-game limit: a final archive may contain all three if the last segment stops voluntarily, but `pi_recovery` refuses to authorize a fourth process once three resumes are already present. A missing segment, a noncontiguous name, or a fourth resume log is an anomaly; never renumber or synthesize a segment.
- Any recovery artifact keeps the archive in recovery mode: a resume log, a leftover resume `.exit`, a transcript with `segments` or `session_id`, or more than one session header in `agent.log`. Deleting the resume logs cannot downgrade a damaged archive to a single segment; the missing log, orphan exit file, or concatenated stream is rejected. `agent_transcript` also refuses to overwrite recovery metadata when the segment logs are gone.
- `pi_recovery` checks all of the following from the live `events.jsonl` and the segment logs:
  - `events.jsonl` is a complete, contiguous stream that starts with the lifecycle start frame, carries the same run token, seed, deck, and stake, and has no result frame or terminal state.
  - Every segment starts with exactly one pi session header, and every header has the same session id, cwd, and timestamp.
  - Each segment ends at a safe boundary. A real provider error is accepted, including an explicit `auto_retry_end` failure with no assistant response. A process killed while waiting is accepted only for abnormal exits (SIGABRT, SIGKILL, SIGSEGV, SIGTERM) with no unresolved tool call, and only when the stream has no explicit `stop`, `length`, or `aborted` evidence. A voluntary stop, abort, cancellation, output-length stop, step budget, terminal game, pending tool call, unknown exit status, or contradictory evidence is rejected. A zero exit with only a session header is not enough to claim a provider failure.
  - The table calls in the segment logs match the completed actions in `events.jsonl` in order, with the same names and arguments, and the logs contain every completed game action exactly once.
- `agent_transcript --log agent.log --exit-code "$STATUS"` discovers the contiguous resume logs automatically. It preserves each segment and its exit code, writes the combined `raw_events`, and records `session_id` plus a `segments` list. Usage is summed once per model request and actions once per completed call; each invocation is collected in its own event order, a killed invocation's completed tool call is recovered from its `tool_result` or execution end, and a reused `toolCallId` in a later process is a different action. `--require-agent-exit` succeeds only when every earlier segment is recoverable and the final segment stops voluntarily in the same session.
- Recovered archives face the same gate as single-segment runs plus a second raw-archive check. `agent_exit.verify_run(directory, require_live=True)`, which `run_panel` and the v2 publisher call, re-reads the segment files and requires the transcript's `raw_events`, `session_id`, `segments`, usage, and tool calls to reproduce them exactly. The legacy publisher applies the same shared check before it builds records. Forged stitching, a missing segment, a fourth restart, a changed transcript, or a different session is rejected. Existing single-segment archives keep the original `classify_exit` behavior and the post-terminal wrap-up rule above; the recovery rule does not relax either.

- For legacy or non-panel runs, move withdrawn crash directories out of the selected range (or exclude them with `--since`, `--pattern`, or `--seeds`), rerun only the missing seeds in fresh directories, and verify one clean attempt per seed.
- New runs are verified while they play, so no offline step is required after the batch finishes. Run the backfill only for legacy runs recorded before live capture, or with `--force` to re-check a live run through the engine:

```bash
.venv/bin/python -m balatro_bench.replay --runs-dir runs --labels YOUR_LABEL --since YYYYMMDD
```

- A live-captured run short-circuits with `source: live-capture` in `replay-report.json` and writes no `events.enriched.jsonl`. A legacy matching run produces `events.enriched.jsonl` and becomes `replay_verified: true, scored: true`.
- If a legacy run diverges during replay (`mismatches` is non-empty), do not patch `events.enriched.jsonl` or force `scored: true`. Report the diverging `seq` and error from `replay-report.json`, and leave the run as `replay_verified: false, scored: false` (or fix the underlying replay bug and re-run `balatro_bench.replay`).

### Official v2 panel campaign

The official v2 campaign is four public keys, each playing five independent 20-game sequences, for 100 games per key and 400 in total. `tools/run_panel.py` locks the public panel, drives `run-bench.sh`, and records accepted runs. It does not call a model itself.

The public manifest includes the panel's seeds and model keys. Keep the original `panel.json` in `runs/`. The default `init` writes the four campaign keys, but `--models` accepts any safe public keys for other batches or experiments. The actual `MODEL` and `PROVIDER` come from the private environment per key. Each batch and key records a hash of that pair in `<key>.state.json`; changing either within the same batch halts before launch. A different batch may bind the same public alias to a different model.

Do not reuse v1 manifest seeds for v2. Create a new batch panel once:

```bash
export BATCH_ID=YOUR-BATCH-ID
export PANEL="runs/$BATCH_ID/panel.json"
.venv/bin/python tools/run_panel.py init --batch-id "$BATCH_ID"
```

For an experiment with a custom public key, use this alternative instead:

```bash
export BATCH_ID=pilot
export PANEL="runs/$BATCH_ID/panel.json"
.venv/bin/python tools/run_panel.py init --batch-id "$BATCH_ID" --models my-alias
```

`init` writes exactly `batch_id`, five arrays of 20 seeds, `models`, `pi_version: "1.10.0"`, `thinking: "max"`, and `max_steps: null`, once. Seeds are six-character uppercase game seeds, distinct across all 100, and excluded from published manifests and every other local panel. The panel never contains model IDs, providers, endpoints, or keys. Batch id `v1` is reserved, and a public key is rejected when its roster or state filename would collide with `panel.json` or another key's files (for example `panel` alone or `a` together with `a.state`).

For a private alias and private pi catalog, set the private environment before launch. The runner forwards `BALATRO_BENCH_PI_MODEL`, `BALATRO_BENCH_PI_PROVIDER`, and `BALATRO_BENCH_PI_THINKING=max` explicitly, so `CLIENT_CONFIG` cannot silently drop the model or thinking level:

```bash
export MODEL="provider/private-model"
export PROVIDER=my-provider
export CLIENT_CONFIG="$HOME/.config/balatro-bench/pi-lab"
.venv/bin/python tools/run_panel.py run --panel "$PANEL" --key my-alias --limit 1
```

Use the same `MODEL` and `PROVIDER` for every resume of that batch and key. A changed binding halts before any API call. Never print or commit the private model, provider, endpoint, key, or runner log.

Start every key with one live game:

```bash
.venv/bin/python tools/run_panel.py run --panel "$PANEL" --key deepseek-flash --limit 1
```

Inspect the accepted run before spending the budget. The runner has already applied the full gate, but verify the seed, live capture, and usage yourself:

```bash
RUN_ID=$(jq -r '.[0]' "runs/$BATCH_ID/deepseek-flash.json")
jq '{seed, ended, steps, tool_calls, invalid_tool_calls}' "runs/$RUN_ID/server-result.json"
jq -r '.usage | (.input + .output + .cacheRead + .cacheWrite)' "runs/$RUN_ID/transcript.json"
.venv/bin/python -m balatro_bench.agent_exit --run-dir "runs/$RUN_ID" --require-live
```

The seed must equal the first seed of sequence 1, usage must be greater than zero, and the agent-exit verifier must print `verified:`. Then resume without `--limit`:

```bash
.venv/bin/python tools/run_panel.py run --panel "$PANEL" --key deepseek-flash
```

`runs/$BATCH_ID/deepseek-flash.json` is a JSON array of accepted run directory basenames under `runs/`, in panel order. Plain resume skips accepted games. Run the other keys as separate processes, one per terminal; the per-key lock rejects a second process for the same key.

To use the machine for more than one of this key's sequences at once, add `--parallel-sequences N` (1 through 5, default 1):

```bash
.venv/bin/python tools/run_panel.py run --panel "$PANEL" --key deepseek-flash --parallel-sequences 3
```

The per-key lock and accepted roster are unchanged. Each sequence still has at most one game in flight, and a game is verified and written to the roster before that sequence starts its next one. `--limit` counts every game this invocation starts, including games still in flight, so `--limit 1` remains a one-game live check. When the budget allows, the runner starts the first N unfinished sequences together instead of taking the first N pending games from sequence 1. A later invocation may switch between serial and parallel modes; the roster stays in panel order. Before the first launch, the runner checks the history volumes of every pending sequence with accepted games and scans the next unrecorded slot of every pending sequence, so a lost volume or leftover attempt halts before any model call. More concurrent sequences mean more simultaneous provider requests and containers; confirm the provider's limits and host capacity first.

The runner passes `CLIENT=pi`, `HISTORY=1`, `THINKING=max`, `DECK=b_red`, `STAKE=1`, `WIKI=1`, `GUIDANCE=0`, `RESET_VOLUMES=0`, `LABEL=$BATCH_ID-$KEY`, `BALATRO_BENCH_PI_THINKING=max`, and an empty step budget to `run-bench.sh`. It passes the private `MODEL` and `PROVIDER` through as `BALATRO_BENCH_PI_MODEL` and `BALATRO_BENCH_PI_PROVIDER`, leaves the remaining private connection settings untouched, and captures runner output in the private `<key>.runner.log` instead of printing provider output. Each sequence gets a fresh random Compose project suffix, persisted in `<key>.state.json`; all 20 games reuse it, and the next sequence gets a new project. Volumes are never deleted.

The acceptance gate uses `runner.validate_server_result`, `publish.extract_usage`, and `balatro_bench.agent_exit.verify_run(directory, require_live=True)`. It requires a matching seed, deck, and stake; a supported ending; a verified live event stream with lifecycle start and result frames; a final state hash matching the result; successful table tool calls equal to `tool_calls - invalid_tool_calls`; non-zero usage; and `client: "pi"` in `transcript.json`. The verifier also checks zero-move `agent_exit` lifecycle streams and the embedded result. It does not assume `steps == tool_calls`. A loss, voluntary exit, or exhausted budget is a valid outcome. An agent error is accepted only when the shared verifier proves the post-terminal wrap-up case above; every other error still halts. Plain resume re-runs this same gate on every run already listed in `<key>.json` before any launch; a missing or tampered archive halts the resume.

If an anomaly leaves a completed, verified run without a recorded id, adopt it explicitly:

```bash
.venv/bin/python tools/run_panel.py run --panel "$PANEL" --key deepseek-flash --adopt-orphan RUN_ID
```

Adoption only accepts the next unaccepted game in that orphan's own sequence, verifies it and the private binding, checks that sequence's history volumes, and writes the accepted roster without a model call. It never skips an earlier seed in that sequence. To restart only a contaminated or otherwise unusable sequence:

```bash
.venv/bin/python tools/run_panel.py run --panel "$PANEL" --key deepseek-flash --recover-sequence 2
```

Recovery removes sequence 2's accepted ids from the roster, records the old run directories in the ignored state, rotates only sequence 2 to a fresh random Compose project, and reruns its 20 seeds. Other sequences and all raw run directories remain, even when `--parallel-sequences` is set; recovery never touches another sequence. It skips re-verification only for sequence 2's accepted records so a damaged record cannot block the explicit reset; every other accepted sequence is still verified before launch. Add `--limit 1` for another one-game live check, then resume without `--recover-sequence`. Pre-recovery attempts are ignored by later resumes; a new failed attempt after recovery still halts. Publication must select runs from the accepted `<key>.json` roster, not by label alone, because old and new attempts for the same seed remain under `runs/`.

The panel must live under the repository's `runs/<batch-id>/`; `run-bench.sh` writes only the repository `runs/`, so the runner refuses a mismatched run root before launch. Never run `docker compose down -v` and never set `RESET_VOLUMES=1` for an official sequence. Use a runtime with pi `1.10.0`, lifecycle start and result frames, `client: "pi"` in `transcript.json`, and `balatro_bench.agent_exit.verify_run(directory, require_live=True)`; the panel runner accepts nothing when that verifier is missing.

## 4. What goes into `results/v1/` vs. what stays private

Only `tools/publish_results.py` writes public data under `results/v1/`:

- Public v1 archive (committed): the root `results/v1/manifest.json`, `leaderboard.json`, `models/<key>.json`, and `runs/<run-id>.json`.
- Public v2 batch (committed): `results/v1/batches/<batch-id>/` with its own `manifest.json`, `leaderboard.json`, `models/<key>.json`, and `runs/<run-id>.json`. Each batch is independent; a complete entry has 100 runs, while a provisional entry publishes a partial prefix in panel order and carries `provisional: true`. Each run record is capped at `512 KB`.
- Private (never committed): `runs/`, including `runs/<batch-id>/panel.json` and the accepted-run rosters; `workspace/`, `compose.log`, `agent-sessions.sqlite`, `transcript.json`, `raw_events.jsonl`, agent notes, raw reasoning text, API keys, private gateway hostnames, temporary live `MODEL`/`PROVIDER` invocation IDs, and `balatro-bench export` files.
- Token accounting invariant: total tokens equal `input + output + cache_read + cache_write`. `input` excludes cached tokens and `reasoning` is already included in `output`.

A v2 batch never merges into the root, and a v2 publish never rewrites the v1 archive. The default `--panel` publisher refuses an existing batch directory instead of overwriting it. Withdrawn attempts stay in `runs/`; they are preserved but ignored unless a roster names them.

## 5. Publishing a new batch

Create a clean data branch from the latest `origin/main` so the batch commit contains only published JSON:

```bash
git fetch origin
git checkout -B data/YYYY-MM-DD-batch origin/main
```

### 5.1 Official v2 batch

Use the existing `runs/ID/panel.json` and its sibling accepted-run rosters from the run workflow. `panel.models` is a JSON array of public leaderboard keys; the run workflow's `init --models` takes those keys as one comma-separated argument. These are leaderboard keys, not the temporary live `MODEL`/`PROVIDER` settings used during play. Public keys may be outside the built-in catalog. Do not initialize a new panel or launch games during publication.

The default `--panel` invocation is unchanged and remains strict: it requires all 100 accepted runs for every model and never publishes a partial batch. Provisional publication uses the append workflow below and requires an explicit opt-in; it is allowed only at the fixed checkpoints after the first 20, 40, 60, or 80 games from sequence 1 (`S1`) in the batch's locked panel order. The published runs must be an exact prefix with no gaps or partial sequence. Provisional model records and leaderboard entries carry `provisional: true` and rank officially in the overall leaderboard with an asterisk. At 100 games the field and asterisk are removed. When comparing models on matched seeds, paired per-sequence results use only sequences both models have published.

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

#### Appending a provisional entry

To publish or extend a provisional entry in an existing batch, use a single-model source panel whose private panel ID may differ from the target batch ID, but whose seeds, sequence order, and protocol match the published batch exactly:

```bash
.venv/bin/python tools/publish_results.py \
  --panel runs/SOURCE/panel.json \
  --append-to results/v1/batches/TARGET \
  --append-key my-model \
  --out runs/staging/results/v1/batches/TARGET \
  --source-commit "${TESTED_SHA:?}" \
  --model-meta runs/SOURCE/model-meta.json
```

`--runs-dir` defaults to `runs`; `--model-meta` is optional when the catalog supplies the key, and `--append-key` is the entry's independent public key. Use the same `--source-commit` as the existing batch. The run count comes from the source accepted roster. Re-appending the same provisional `--append-key` must retain the published prefix and strictly increase the count; at 100 runs the entry becomes complete automatically. `generated_at` is updated, and `--out` must be a fresh empty path ending in `results/v1/batches/TARGET`; the existing batch is never overwritten. Inspect the staged copy, copy its generated files back into the working-tree batch directory, run the validation block below, and commit only `results/v1/batches/TARGET/`.

The publisher validates before writing and fails on any of these conditions:

- the panel does not contain five ordered blocks of 20 distinct seeds;
- any roster is missing, unsafe, duplicated, or does not contain exactly 100 accepted runs in panel order, or at an explicit provisional checkpoint is not exactly the completed prefix;
- a run label or seed does not match its model and panel slot;
- a run lacks a complete authoritative event stream, or `replay_verified` and `scored` are not both true;
- token usage is missing or zero, the deck is not `b_red`, the stake is not `1`, or the client is not `pi`;
- an ending is not `won`, `game_over`, `agent_exit`, or `step_budget`;
- a transcript error is not the verified post-terminal wrap-up case in §3;
- a claimed win lacks a consistent terminal phase across the result, last action, and final lifecycle frame.

A complete model publishes 100 of 100 runs and omits `provisional`. A provisional model publishes its completed prefix and carries `provisional: true`. Its score is the full-precision mean of the published runs, with no scaling to 100 games. `agent_exit` and `step_budget` are accepted endings and score the verified progress reached; they are not skipped. Only an engine-confirmed win sets `outcome.won`. For older Jackdaw 1.3.0 runs, the [v2 publisher](data-format.md) resolves premature win flags from the recorded terminal phase. Do not edit or rerun those games.

Seeds must be fresh: the runner excludes seeds from the v1 root and other local panels, and the validator rejects a seed that already appears in the root or another published batch. Raw attempts not named in a roster are preserved in `runs/` and ignored, not rejected.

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
