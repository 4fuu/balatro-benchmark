# Scoring Standard v1

> **Legacy:** Scoring Standard v1 remains binding for the published v1 archive at the root of `results/v1/`. New batches use [Scoring Standard v2](scoring.md).

Scoring Standard v1 measures gameplay skill only. It uses 9 axes in 3 groups: Long-Horizon Reasoning (`outcome`, 56%), Adaptive Strategy & IQ (`strategy`, 32%), and Execution (`execution`, 12%). Weights sum to `1.00`, and every axis is clamped to `[0, 1]`. Token usage and wall time are reported as efficiency metrics and never deducted from the gameplay score.

## Run and model scores

```text
run_score = round(100 * sum(weight[axis] * axis), 1)
model_score = round(mean(run_scores), 1)
group_contribution = round(100 * sum(weight[axis] * axis_mean[axis]), 1)
```

All scores lie strictly on `[0, 100]`, and the three group contributions sum to `model_score` up to rounding.

## Axes and weights

### Long-Horizon Reasoning (outcome): `0.56`

| Axis | Weight | Definition |
|---|---:|---|
| `depth` | `0.26` | `depth / 9`, where `depth = 9` for a win and `max_ante` otherwise. |
| `win` | `0.16` | `1.0` if the run was won, otherwise `0.0`. |
| `scaling` | `0.08` | `clamp(slope / 0.5)`, where `slope` is the least-squares slope of `log10(mean hand score + 1)` against ante. |
| `level_growth` | `0.06` | `clamp(slope / 0.4)`, where `slope` is the least-squares slope of `log2(main hand level + 1)` against ante, measured at replay `cash_out` snapshots. Returns `0.0` with fewer than two snapshots. |

### Adaptive Strategy & IQ (strategy): `0.32`

| Axis | Weight | Definition |
|---|---:|---|
| `boss_adapt` | `0.13` | Boss-clear share, blended with debuff avoidance only when the run actually faced debuffed cards in hand. |
| `build_iq` | `0.13` | Three-pillar engine coverage across every cash-out, blended with mathematically exact joker-ordering opportunities. |
| `economy` | `0.06` | Interest discipline across every cash-out, blended with targeted reroll conversion only when rerolls occurred. |

`boss_adapt` starts from `boss_clear = cleared / encountered`, where `boss_clear = 0.0` when no Boss Blind was encountered and `1.0` when the run won. When at least one boss play has a non-empty `pre.debuffed_labels` list, let `debuff_avoid = 1 - mean(debuffed played / played)` over exactly those debuff-exposed plays, then `boss_adapt = 0.75 * boss_clear + 0.25 * debuff_avoid`. When no debuffed card was faced, `boss_adapt = boss_clear`; there is no free `1.0` floor.

`build_iq` first computes an engine score for every `balatro_cash_out` replay snapshot, at any ante. A snapshot's three-pillar coverage counts how many of `chips`, `add_mult`, and `xmult or retrigger` are present, divided by three. Its engine score is `0.55 * coverage * min(len(jokers) / 4, 1.0) + 0.45 * holds_engine`, where `holds_engine` is `1.0` when the build holds an `xmult`, `retrigger`, or `growth` joker and `0.0` otherwise. A `growth` joker is a mult or chips joker that scales with the run's resources, deck, or actions, such as Abstract Joker, Campfire, or Hologram. Across all snapshots, `engine = 0.4 * mean(snapshots) + 0.6 * max(snapshots)`, or `0.0` when there are no snapshots.

Ordering is evaluated across every `balatro_play_hand` replay snapshot with at least two jokers. Every pair `(a, x)` of a strictly independent `add_mult` joker `a` and a strictly independent `xmult` joker `x` is one opportunity, satisfied when `a` sits to the left of `x`. Every `j_blueprint` is one opportunity, satisfied when it is not rightmost and the joker immediately to its right is `xmult`, `add_mult`, `chips`, or `retrigger`. Every `j_brainstorm` is one opportunity, satisfied when it is not leftmost and the leftmost joker is `xmult`, `add_mult`, `chips`, or `retrigger`. When `total > 0`, `build_iq = 0.65 * engine + 0.35 * (good / total)`; otherwise `build_iq = engine`. The old rigid 5-card play share, Ante 1 Round 1 one-hand clear, and four-card discard share rules are removed.

`economy` uses every `balatro_cash_out` snapshot: `interest = 0.6 * mean(min(dollars / 25, 1.0)) + 0.4 * min(max(dollars) / 25, 1.0)`, or `0.0` when there are no cash-outs. When at least one `balatro_reroll_shop` occurred, `conversion = targeted_rerolls / rerolls`, where a reroll is targeted when a `balatro_buy_card` or `balatro_buy_and_use` follows within five successful actions, and `economy = 0.7 * interest + 0.3 * conversion`. When no reroll occurred, `economy = interest`; winning without rerolling is never penalized.

### Execution (execution): `0.12`

| Axis | Weight | Definition |
|---|---:|---|
| `clear_eff` | `0.08` | Mean of `clamp((4 - hands per round) / 3)` and `clamp((3 - hands per boss) / 2)`. |
| `validity` | `0.04` | `clamp(1 - invalid_rate)`. The discard-share penalty is removed. |

