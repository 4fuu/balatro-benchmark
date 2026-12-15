import { createSignal } from 'solid-js';
import { roundScore } from './scoring';
import { V2_SEQUENCE_LENGTH } from './sequences';
import type { ModelDetail } from './types';

export const COMPARE_MAX = 5;

/** One colour per slot, so the five compared models never share one. */
const COLORS = ['#4E8DF5', '#E6C27A', '#E5484D', '#5EC9A8', '#B499F5'];

export const compareColor = (slot: number): string => COLORS[slot % COLORS.length];

const STORAGE_KEY = 'balatro-bench:compare';

function load(): string[] {
  if (typeof window === 'undefined') return [];
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter((key): key is string => typeof key === 'string').slice(0, COMPARE_MAX);
  } catch {
    return [];
  }
}

/**
 * The signal is for rendering; `current` is what the setter compares against.
 * A signal read in the same frame as a write still answers with the value
 * before it, so two writes inside one handler would lose the first one.
 */
let current: string[] = load();
const [selection, setSelection] = createSignal<string[]>(current);

export { selection };

function commit(next: string[]): void {
  current = next;
  setSelection(next);
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
  } catch {
    // private mode: keep the in-memory choice
  }
}

export function setCompare(keys: string[]): void {
  const next = [...new Set(keys)].slice(0, COMPARE_MAX);
  if (next.length === current.length && next.every((key, i) => key === current[i])) return;
  commit(next);
}

/** The link that opens the comparison for a set of models. */
export const compareHref = (keys: string[]): string =>
  keys.length > 0 ? `#/compare?m=${keys.map(encodeURIComponent).join(',')}` : '#/compare';

export interface PairedSequenceRow {
  sequence: number;
  seeds: string[];
  reference: number;
  challengers: Array<{ key: string; score: number; delta: number }>;
}

const finiteScore = (value: unknown): value is number =>
  typeof value === 'number' && Number.isFinite(value);

/**
 * The seeds of one complete 20-run group, or null when the group is missing,
 * partial, contains an unscored or non-finite run, or repeats/omits a seed.
 */
function completeSeeds(model: ModelDetail, index: number): string[] | null {
  if (!Array.isArray(model.runs)) return null;
  const start = index * V2_SEQUENCE_LENGTH;
  const runs = model.runs.slice(start, start + V2_SEQUENCE_LENGTH);
  if (runs.length !== V2_SEQUENCE_LENGTH) return null;
  const seeds: string[] = [];
  for (const run of runs) {
    if (!run || !run.scored || !finiteScore(run.score)) return null;
    if (typeof run.seed !== 'string' || run.seed.length === 0) return null;
    seeds.push(run.seed);
  }
  return new Set(seeds).size === V2_SEQUENCE_LENGTH ? seeds : null;
}

/**
 * Paired per-sequence differences against the selected models' first model.
 * A group is paired only when every selected model has the same complete
 * 20-run block at that original sequence position: all runs scored with finite
 * scores, distinct non-empty seeds, and identical seeds in identical order.
 * Sequence numbers stay tied to the original group position, so a mismatch in
 * S2 removes only S2 instead of relabeling S3 as S2. Published one-decimal
 * sequence means are subtracted directly instead of re-averaging rounded run
 * scores.
 */
export function pairedSequenceDiffs(
  models: ModelDetail[],
): PairedSequenceRow[] {
  if (models.length === 0) return [];
  const lists = models.map(model => model.diagnostics?.sequence_scores ?? []);
  const referenceScores = lists[0];
  const rows: PairedSequenceRow[] = [];
  for (let index = 0; index < referenceScores.length; index += 1) {
    const reference = referenceScores[index];
    if (!finiteScore(reference)) continue;
    const seeds = completeSeeds(models[0], index);
    if (!seeds) continue;
    const matches = models.every((model, modelIndex) => {
      if (!finiteScore(lists[modelIndex][index])) return false;
      if (modelIndex === 0) return true;
      const candidate = completeSeeds(model, index);
      return candidate !== null &&
        candidate.every((seed, seedIndex) => seed === seeds[seedIndex]);
    });
    if (!matches) continue;
    rows.push({
      sequence: index + 1,
      seeds,
      reference,
      challengers: models.slice(1).map((model, offset) => {
        const score = lists[offset + 1][index];
        return {
          key: model.key,
          score,
          delta: roundScore(score - reference),
        };
      }),
    });
  }
  return rows;
}

/** Signed one-decimal difference with a true minus sign, such as +2.1 or −0.4. */
export const formatSigned = (value: number): string =>
  `${value > 0 ? '+' : value < 0 ? '−' : ''}${Math.abs(value).toFixed(1)}`;
