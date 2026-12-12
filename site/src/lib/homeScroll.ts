import Lenis from 'lenis';
import { gsap, ScrollTrigger } from './motion';
import { syncStickyHeads } from './sticky';

const SCROLLBAR_CLASS = 'home-scroll-hidden';

/** The smooth scroller while the home page is mounted, if any. */
let homeScrollTo: ((target: HTMLElement) => void) | null = null;

/**
 * Scroll a home-only target through Lenis. Returns false when the home page
 * is not mounted, so the router can fall back to native scrolling.
 */
export function scrollHomeTo(target: HTMLElement): boolean {
  if (!homeScrollTo) return false;
  homeScrollTo(target);
  return true;
}

/** Keys the browser turns into a native page scroll. */
const SCROLL_KEYS = new Set([
  'ArrowUp',
  'ArrowDown',
  'PageUp',
  'PageDown',
  'Home',
  'End',
  ' ',
  'Spacebar',
]);

/**
 * Home-only polish: hide the root scrollbar without moving the layout, and
 * ease wheel scrolling through Lenis. Touch, keyboard, zoom, and nested
 * scrollers stay native; reduced motion keeps everything native. The instance
 * is destroyed when the home page unmounts.
 */
export function attachHomeScroll(): () => void {
  const root = document.documentElement;
  const gutter = Math.max(0, window.innerWidth - root.clientWidth);
  root.style.setProperty('--home-scrollbar-gutter', `${gutter}px`);
  root.classList.add(SCROLLBAR_CLASS);

  const motion = window.matchMedia('(prefers-reduced-motion: reduce)');
  let lenis: Lenis | null = null;

  const syncScroll = () => {
    ScrollTrigger.update();
    // Lenis moves the table after GSAP animates the nav, before the native scroll event.
    syncStickyHeads();
  };
  const tick = (time: number) => lenis?.raf(time * 1000);

  const stop = () => {
    homeScrollTo = null;
    if (!lenis) return;
    lenis.off('scroll', syncScroll);
    gsap.ticker.remove(tick);
    lenis.destroy();
    lenis = null;
  };

  const start = () => {
    if (lenis || motion.matches) return;
    lenis = new Lenis({
      smoothWheel: true,
      syncTouch: false,
      autoRaf: false,
      allowNestedScroll: true,
    });
    lenis.on('scroll', syncScroll);
    gsap.ticker.add(tick);
    homeScrollTo = target => lenis?.scrollTo(target);
  };

  /** Let the browser take over a keyboard scroll at once, not a stale target. */
  const onKeyDown = (event: KeyboardEvent) => {
    if (!lenis || event.altKey || event.ctrlKey || event.metaKey) return;
    if (SCROLL_KEYS.has(event.key)) lenis.reset();
  };

  const onMotionChange = () => {
    if (motion.matches) stop();
    else start();
  };

  start();
  window.addEventListener('keydown', onKeyDown, { passive: true });
  motion.addEventListener('change', onMotionChange);

  return () => {
    motion.removeEventListener('change', onMotionChange);
    window.removeEventListener('keydown', onKeyDown);
    stop();
    root.classList.remove(SCROLLBAR_CLASS);
    root.style.removeProperty('--home-scrollbar-gutter');
  };
}
