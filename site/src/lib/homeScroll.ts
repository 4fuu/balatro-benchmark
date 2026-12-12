import { gsap } from './motion';

const PULSE_WINDOW_MS = 250;
const PULSE_GAP_MS = 8;
const MIN_PULSE_PX = 32;
const NOTCH_EPSILON_PX = 0.6;
const START_ZONE = 0.4;

function landingForLeaderboard(): number | null {
  const board = document.getElementById('leaderboard');
  if (!board) return null;
  const margin = Number.parseFloat(getComputedStyle(board).scrollMarginTop) || 0;
  const top = board.getBoundingClientRect().top + window.scrollY - margin;
  return Math.min(top, document.documentElement.scrollHeight - window.innerHeight);
}

function keepNativeTarget(event: WheelEvent, pending: boolean): boolean {
  if (document.querySelector('[role="dialog"][aria-modal="true"]')) return true;

  for (const node of event.composedPath()) {
    if (!(node instanceof HTMLElement)) continue;
    if (node === document.body || node === document.documentElement) break;
    // The first notch can move the board under a stationary pointer.
    if (node.id === 'leaderboard' && !pending) return true;
    if (node.matches('input, textarea, select') || node.isContentEditable) return true;
    if (node.scrollHeight <= node.clientHeight + 1) continue;
    if (['auto', 'scroll', 'overlay'].includes(getComputedStyle(node).overflowY)) return true;
  }
  return false;
}

export function attachHomeScroll(): () => void {
  const root = document.documentElement;
  const gutter = Math.max(0, window.innerWidth - root.clientWidth);
  root.style.setProperty('--home-scrollbar-gutter', `${gutter}px`);
  root.classList.add('home-scroll-hidden');

  const motion = window.matchMedia('(prefers-reduced-motion: reduce)');
  let lastWheelAt = -Infinity;
  let pending: { mode: number; size: number } | null = null;
  let tween: gsap.core.Tween | null = null;

  const stop = () => {
    pending = null;
    tween?.kill();
    tween = null;
  };

  const onWheel = (event: WheelEvent) => {
    const gap = event.timeStamp - lastWheelAt;
    lastWheelAt = event.timeStamp;
    const { deltaMode: mode, deltaY: size } = event;
    if (gap > PULSE_WINDOW_MS) pending = null;

    if (
      event.defaultPrevented || !event.cancelable || motion.matches ||
      event.ctrlKey || event.metaKey || event.altKey || event.shiftKey ||
      size <= 0 || Math.abs(event.deltaX) > size * 0.3
    ) return stop();

    if (tween) {
      event.preventDefault();
      return;
    }

    const pixels = mode === WheelEvent.DOM_DELTA_PIXEL;
    const notch = pixels
      ? size >= MIN_PULSE_PX && size <= window.innerHeight * 0.6
      : mode === WheelEvent.DOM_DELTA_LINE && Number.isInteger(size);
    const nearTop = window.scrollY <= window.innerHeight * START_ZONE;
    if (!notch || gap < PULSE_GAP_MS || (!pending && !nearTop)) return stop();
    if (keepNativeTarget(event, pending !== null)) return stop();

    // Repeated notches have the same size, including fractional one-line deltas.
    if (pending?.mode === mode && Math.abs(pending.size - size) <= NOTCH_EPSILON_PX) {
      pending = null;
      const landing = landingForLeaderboard();
      if (landing === null || landing - window.scrollY < 80) return;
      event.preventDefault();
      const state = { y: window.scrollY };
      tween = gsap.to(state, {
        y: landing,
        duration: 0.65,
        ease: 'power2.out',
        onUpdate: () => window.scrollTo({ top: state.y, behavior: 'instant' }),
        onComplete: () => { tween = null; },
      });
      return;
    }

    pending = nearTop ? { mode, size } : null;
    // Keep the second Chrome event cancelable. Only the browser knows the line height.
    if (pending && pixels) {
      event.preventDefault();
      window.scrollBy({ top: size, behavior: 'instant' });
    }
  };

  const controller = new AbortController();
  const { signal } = controller;
  window.addEventListener('wheel', onWheel, { passive: false, signal });
  for (const type of ['keydown', 'pointerdown', 'touchstart', 'hashchange', 'popstate', 'resize']) {
    window.addEventListener(type, stop, { passive: true, signal });
  }
  document.addEventListener('visibilitychange', stop, { signal });
  motion.addEventListener('change', stop, { signal });

  return () => {
    stop();
    controller.abort();
    root.classList.remove('home-scroll-hidden');
    root.style.removeProperty('--home-scrollbar-gutter');
  };
}
