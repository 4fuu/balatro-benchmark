# Public data format

`results/v1/` is the public, committed view of the benchmark. The root is the archived v1 bundle; each v2 batch is a self-contained bundle under `results/v1/batches/<batch-id>/`. A complete v2 batch has 100 published games per model; a provisional batch may contain entries at the fixed 20, 40, 60, or 80-game prefix of the locked panel order. Both standards use the same filenames and schema-version strings, and `standard` selects the scoring standard.

Raw material stays in `runs/`, which is local and gitignored.

## Private and public boundaries

| Path | Visibility | Contents |
|---|---|---|
| `runs/` | Private, gitignored | Raw engine results and events, panels and accepted-run rosters, `compose.log`, `agent-sessions.sqlite`, the agent's `workspace/`, exports, and failed or withdrawn attempts. |
| `results/v1/` (root) | Public, committed | The archived v1 manifest, leaderboard, per-model records, and per-run records. |
| `results/v1/batches/<batch-id>/` | Public, committed | One v2 batch with its own manifest, leaderboard, per-model records, and per-run records; entries may be complete or provisional. |

Exports produced by `balatro-bench export` inherit the visibility of `runs/`. They contain the client's own event stream, the agent's notes, and verbatim final text; never commit them.

## Bundle layout

```text
results/v1/
  manifest.json              # archived v1
  leaderboard.json
  models/<key>.json
  runs/<run-id>.json
  batches/<batch-id>/
    manifest.json            # one v2 batch
    leaderboard.json
    models/<key>.json
    runs/<run-id>.json
```

A v2 batch never inherits models or runs from the root or another batch. Publishing a v2 batch never rewrites the root.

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

`batches[]` grows as v1 model batches are merged. Each entry carries `id`, `generated_at`, `source_commit`, `models`, `runs`, `runs_total`, and `runs_scored`. See [Scoring Standard v1](scoring-v1.md).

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

The protocol is fixed: `deck` is `b_red`, `stake` is `1`, `client` is `pi`, and `clients` is `["pi"]`. `source_commit` is the commit actually tested, not the later data-only commit. `groups` and `axes` are empty objects. `batches[]` contains exactly one entry with the same `id`, `generated_at`, `source_commit`, `models`, `runs`, `runs_total`, and `runs_scored` fields as v1. In a v2 batch, `runs` and the run counts cover the published runs, including a provisional prefix. For a new batch, the directory name, panel `batch_id`, and this entry's `id` must match. When appending with `--append-to`, the target directory and `id` keep the existing batch id; the source single-model panel's private `batch_id` may differ, but its seeds, sequence order, and protocol must match the published batch. See [Scoring Standard v2](scoring.md).

`panel.models` is a JSON array of public leaderboard keys; the run workflow's `init --models` takes those keys as one comma-separated argument. The keys are not the temporary live `MODEL`/`PROVIDER` settings, and they may be outside the built-in catalog. Publication requires `--model-meta` to supply `name`, `provider`, and `model_id` for every unknown key; catalog keys inherit defaults. Temporary invocation IDs and gateway configuration are private and never published.

## `leaderboard.json`

Both standards use `schema_version: "balatro-bench/leaderboard/v1"` and sort `models[]` by descending composite score:

```text
key, name, provider, model_id
score, group_scores
diagnostics        # v2 only
provisional        # v2 only; true on an incomplete entry, omitted at 100 runs
runs_total, runs_scored, wins, win_rate
mean_ante, max_ante, worst_depth
best_hand, best_hand_type, invalid_rate
usage.input, usage.output, usage.reasoning
usage.cache_read, usage.cache_write, usage.total
wall_time_seconds
```

A v1 leaderboard declares `standard: "v1"` at the top level and fills each entry's `group_scores` with the 3 group contributions.

A v2 leaderboard declares `standard: "v2"`, sets each entry's `group_scores` to `{}`, and adds the `diagnostics` object described below. Each entry's `score` and diagnostics match the model record. A complete v2 entry has `runs_total` and `runs_scored` equal to 100 and omits `provisional`. A provisional v2 entry carries `provisional: true`, has `runs_total` and `runs_scored` equal to its published prefix length, and ranks in the same overall leaderboard with an asterisk on its displayed score.

`usage.total` is `input + output + cache_read + cache_write`; `input` excludes cached tokens and `reasoning` is already inside `output`.

## `models/<key>.json`

Both standards use `schema_version: "balatro-bench/model/v1"` and share:

```text
schema_version, standard
key, name, provider, model_id
score
group_scores
axes_mean
diagnostics        # v2 only
provisional        # v2 only; true on an incomplete record, omitted at 100 runs
radar              # all 6 radar values
runs_total, runs_scored, wins, win_rate
mean_ante, max_ante, worst_depth
best_hand, best_hand_type, invalid_rate
usage              # input, output, reasoning, cache_read, cache_write, total
wall_time_seconds
skipped[]          # replay_verified: false, scored: false
runs[]             # per-run summaries
learning           # ordering diagnostic; see below
batch_ids[]
```

A v1 record declares `standard: "v1"`, fills `group_scores` with the 3 group contributions and `axes_mean` with all 9 axes, and sorts `runs[]` chronologically by `run_id`. `skipped[]` lists selected runs that failed verification.

A v2 record declares `standard: "v2"`, sets `group_scores` and `axes_mean` to `{}`, keeps `radar`, and adds `diagnostics`. `skipped[]` is empty. A complete v2 record omits `provisional` and contains exactly 100 entries in `runs[]` in panel order, with no repeats or omissions. A provisional v2 record carries `provisional: true` and contains exactly its published prefix in panel order. Its score and aggregates use only those published runs, with no scaling to 100 games.

