# Scoring Standard v2

Scoring Standard v2 ranks a model and its harness by how far they get in real Balatro games. A run scores from the highest stage the engine confirms; a batch scores as the equal-weight mean of every planned run. Build, economy, adaptation, and cross-game learning enter only through their effect on observed progress. The standard does not measure IQ or general intelligence, and a win by itself does not show how much planning produced it. Token usage, wall time, API cost, best hand, dollars, and joker choices are reported separately and never enter the score.

The published v1 archive stays at the root of `results/v1/` and keeps [Scoring Standard v1](scoring-v1.md). Official v2 batches will be published under `results/v1/batches/<batch-id>/`.

## Run score

Let `B` be the highest completed stage confirmed by the engine:

- Without a win, use `B = min(7, max(0, max_ante - 1))`, even if a voucher lowered the current Ante.
- Only an engine-confirmed win gives `B = 8`.

An engine-confirmed win requires the final replay state to be a win. Losing on the final boss is a loss in Ante 8 (`B = 7`); reaching Ante 8, or recording `max_ante` 8 or 9, does not by itself establish a win. The two archived records whose win claim contradicts their final `game_over` frame are treated as losses in [Calibration](#calibration).

```text
run_score = 100 * (B / 8) ** (4 / 3)
```

| Final result | B | Run score | Gain from previous stage |
|---|---:|---:|---:|
| Lost in Ante 1 | 0 | 0.00 | 0.00 |
| Lost in Ante 2 | 1 | 6.25 | 6.25 |
| Lost in Ante 3 | 2 | 15.75 | 9.50 |
| Lost in Ante 4 | 3 | 27.04 | 11.29 |
| Lost in Ante 5 | 4 | 39.69 | 12.64 |
| Lost in Ante 6 | 5 | 53.44 | 13.75 |
| Lost in Ante 7 | 6 | 68.14 | 14.71 |
| Lost in Ante 8 | 7 | 83.69 | 15.55 |
| Won | 8 | 100.00 | 16.31 |

For example, a run that loses in Ante 5 completes four stages and scores `100 * (4 / 8) ** (4 / 3) = 39.69`.

Revisiting a stage, skipping a small or big blind, or entering the boss of the same Ante does not add points. Round half-up to one decimal for display only; equal displayed scores are ties. The table keeps two decimals so the curve and step gains remain visible.

The server must confirm the outcome and record a snapshot for every successful game action. Missing evidence is a verification failure, not a zero. For the legacy backfill protocol, see [v1 state verification](scoring-v1.md#state-verification). A published v2 record must also agree with its replay: a run that claims a win may not end in `game_over`, and `tools/validate_results.py` rejects that contradiction. The v1 archive is exempt so its published records remain valid.

The curve is convex. Two runs that both end in Ante 5 score 39.69 each, for a mean of 39.69. One run ending in Ante 3 and one in Ante 7 score 15.75 and 68.14, for a mean of 41.95. The second pair has the same mean completed stage but 2.26 more points, because v2 deliberately pays for late progress. Stability is reported separately so the main score is not read as a floor guarantee.

## Batch score and protocol

```text
batch_score = mean(run_score over all planned runs)
```

Every planned game has equal weight. There is no separate win bonus and no style, cost, or efficiency term.

Official v2 batches use this protocol:

- Client: `pi 1.10.0` with thinking set to `max`. A provider may clamp `max` to its highest supported level; record the effective level.
- Game: Red deck (`b_red`), White stake (`1`), and a fixed engine, tool set, prompt, and action budget.
- Five independently initialized sequences per model, with 20 consecutive games in each sequence and 100 games in total.
- Each sequence starts from an empty workspace and session store. `HISTORY=1` stays on for all 20 games, so notes and sessions persist within the sequence. Reset between sequences.
- Lock the seed order (five blocks of 20), sequence boundaries, and budget before the first game. Every model in the batch plays the same order. Resample seeds for the next batch.
- Record the model, reasoning effort, harness and client versions, and memory policy with the batch.

History is part of the measured condition. The protocol measures how a model uses 20 games of accumulated notes and sessions. A continuous 100-game run without resets is a different memory condition and cannot share the leaderboard.

Use [Running the benchmark](running.md) for container, pi, history, and parallel-series mechanics, and the [Model benchmark & data guide](model-benchmark-guide.md) for batch operations and raw-artifact preservation.

A normal loss, a voluntary stop, or an exhausted action budget scores the verified progress. An exit attributed to the model with no verified progress scores 0. Only a verifiable infrastructure failure or a corrupted record may be rerun. Restore the memory state from before that game; if that is impossible, rerun the whole sequence. Keep every raw attempt and do not choose the best result. A rerun replaces the failed attempt, so the published batch has exactly one result per planned game. A batch with untrusted or incomplete state is not officially ranked.

Compare models only within one batch. A new batch uses new seeds, and different batches are shown separately. To track a model across batches, rerun a fixed reference model at a fixed version in each batch; do not normalize against that batch's opponents.

Publish each sequence's score and the pooled batch score. Within a batch, report paired per-sequence differences. History makes games dependent, so 100 games are not 100 independent experiments. With five sequences, list the five differences; do not declare a winner on a small margin.

## Calibration

The v2 exponent was chosen once from the raw v1 archive. The four published models completed 19 shared seeds, for 76 scored runs. The archive labels 10 of its 79 scored runs as wins. Two of those, `hy-flash` on seed `793DXB` and `deepseek-flash` on seed `ZFKSS6`, both finish at Ante 8 round 24 with the last replay frame in `game_over`, against Amber Acorn and Verdant Leaf respectively; the other eight end after a resolved round. This page keeps the archive as published and calibrates on corrected outcomes: a win requires a winning terminal state, so those two count as losses in Ante 8. Reaching Ante 8, or recording `max_ante` 8 or 9, does not prove a win.

| View | Scored runs | Wins | Lost in Ante 8 | Reach counts `B = 0..8` |
|---|---:|---:|---:|---|
| Raw archive | 79 | 10 | 0 | 79, 67, 59, 49, 38, 24, 17, 10, 10 |
| Corrected | 79 | 8 | 2 | 79, 67, 59, 49, 38, 24, 17, 10, 8 |
| Raw shared sample | 76 | 9 | 0 | 76, 64, 56, 47, 37, 23, 16, 9, 9 |
| Corrected shared sample | 76 | 7 | 2 | 76, 64, 56, 47, 37, 23, 16, 9, 7 |

The corrected 76-run shared sample is the reference below: the raw archive has nine wins and no final-boss losses in that sample; the correction turns two of those wins into Ante 8 losses.

The calibration uses the rarity of reaching a stage as a reference. Let `p(B)` be the share of the 76 shared runs with at least `B` completed stages:

```text
D(B) = 100 * ln(1 / p(B)) / ln(1 / p(8))
```

The log turns conditional pass rates into additive difficulty. This describes the four models, not the game's intrinsic difficulty. The corrected sample separates reaching Ante 8 (`B = 7`, 9 runs) from winning (`B = 8`, 7 runs): `D(7) = 89.46` and `D(8) = 100`. Two final-boss losses are too few to estimate the boss's difficulty separately.

A grid search over `0.50` to `4.00` in steps of `0.01`, minimizing RMSE over `B = 1..7`, gives `1.32` on the raw archive; leaving out one model at a time gives `1.28` to `1.42`, and dropping `B = 7` gives `1.38`. With the corrected outcomes the same search gives `1.52`; leave-one-model-out gives `1.40` to `1.61`, and dropping `B = 7` gives `1.56`.

The official exponent remains `4/3`. It was fixed before publication and is not refitted after the correction; on the corrected reference its RMSE is `5.34`, `1.56` above the corrected minimum. The table reports both fits so the change is visible, but neither replaces the fixed curve.

| Formula | Reference RMSE | DeepSeek Flash | Hy4 Flash | Muse Ember | Step 5 |
|---|---:|---:|---:|---:|---:|
| Linear | 12.65 | 54.6 | 41.4 | 40.8 | 33.6 |
| 60% linear progress + 40% win | 16.69 | 41.2 | 27.0 | 28.7 | 20.1 |
| 1.32 power (raw fit) | 5.55 | 48.9 | 35.5 | 34.7 | 25.8 |
| 1.52 power (corrected fit) | 3.78 | 46.1 | 32.5 | 31.8 | 22.0 |
| **4/3 power** | **5.34** | **48.7** | **35.3** | **34.5** | **25.5** |
| 1.5 power | 3.80 | 46.4 | 32.8 | 32.0 | 22.3 |
| Square | 8.54 | 40.9 | 26.9 | 26.5 | 15.2 |

These are retrospective scores on the corrected shared v1 sample, labeled as a trial. They do not replace published v1 results, and the reference error measures distance from the rarity reference, not intelligence. DeepSeek Flash ranks first and Step 5 last under every formula; the 60/40 blend puts Muse Ember 1.7 points above Hy4 Flash, while the other six formulas put Hy4 Flash ahead. Deleting one shared seed at a time leaves DeepSeek Flash first and Step 5 last in all 19 folds; Hy4 Flash and Muse Ember swap order in 7 of 19, and the Hy4 minus Muse difference ranges from -3.46 to +6.40. That is a sensitivity check, not a confidence interval: deleting a seed does not replay the memory that would have followed.

Never refit the exponent after publication, even when new seeds or models arrive. This standard applies to the next official batch.

## Diagnostics

Diagnostics are reported next to the score, not folded into it. They describe reliability and decision evidence without adding points.

| Diagnostic | Definition |
|---|---|
| Reach counts | For each Ante `N`, count runs with `B >= N - 1` and divide by all planned runs. Report counts and rates. |
| Final boss | Count runs that successfully selected a Boss Blind in Ante 8. This is separate from entering Ante 8 (`B >= 7`) and from winning. |
| Win rate | Engine-confirmed wins divided by all planned runs. |
| Early failure | Share of runs with `B <= 1`, meaning the run ended in Ante 1 or 2. Report the count. |
| Bottom fifth | Mean of the lowest 20% of run scores. When 20% of `N` is not an integer, count the boundary run fractionally: sum the lowest `floor(0.2 * N)` scores plus the fractional part of the next score, then divide by `0.2 * N`. |
| Late conversion | Wins divided by runs with `B >= 6`, which reached Ante 7. Show the numerator and denominator; leave it blank when the denominator is 0. |
| Five-game position scores | Split each 20-game sequence into four blocks of five. For each block position, average its 25 games across the five sequences. |
| History | The five-game position scores describe change over a sequence. They do not show that memory caused the change. |
| Avoidable endgame loss | Not published. The check would ask whether, from the information visible on the losing hand, a legal play was certain to clear. The offline engine check is not validated yet. |

On the corrected v1 trial, the bottom-fifth means remain 4.96, 0.00, 1.32, and 1.32 for DeepSeek Flash, Hy4 Flash, Muse Ember, and Step 5, because both corrections move top-of-distribution wins. An 80% score plus 20% floor blend would give 40.0, 28.2, 27.9, and 20.7. The floor is near zero and driven by a few runs, so v2 reports it separately and gives it no weight.

## Publication and comparability

The v1 archive remains at the root of `results/v1/`. Its manifest and records declare `standard: v1`, and [Scoring Standard v1](scoring-v1.md) remains binding for them. The [public data format](data-format.md) documents that bundle.

Official v2 batches live under `results/v1/batches/<batch-id>/` and declare `standard: v2`. Each manifest records the seed order, sequence boundaries, deck, stake, client version, reasoning effort, action budget, memory policy, and source commit. The commit pins the engine, tools, and prompt. Follow the [Model benchmark & data guide](model-benchmark-guide.md) to preserve raw runs and publish a separate batch.

Different batches are separate leaderboards. Do not compare scores across batches without a fixed reference model run in both.
