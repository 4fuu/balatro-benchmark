import { createSignal } from 'solid-js';

export const COMPARE_MAX = 4;

/** One colour per slot, so the four compared models never share one. */
const COLORS = ['#4E8DF5', '#E6C27A', '#E5484D', '#5EC9A8'];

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
