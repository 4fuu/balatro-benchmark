import gsap from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import { onCleanup } from 'solid-js';

gsap.registerPlugin(ScrollTrigger);

// Software rendering and throttled tabs make frames slow; without this GSAP
// stretches a 350 ms tween into seconds and values appear stuck mid-count.
gsap.ticker.lagSmoothing(0);

export { gsap, ScrollTrigger };

export const reducedMotion = (): boolean =>
  typeof window !== 'undefined' &&
  window.matchMedia('(prefers-reduced-motion: reduce)').matches;

const REVEAL_SECONDS = 0.9;
/** Share of the timeline spent spreading bar starts; the rest is each rise. */
const STAGGER_SHARE = 0.55;

let ditherObserver: IntersectionObserver | undefined;
let ditherBarObserver: IntersectionObserver | undefined;

/** Bars in reading order, with each item's stack ordered from its base up. */
function barsInGroup(group: Element): HTMLElement[] {
  const seen = new Set<HTMLElement>();
  const bars: HTMLElement[] = [];
  const add = (bar: HTMLElement) => {
    if (seen.has(bar)) return;
    seen.add(bar);
    bars.push(bar);
  };

  for (const item of group.querySelectorAll<HTMLElement>('[data-dither-item]')) {
    const nested = Array.from(item.querySelectorAll<HTMLElement>('[data-dither-bar]'));
    if (item.hasAttribute('data-dither-bar')) nested.push(item);
    nested.sort(
      (a, b) => b.getBoundingClientRect().bottom - a.getBoundingClientRect().bottom,
    );
    nested.forEach(add);
  }

  for (const bar of group.querySelectorAll<HTMLElement>('[data-dither-bar]')) add(bar);
  return bars;
}

/** Grow a group's bars once, bottom-up, within one 900 ms wave. */
function revealDitherBars(group: Element): void {
  group.setAttribute('data-dither-enter', 'active');
  const bars = barsInGroup(group);
  if (bars.length === 0 || reducedMotion()) return;

  gsap.set(bars, { transformOrigin: 'bottom center', scaleY: 0 });
  const duration = bars.length > 1 ? REVEAL_SECONDS * (1 - STAGGER_SHARE) : REVEAL_SECONDS;
  const stagger = bars.length > 1 ? (REVEAL_SECONDS * STAGGER_SHARE) / (bars.length - 1) : 0;

  gsap.to(bars, {
    scaleY: 1,
    duration,
    ease: 'power2.out',
    stagger,
    overwrite: 'auto',
    onComplete: () => gsap.set(bars, { clearProps: 'transform' }),
  });
}

function barObserver(): IntersectionObserver {
  ditherBarObserver ??= new IntersectionObserver(
    (entries, observer) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        observer.unobserve(entry.target);
        revealDitherBars(entry.target);
      }
    },
    // Match revealOnScroll's 88% line so a card's own fade does not hide the wave.
    { rootMargin: '0px 0px -12% 0px' },
  );
  return ditherBarObserver;
}

/**
 * Reveal a dither meter or bar group on first view. Hosts marked as groups
 * also carry the hover/focus state that brightens one item and dims its peers.
 */
export function createDitherReveal() {
  let host: Element | undefined;
  let controller: AbortController | undefined;
  let hovered: HTMLElement | undefined;
  let focused: HTMLElement | undefined;
  let active: HTMLElement | undefined;

  const setActive = (item?: HTMLElement) => {
    if (active === item) return;
    active?.removeAttribute('data-dither-active');
    active = item;
    if (item) {
      item.setAttribute('data-dither-active', '');
      host?.setAttribute('data-dither-focus', '');
    } else {
      host?.removeAttribute('data-dither-focus');
    }
  };

  const hasVisibleBar = (item: HTMLElement): boolean => {
    if (item.hasAttribute('data-dither-bar') && item.offsetHeight > 0) return true;
    return Array.from(item.querySelectorAll<HTMLElement>('[data-dither-bar]')).some(
      bar => bar.offsetHeight > 0,
    );
  };

  const sync = () => {
    const item = hovered && hasVisibleBar(hovered) ? hovered : focused;
    setActive(item && hasVisibleBar(item) ? item : undefined);
  };

  const itemAt = (target: EventTarget | null): HTMLElement | undefined => {
    if (!(target instanceof Element)) return undefined;
    const item = target.closest<HTMLElement>('[data-dither-item]');
    return item && host?.contains(item) ? item : undefined;
  };

  const bindFocus = (el: Element, signal: AbortSignal) => {
    el.addEventListener(
      'pointerover',
      event => {
        const item = itemAt(event.target);
        if (item === hovered) return;
        hovered = item;
        sync();
      },
      { signal },
    );
    el.addEventListener(
      'pointerleave',
      () => {
        hovered = undefined;
        sync();
      },
      { signal },
    );
    el.addEventListener(
      'focusin',
      event => {
        const item = itemAt(event.target);
        if (!item) return;
        focused = item;
        sync();
      },
      { signal },
    );
    el.addEventListener(
      'focusout',
      event => {
        const next = (event as FocusEvent).relatedTarget;
        if (focused && next instanceof Node && focused.contains(next)) return;
        focused = undefined;
        sync();
      },
      { signal },
    );
  };

  onCleanup(() => {
    if (host) {
      ditherObserver?.unobserve(host);
      ditherBarObserver?.unobserve(host);
      gsap.killTweensOf(host.querySelectorAll('[data-dither-bar]'));
    }
    controller?.abort();
  });

  return (el: Element) => {
    controller?.abort();
    if (host) {
      ditherObserver?.unobserve(host);
      ditherBarObserver?.unobserve(host);
      host.removeAttribute('data-dither-focus');
      gsap.killTweensOf(host.querySelectorAll('[data-dither-bar]'));
    }
    active?.removeAttribute('data-dither-active');
    host = el;
    hovered = undefined;
    focused = undefined;
    active = undefined;
    controller = new AbortController();
    const { signal } = controller;

    queueMicrotask(() => {
      if (signal.aborted || host !== el) return;
      const isGroup = el.hasAttribute('data-dither-group');
      if (isGroup) bindFocus(el, signal);
      if (reducedMotion()) return;

      el.setAttribute('data-dither-enter', 'pending');
      if (isGroup) {
        barObserver().observe(el);
        return;
      }
      ditherObserver ??= new IntersectionObserver((entries, observer) => {
        for (const entry of entries) {
          if (!entry.isIntersecting) continue;
          observer.unobserve(entry.target);
          entry.target.setAttribute('data-dither-enter', 'active');
        }
      });
      ditherObserver.observe(el);
    });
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