For v2, `mean_ante` averages 8 for each win and `min(max_ante, 8)` for each other outcome. The win rate is `wins / runs_scored`. Model and leaderboard aggregates use unrounded run scores. Published scores use half-up rounding to one decimal.

## `learning`

`learning` summarizes the order of a model's scored runs. It is descriptive; do not read `delta` as a learning effect.

```text
scored_count   number of scored runs
early_mean     mean of the early half, rounded to 1 decimal
late_mean      mean of the late half, rounded to 1 decimal
delta          late_mean - early_mean, rounded to 1 decimal
run_scores[]   {run_id, seed, score, max_ante, won}
```

A v1 record uses scored runs sorted by `run_id`, and `scored_count` may be less than the panel size. With one scored run, both means equal that score and `delta` is `0.0`; with none, all three values are `0.0` and `run_scores` is empty.

A complete v2 record has `scored_count: 100`, with the first 50 runs in panel order on the early side and the last 50 on the late side. A provisional v2 record uses its published runs in panel order and splits that prefix into its early and late halves. The means and `delta` come from unrounded run scores; `run_scores[].score` is the one-decimal display value. A v2 panel resets workspace and sessions every 20 games, so a later-half difference mixes sequence boundaries and is not evidence of learning. Use `diagnostics.history_scores` for the pooled five-game position curve across published sequences.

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

usage.input, usage.output, usage.reasoning
usage.cache_read, usage.cache_write, usage.total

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

In a v2 batch, every run is `replay_verified: true` and `scored: true`, and `axes` is `null`. `score` is `100 * (B / 8) ** (4 / 3)`, rounded half-up to one decimal, where `B = 8` for an engine-confirmed win and otherwise `B = min(7, max(0, max_ante - 1))`. `outcome.won` is true only for an engine-confirmed win. Accepted endings are `won`, `game_over`, `agent_exit`, and `step_budget`; a verified voluntary exit or exhausted budget scores the progress reached. A missing or incomplete authoritative event stream is a verification failure, not a zero.

Jackdaw 1.3.0 sets its win flag before checking for a loss on the Ante 8 boss. For each claimed win, the v2 publisher checks the verified result against the final action and lifecycle result, including their replay phases when present. A consistent `game_over` overrides the flag: the publisher uses `ending=game_over` and `won=false` for all scores and summaries without changing the raw files. A consistent `round_eval` or `won` preserves the win. Missing state phases, conflicting phases, or an unexpected winning phase block publication.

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
sequence_scores[]    one mean per published 20-game sequence
history_scores[]     pooled means by 5-game block position across published sequences
```

A run counts toward `reach_counts[N - 1]` when it won or its `max_ante` is at least `N`; a win reaches all 8 entries. `final_boss_count` counts distinct runs with a successful Ante 8 Boss Blind selection and excludes small and big blinds. `late_conversion` uses `reach_counts[6]` as its denominator and is `null` when that count is zero; report the win count and denominator alongside it. `floor_score` sums the lowest `floor(0.2 * N)` scores plus the fractional part of the next score, then divides by `0.2 * N`. For a provisional entry, rates that divide by planned runs use the published run count instead, `N` is the published run count, `sequence_scores` covers only published sequences, and `history_scores` pools only published sequences.

`score`, `floor_score`, `sequence_scores`, and `history_scores` are rounded half-up to one decimal. `early_failure_rate` and `late_conversion` keep four decimal places. All diagnostics are computed from unrounded run scores and are reported next to the score, never folded into it. `history_scores` is the within-sequence change measure; do not infer learning from a later-half difference in `learning`.

## What must never be published

The publisher takes only whitelisted fields from a run. It excludes:

- raw events, agent notes, `compose.log`, and workspace contents;
- final agent text and reasoning;
- SQLite databases, their paths, and their blobs;
- API keys, gateway URLs, temporary live `MODEL`/`PROVIDER` invocation IDs, and other private infrastructure;
- panels, accepted-run rosters, and failed or withdrawn attempts.

`tools/validate_results.py` rejects forbidden keys such as `raw_events`, `notes`, and `compose_log`, private gateway hostnames, API-key-looking strings, and any run record larger than `512 KB`. It also requires consistent scores, diagnostics, panel order, and a consistent `learning` block on every model record.

## Publishing overview

Only `tools/publish_results.py` writes public data, and it makes no model calls. A default v2 `--panel` run is unchanged and requires a complete 100-game roster for every model; it writes one complete batch under `results/v1/batches/<batch-id>/` from the panel and its sibling accepted-run rosters. It never merges into the root or overwrites an existing batch. Provisional publication uses `--append-to` on an existing batch and is allowed only for the exact published prefix from S1 in the batch's locked panel order, with no gaps or partial sequences. Provisional model records and leaderboard entries carry `provisional: true` and rank with an asterisk; the field and asterisk are omitted at 100 runs. When models are compared on matched seeds, paired per-sequence results use only sequences both models have published. Raw attempts not listed in the rosters are preserved under `runs/` but ignored, not rejected.

`tools/validate_results.py --require-data` checks the v1 root and every v2 batch by default. See the [Model benchmark & data guide](model-benchmark-guide.md) for panel operations, publication, validation, and re-export.

## Reproducing v2 scores

Score a published batch offline from its sanitized run records:

```bash
.venv/bin/python tools/score.py --results-dir results/v1/batches/ID
```

The scorer reads `runs/*.json`, applies the v2 formula, and reports each model's score and diagnostics. It makes no model or engine calls. `--standard v2` is the default; `--out path.json` saves the summary. For the archived v1 standard, see [Scoring Standard v1](scoring-v1.md).
