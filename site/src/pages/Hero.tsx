import type { Component } from 'solid-js';
import { createSignal, onSettled } from 'solid-js';
import { BalatroStage3D } from '../components/BalatroStage3D';
import { PrismLogo } from '../components/PrismLogo';
import { COPY, locale, t } from '../lib/i18n';
import { gsap, reducedMotion, ScrollTrigger } from '../lib/motion';

const SCORING_URL = 'https://github.com/4fuu/balatro-benchmark/blob/main/docs/scoring.md';

const clamp01 = (v: number) => Math.max(0, Math.min(1, v));
const ramp = (v: number, from: number, to: number) => clamp01((v - from) / (to - from));

export const Hero: Component = () => {
  let root: HTMLElement | undefined;
  let copy: HTMLDivElement | undefined;
  let cue: HTMLElement | undefined;
  const [dim, setDim] = createSignal(0);

  onSettled(() => {
    const el = root;
    if (!el) return;

    const ctx = gsap.context(() => {
      if (reducedMotion()) {
        gsap.set('[data-hero]', { opacity: 1, y: 0 });
        return;
      }

      gsap.set('[data-hero]', { opacity: 0, y: 28 });
      gsap
        .timeline({ defaults: { ease: 'power3.out' } })
        .to('[data-hero]', { opacity: 1, y: 0, duration: 0.85, stagger: 0.09 }, 0.15);

      // Scroll runway: the leaderboard starts at the fold and covers the pinned
      // 3D stage over 100vh while cards stay brightly lit. The copy clears the
      // sheet's header just before the two can overlap.
      ScrollTrigger.create({
        trigger: el,
        start: 'top top',
        end: 'bottom bottom',
        scrub: 0.45,
        onUpdate: self => {
          const p = self.progress;
          // Opacity follows the real scroll position, not the scrub lag, so a
          // fast jump to the board cannot leave the copy fading over its rows.
          const direct = clamp01((self.scroll() - self.start) / (self.end - self.start));
          if (copy) {
            copy.style.transform = `translate3d(0, ${(-p * 170).toFixed(1)}px, 0) scale(${(1 - p * 0.06).toFixed(4)})`;
            copy.style.opacity = String(1 - ramp(direct, 0.03, 0.13));
          }
          if (cue) cue.style.opacity = String(1 - ramp(direct, 0.01, 0.06));
          setDim(ramp(p, 0.72, 1) * 0.65);
        },
      });
    }, el);

    return () => ctx.revert();
  });

  return (
    <section ref={el => (root = el)} class="hero-runway relative z-10">
      <div class="hero-pin">
        {/* The stage is the first child, so every later sibling paints over it
            and no ancestor stacking context can hide it. */}
        <BalatroStage3D />
        <div
          aria-hidden="true"
          class="pointer-events-none absolute inset-0"
          style={{ 'background-color': 'var(--scrim)', opacity: dim() }}
        />
        <div aria-hidden="true" class="hero-scrim pointer-events-none absolute inset-0" />
        <div aria-hidden="true" class="hero-head pointer-events-none absolute inset-x-0 top-0 h-[120px]" />

        <div class="shell relative flex h-full min-h-[560px] flex-col justify-end pt-[76px] pb-14 md:min-h-[460px]">
          <div ref={el => (copy = el)} class="max-w-[660px] will-change-transform">
            <div data-hero>
              <PrismLogo class="w-[248px] sm:w-[336px]" alt={t(COPY.hero.logoAlt)} />
            </div>
            <p
              data-hero
              class="mt-6 text-[12.5px] tracking-[0.24em] whitespace-nowrap text-ink-2 uppercase"
            >
              {t(COPY.hero.lockup)}
            </p>
            <h1
              data-hero
              class={
                locale() === 'zh'
                  ? 'display mt-4 text-[34px] leading-[1.1] text-ink sm:text-[48px]'
                  : 'editorial mt-4 text-[38px] leading-[1.04] text-ink sm:text-[54px]'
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

          <div
            ref={el => (cue = el)}
            aria-hidden="true"
            class="hero-cue pointer-events-none absolute inset-x-0 bottom-5 flex justify-center"
          >
            <span class="flex items-center gap-2 text-[10.5px] tracking-[0.24em] text-ink-3 uppercase">
              {t(COPY.hero.scroll)}
              <span class="block h-[14px] w-px bg-[rgba(245,242,235,0.28)]" />
            </span>
          </div>
        </div>
      </div>
    </section>
  );
};
