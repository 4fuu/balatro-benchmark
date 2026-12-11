# Public data format

`results/v1/` is the public, committed view of the benchmark. Everything needed
to audit a score is derived from the authoritative server record and sanitized
before publication. Raw run material stays in `runs/`, which is local and
gitignored.

## Private and public boundaries

| Path | Visibility | Contents |
|---|---|---|
| `runs/` | Private, gitignored | Raw engine result and event logs, `compose.log`, `agent-sessions.sqlite`, the agent's `workspace/`, exported `raw_events.jsonl`, and failed or withdrawn attempts. |
| `results/v1/` | Public, committed | Sanitized manifest, leaderboard, per-model records, and per-run records. |

Exports produced by `balatro-bench export` inherit the visibility of `runs/`.
They contain the client's own event stream, the agent's notes, and verbatim final
text; never commit them.

## Bundle layout

```text
results/v1/
  manifest.json
  leaderboard.json
  models/<key>.json
  runs/<run-id>.json
```

### `manifest.json`

Pins what the bundle contains and how it was scored:

```text
schema_version   "balatro-bench/results/v1"
standard         "v1"
generated_at     UTC timestamp
source_commit    repository commit that produced the batch
seeds[]          the seed panel
deck             deck key
stake            stake number
client           client adapter
groups/axes      group and axis definitions with weights
batches[]        published batches and their model labels
```

### `leaderboard.json`

```text
schema_version   "balatro-bench/leaderboard/v1"
standard         "v1"
generated_at     UTC timestamp
models[]         entries sorted by descending composite score
```

Each leaderboard entry contains:

```text
key, name, provider, model_id
score, group_scores
runs_total, runs_scored, wins, win_rate
mean_ante, max_ante, worst_depth
best_hand, best_hand_type, invalid_rate
usage.input, usage.output, usage.reasoning, usage.cache_read, usage.total
wall_time_seconds
```

### `models/<key>.json`

The full record for one model:

```text
metadata
score
group_scores
axes_mean          # all 10 axes
radar              # all 6 radar values
aggregate stats
usage
skipped[]          # replay_verified: false, scored: false
runs[]             # per-run summaries
```

### `runs/<run-id>.json`

One sanitized run, capped at `512 KB`:

```text
run_id, model_key, seed
scored, replay_verified

outcome.won, outcome.ending, outcome.max_ante, outcome.depth
outcome.rounds_played, outcome.best_hand, outcome.best_hand_type
outcome.dollars, outcome.tool_calls, outcome.invalid_tool_calls
outcome.wall_time_seconds

usage.input, usage.output, usage.reasoning, usage.cache_read, usage.total

score              # null when not scored
axes               # null when not scored

final_board.jokers, final_board.hand_levels
final_board.vouchers, final_board.dollars

build_changes[]
tool_counts{}

timeline[].seq, timeline[].name, timeline[].ok
timeline[].ante, timeline[].round, timeline[].phase
timeline[].dollars, timeline[].score_total, timeline[].hand_type
```

`timeline` is a compact ordered view of tool calls, not the raw event stream.

## What must never be published

The publisher takes only whitelisted fields from a run. It excludes:

- raw events, agent notes, `compose.log`, and workspace contents;
- final agent text and reasoning;
- SQLite databases, their paths, and their blobs;
- API keys, gateway URLs, and other private infrastructure;
- failed, partial, or withdrawn attempts.

`tools/validate_results.py` rejects forbidden keys such as `raw_events`, `notes`,
and `compose_log`, private gateway hostnames, API-key-looking strings, and any
run record larger than `512 KB`. Publication is data minimization, not a copy of
the run directory.

## Publishing a new model batch

The workflow is replay, merge, then validate.

```bash
# 1. Verify every run offline. Only a full hash match is scoreable.
.venv/bin/python -m balatro_bench.replay --runs-dir runs --labels YOUR_MODEL --since YYYYMMDD

# 2. Publish a sanitized batch. --merge keeps previously published models.
.venv/bin/python tools/publish_results.py --runs-dir runs --labels YOUR_MODEL \
  --model-meta path/to/model-meta.json --batch-id YYYY-MM \
  --out results/v1 --merge

# 3. Validate schema, references, scores, and the privacy boundary.
.venv/bin/python tools/validate_results.py
```

1. Finish every seed in the panel before publishing. Do not publish partial
   series or attempts you intend to withdraw.
2. Replay the selected labels. A run without `events.enriched.jsonl` is recorded
   as `replay_verified: false` and `scored: false`; investigate a divergence and
   withdraw the run rather than publishing it.
3. Provide model metadata with `--model-meta`: a JSON mapping from run label to
   `name`, `provider`, and `model_id`. Known labels may come from the built-in
   catalog.
4. Use `--merge` for every batch after the first. It adds or updates this model
   without dropping other models, so the leaderboard covers the whole public
   history.
5. Run the validator. A missing `results/v1/manifest.json` passes by default
   with a message; `--allow-empty` states that intent explicitly, and
   `--require-data` makes missing data an error.
6. Review `git diff results/v1/` and commit the changed JSON files. Never edit a
   public record by hand; rerun the publisher instead.

CI runs the validator when `tools/validate_results.py` is present, so a broken
bundle or a privacy leak fails the branch before merge.

## Reproducing a score

Check out `source_commit` from `manifest.json`, use the recorded seed panel, deck,
stake, client, and prompt, then replay and publish the same model. Scores are
comparable only within one seed panel and setting; see
[Scoring Standard v1](scoring.md).
