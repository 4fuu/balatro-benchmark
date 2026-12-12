import type { Component } from 'solid-js';
import { createEffect, createMemo, createSignal, onSettled } from 'solid-js';
import { compareHref, selection } from '../lib/compare';
import { applyDocumentLocale, COPY, locale, t, titleFor, toggleLocale } from '../lib/i18n';
import { route, withBatch } from '../lib/router';
import { gsap, reducedMotion } from '../lib/motion';

const SCORING_URL = 'https://github.com/4fuu/balatro-benchmark/blob/main/docs/scoring.md';
const REPO_URL = 'https://github.com/4fuu/balatro-benchmark';

export const TopNav: Component = () => {
  let header: HTMLElement | undefined;
  const [scrolled, setScrolled] = createSignal(false);

  const routeName = createMemo(() => route().name);

  createEffect(
    () => routeName(),
    () => {
      window.scrollTo({ top: 0, behavior: 'instant' as ScrollBehavior });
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
    const onScroll = () => setScrolled(window.scrollY > 12);
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });

    if (!el || reducedMotion()) {
      return () => window.removeEventListener('scroll', onScroll);
    }

    gsap.fromTo(
      el,
      { y: -18, opacity: 0 },
      { y: 0, opacity: 1, duration: 0.7, ease: 'power3.out', delay: 0.1 },
    );
    return () => window.removeEventListener('scroll', onScroll);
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
          href={SCORING_URL}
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
