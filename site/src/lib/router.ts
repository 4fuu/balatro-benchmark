import { createSignal } from 'solid-js';
import { resolvedBatchId } from './data';
import { scrollHomeTo } from './homeScroll';

const SCORING_V1 = 'https://github.com/4fuu/balatro-benchmark/blob/main/docs/scoring-v1.md';
const SCORING_V2 = 'https://github.com/4fuu/balatro-benchmark/blob/main/docs/scoring.md';

export const scoringHref = (standard: string | null | undefined): string =>
  standard === 'v1' ? SCORING_V1 : SCORING_V2;

export const scoringLabel = (standard: string | null | undefined): string =>
  standard === 'v1' ? 'docs/scoring-v1.md' : 'docs/scoring.md';

export type RouteName = 'home' | 'runs' | 'model' | 'run' | 'compare';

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

if (typeof window !== 'undefined') {
  window.addEventListener('hashchange', () => setRoute(parse(location.hash)));
}

export { route };

export function navigate(to: string, options?: { replace?: boolean }): void {
  if (location.hash === to) return;
  if (options?.replace) {
    // replaceState fires no hashchange, so the route is updated here.
    history.replaceState(null, '', to);
    setRoute(parse(to));
    return;
  }
  location.hash = to;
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
  history.replaceState(history.state, '', `#${path || '/'}${next ? `?${next}` : ''}`);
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
