export type EntryKind = 'home' | 'runs' | 'model' | 'run' | 'compare';

/** Where a page was left, stored on that history entry. */
export interface EntryView {
  kind: EntryKind;
  href: string;
  y: number;
  /** A page's selected tab, when it has one that should survive a return. */
  tab?: string;
  /** Set only when the entry is left; page-local saves leave it false. */
  restore?: boolean;
}

export interface EntryState {
  view?: EntryView;
  from?: EntryView;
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

/** Saves the current page's view, keeping any page-owned fields such as a tab. */
export function rememberEntryView(kind: EntryKind, patch: Partial<EntryView> = {}): void {
  const current = readEntryState();
  const view: EntryView = {
    ...current.view,
    kind,
    href: liveHref(),
    y: Math.max(0, window.scrollY),
    ...patch,
    restore: false,
  };
  writeEntryState({ ...current, view });
}

/** The page this entry was opened from, if the app recorded one. */
export function entrySource(): EntryView | null {
  const from = readEntryState().from;
  return from && typeof from.href === 'string' ? from : null;
}

/** The saved view for this exact URL, or null for a fresh or stale entry. */
export function entryView(): EntryView | null {
  const view = readEntryState().view;
  if (!view || normalizeHref(view.href) !== liveHref()) return null;
  return view;
}

/** The saved offset for this exact entry, or null for a fresh entry. */
export function entryScrollY(): number | null {
  const view = entryView();
  if (!view || !view.restore) return null;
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
}
