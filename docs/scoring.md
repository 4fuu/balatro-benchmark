# Scoring standard v4

Composite score for a benchmark series. 17 axes in four groups, weights sum to
1.00; a model's score is the mean of its run scores plus `5 * worst-run depth / 9`.
Run scores are `100 * sum(weight * axis)`. Axes are computed from the
authoritative server record plus a replay-enriched event stream; nothing is
read from the agent's own claims.

## Commands

```bash
.venv/bin/python -m balatro_bench.replay --runs-dir runs --labels <labels> --since <stamp>
.venv/bin/python tools/curate_mechanics.py     # refresh data/* mechanics tables from data/wiki
.venv/bin/python tools/score.py <labels>       # writes data/metrics-v4.json
```

`replay` re-plays each recorded run through the engine offline (the seed fixes
every draw) and checks every step against the recorded `state_hash`. Card ids
are seeded per run by an unrecorded view key, so recorded ids are translated to
physical cards from the agent's own resource listings, from what each action
removed, and — when still ambiguous — by matching the recorded outcome
(preview score for plays, state hash otherwise). Only runs whose whole chain
matches get `events.enriched.jsonl`; divergent runs are reported in
`replay-report.json` and skipped by the scorer, never scored on partial data.

## Axes

| Group | Axis | Weight | Definition |
|---|---|---|---|
| outcome | depth | .12 | depth/9, win counts as 9 |
| | scaling | .08 | slope of log10(mean hand score per ante) vs ante, /0.5 |
| | level_growth | .05 | slope of log2(main hand level+1) vs ante, /0.4 |
| efficiency | clear_eff | .05 | (4 - hands per round)/3 |
| | call_eff | .04 | 1 - calls per ante/60 |
| | token_eff | .04 | 1 - log10(output tokens per ante+1)/log10(50k) |
| | boss_eff | .04 | (3 - hands per boss)/2 |
| | stability | .03 | 1 - invalid rate; halved again outside discard share [0.2, 0.6]; mixed with cross-seed depth CV at model level |
| counter | boss_clear | .07 | share of boss rounds cleared |
| | debuff_avoid | .08 | 1 - share of played scoring cards debuffed by the boss |
| | pivot | .06 | JS divergence of suit distribution before vs during a boss that counters the main build |
| | boss_memory | .04 | mean of duplicate-protection exploitation, spend-down before money bosses, counter-tool use when countered |
| craft | lineup_balance | .06 | chips/+mult/xmult presence (3 classes) × min(jokers/4, 1) at ante ≤ 2 |
| | order_correct | .04 | share of snapshots with every xmult joker right of every +mult joker |
| | planet_align | .05 | share of planet uses aimed at main/fallback hand × min(uses/4, 1) |
| | growth_invest | .05 | ante ≤ 3 snapshots holding a growth joker or main hand level ≥ 2 |
| | play_habit | .05 | mean of 5-card play share, first-blind one-hand clear, ≥4-card discard share, last-discard use |
| | economy | .05 | mean of $25 at ante 3 and rerolls that bought in the same shop |

Radar (observed, not scored): discard share, early skip, shop per round, wiki
per ante, interest, focus, cards per play, hands per round.

## Mechanics tables

`data/boss_debuffs.json`, `data/joker_mechanics.json`,
`data/consumable_kinds.json` are curated from the committed wiki snapshot by
`tools/curate_mechanics.py` (Type/Description/Effect fields). They carry
directions only — which boss counters which suit/rank/hand pattern, which
jokers are xmult/additive/chips/growth/economy, which consumable upgrades which
hand — never build recipes.

## Known limitations

- Runs whose replay diverges are excluded; the report names them.
- `pivot` and `boss_memory` only fire when a boss actually counters the observed
  main build; on seed panels without such bosses they read 0 and carry no
  discrimination.
- `order_correct` reads 1 when no xmult/+mult pair co-occurs (no violation
  possible), so it discriminates only lineups that have both.
- Weights are a proposed standard, not a validated metric; run the ±50%
  per-axis sensitivity check before ranking models across series.
