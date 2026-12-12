/** The published score is displayed and ranked at one decimal place. */
export const roundScore = (value: number): number => Math.round((value + Number.EPSILON) * 10) / 10;

/** Stages completed by a v2 run: a loss banks the Antes before the one it died in. */
export function v2Stages(maxAnte: number, won: boolean): number {
  if (won) return 8;
  return Math.max(0, Math.min(7, Math.trunc(maxAnte) - 1));
}

/** v2 run score: 100 * (stages / 8)^(4/3); a win is exactly 100. */
export function v2RunScore(maxAnte: number, won: boolean): number {
  return 100 * Math.pow(v2Stages(maxAnte, won) / 8, 4 / 3);
}

export interface ScoreLadderRow {
  stages: number;
  /** 1..8 for losses, 9 for a win. */
  ante: number;
  won: boolean;
  score: number;
}

/** The nine published run-score outcomes, for the v2 scoring panel. */
export function v2ScoreLadder(): ScoreLadderRow[] {
  const rows: ScoreLadderRow[] = Array.from({ length: 8 }, (_, i) => {
    const ante = i + 1;
    return {
      stages: v2Stages(ante, false),
      ante,
      won: false,
      score: v2RunScore(ante, false),
    };
  });
  return [...rows, { stages: 8, ante: 9, won: true, score: v2RunScore(1, true) }];
}

/**
 * Competition ranks: equal one-decimal scores share a rank and the next score
 * skips the tied places. Ranking uses the displayed score, not full precision.
 */
export function rankByScore(models: Array<{ key: string; score: number }>): Map<string, number> {
  const sorted = [...models].sort((a, b) => roundScore(b.score) - roundScore(a.score));
  const ranks = new Map<string, number>();
  let previous: number | null = null;
  let rank = 0;
  sorted.forEach((model, index) => {
    const score = roundScore(model.score);
    if (score !== previous) {
      rank = index + 1;
      previous = score;
    }
    ranks.set(model.key, rank);
  });
  return ranks;
}
