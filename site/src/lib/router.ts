import { createSignal } from 'solid-js';
import { resolvedBatchId } from './data';
import {
  entrySource,
  liveHref,
  normalizeHref,
  readEntryState,
  writeEntryState,
  type EntryKind,
  type EntrySource,
  type EntryView,
} from './entry';
import { scrollHomeTo } from './homeScroll';

const SCORING_V1 = 'https://github.com/4fuu/balatro-benchmark/blob/main/docs/scoring-v1.md';
const SCORING_V2 = 'https://github.com/4fuu/balatro-benchmark/blob/main/docs/scoring.md';

export const scoringHref = (standard: string | null | undefined): string =>
  standard === 'v1' ? SCORING_V1 : SCORING_V2;

export const scoringLabel = (standard: string | null | undefined): string =>
  standard === 'v1' ? 'docs/scoring-v1.md' : 'docs/scoring.md';

export type RouteName = EntryKind;

export interface Route {
  name: RouteName;
  param: string;
  /** The raw path, without the query string. */
  path: string;
  query: URLSearchParams;
}

function parse(hash: string): Route {
  const raw = hash.replace(/^#/, '') || '/';
  const [pathname, search = ''] = raw.split('?');
  const segments = pathname.split('/').filter(Boolean);
  const query = new URLSearchParams(search);
  const path = pathname || '/';

  if (segments.length === 0) return { name: 'home', param: '', path, query };
  if (segments[0] === 'runs') return { name: 'runs', param: '', path, query };
  if (segments[0] === 'compare') return { name: 'compare', param: '', path, query };
  if (segments[0] === 'model' && segments[1]) {
    return { name: 'model', param: decodeURIComponent(segments[1]), path, query };
  }
  if (segments[0] === 'run' && segments[1]) {
    return { name: 'run', param: decodeURIComponent(segments[1]), path, query };
  }
  return { name: 'home', param: '', path, query };
}

const [route, setRoute] = createSignal<Route>(
  typeof location === 'undefined' ? parse('/') : parse(location.hash),
);

let syncedHash = liveHref();

function syncFromLocation(): void {
  const next = liveHref();
  if (next === syncedHash) return;
  syncedHash = next;
  setRoute(parse(next));
}

const currentView = (): EntryView => ({
  kind: route().name,
  href: liveHref(),
  y: Math.max(0, window.scrollY),
});

/** Records this entry's own view, then pushes the next page as a new entry. */
function pushFromHere(to: string): void {
  const target = normalizeHref(to);
  if (target === liveHref()) return;
  const current = readEntryState();
  const index = typeof current.index === 'number' ? current.index : 0;
  const view = currentView();
  writeEntryState({ ...current, index, view });
  const from: EntrySource = { ...view, index };
  history.pushState({ index: index + 1, from }, '', target);
  syncedHash = target;
  setRoute(parse(target));
}

if (typeof window !== 'undefined') {
  window.addEventListener('hashchange', syncFromLocation);
  window.addEventListener('popstate', syncFromLocation);
  document.addEventListener('click', event => {
    if (event.defaultPrevented || event.button !== 0) return;
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const target = event.target;
    if (!(target instanceof Element)) return;
    const anchor = target.closest('a[href]') as HTMLAnchorElement | null;
    if (!anchor || anchor.hasAttribute('download')) return;
    const anchorTarget = anchor.getAttribute('target');
    if (anchorTarget && anchorTarget !== '_self') return;
    const href = anchor.getAttribute('href') ?? '';
    if (!href.startsWith('#')) return;
    const next = normalizeHref(href);
    if (next === liveHref()) return;
    event.preventDefault();
    pushFromHere(next);
  });
}

export { route };

/**
 * Opens a page as a new history entry and records where it was opened from.
 * The source entry keeps its own scroll view, so going back restores it.
 */
export function navigate(to: string, options?: { replace?: boolean }): void {
  const target = normalizeHref(to);
  if (target === liveHref()) return;
  if (options?.replace) {
    // replaceState fires no hashchange, so the route is updated here. The
    // entry now names a different page, so its old view no longer applies.
    const current = readEntryState();
    history.replaceState({ index: current.index, from: current.from }, '', target);
    syncedHash = target;
    setRoute(parse(target));
    return;
  }
  pushFromHere(target);
}

/**
 * Returns to the entry this page was opened from. It moves through the
 * existing history by that entry's index, so repeated use cannot create a
 * duplicate page or a back-and-forth loop. Only an unreachable source is
 * pushed as a new entry.
 */
export function returnToSource(): boolean {
  const source = entrySource();
  if (!source) return false;
  const current = readEntryState();
  const index = typeof current.index === 'number' ? current.index : 0;
  const view = currentView();
  // Save this page's view too, so stepping forward to it later restores it.
  writeEntryState({ ...current, index, view });
  const delta = source.index - index;
  if (delta < 0) {
    history.go(delta);
    return true;
  }
  if (delta === 0) return true;

  const target = normalizeHref(source.href);
  if (target === liveHref()) return true;
  history.pushState(
    {
      index: index + 1,
      from: { ...view, index },
      view: { kind: source.kind, href: source.href, y: source.y },
    },
    '',
    target,
  );
  syncedHash = target;
  setRoute(parse(target));
  return true;
}

/**
 * Rewrites the query string of the current route. A filter change replaces
 * the history entry, so the back button leaves the page instead of stepping
 * through every keystroke; navigation between pages still pushes.
 */
export function setQuery(
  mutate: (params: URLSearchParams) => void,
  options?: { replace?: boolean },
): void {
  // Read the live hash, not the route signal: the resolved batch may have been
  // canonicalized into the URL without rerouting the page.
  const raw =
    typeof location === 'undefined' ? route().path : location.hash.replace(/^#/, '') || '/';
  const [path, search = ''] = raw.split('?');
  const params = new URLSearchParams(search);
  mutate(params);
  const next = params.toString();
  navigate(`#${path || '/'}${next ? `?${next}` : ''}`, options);
}

/**
 * Locks the official batch that was actually resolved into the address bar,
 * preserving every filter already there. The root bundle has no batch id, so
 * switching to it removes any stale `batch` value instead.
 */
export function lockBatchInUrl(id: string | null): void {
  if (typeof location === 'undefined') return;
  const raw = location.hash.replace(/^#/, '') || '/';
  const [path, search = ''] = raw.split('?');
  const params = new URLSearchParams(search);
  if (params.get('batch') === id) return;
  if (id) params.set('batch', id);
  else params.delete('batch');
  const next = params.toString();
  const nextHref = normalizeHref(`#${path || '/'}${next ? `?${next}` : ''}`);
  if (nextHref === liveHref()) return;
  // The entry now names a different URL, so any saved offset is stale.
  const current = readEntryState();
  history.replaceState({ index: current.index, from: current.from }, '', nextHref);
  syncedHash = nextHref;
}

/** Keeps the resolved official batch on an internal link. */
export function withBatch(path: string): string {
  const batch = resolvedBatchId();
  if (!batch) return path;
  const [target, search = ''] = path.split('?');
  const params = new URLSearchParams(search);
  if (!params.has('batch')) params.set('batch', batch);
  const query = params.toString();
  return `${target}${query ? `?${query}` : ''}`;
}

export function scrollToId(id: string): void {
  const el = document.getElementById(id);
  if (!el) return;
  if (scrollHomeTo(el)) return;
  el.scrollIntoView({ behavior: 'smooth', block: 'start' });
}
