import { createSignal } from 'solid-js';
import { roundScore } from './scoring';
import type { Diagnostics } from './types';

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

/** A model's published sequence means; empty when the bundle has no v2 diagnostics. */
export function sequenceScores(diagnostics: Diagnostics | undefined): number[] {
  return Array.isArray(diagnostics?.sequence_scores) ? diagnostics.sequence_scores : [];
}

interface PairedSequenceRow {
  sequence: number;
  reference: number | null;
  challengers: Array<{ key: string; score: number | null; delta: number | null }>;
}

/**
 * Paired per-sequence differences against the first model. Only sequences
 * every compared model published are included, so an unfinished model never
 * contributes zeroes for sequences it has not played. Published sequence means
 * are one-decimal values already computed from unrounded run scores;
 * subtracting them avoids re-averaging the rounded per-run records.
 */
export function pairedSequenceDiffs(
  models: Array<{ key: string; diagnostics?: Diagnostics }>,
): PairedSequenceRow[] {
  if (models.length === 0) return [];
  const lists = models.map(model => sequenceScores(model.diagnostics));
  const reference = lists[0];
  const common = reference
    .map((_, index) =>
      lists.every(list => typeof list[index] === 'number' && Number.isFinite(list[index]))
        ? index
        : -1,
    )
    .filter(index => index >= 0);

  return common.map(index => {
    const ref = reference[index];
    return {
      sequence: index + 1,
      reference: ref,
      challengers: models.slice(1).map((model, offset) => {
        const score = lists[offset + 1][index];
        return {
          key: model.key,
          score,
          delta: roundScore(score - ref),
        };
      }),
    };
  });
}

/** Signed one-decimal difference with a true minus sign, such as +2.1 or −0.4. */
export const formatSigned = (value: number): string =>
  `${value > 0 ? '+' : value < 0 ? '−' : ''}${Math.abs(value).toFixed(1)}`;
