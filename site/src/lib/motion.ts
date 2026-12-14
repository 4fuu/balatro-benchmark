import gsap from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import { onCleanup } from 'solid-js';
import { isEntryReturn } from './entry';

gsap.registerPlugin(ScrollTrigger);

// Software rendering and throttled tabs make frames slow; without this GSAP
// stretches a 350 ms tween into seconds and values appear stuck mid-count.
gsap.ticker.lagSmoothing(0);

export { gsap, ScrollTrigger };

export const reducedMotion = (): boolean =>
  typeof window !== 'undefined' &&
  window.matchMedia('(prefers-reduced-motion: reduce)').matches;

let ditherObserver: IntersectionObserver | undefined;

// One row's sweep starts this long after the row above it. The cap keeps the
// last rows of a long list from waiting on a delay longer than the sweep.
const DITHER_STAGGER_MS = 34;
const DITHER_STAGGER_MAX_MS = 238;

export const ditherDelay = (index: number): number =>
  Math.min(Math.max(0, index) * DITHER_STAGGER_MS, DITHER_STAGGER_MAX_MS);

export function createDitherReveal() {
  let host: Element | undefined;
  onCleanup(() => {
    if (host) ditherObserver?.unobserve(host);
  });

  return (el: Element) => {
    if (reducedMotion() || isEntryReturn()) return;
    ditherObserver ??= new IntersectionObserver((entries, observer) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        observer.unobserve(entry.target);
        entry.target.setAttribute('data-dither-enter', 'active');
      }
    });
    host = el;
    el.setAttribute('data-dither-enter', 'pending');
    ditherObserver.observe(el);
  };
}

/** Run `fn` after Solid has flushed the DOM for the current write. */
export const afterFlush = (fn: () => void): void => {
  queueMicrotask(() => requestAnimationFrame(fn));
};

/**
 * Reveal every `[data-reveal]` element under `root` once it scrolls into view:
 * a short rise with stagger. Returns a cleanup that reverts the gsap context.
 */
export function revealOnScroll(root: HTMLElement): () => void {
  // A reopened entry is already in place; replaying the entrance would make
  // the restored viewport look like a fresh visit.
  if (isEntryReturn()) return () => {};
  const ctx = gsap.context(() => {
    const targets = gsap.utils.toArray<HTMLElement>('[data-reveal]', root);
    if (targets.length === 0) return;

    if (reducedMotion()) {
      gsap.set(targets, { opacity: 1, y: 0 });
      return;
    }

    gsap.set(targets, { opacity: 0, y: 14 });

    const groups = new Map<HTMLElement, HTMLElement[]>();
    for (const el of targets) {
      const group = (el.closest('[data-reveal-group]') as HTMLElement | null) ?? root;
      const list = groups.get(group) ?? [];
      list.push(el);
      groups.set(group, list);
    }

    for (const [group, els] of groups) {
      ScrollTrigger.create({
        trigger: group === root ? els[0] : group,
        start: 'top 88%',
        once: true,
        onEnter: () => {
          gsap.to(els, {
            opacity: 1,
            y: 0,
            duration: 0.5,
            ease: 'power3.out',
            stagger: 0.045,
            overwrite: 'auto',
          });
        },
      });
    }
  }, root);

  return () => ctx.revert();
}

/** Smoothly swap the contents of a persistent panel (tabs). */
export function panelEnter(panel: HTMLElement): void {
  if (reducedMotion()) {
    gsap.set(panel, { opacity: 1, y: 0 });
    return;
  }
  gsap.fromTo(
    panel,
    { opacity: 0, y: 8 },
    { opacity: 1, y: 0, duration: 0.3, ease: 'power2.out', overwrite: true },
  );
}

/** Animate a collapsible block between `height: 0` and its natural height. */
export function setExpanded(el: HTMLElement, open: boolean, done?: () => void): void {
  if (reducedMotion()) {
    gsap.set(el, { height: open ? 'auto' : 0, opacity: open ? 1 : 0 });
    done?.();
    return;
  }
  gsap.to(el, {
    height: open ? 'auto' : 0,
    opacity: open ? 1 : 0,
    duration: open ? 0.34 : 0.22,
    ease: open ? 'power3.out' : 'power2.in',
    overwrite: true,
    onComplete: done,
  });
}
