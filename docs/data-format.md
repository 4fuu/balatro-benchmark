# Public data format

`results/v1/` is the public, committed view of the benchmark. It holds the archived v1 bundle at its root and each official v2 batch in a complete, self-contained bundle under `results/v1/batches/<batch-id>/`. Both use the same filenames and schema-version strings; the `standard` field says which scoring standard applies.

Raw material stays in `runs/`, which is local and gitignored.

## Private and public boundaries

| Path | Visibility | Contents |
|---|---|---|
| `runs/` | Private, gitignored | Raw engine result and event logs, `compose.log`, `agent-sessions.sqlite`, the agent's `workspace/`, exported `raw_events.jsonl`, panel files, and failed or withdrawn attempts. |
| `results/v1/` (root) | Public, committed | The archived v1 manifest, leaderboard, per-model records, and per-run records. |
| `results/v1/batches/<batch-id>/` | Public, committed | One complete v2 batch with its own manifest, leaderboard, per-model records, and per-run records. |

Exports produced by `balatro-bench export` inherit the visibility of `runs/`. They contain the client's own event stream, the agent's notes, and verbatim final text; never commit them.

## Bundle layout

```text
results/v1/
  manifest.json              # archived v1
  leaderboard.json
  models/<key>.json
  runs/<run-id>.json
  batches/<batch-id>/
    manifest.json            # one complete v2 batch
    leaderboard.json
    models/<key>.json
    runs/<run-id>.json
```

A v2 batch never inherits models or runs from the root or from another batch. The root is never merged into a v2 batch, and publishing a v2 batch never rewrites the root.

## `manifest.json`

Both standards share these fields:

```text
schema_version   "balatro-bench/results/v1"
standard         "v1" or "v2"
standard_name    the matching scoring standard name
generated_at     UTC timestamp
source_commit    commit that produced the bundle
seeds[]          the seed panel
deck             deck key
stake            stake number
client           client adapter
clients[]        client adapters represented in the bundle
groups           group definitions
axes             axis definitions
batches[]        published batches and their model labels
```

### Legacy v1 manifest

The root manifest declares `standard: "v1"`. It keeps the 3 groups and all 9 axis definitions with weights:

```text
outcome   0.56   depth 0.26, win 0.16, scaling 0.08, level_growth 0.06
strategy  0.32   boss_adapt 0.13, build_iq 0.13, economy 0.06
execution 0.12   clear_eff 0.08, validity 0.04
```

`batches[]` grows as model batches are merged. Each entry carries `id`, `generated_at`, `source_commit`, `models`, `runs`, `runs_total`, and `runs_scored`. See [Scoring Standard v1](scoring-v1.md).

### v2 batch manifest

A v2 batch declares `standard: "v2"` and `standard_name: "Balatro Benchmark Scoring Standard v2"`. It keeps the shared fields and adds:

```text
sequences       5 ordered arrays of 20 distinct seeds
seeds           the 100 seeds flattened from sequences in panel order
history         true
pi_version      "1.10.0"
thinking        "max"
max_steps       null
```

The protocol is fixed: `deck` is `b_red`, `stake` is `1`, `client` is `pi`, and `clients` is `["pi"]`. `source_commit` is the commit actually tested, not the later data-only commit. `groups` and `axes` are empty objects. `batches[]` contains exactly one entry, with the same `id`, `generated_at`, `source_commit`, `models`, `runs`, `runs_total`, and `runs_scored` fields as v1. The directory name, panel `batch_id`, and this entry's `id` must match. See [Scoring Standard v2](scoring.md).

## `leaderboard.json`

Both standards use `schema_version: "balatro-bench/leaderboard/v1"` and sort `models[]` by descending composite score:

```text
key, name, provider, model_id
score, group_scores
diagnostics        # v2 only
runs_total, runs_scored, wins, win_rate
mean_ante, max_ante, worst_depth
best_hand, best_hand_type, invalid_rate
usage.input, usage.output, usage.reasoning, usage.cache_read, usage.total
wall_time_seconds
```

A v1 leaderboard declares `standard: "v1"` at the top level and fills each entry's `group_scores` with the 3 group contributions.

A v2 leaderboard declares `standard: "v2"`, sets each entry's `group_scores` to `{}`, and adds the `diagnostics` object described below. Each entry's `score` and diagnostics are the same values as the matching model record. An official v2 entry has `runs_total` and `runs_scored` equal to 100.

## `models/<key>.json`

Both standards use `schema_version: "balatro-bench/model/v1"` and share:

```text
schema_version, standard
key, name, provider, model_id
score
group_scores
axes_mean
diagnostics        # v2 only
radar              # all 6 radar values
runs_total, runs_scored, wins, win_rate
mean_ante, max_ante, worst_depth
best_hand, best_hand_type, invalid_rate
usage
wall_time_seconds
skipped[]          # replay_verified: false, scored: false
runs[]             # per-run summaries
learning           # cross-run diagnostic
batch_ids[]
```

A v1 record declares `standard: "v1"`, fills `group_scores` with the 3 group contributions and `axes_mean` with all 9 axes, and sorts `runs[]` chronologically by `run_id`. `skipped[]` lists selected runs that failed verification.

