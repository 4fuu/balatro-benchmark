# Scoring Standard v2

Scoring Standard v2 evaluates **applied intelligence and long-horizon reasoning** through full games of Balatro. An agent has to weigh immediate survival against future opportunities. Buying a Joker now can help clear the next blind but reduce interest income. Skipping a blind for a tag means giving up a shop visit for a benefit that may come several rounds later.

One win cannot tell us how much planning contributed to it. Instead, v2 uses the progress a model and its harness achieve across many games as indirect evidence of these abilities. The result is not a standardized IQ score.

The engine confirms the highest stage completed in each run. The batch score gives every included run equal weight. Strategy, adaptation, and learning from earlier games matter only insofar as they improve progress. Token usage, wall time, API cost, best hand, dollars, and Joker choices are reported separately and never enter the score.

The published v1 archive stays at the root of `results/v1/` and keeps [Scoring Standard v1](scoring-v1.md). Official v2 batches will be published under `results/v1/batches/<batch-id>/`.

## Run score

Let `B` be the highest completed stage confirmed by the engine:

- Without a win, use `B = min(7, max(0, max_ante - 1))`, even if a voucher lowered the current Ante.
- Only an engine-confirmed win gives `B = 8`.

Reaching the final boss does not count as beating it. A final `game_over` state overrides a positive win flag. Losing to the Ante 8 boss earns `B = 7` (83.7 points), not `B = 8` (100 points).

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

The server must confirm the outcome and record a snapshot for every successful game action. Missing evidence is a verification failure, not a zero. The v2 validator rejects a published win if the last recorded replay phase is `game_over`. For the legacy backfill protocol, see [v1 state verification](scoring-v1.md#state-verification).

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

A normal loss, a voluntary stop, or an exhausted action budget scores the verified progress. An exit attributed to the model with no verified progress scores 0. Only a verifiable infrastructure failure or a corrupted record may be rerun. Restore the memory state from before that game; if that is impossible, rerun the whole sequence. Keep every raw attempt and do not choose the best result. A rerun replaces the failed attempt, so the published batch has exactly one result per included game. A batch with untrusted or unverified state is not officially ranked.

**Keep the original win or loss if the only provider error occurred during wrap-up.** Both the panel runner and the publisher must verify from event order that pi received the server's final result with no legal moves left before the failed request. No tool may run afterward. An earlier error, a retry, an unresolved table call, or conflicting evidence still blocks acceptance. This exception never applies to voluntary exits or exhausted budgets. See the [verification rules](model-benchmark-guide.md#3-handling-crashes-partial-runs-and-verification-mismatches).

Compare models only within one batch. A new batch uses new seeds, and different batches are shown separately. To track a model across batches, rerun a fixed reference model at a fixed version in each batch; do not normalize against that batch's opponents.

Publish each sequence's score and the pooled batch score. Within a batch, report paired per-sequence differences using only sequences both models have published. History makes games dependent, so 100 games are not 100 independent experiments. Do not declare a winner on a small margin.

## Provisional entries

A model may publish a provisional v2 score only at the fixed checkpoints after completing the first 20, 40, 60, or 80 games of its batch's locked panel order, as an exact prefix from sequence 1 (`S1`) with no gaps or partial sequence. The score is the full-precision mean of the published run scores, without treating missing games as zeros or scaling to 100 games; display rounding remains half-up to one decimal. It carries an asterisk and ranks officially on the v2 overall leaderboard alongside complete entries. Its model record and leaderboard entry carry `provisional: true`; a complete 100-game entry omits the field and asterisk. The default `--panel` publication remains strict and requires a complete 100-game roster; provisional publication requires an explicit opt-in and never changes locked seeds or run order.

## Calibration

We fixed the exponent at `4/3` before the first official v2 batch. The calibration sample consists of 76 historical games: four models played the same 19 seeds. Applying the v2 terminal-state rule gives reach counts of 76, 64, 56, 47, 37, 23, 16, 9, 7 for `B = 0..8`.

The calibration uses the rarity of reaching a stage as a reference. Let `p(B)` be the share of the sample with at least `B` completed stages:

```text
D(B) = 100 * ln(1 / p(B)) / ln(1 / p(8))
```

The log turns conditional pass rates into additive difficulty. It describes the four models in the sample, not the game's intrinsic difficulty. Only nine games reached Ante 8, so the sample gives little information about the final boss.

The initial grid search on archived outcome labels gave `1.32`, close to `4/3`. As a sensitivity check, repeating the search with v2 terminal states gives `1.52` (range `1.40` to `1.61` when leaving out one model at a time). Both searches minimize root mean squared error against `D(B)` over `B = 1..7` for exponents from `0.50` to `4.00` in steps of `0.01`. The error measures fit to this sample, not reasoning ability. The official curve stays fixed across batches.

## Diagnostics

Diagnostics are reported next to the score, not folded into it. They describe reliability and decision evidence without adding points. For a provisional entry, rates that divide by planned runs use published runs instead, `N` is the published run count, and only published sequences contribute to sequence and history measures.

| Diagnostic | Definition |
|---|---|
| Reach counts | For each Ante `N`, count runs with `B >= N - 1` and divide by all planned runs. Report counts and rates. |
| Final boss | Count runs that successfully selected a Boss Blind in Ante 8. This is separate from entering Ante 8 (`B >= 7`) and from winning. |
| Win rate | Engine-confirmed wins divided by all planned runs. |
| Early failure | Share of runs with `B <= 1`, meaning the run ended in Ante 1 or 2. Report the count. |
| Bottom fifth | Mean of the lowest 20% of run scores. When 20% of `N` is not an integer, count the boundary run fractionally: sum the lowest `floor(0.2 * N)` scores plus the fractional part of the next score, then divide by `0.2 * N`. |
| Late conversion | Wins divided by runs with `B >= 6`, which reached Ante 7. Show the numerator and denominator; leave it blank when the denominator is 0. |
| Five-game position scores | Split each 20-game sequence into four blocks of five. For each block position, average its games across the published sequences, 25 games for a complete entry. |
| History | The five-game position scores describe change over a sequence. They do not show that memory caused the change. |
| Avoidable endgame loss | Not published. The check would ask whether, from the information visible on the losing hand, a legal play was certain to clear. The offline engine check is not validated yet. |

The bottom-fifth means in the calibration sample range from 0 to 4.96. A few early losses drive this metric, so v2 reports it separately and gives it no weight.

## Publication and comparability

The v1 archive remains at the root of `results/v1/`. Its manifest and records declare `standard: v1`, and [Scoring Standard v1](scoring-v1.md) remains binding for them. The [public data format](data-format.md) documents that bundle.

Official v2 batches live under `results/v1/batches/<batch-id>/` and declare `standard: v2`. Each manifest records the seed order, sequence boundaries, deck, stake, client version, reasoning effort, action budget, memory policy, and source commit. The commit pins the engine, tools, and prompt. Follow the [Model benchmark & data guide](model-benchmark-guide.md) to preserve raw runs and publish a separate batch.

Different batches are separate leaderboards. Do not compare scores across batches without a fixed reference model run in both.
