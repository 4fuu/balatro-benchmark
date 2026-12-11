import { createSignal } from 'solid-js';

export type RouteName = 'home' | 'runs' | 'model' | 'run';

export interface Route {
  name: RouteName;
  param: string;
  query: URLSearchParams;
}

function parse(hash: string): Route {
  const raw = hash.replace(/^#/, '') || '/';
  const [pathname, search = ''] = raw.split('?');
  const segments = pathname.split('/').filter(Boolean);
  const query = new URLSearchParams(search);

  if (segments.length === 0) return { name: 'home', param: '', query };
  if (segments[0] === 'runs') return { name: 'runs', param: '', query };
  if (segments[0] === 'model' && segments[1]) {
    return { name: 'model', param: decodeURIComponent(segments[1]), query };
  }
  if (segments[0] === 'run' && segments[1]) {
    return { name: 'run', param: decodeURIComponent(segments[1]), query };
  }
  return { name: 'home', param: '', query };
}

const [route, setRoute] = createSignal<Route>(
  typeof location === 'undefined' ? parse('/') : parse(location.hash),
);

if (typeof window !== 'undefined') {
  window.addEventListener('hashchange', () => setRoute(parse(location.hash)));
}

export { route };

export function navigate(to: string): void {
  if (location.hash === to) return;
  location.hash = to;
}

export function scrollToId(id: string): void {
  const el = document.getElementById(id);
  if (!el) return;
  el.scrollIntoView({ behavior: 'smooth', block: 'start' });
}
