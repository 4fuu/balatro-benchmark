import { gsap, reducedMotion } from './motion';

const SCROLLBAR_CLASS = 'home-scroll-hidden';
/** 1/s: a notch settles in roughly 250 ms without feeling floaty. */
const RESPONSE = 14;
/** Keep a burst of notches from turning into a long coast. */
const MAX_SPEED = 3200;
const SETTLE = 0.5;
/** Trackpads stream events near the frame rate; a wheel notch is discrete. */
const PRECISE_GAP = 16;

const isChromium = (): boolean =>
  typeof navigator !== 'undefined' && /(?:Chrome|Chromium|Edg|OPR)\//.test(navigator.userAgent);

const clamp = (value: number, min: number, max: number): number =>
  Math.min(Math.max(value, min), max);

const maxScroll = (): number =>
  Math.max(0, document.documentElement.scrollHeight - window.innerHeight);

/**
 * A wheel event is a classic mouse notch only when it is a discrete, vertical,
 * pixel delta. Trackpads send fractional deltas, diagonal deltas, or a stream
 * of small events; those keep the browser's native scrolling.
 */
function isMouseNotch(event: WheelEvent, now: number, lastAt: number, lastPreciseAt: number): boolean {
  if (event.deltaMode !== WheelEvent.DOM_DELTA_PIXEL) return false;
  if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return false;
  if (event.deltaX !== 0 || (event.deltaZ ?? 0) !== 0) return false;

  const delta = event.deltaY;
  const size = Math.abs(delta);
  const gap = lastAt > 0 ? now - lastAt : Infinity;
  const precise =
    !Number.isInteger(delta) || size < 50 || size % 10 !== 0 || gap < PRECISE_GAP;
  if (precise || now - lastPreciseAt < 120) return false;
  return true;
}

/**
 * Leave wheel events inside a scrollable child (filter lists, textareas) to
 * the browser, including its native scroll chaining at the edges.
 */
function inNestedScroller(event: WheelEvent): boolean {
  for (const node of event.composedPath()) {
    if (!(node instanceof HTMLElement)) continue;
    if (node === document.body || node === document.documentElement) break;
    if (node.tagName === 'INPUT' || node.tagName === 'TEXTAREA' || node.tagName === 'SELECT') {
      return true;
    }
    if (node.isContentEditable) return true;

    const overflow = getComputedStyle(node).overflowY;
    if (overflow !== 'auto' && overflow !== 'scroll' && overflow !== 'overlay') continue;
    if (node.scrollHeight <= node.clientHeight + 1) continue;
    return true;
  }
  return false;
}

/**
 * Home-only page polish: hide the page scrollbar and ease discrete mouse
 * wheel notches, while every other input keeps native scrolling.
 */
export function attachHomeScroll(): () => void {
  const root = document.documentElement;
  const gutter = Math.max(0, window.innerWidth - root.clientWidth);
  root.style.setProperty('--home-scrollbar-gutter', `${gutter}px`);
  root.classList.add(SCROLLBAR_CLASS);

  let current = 0;
  let target = 0;
  let running = false;
  let lastFrame = 0;
  let lastWheelAt = 0;
  let lastPreciseAt = -Infinity;
  let lastDirection = 0;

  const write = () => {
    window.scrollTo({ top: current, behavior: 'instant' as ScrollBehavior });
  };

  const tick = () => {
    const now = performance.now();
    const dt = Math.min(Math.max(now - lastFrame, 0), 250) / 1000;
    lastFrame = now;

    const limit = maxScroll();
    target = clamp(target, 0, limit);
    const distance = target - current;
    if (Math.abs(distance) < SETTLE) {
      current = target;
      write();
      stop();
      return;
    }

    // A slow frame must not stretch the tween: on a 10 fps device the next
    // frame should carry most of the remaining distance, not 3% of it.
    const eased = distance * (1 - Math.exp(-dt * RESPONSE));
    const step = MAX_SPEED * dt;
    current = clamp(current + clamp(eased, -step, step), 0, limit);
    write();
  };

  const start = () => {
    if (running) return;
    running = true;
    lastFrame = performance.now();
    gsap.ticker.add(tick);
  };

  const stop = () => {
    if (!running) return;
    running = false;
    gsap.ticker.remove(tick);
  };

  const onWheel = (event: WheelEvent) => {
    if (event.defaultPrevented || !event.cancelable || !isChromium()) return;

    const now = performance.now();
    const lastAt = lastWheelAt;
    lastWheelAt = now;

    if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey || reducedMotion()) {
      stop();
      return;
    }

    if (!isMouseNotch(event, now, lastAt, lastPreciseAt)) {
      lastPreciseAt = now;
      stop();
      return;
    }

    if (inNestedScroller(event)) {
      stop();
      return;
    }

    if (!running) {
      current = window.scrollY;
      target = current;
    } else if (lastDirection !== 0 && Math.sign(event.deltaY) !== lastDirection) {
      // A burst can leave the target far ahead; pull it back so a reversed
      // notch turns the page immediately instead of coasting the old way.
      current = window.scrollY;
      target = current;
    }
    lastDirection = Math.sign(event.deltaY);

    const limit = maxScroll();
    const next = clamp(target + event.deltaY, 0, limit);
    if (next === target && Math.abs(current - target) < SETTLE) {
      stop();
      return;
    }

    event.preventDefault();
    target = next;
    start();
  };

  const onResize = () => {
    if (!running) {
      current = window.scrollY;
      target = current;
      return;
    }
    target = clamp(target, 0, maxScroll());
  };

  const motion = window.matchMedia('(prefers-reduced-motion: reduce)');
  const onMotionChange = () => {
    if (motion.matches) stop();
  };
  const onVisibility = () => {
    if (document.hidden) stop();
  };

  window.addEventListener('wheel', onWheel, { passive: false });
  window.addEventListener('keydown', stop);
  window.addEventListener('pointerdown', stop, { passive: true });
  window.addEventListener('touchstart', stop, { passive: true });
  window.addEventListener('hashchange', stop);
  window.addEventListener('resize', onResize);
  document.addEventListener('visibilitychange', onVisibility);
  motion.addEventListener('change', onMotionChange);

  return () => {
    stop();
    window.removeEventListener('wheel', onWheel);
    window.removeEventListener('keydown', stop);
    window.removeEventListener('pointerdown', stop);
    window.removeEventListener('touchstart', stop);
    window.removeEventListener('hashchange', stop);
    window.removeEventListener('resize', onResize);
    document.removeEventListener('visibilitychange', onVisibility);
    motion.removeEventListener('change', onMotionChange);
    root.classList.remove(SCROLLBAR_CLASS);
    root.style.removeProperty('--home-scrollbar-gutter');
  };
}
