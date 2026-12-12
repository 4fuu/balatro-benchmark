import { createSignal } from 'solid-js';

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
  const params = new URLSearchParams(route().query);
  mutate(params);
  const search = params.toString();
  navigate(`#${route().path}${search ? `?${search}` : ''}`, options);
}

/** Keeps the selected batch on an internal link, so navigation never changes it. */
export function withBatch(path: string): string {
  const batch = route().query.get('batch');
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
  el.scrollIntoView({ behavior: 'smooth', block: 'start' });
}
