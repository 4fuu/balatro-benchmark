export type EntryKind = 'home' | 'runs' | 'model' | 'run' | 'compare';

/** Where a page was left, stored on that history entry. */
export interface EntryView {
  kind: EntryKind;
  href: string;
  y: number;
}

/** The entry a detail page was opened from, stored on the detail entry. */
export interface EntrySource extends EntryView {
  /** The source entry's position in the session history. */
  index: number;
}

export interface EntryState {
  index?: number;
  view?: EntryView;
  from?: EntrySource;
}

export const normalizeHref = (href: string): string => {
  const raw = href.replace(/^#/, '') || '/';
  return `#${raw}`;
};

export const liveHref = (): string =>
  typeof location === 'undefined' ? '#/' : normalizeHref(location.hash);

export function readEntryState(): EntryState {
  if (typeof history === 'undefined') return {};
  const value = history.state;
  return value && typeof value === 'object' ? (value as EntryState) : {};
}

export function writeEntryState(next: EntryState): void {
  if (typeof history === 'undefined') return;
  history.replaceState(next, '', location.href);
}

/** The page this entry was opened from, if the app recorded one. */
export function entrySource(): EntrySource | null {
  const from = readEntryState().from;
  if (!from || typeof from.href !== 'string' || typeof from.index !== 'number') return null;
  return from;
}

/** The saved offset for this exact entry, or null for a fresh entry. */
export function entryScrollY(): number | null {
  const view = readEntryState().view;
  if (!view || normalizeHref(view.href) !== liveHref()) return null;
  return Number.isFinite(view.y) ? Math.max(0, view.y) : null;
}

/** True when the current entry is being reopened at a saved offset. */
export const isEntryReturn = (): boolean => entryScrollY() !== null;

/** Restores the current entry without easing; returns null for a fresh entry. */
export function restoreEntryScroll(): number | null {
  const y = entryScrollY();
  if (y === null) return null;
  window.scrollTo({ top: y, behavior: 'instant' as ScrollBehavior });
  return y;
}

if (typeof window !== 'undefined') {
  // The app restores per-entry offsets itself; native restoration would race
  // it and could apply a position to the wrong entry.
  history.scrollRestoration = 'manual';
  const initial = readEntryState();
  if (typeof initial.index !== 'number') writeEntryState({ ...initial, index: 0 });
}
