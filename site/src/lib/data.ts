import type {
  Leaderboard,
  Manifest,
  ModelDetail,
  RunDetail,
  RunIndexEntry,
} from './types';

const BASE = './results/v1';

async function getJSON<T>(path: string): Promise<T> {
  const res = await fetch(`${BASE}/${path}`);
  if (!res.ok) throw new Error(`${path} · HTTP ${res.status}`);
  return (await res.json()) as T;
}

export const fetchManifest = () => getJSON<Manifest>('manifest.json');
export const fetchLeaderboard = () => getJSON<Leaderboard>('leaderboard.json');
export const fetchModel = (key: string) => getJSON<ModelDetail>(`models/${encodeURIComponent(key)}.json`);
export const fetchRun = (id: string) => getJSON<RunDetail>(`runs/${encodeURIComponent(id)}.json`);

/**
 * A run's index row is derived from its own record, so the runs table can be
 * built by loading every published run file in parallel.
 */
export function toRunIndex(run: RunDetail): RunIndexEntry {
  return {
    run_id: run.run_id,
    model_key: run.model_key,
    seed: run.seed,
    scored: run.scored,
    replay_verified: run.replay_verified,
    won: run.outcome.won,
    depth: run.outcome.depth,
    max_ante: run.outcome.max_ante,
    rounds: run.outcome.rounds_played,
    score: run.score,
    best_hand: run.outcome.best_hand,
    best_hand_type: run.outcome.best_hand_type,
    usage: run.usage,
    output: run.usage.output,
    reasoning: run.usage.reasoning,
    wall_time_seconds: run.outcome.wall_time_seconds,
  };
}

export async function fetchRunIndex(manifest: Manifest): Promise<RunIndexEntry[]> {
  const ids = manifest.batches.flatMap(b => b.runs);
  const runs = await Promise.all(ids.map(id => fetchRun(id)));
  return runs
    .map(toRunIndex)
    .sort((a, b) => (a.run_id < b.run_id ? 1 : a.run_id > b.run_id ? -1 : 0));
}
