/**
 * Types mirror the published `results/v1` JSON exactly.
 * Source of truth: results/v1/{manifest,leaderboard}.json, models/*.json, runs/*.json
 */

export type GroupKey = 'outcome' | 'strategy' | 'execution';

export interface AxisMeta {
  group: GroupKey;
  weight: number;
  name: string;
  description: string;
}

export interface Manifest {
  schema_version: string;
  standard: string;
  standard_name: string;
  generated_at: string;
  source_commit: string;
  seeds: string[];
  deck: string;
  stake: number;
  client: string;
  clients: string[];
  groups: Record<GroupKey, { weight: number; axes: string[] }>;
  axes: Record<string, AxisMeta>;
  batches: Array<{
    id: string;
    generated_at: string;
    source_commit: string;
    models: string[];
    runs: string[];
    runs_total: number;
    runs_scored: number;
  }>;
}

export interface Usage {
  /** Excludes cached tokens. */
  input: number;
  /** Already contains `reasoning`. */
  output: number;
  reasoning: number;
  cache_read: number;
  cache_write?: number;
  /** Vendor-reported total; never trusted for display. */
  total: number;
}

export interface LeaderboardModel {
  key: string;
  name: string;
  provider: string;
  model_id: string;
  score: number;
  group_scores: Record<GroupKey, number>;
  runs_total: number;
  runs_scored: number;
  wins: number;
  win_rate: number;
  mean_ante: number;
  max_ante: number;
  worst_depth: number;
  best_hand: number;
  best_hand_type: string;
  invalid_rate: number;
  usage: Usage;
  wall_time_seconds: number;
}

export interface Leaderboard {
  schema_version: string;
  standard: string;
  generated_at: string;
  models: LeaderboardModel[];
}

export interface ModelRunRef {
  run_id: string;
  seed: string;
  score: number | null;
  depth: number;
  won: boolean;
  scored: boolean;
  replay_verified: boolean;
}

export interface LearningRunScore {
  run_id: string;
  seed: string;
  score: number;
  max_ante: number;
  won: boolean;
}

/** How a model's score moved from the first half of its run series to the second. */
export interface Learning {
  scored_count: number;
  early_mean: number;
  late_mean: number;
  delta: number;
  /** Scored runs in the order they were played. */
  run_scores: LearningRunScore[];
}

export interface ModelDetail extends LeaderboardModel {
  axes_mean: Record<string, number>;
  radar: Record<string, number>;
  skipped: string[];
  runs: ModelRunRef[];
  learning: Learning;
  batch_ids: string[];
}

export interface RunOutcome {
  won: boolean;
  ending: string;
  max_ante: number;
  depth: number;
  rounds_played: number;
  best_hand: number;
  best_hand_type: string;
  dollars: number;
  tool_calls: number;
  invalid_tool_calls: number;
  wall_time_seconds: number;
}

export interface TimelineEntry {
  seq: number;
  name: string;
  ok: boolean;
  ante: number;
  round: number;
  phase: string;
  dollars: number;
  score_total: number | null;
  hand_type: string | null;
}

export interface BuildChange {
  seq: number;
  ante: number;
  round: number;
  added_jokers: string[];
  removed_jokers: string[];
  added_vouchers: string[];
  hand_levels: Record<string, number>;
}

export interface FinalBoard {
  jokers: string[];
  hand_levels: Record<string, number>;
  vouchers: string[];
  dollars: number;
}

export interface RunDetail {
  schema_version: string;
  standard: string;
  run_id: string;
  model_key: string;
  seed: string;
  scored: boolean;
  replay_verified: boolean;
  outcome: RunOutcome;
  usage: Usage;
  score: number | null;
  axes: Record<string, number> | null;
  final_board: FinalBoard;
  build_changes: BuildChange[];
  tool_counts: Record<string, number>;
  timeline: TimelineEntry[];
}

export interface RunIndexEntry {
  run_id: string;
  model_key: string;
  seed: string;
  scored: boolean;
  replay_verified: boolean;
  won: boolean;
  depth: number;
  max_ante: number;
  rounds: number;
  score: number | null;
  best_hand: number;
  best_hand_type: string;
  usage: Usage;
  output: number;
  reasoning: number;
  wall_time_seconds: number;
}