A v2 record declares `standard: "v2"`, sets `group_scores` and `axes_mean` to `{}`, keeps `radar`, and adds `diagnostics`. `skipped[]` is empty. `runs[]` contains exactly 100 entries in panel order, with no repeats or omissions.

For v2, `mean_ante` averages `min(max_ante, 8)` and `win_rate` is `wins / 100`; both use raw outcomes rather than rounded scores. Published scores are rounded half-up to one decimal only at display time, and model and leaderboard aggregates are computed from unrounded run scores.

## `learning`

`learning` describes how a model performed as its sequential series progressed:

```text
scored_count   number of scored runs
early_mean     mean of the early half, rounded to 1 decimal
late_mean      mean of the late half, rounded to 1 decimal
delta          late_mean - early_mean, rounded to 1 decimal
run_scores[]   {run_id, seed, score, max_ante, won} in panel order for v2
```

A v1 record uses scored runs sorted by `run_id` and `scored_count` may be less than the panel size. With one scored run, both means equal that score and `delta` is `0.0`; with none, all three values are `0.0` and `run_scores` is empty.

A complete v2 record has `scored_count: 100`. The early half is the first 50 runs and the late half is the last 50 in panel order. The means and `delta` come from unrounded run scores; `run_scores[].score` is the one-decimal display value. `model.runs` and `learning.run_scores` therefore preserve the same order in which the panel was played. A positive `delta` means later runs scored higher after notes accumulated; a negative `delta` means they scored lower.

## `runs/<run-id>.json`

Both standards use `schema_version: "balatro-bench/run/v1"` and the same sanitized shape, capped at `512 KB`:

```text
run_id, model_key, seed
standard
scored, replay_verified

outcome.won, outcome.ending, outcome.max_ante, outcome.depth
outcome.rounds_played, outcome.best_hand, outcome.best_hand_type
outcome.dollars, outcome.tool_calls, outcome.invalid_tool_calls
outcome.wall_time_seconds

usage.input, usage.output, usage.reasoning, usage.cache_read, usage.total

score              # null when not scored
axes               # null in v2; all 9 axes in v1 when scored

final_board.jokers, final_board.hand_levels
final_board.vouchers, final_board.dollars

build_changes[]
tool_counts{}

timeline[].seq, timeline[].name, timeline[].ok
timeline[].ante, timeline[].round, timeline[].phase
timeline[].dollars, timeline[].score_total, timeline[].hand_type
```

In a v2 batch, every run is `replay_verified: true` and `scored: true`, and `axes` is `null`. `score` is `100 * (B / 8) ** (4 / 3)`, rounded half-up to one decimal, where `B = 8` for an engine-confirmed win and otherwise `B = min(7, max(0, max_ante - 1))`. `outcome.won` is true only for an engine-confirmed win. Accepted endings are `won`, `game_over`, `agent_exit`, and `step_budget`; a verified voluntary exit or exhausted budget scores the progress reached rather than being discarded. A missing or incomplete authoritative event stream is a verification failure, not a zero.

`timeline` is a compact ordered view of tool calls, not the raw event stream. Live-captured runs, and legacy runs enriched by replay, may add these optional fields to any timeline event:

```text
blind_key, blind_name, blind_target   blind identity and chip target
round_chips                           chips accumulated in the current round
score_chips, score_mult               the recorded score breakdown
played[]                              compact labels of the cards played
hand[]                                compact hand cards: r, s, e, ed, sl, d, f
jokers[], consumables[]               compact {k, n, ed} entries
shop{cards[], boosters[], vouchers[]} shop offers as {k, n, cost, ed}
tags[]                                acquired tag names
```

`hand[]` uses `r` rank, `s` suit, `e` enhancement key, `ed` edition, `sl` seal, `d` debuffed, and `f` face down. Unknown ranks or suits are published as `?`.

## v2 diagnostics

Every v2 model record and leaderboard entry carries:

```text
reach_counts[]       8 integer counts for reaching Ante 1 through Ante 8
final_boss_count     runs that successfully selected an Ante 8 Boss Blind
early_failure_rate   non-wins ending in Ante 1 or 2, divided by all planned runs
late_conversion      wins divided by runs reaching Ante 7, or null
floor_score          mean of the lowest fractional fifth of run scores
sequence_scores[]    one mean per 20-game sequence
history_scores[]     pooled means by 5-game block position across sequences
```

A run counts toward `reach_counts[N - 1]` when it won or its `max_ante` is at least `N`; a win reaches all 8 entries. `final_boss_count` counts distinct runs with a successful Ante 8 Boss Blind selection and excludes small and big blinds. `late_conversion` uses `reach_counts[6]` as its denominator and is `null` when that count is zero; report the win count and denominator alongside it. `floor_score` sums the lowest `floor(0.2 * N)` scores plus the fractional part of the next score, then divides by `0.2 * N`.

`score`, `floor_score`, `sequence_scores`, and `history_scores` are rounded half-up to one decimal. `early_failure_rate` and `late_conversion` keep four decimal places. All diagnostics are computed from unrounded run scores and are reported next to the score, never folded into it.

