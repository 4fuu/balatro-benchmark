import type { Component } from 'solid-js';
import { createEffect, createMemo, createSignal, onSettled } from 'solid-js';
import { compareHref, selection } from '../lib/compare';
import { resolvedStandard } from '../lib/data';
import { applyDocumentLocale, COPY, locale, t, titleFor, toggleLocale } from '../lib/i18n';
import { route, scoringHref, withBatch } from '../lib/router';
import { afterFlush, gsap, reducedMotion } from '../lib/motion';
import { setNavCollapseProgress } from '../lib/sticky';

const REPO_URL = 'https://github.com/4fuu/balatro-benchmark';
const HIDE_DELTA = 24;
const SHOW_DELTA = 12;
const BOTTOM_GUARD = 72;

export const TopNav: Component = () => {
  let header: HTMLElement | undefined;
  const [scrolled, setScrolled] = createSignal(false);
  let collapsed = false;

  let lastY = 0;
  let up = 0;
  let down = 0;
  let focusWithin = false;
  let routeSettling = false;
  let reduce = reducedMotion();
  const collapse = { value: 0 };
  let collapseTween: ReturnType<typeof gsap.to> | undefined;

  const routeName = createMemo(() => route().name);
  const pageKey = createMemo(() => `${route().name}:${route().param}`);

  const renderCollapse = () => {
    header?.style.setProperty('--nav-hide', collapse.value.toFixed(3));
    setNavCollapseProgress(collapse.value);
  };

  const setNavCollapsed = (hidden: boolean, instant = false) => {
    collapsed = hidden;
    collapseTween?.kill();
    collapseTween = undefined;

    const target = hidden ? 1 : 0;
    if (instant || reduce || collapse.value === target) {
      collapse.value = target;
      renderCollapse();
      return;
    }
    collapseTween = gsap.to(collapse, {
      value: target,
      duration: 0.28,
      ease: 'power2.out',
      overwrite: true,
      onUpdate: renderCollapse,
    });
  };

  createEffect(
    () => pageKey(),
    () => {
      lastY = window.scrollY;
      up = 0;
      down = 0;
      focusWithin = false;
      routeSettling = true;
      setNavCollapsed(false, true);
      // The router and the page restore the entry's offset in this update.
      // Read it once more before the next frame so the first scroll event
      // measures direction from the restored position, not the old page's.
      afterFlush(() => {
        lastY = window.scrollY;
        up = 0;
        down = 0;
        routeSettling = false;
      });
    },
  );

  createEffect(
    () => [locale(), routeName()] as const,
    ([lang, name]) => {
      const page =
        name === 'home' ? t(COPY.nav.leaderboard) : name === 'compare' ? t(COPY.nav.compare) : t(COPY.nav.runs);
      applyDocumentLocale(lang, titleFor(page));
    },
  );

  const active = createMemo(() =>
    routeName() === 'runs' ? 'runs' : routeName() === 'compare' ? 'compare' : 'home',
  );
  const compareLink = createMemo(() => compareHref(selection()));

  onSettled(() => {
    const el = header;
    lastY = window.scrollY;
    renderCollapse();

    const onScroll = () => {
      const rawY = window.scrollY;
      setScrolled(rawY > 12);

      if (routeSettling) {
        lastY = Math.max(0, rawY);
        up = 0;
        down = 0;
        return;
      }

      if (routeName() !== 'home' || reduce) {
        lastY = Math.max(0, rawY);
        up = 0;
        down = 0;
        if (collapsed) setNavCollapsed(false, true);
        return;
      }

      const max = Math.max(0, document.documentElement.scrollHeight - window.innerHeight);
      const y = Math.max(0, Math.min(rawY, max));
      const delta = y - lastY;
      lastY = y;

      if (y <= 1) {
        up = 0;
        down = 0;
        if (collapsed) setNavCollapsed(false, true);
        return;
      }
      if (Math.abs(delta) < 0.5) return;

      if (delta > 0) {
        up = 0;
        if (collapsed || focusWithin) return;
        down += delta;
        if (down < HIDE_DELTA || y < Math.min(window.innerHeight, max)) return;
        down = 0;
        setNavCollapsed(true);
        return;
      }

      down = 0;
      if (!collapsed) return;
      up += -delta;
      if (up < SHOW_DELTA) return;
      // A rubber-band bounce at the footer can report a brief upward delta.
      // Stay hidden until the reader has actually left the bottom edge; keep
      // the accumulated travel so crossing the guard reveals immediately.
      if (max - y < BOTTOM_GUARD) return;
      up = 0;
      setNavCollapsed(false);
    };

    const onFocusIn = (event: FocusEvent) => {
      up = 0;
      down = 0;
      setNavCollapsed(false, true);
      focusWithin =
        event.target instanceof Element && event.target.matches(':focus-visible');
    };

    const onFocusOut = (event: FocusEvent) => {
      const next = event.relatedTarget;
      if (el && next instanceof Node && el.contains(next)) return;
      focusWithin = false;
    };

    const motion = window.matchMedia('(prefers-reduced-motion: reduce)');
    const onMotionChange = () => {
      reduce = motion.matches;
      if (!reduce) return;
      up = 0;
      down = 0;
      setNavCollapsed(false, true);
    };

    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    el?.addEventListener('focusin', onFocusIn);
    el?.addEventListener('focusout', onFocusOut);
    motion.addEventListener('change', onMotionChange);

    if (el && !reduce) {
      gsap.fromTo(
        el,
        { y: -18, opacity: 0 },
        { y: 0, opacity: 1, duration: 0.7, ease: 'power3.out', delay: 0.1 },
      );
    }

    return () => {
      window.removeEventListener('scroll', onScroll);
      el?.removeEventListener('focusin', onFocusIn);
      el?.removeEventListener('focusout', onFocusOut);
      motion.removeEventListener('change', onMotionChange);
      collapseTween?.kill();
      collapse.value = 0;
      el?.style.removeProperty('--nav-hide');
      setNavCollapseProgress(0);
    };
  });

  return (
    <header
      ref={el => (header = el)}
      class="pointer-events-none fixed inset-x-0 top-4 z-50 flex justify-center px-3"
    >
      <nav
        aria-label="Primary"
        data-scrolled={scrolled() ? 'true' : 'false'}
        class="nav-capsule pointer-events-auto flex h-[44px] max-w-[calc(100vw-24px)] items-center gap-0.5 rounded-full px-1.5"
      >
        <a
          href={withBatch('#/')}
          aria-label="Balatro Bench"
          class="group flex h-[30px] w-[30px] shrink-0 items-center justify-center rounded-full transition-colors hover:bg-[rgba(245,242,235,0.06)]"
        >
          <span class="block h-[9px] w-[9px] rotate-45 border border-gold/70 transition-transform duration-300 group-hover:rotate-[135deg]" />
        </a>

        <a
          href={withBatch('#/')}
          class="nav-link"
          data-active={active() === 'home' ? 'true' : 'false'}
        >
          {t(COPY.nav.leaderboard)}
        </a>
        <a
          href={withBatch('#/runs')}
          class="nav-link"
          data-active={active() === 'runs' ? 'true' : 'false'}
        >
          {t(COPY.nav.runs)}
        </a>
        <a
          href={withBatch(compareLink())}
          class="nav-link"
          data-active={active() === 'compare' ? 'true' : 'false'}
        >
          {t(COPY.nav.compare)}
        </a>
        <a
          href={scoringHref(resolvedStandard())}
          target="_blank"
          rel="noreferrer"
          class="nav-link nav-link-docs"
        >
          {t(COPY.nav.standard)}
          <span aria-hidden="true" class="text-[10px] text-ink-3">
            ↗
          </span>
        </a>
        <a href={REPO_URL} target="_blank" rel="noreferrer" class="nav-link nav-link-wide">
          {t(COPY.nav.github)}
        </a>

        <span aria-hidden="true" class="nav-divider mx-1.5 shrink-0" />

        <button
          type="button"
          class="lang shrink-0"
          aria-label="切换语言 / Switch language"
          onClick={() => toggleLocale()}
        >
          <span data-on={locale() === 'zh' ? 'true' : 'false'}>中</span>
          <span class="mx-1 text-ink-3">/</span>
          <span data-on={locale() === 'en' ? 'true' : 'false'}>EN</span>
        </button>
      </nav>
    </header>
  );
};
