import { gsap, reducedMotion } from './motion';

const SCROLLBAR_CLASS = 'home-scroll-hidden';
/** The assisted move has one duration regardless of distance or wheel size. */
const TRANSITION_SECONDS = 0.65;
/** One intercepted notch still moves immediately and stops on its own. */
const NUDGE_SECONDS = 0.16;
/** Pulses older than this do not belong to the same downward gesture. */
const PULSE_WINDOW_MS = 250;
/** A trackpad stream arrives near the frame rate; wheel notches do not. */
const PULSE_GAP_MS = 32;
/** A one-line notch can be small, but not as small as a trackpad tick. */
const MIN_PULSE_PX = 32;
/** A full-page wheel event keeps its native page step. */
const MAX_PULSE_FRACTION = 0.6;
/** Near the board, native scrolling is enough; never pull the user back. */
const MIN_REMAINING_PX = 80;
/** Only a gesture that starts in the upper part of the first screen counts. */
const START_ZONE = 0.4;

interface Pulse {
  at: number;
  size: number;
}

type Mode = 'idle' | 'nudge' | 'board';

const clamp = (value: number, min: number, max: number): number =>
  Math.min(Math.max(value, min), max);

const maxScroll = (): number =>
  Math.max(0, document.documentElement.scrollHeight - window.innerHeight);

/** Where the browser would put `#leaderboard` for a native fragment jump. */
function landingForLeaderboard(): number | null {
  const board = document.getElementById('leaderboard');
  if (!board) return null;
  const margin = Number.parseFloat(getComputedStyle(board).scrollMarginTop) || 0;
  return clamp(board.getBoundingClientRect().top + window.scrollY - margin, 0, maxScroll());
}

/**
 * A pulse must look like a discrete mouse notch, not one sample of a trackpad
 * stream: vertical, substantial, whole-pixel, and not a page-sized step.
 * Trackpads send fractional, closely spaced deltas; page and line modes keep
 * their native stepping because this code never guesses their pixel size.
 */
function notchSize(event: WheelEvent): number | null {
  if (event.deltaMode !== WheelEvent.DOM_DELTA_PIXEL) return null;
  if (event.deltaY < MIN_PULSE_PX) return null;
  if (event.deltaY > window.innerHeight * MAX_PULSE_FRACTION) return null;
  if (Math.abs(event.deltaX) > Math.abs(event.deltaY) * 0.3) return null;
  return Math.abs(event.deltaY - Math.round(event.deltaY)) < 0.01 ? event.deltaY : null;
}

/**
 * Wheel input stays native over dialogs, inside the board, and inside any
 * vertical child scroller (including its native chaining at the edges).
 */