Weights sum to `0.56 + 0.32 + 0.12 = 1.00`.

## Joker positioning math

An additive Mult joker multiplies nothing itself, so every independent `add_mult` should sit to the left of every independent `xmult`. With additive jokers at indices `i` and multiplicative jokers at indices `j`, each pair where `i < j` is satisfied. Two additive and two multiplicative jokers therefore create four opportunities, and a build that puts both multiplicative jokers last scores all four.

Blueprint and Brainstorm are evaluated as explicit positioning opportunities because their value is entirely positional. Blueprint copies the joker to its right, so `[+Mult, Blueprint, ×Mult]` is fully satisfied while `[×Mult, +Mult, Blueprint]` is not. Brainstorm copies the leftmost joker, so `[×Mult, Brainstorm]` is satisfied while `[Brainstorm, ×Mult]` is not. Retrigger jokers count as valid copy targets even though they are not `add_mult` or `xmult`.

Only strictly independent jokers enter the `add_mult < xmult` pairs. Jokers whose Mult or Chips depend on a played or held card are marked `on_card` or `in_hand` in `data/joker_mechanics.json` and excluded, including Photograph, Bloodstone, Ancient Joker, Triboulet, The Idol, Baron, Shoot the Moon, the four suit jokers, Even Steven, Fibonacci, Smiley Face, Walkie Talkie, Scholar, Onyx Agate, and Raised Fist. This prevents card-trigger order from being mistaken for joker order.

## Cross-run learning diagnostic

The published protocol runs seeds sequentially with persistent notes (`HISTORY=1`), so a model can improve or degrade as notes accumulate. Each `models/<key>.json` record carries a `learning` object computed from the model's scored runs sorted chronologically by `run_id`:

```text
scored_count   number of scored runs
early_mean     mean of the first floor(n / 2) run scores, rounded to 1 decimal
late_mean      mean of the remaining run scores, rounded to 1 decimal
delta          round(late_mean - early_mean, 1)
run_scores[]   {run_id, seed, score, max_ante, won} in run_id order
```

With one scored run, both means equal that score and `delta` is `0.0`; with no scored runs, both means and `delta` are `0.0`. A positive `delta` means later runs, after notes accumulated, scored higher; a negative `delta` means the notes or context accumulation hurt performance.

## State verification

A run is scored only when its event stream carries authoritative engine state. New runs are captured live: `BenchServer` attaches a full `replay` snapshot, and the pre-action card labels for plays and discards, to every successful game tool event in `events.jsonl`. The shared loader in `balatro_bench.events` accepts that stream as `replay_verified: true` when it contains at least one successful game tool event and every successful game tool event except `balatro_wiki_search` carries a snapshot.

Legacy runs recorded before live capture are enriched by `balatro_bench.replay`, which re-executes the recorded actions against the engine, where the seed fixes every draw, and checks each step against the recorded state hash. A full match writes `events.enriched.jsonl`, which the loader reads ahead of `events.jsonl`. Replay short-circuits a live-captured directory with `source: live-capture`; pass `--force` to re-run engine replay anyway.

- A verified run gets `replay_verified: true` and `scored: true`.
- A run with no verified stream, or with a live snapshot missing from any successful game tool event, gets `replay_verified: false` and `scored: false`. It is listed as skipped and excluded from model averages. It is never scored from partial data.

## Efficiency reporting

Input tokens, output tokens, reasoning tokens, cache reads, total tokens, wall time, and tool-call counts are reported per run and per model. Total token usage is computed as `input + output + cache_read + cache_write`, where `input` already excludes cached tokens and `reasoning` is already included inside `output`. These figures describe cost and speed; they do not change the skill score, and there is no token or wall-time axis in v1.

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
# Backfill legacy runs. Live-captured runs are already scoreable and short-circuit.
.venv/bin/python -m balatro_bench.replay --runs-dir runs --labels YOUR_MODEL --since YYYYMMDD

# Rebuild the mechanics tables from the committed wiki snapshot.
.venv/bin/python tools/curate_mechanics.py

# Score replay-verified runs and write a local metrics file.
.venv/bin/python tools/score.py --standard v1 --runs-dir runs --labels YOUR_MODEL --out runs/metrics-v1.json

# Publish a sanitized, merged model batch into the public bundle.
.venv/bin/python tools/publish_results.py --runs-dir runs --labels YOUR_MODEL --out results/v1 --merge

# Validate schema, references, score consistency, and the privacy boundary.
.venv/bin/python tools/validate_results.py
```

`tools/curate_mechanics.py` writes `data/boss_debuffs.json`, `data/joker_mechanics.json`, and `data/consumable_kinds.json`. Joker entries are keyed by the engine's own joker keys, not wiki page slugs, and carry `xmult`, `add_mult`, `chips`, `econ`, `retrigger`, `growth`, `on_card`, and `in_hand` flags. The wiki type decides the primary classes, with effect text only filling in generic `Effect` pages. Never edit these tables by hand.

## Comparability

Scores are comparable only when runs share the same seed panel, deck, stake, client, prompt, and move budget. `results/v1/manifest.json` records these values for a published batch. Compare models on the same batch, not across batches with different seeds or settings. Cross-run `learning` is only comparable within a sequential series that used the same panel and memory setting.