## What must never be published

The publisher takes only whitelisted fields from a run. It excludes:

- raw events, agent notes, `compose.log`, and workspace contents;
- final agent text and reasoning;
- SQLite databases, their paths, and their blobs;
- API keys, gateway URLs, and other private infrastructure;
- panel files, accepted-run rosters, and failed, partial, or withdrawn attempts.

`tools/validate_results.py` rejects forbidden keys such as `raw_events`, `notes`, and `compose_log`, private gateway hostnames, API-key-looking strings, and any run record larger than `512 KB`. It also requires consistent scores, diagnostics, panel order, and a consistent `learning` block on every model record. Publication is data minimization, not a copy of the run directory.

## Publishing a new batch

Only `tools/publish_results.py` writes public data. It makes no model calls.

### Official v2 batch

The panel runner writes the private panel and one accepted-run roster per model:

```text
runs/<batch-id>/panel.json
runs/<batch-id>/<model-key>.json
```

Create the panel and run one model's sequences with:

```bash
tools/run_panel.py init --batch-id ID
tools/run_panel.py run --panel runs/ID/panel.json --key KEY
```

`panel.json` has exactly this shape:

```json
{
  "batch_id": "ID",
  "sequences": [
    ["20 distinct 6-character uppercase seeds"],
    ["20 distinct 6-character uppercase seeds"],
    ["20 distinct 6-character uppercase seeds"],
    ["20 distinct 6-character uppercase seeds"],
    ["20 distinct 6-character uppercase seeds"]
  ],
  "models": ["KEY", "..."],
  "pi_version": "1.10.0",
  "thinking": "max",
  "max_steps": null
}
```

Each sibling `<KEY>.json` is an ordered JSON array of the 100 accepted run-directory basenames under `runs/`, in panel order. The publisher reads those rosters and never globs arbitrary local runs.

```bash
.venv/bin/python tools/publish_results.py \
  --panel runs/ID/panel.json \
  --source-commit "$(git rev-parse <actual-tested-commit>)" \
  --out results/v1/batches/ID
```

`--panel` selects the v2 publisher. `--runs-dir` defaults to `runs`, and `--out` defaults to `results/v1/batches/ID`. The output directory must be empty or absent. There is no merge mode for a panel, and an existing v2 batch or the v1 root is never overwritten.

Before writing, the publisher fails unless every model has exactly 100 accepted runs in panel order, each run's label and seed match its slot, the authoritative event stream verifies every successful game action, token usage is positive, the deck, stake, and client match the v2 protocol, and every ending is `won`, `game_over`, `agent_exit`, or `step_budget`. It also rejects duplicate seeds, duplicate run IDs, and runs not named in the rosters.

Then validate the root and every batch, review the diff, and commit the batch directory:

```bash
.venv/bin/python tools/validate_results.py --require-data
git status --short
git diff --stat results/v1/
```

`tools/validate_results.py --require-data` checks the v1 root and every `results/v1/batches/<batch-id>/` bundle by default. Pass `--results-dir` to check one staging directory.

### Legacy v1 root

The root keeps the v1 merge workflow:

```bash
# 1. Backfill legacy runs only. Live-captured runs are already scoreable.
.venv/bin/python -m balatro_bench.replay --runs-dir runs --labels YOUR_MODEL --since YYYYMMDD

# 2. Publish a sanitized v1 batch. --merge keeps previously published models.
.venv/bin/python tools/publish_results.py --runs-dir runs --labels YOUR_MODEL \
  --model-meta path/to/model-meta.json --batch-id YYYY-MM \
  --out results/v1 --merge

# 3. Validate schema, references, scores, and the privacy boundary.
.venv/bin/python tools/validate_results.py --require-data
```

1. Finish every seed in the v1 panel before publishing. Do not publish partial series or attempts you intend to withdraw.
2. New runs are verified during play. For legacy runs, replay the selected labels; a run with neither a complete live snapshot set nor `events.enriched.jsonl` is recorded as `replay_verified: false` and `scored: false`. Investigate a divergence and withdraw the run rather than publishing it.
3. Provide model metadata with `--model-meta`: a JSON mapping from run label to optional `key` (to alias a series-prefixed label onto a canonical model key) plus `name`, `provider`, and `model_id`.
4. Use `--merge` for every v1 batch after the first. It adds or updates one model without dropping other models.
5. Run the validator. `--require-data` makes missing data an error; without it, a missing root manifest passes with a message.
6. Review `git diff results/v1/` and commit the changed JSON files. Never edit a public record by hand; rerun the publisher instead.

CI runs the validator when `tools/validate_results.py` is present, so a broken bundle or a privacy leak fails the branch before merge.

## Reproducing a score

For a v2 batch, check out `source_commit` from the batch manifest, replay the 5 ordered sequences of 20 seeds with the recorded history policy and the fixed deck, stake, client, and thinking level, then publish with the same panel and rosters. Scores are comparable only within one batch; use a fixed reference model to compare across batches.

For a v1 root record, check out `source_commit` from the root manifest and replay its seed panel with the recorded deck, stake, client, and prompt. See [Scoring Standard v1](scoring-v1.md).
