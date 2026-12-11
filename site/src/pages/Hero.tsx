import type { Component } from 'solid-js';
import { createSignal, onSettled } from 'solid-js';
import { BalatroStage3D } from '../components/BalatroStage3D';
import { COPY, locale, t } from '../lib/i18n';
import { gsap, reducedMotion } from '../lib/motion';

const SCORING_URL = 'https://github.com/4fuu/balatro-benchmark/blob/main/docs/scoring.md';

export const Hero: Component = () => {
  let root: HTMLElement | undefined;
  const [dim, setDim] = createSignal(0);

  onSettled(() => {
    const el = root;
    if (!el) return;

    // The stage recedes into the dark as the leaderboard scrolls in.
    const onScroll = () => {
      const vh = window.innerHeight || 1;
      setDim(Math.max(0, Math.min(1, window.scrollY / (vh * 0.62))));
    };
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    const stopScroll = () => window.removeEventListener('scroll', onScroll);
    const ctx = gsap.context(() => {
      const items = gsap.utils.toArray<HTMLElement>('[data-hero]', el);
      if (reducedMotion()) {
        gsap.set(items, { opacity: 1, y: 0 });
        return;
      }
      gsap.set(items, { opacity: 0, y: 28 });
      gsap
        .timeline({ defaults: { ease: 'power3.out' } })
        .to(items, { opacity: 1, y: 0, duration: 0.85, stagger: 0.09 }, 0.15);
    }, el);
    return () => {
      stopScroll();
      ctx.revert();
    };
  });

  return (
    <section ref={el => (root = el)} class="hero relative z-10">
      {/* The stage is the first child, so every later sibling paints over it
          and no ancestor stacking context can hide it. */}
      <BalatroStage3D />
      <div
        aria-hidden="true"
        class="pointer-events-none absolute inset-0"
        style={{ 'background-color': 'var(--scrim)', opacity: dim() }}
      />
      <div aria-hidden="true" class="hero-scrim pointer-events-none absolute inset-0" />
      <div aria-hidden="true" class="hero-foot pointer-events-none absolute inset-x-0 bottom-0 h-[180px]" />
      <div aria-hidden="true" class="hero-head pointer-events-none absolute inset-x-0 top-0 h-[120px]" />
      <div class="shell flex min-h-[560px] flex-col justify-end pt-[60px] pb-12 md:min-h-[460px]">
        <div class="max-w-[640px]">
          <p data-hero class="editorial text-[15px] tracking-[0.22em] text-ink-2 uppercase">
            {t(COPY.hero.kicker)}
          </p>
          <h1
            data-hero
            class={
              locale() === 'zh'
                ? 'display mt-4 text-[42px] leading-[1.08] text-ink sm:text-[60px]'
                : 'editorial mt-4 text-[46px] leading-[1.02] text-ink sm:text-[64px]'
            }
          >
            {t(COPY.hero.title)}
          </h1>
          <p data-hero class="mt-4 text-[15px] leading-[1.7] text-ink-2">
            {t(COPY.hero.subtitle)}
          </p>
          <div data-hero class="mt-7 flex items-center gap-6">
            <a
              href="#leaderboard"
              class="text-[13.5px] text-ink underline decoration-[rgba(245,242,235,0.28)] underline-offset-[6px] transition-colors hover:decoration-ink"
            >
              {t(COPY.hero.viewBoard)}
            </a>
            <a href={SCORING_URL} target="_blank" rel="noreferrer" class="link-quiet text-[13.5px]">
              {t(COPY.hero.scoring)} <span aria-hidden="true">↗</span>
            </a>
          </div>
        </div>
      </div>
    </section>
  );
};
