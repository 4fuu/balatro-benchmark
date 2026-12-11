import type { Component } from 'solid-js';
import { createEffect, createMemo, createSignal, onSettled } from 'solid-js';
import { applyDocumentLocale, COPY, locale, t, titleFor, toggleLocale } from '../lib/i18n';
import { route } from '../lib/router';

const SCORING_URL = 'https://github.com/4fuu/balatro-benchmark/blob/main/docs/scoring.md';
const REPO_URL = 'https://github.com/4fuu/balatro-benchmark';

export const TopNav: Component = () => {
  const [scrolled, setScrolled] = createSignal(false);

  onSettled(() => {
    const onScroll = () => setScrolled(window.scrollY > 8);
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  });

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
      const page = name === 'home' ? t(COPY.nav.leaderboard) : t(COPY.nav.runs);
      applyDocumentLocale(lang, titleFor(page));
    },
  );

  const active = createMemo(() => (routeName() === 'runs' ? 'runs' : 'home'));

  const linkClass = (key: string) => ({
    'text-[13px] transition-colors duration-150': true,
    'text-ink': active() === key,
    'text-ink-2 hover:text-ink': active() !== key,
  });

  return (
    <header
      class="fixed inset-x-0 top-0 z-40 h-[60px] transition-colors duration-300"
      style={{
        'background-color': scrolled() ? 'rgba(6, 7, 10, 0.72)' : 'rgba(6, 7, 10, 0.35)',
        'backdrop-filter': 'blur(14px) saturate(140%)',
        '-webkit-backdrop-filter': 'blur(14px) saturate(140%)',
        'border-bottom': '1px solid var(--hairline)',
      }}
    >
      <div class="shell flex h-full items-center justify-between gap-4">
        <a href="#/" class="group flex items-center gap-2.5 text-ink" aria-label="Balatro Bench">
          <span class="block h-[9px] w-[9px] rotate-45 border border-gold/70 transition-transform duration-300 group-hover:rotate-[135deg]" />
          <span class="text-[14px] font-medium tracking-[0.01em]">{t(COPY.brand)}</span>
          <span class="num rounded-full bg-[rgba(245,242,235,0.06)] px-1.5 py-[2px] text-[10.5px] leading-none text-ink-2">
            {t(COPY.brandTag)}
          </span>
        </a>

        <nav class="flex items-center gap-4 sm:gap-6">
          <a href="#/" class={linkClass('home')}>
            {t(COPY.nav.leaderboard)}
          </a>
          <a href="#/runs" class={linkClass('runs')}>
            {t(COPY.nav.runs)}
          </a>
          <a href={SCORING_URL} target="_blank" rel="noreferrer" class="link-quiet text-[13px]">
            {t(COPY.nav.standard)}
          </a>
          <a href={REPO_URL} target="_blank" rel="noreferrer" class="link-quiet hidden text-[13px] sm:inline">
            {t(COPY.nav.github)}
          </a>
          <button
            type="button"
            class="lang"
            aria-label="切换语言 / Switch language"
            onClick={() => toggleLocale()}
          >
            <span data-on={locale() === 'zh' ? 'true' : 'false'}>中</span>
            <span class="mx-1 text-ink-3">/</span>
            <span data-on={locale() === 'en' ? 'true' : 'false'}>EN</span>
          </button>
        </nav>
      </div>
    </header>
  );
};