function keepNativeTarget(event: WheelEvent): boolean {
  if (document.querySelector('[role="dialog"][aria-modal="true"]')) return true;

  for (const node of event.composedPath()) {
    if (!(node instanceof HTMLElement)) continue;
    if (node === document.body || node === document.documentElement) break;
    if (node.id === 'leaderboard') return true;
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

export function attachHomeScroll(): () => void {
  const root = document.documentElement;
  const gutter = Math.max(0, window.innerWidth - root.clientWidth);
  root.style.setProperty('--home-scrollbar-gutter', `${gutter}px`);
  root.classList.add(SCROLLBAR_CLASS);

  let mode: Mode = 'idle';
  let lastPulse: Pulse | null = null;
  let lastWheelAt = -Infinity;
  let target = 0;
  let startFrame = 0;
  let runId = 0;
  const state = { y: 0 };
  let tween: gsap.core.Tween | null = null;

  const write = () => {
    window.scrollTo({ top: state.y, behavior: 'instant' as ScrollBehavior });
  };

  const clearMotion = () => {
    runId += 1;
    if (startFrame) {
      cancelAnimationFrame(startFrame);
      startFrame = 0;
    }
    if (tween) {
      tween.kill();
      tween = null;
    }
    target = 0;
  };

  const stop = () => {
    clearMotion();
    mode = 'idle';
    lastPulse = null;
  };

  const animateTo = (to: number, seconds: number, done: () => void) => {
    clearMotion();
    const id = runId;
    target = to;
    startFrame = requestAnimationFrame(() => {
      startFrame = 0;
      if (id !== runId) return;
      state.y = window.scrollY;
      if (Math.abs(target - state.y) < 0.5) {
        state.y = target;
        write();
        done();
        return;
      }
      tween = gsap.to(state, {
        y: target,
        duration: seconds,
        ease: 'power2.out',
        overwrite: true,
        onUpdate: write,
        onComplete: () => {
          if (id !== runId) return;
          tween = null;
          state.y = target;
          write();
          done();
        },
      });
    });
  };

  const nudge = (size: number) => {
    const from = window.scrollY;
    const to = clamp(from + size, 0, maxScroll());
    if (to <= from) return;
    mode = 'nudge';
    animateTo(to, NUDGE_SECONDS, () => {
      if (mode === 'nudge') mode = 'idle';
    });
  };

  const onWheel = (event: WheelEvent) => {
    // Event time, not handler time: a busy main thread can delay delivery of
    // two quick notches, and the gesture must still count as continuous.
    const now = event.timeStamp > 0 ? event.timeStamp : performance.now();
    const dense = now - lastWheelAt < PULSE_GAP_MS;
    lastWheelAt = now;

    if (event.defaultPrevented) return;

    if (mode === 'board') {
      if (
        event.ctrlKey ||
        event.metaKey ||
        event.altKey ||
        event.shiftKey ||
        event.deltaY <= 0 ||
        Math.abs(event.deltaX) > Math.abs(event.deltaY) * 0.3
      ) {
        stop();
        return;
      }
      // A continued downward gesture neither restarts nor extends the move.
      // The page moving under a still pointer must not count as entering the
      // board; only a new gesture after the move does.
      if (event.cancelable) event.preventDefault();
      return;
    }

    // Zoom, horizontal gestures, dialogs and child scrollers stay native,
    // and any of them ends a pending gesture.
    if (
      event.ctrlKey ||
      event.metaKey ||
      event.altKey ||
      event.shiftKey ||
      keepNativeTarget(event)
    ) {
      stop();
      return;
    }

    if (reducedMotion()) return;
    if (!event.cancelable) return;

    const size = notchSize(event);
    if (size === null) {
      if (mode === 'nudge') stop();
      lastPulse = null;
      return;
    }

    // Fine-grained streams never count, even if a light touch emits many
    // events. The notch already followed the input; a stream ends the gesture.
    if (dense) {
      if (mode === 'nudge') stop();
      lastPulse = null;
      return;
    }

    if (lastPulse && now - lastPulse.at > PULSE_WINDOW_MS) lastPulse = null;

    if (lastPulse && lastPulse.size === size) {
      const landing = landingForLeaderboard();
      if (landing !== null && landing - window.scrollY >= MIN_REMAINING_PX) {
        // The first notch already followed the wheel. The second one confirms
        // continuous intent, so take over from the current position without a
        // pause and cover the remaining distance in one fixed-duration move.
        event.preventDefault();
        mode = 'board';
        lastPulse = null;
        animateTo(landing, TRANSITION_SECONDS, () => {
          if (mode === 'board') mode = 'idle';
        });
        return;
      }
    }

    if (window.scrollY > window.innerHeight * START_ZONE) {
      lastPulse = null;
      return;
    }

    // Chrome stops making notches in a gesture cancelable once native
    // scrolling begins, so replay this first notch here; only a notch-shaped
    // event is taken, and it still moves its exact distance and stops.
    event.preventDefault();
    lastPulse = { at: now, size };
    nudge(size);
  };

  const onInterrupt = () => stop();
  const onVisibility = () => {
    if (document.hidden) stop();
  };
  const motion = window.matchMedia('(prefers-reduced-motion: reduce)');
  const onMotionChange = () => {
    if (motion.matches) stop();
  };

  window.addEventListener('wheel', onWheel, { passive: false });
  window.addEventListener('keydown', onInterrupt);
  window.addEventListener('pointerdown', onInterrupt, { passive: true });
  window.addEventListener('touchstart', onInterrupt, { passive: true });
  window.addEventListener('hashchange', onInterrupt);
  window.addEventListener('popstate', onInterrupt);
  window.addEventListener('resize', onInterrupt);
  document.addEventListener('visibilitychange', onVisibility);
  motion.addEventListener('change', onMotionChange);

  return () => {
    stop();
    window.removeEventListener('wheel', onWheel);
    window.removeEventListener('keydown', onInterrupt);
    window.removeEventListener('pointerdown', onInterrupt);
    window.removeEventListener('touchstart', onInterrupt);
    window.removeEventListener('hashchange', onInterrupt);
    window.removeEventListener('popstate', onInterrupt);
    window.removeEventListener('resize', onInterrupt);
    document.removeEventListener('visibilitychange', onVisibility);
    motion.removeEventListener('change', onMotionChange);
    root.classList.remove(SCROLLBAR_CLASS);
    root.style.removeProperty('--home-scrollbar-gutter');
  };
}
