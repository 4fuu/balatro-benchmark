# Scoring Standard v1

Scoring Standard v1 measures gameplay skill only. It uses 10 axes in 3 groups,
with weights summing to `1.00`; every axis is clamped to `[0, 1]`. Token usage
and wall time are reported as efficiency metrics and never deducted from the
gameplay score.

## Run and model scores

```text
run_score = round(100 * sum(weight[axis] * axis), 1)
model_score = round(mean(run_scores), 1)
group_contribution = round(100 * sum(weight[axis] * axis_mean[axis]), 1)
```

All scores lie strictly on `[0, 100]`, and the three group contributions sum to
`model_score` (up to rounding).

## Axes and weights

### Outcome: `0.60`

| Axis | Weight | Definition |
|---|---:|---|
| `depth` | `0.28` | `depth / 9`, where `depth = 9` for a win and `max_ante` otherwise. |
| `win` | `0.16` | `1.0` if the run was won, otherwise `0.0`. |
| `scaling` | `0.10` | `clamp(slope / 0.5)`, where `slope` is the least-squares slope of `log10(mean hand score + 1)` against ante. |
| `level_growth` | `0.06` | `clamp(slope / 0.4)`, where `slope` is the least-squares slope of `log2(main hand level + 1)` against ante, measured at replay `cash_out` snapshots. Returns `0.0` with fewer than two snapshots. |

### Strategy: `0.28`

| Axis | Weight | Definition |
|---|---:|---|
| `boss_clear` | `0.10` | Share of encountered Boss Blinds cleared; `0.0` if none were encountered. |
| `debuff_avoid` | `0.06` | `1 - mean(debuffed cards played / cards played)` across boss-round plays; `1.0` if there are no boss plays. |
| `economy` | `0.05` | Mean of (a) early interest discipline: at least `$25` at the Ante 3 cash-out, or the share of Ante ≤ 3 cash-outs that reached `$25`; and (b) targeted rerolls: rerolls followed by a buy within five successful actions, divided by rerolls, or `0.0` with no rerolls. |
| `build_craft` | `0.07` | Mean of (a) build scaling across Ante ≤ 3 cash-out snapshots: holding a growth joker or main hand level ≥ 2, averaged with chips/+mult/xmult class diversity times `min(jokers / 4, 1)`; and (b) hand discipline: mean of 5-card play share, an Ante 1 Round 1 one-hand clear, and ≥ 4-card discard share. |

### Execution: `0.12`

| Axis | Weight | Definition |
|---|---:|---|
| `clear_eff` | `0.06` | Mean of `clamp((4 - hands per round) / 3)` and `clamp((3 - hands per boss) / 2)`. |
| `stability` | `0.06` | `1 - invalid_rate`, minus `0.5` clamped at zero when `discard_share` falls outside `[0.15, 0.65]`. |

Weights sum to `0.60 + 0.28 + 0.12 = 1.00`.

## Replay verification

A run is scored only after hash-verified offline replay through
`balatro_bench.replay`. Replay re-executes the recorded actions against the
engine, where the seed fixes every draw, and checks each step against the
recorded state hash.

- A full match writes `events.enriched.jsonl`; the run gets
  `replay_verified: true` and `scored: true`.
- A diverging or unreplayable run gets `replay_verified: false` and
  `scored: false`. It is listed as skipped and excluded from model averages. It
  is never scored from partial data.

## Efficiency reporting

Input tokens, output tokens, reasoning tokens, cache reads, total tokens, wall
time, and tool-call counts are reported per run and per model. Total token usage
is computed as `input + output + cache_read + cache_write`, where `input`
already excludes cached tokens and `reasoning` is already included inside
`output`. These figures describe cost and speed; they do not change the skill
score, and there is no token or wall-time axis in v1.

## Behavioral radar

Six values in `[0, 1]` are reported for diagnosis but not scored:

| Radar value | Definition |
|---|---|
| `discard_share` | Discards / (plays + discards). |
| `skip_rate` | Blinds skipped / blind choices. |
| `shop_activity` | `clamp(shop actions per round / 2)`. |
| `wiki_lookup` | `clamp(wiki searches per ante / 3)`. |
| `hand_focus` | Share of mid-run plays using the most common hand type. |
| `cards_per_play` | `clamp(cards per play / 5)`. |

## Commands

```bash
# Verify every recorded run offline and write enriched event streams.
.venv/bin/python -m balatro_bench.replay --runs-dir runs --labels YOUR_MODEL --since YYYYMMDD

# Rebuild the mechanics tables from the committed wiki snapshot.
.venv/bin/python tools/curate_mechanics.py

# Score replay-verified runs and write a local metrics file.
.venv/bin/python tools/score.py --runs-dir runs --labels YOUR_MODEL --out data/metrics-v1.json

# Publish a sanitized, merged model batch into the public bundle.
.venv/bin/python tools/publish_results.py --runs-dir runs --labels YOUR_MODEL --out results/v1 --merge

# Validate schema, references, score consistency, and the privacy boundary.
.venv/bin/python tools/validate_results.py
```

`tools/curate_mechanics.py` writes `data/boss_debuffs.json`,
`data/joker_mechanics.json`, and `data/consumable_kinds.json`. These tables carry
directions only: which boss counters which suit, rank, or hand pattern; which
jokers are chips, additive mult, xmult, growth, or economy; which consumables
upgrade which hand. Never edit them by hand.

## Comparability

Scores are comparable only when runs share the same seed panel, deck, stake,
client, prompt, and move budget. `results/v1/manifest.json` records these values
for a published batch. Compare models on the same batch, not across batches with
different seeds or settings.
