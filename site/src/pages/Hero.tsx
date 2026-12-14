import type { Component } from 'solid-js';
import { createSignal, onSettled, Show } from 'solid-js';
import { BalatroStage3D } from '../components/BalatroStage3D';
import { PrismLogo } from '../components/PrismLogo';
import { resolvedBatchId as batchId, resolvedStandard as standard } from '../lib/data';
import { isEntryReturn } from '../lib/entry';
import { COPY, locale, t } from '../lib/i18n';
import { gsap, reducedMotion } from '../lib/motion';
import { scoringHref, scrollToId, withBatch } from '../lib/router';

const COPY_FADE_END = 0.24;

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

    const returning = isEntryReturn();
    const ctx = gsap.context(() => {
      if (reducedMotion()) {
        gsap.set('[data-hero]', { opacity: 1, y: 0 });
        return;
      }

      if (returning) {
        // The reader has already seen the opening; show its settled state.
        gsap.set('[data-hero]', { opacity: 1, y: 0 });
      } else {
        gsap.set('[data-hero]', { opacity: 0, y: 28 });
        gsap
          .timeline({ defaults: { ease: 'power3.out' } })
          .to('[data-hero]', { opacity: 1, y: 0, duration: 0.85, stagger: 0.09 }, 0.15);
      }

      const scroll = { progress: 0 };
      const render = (p: number) => {
        if (copy) {
          copy.style.transform = `translate3d(0, ${-p * 100}vh, 0) scale(${1 - p * 0.06})`;
          copy.style.opacity = String(1 - ramp(p, 0.02, COPY_FADE_END));
          copy.style.visibility = p >= COPY_FADE_END ? 'hidden' : 'visible';
        }
        if (cue) cue.style.opacity = String(1 - ramp(p, 0.01, 0.1));
        setDim(ramp(p, 0.72, 1) * 0.65);
      };

      render(0);
      gsap.to(scroll, {
        progress: 1,
        ease: 'none',
        scrollTrigger: {
          trigger: el,
          start: 'top top',
          end: 'bottom bottom',
          // Lenis already smooths the scroll position; a scrubbed tween here
          // would ease the hero a second time.
          scrub: true,
        },
        onUpdate: () => render(scroll.progress),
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
            <div data-hero class="select-none">
              <PrismLogo class="w-[clamp(152px,100svh-560px,248px)] sm:w-[336px]" alt={t(COPY.hero.logoAlt)} />
            </div>
            <div data-hero class="mt-3 flex min-h-11 flex-col justify-center gap-1 select-none">
              <p class="flex flex-wrap items-baseline gap-x-2 text-[12.5px] tracking-[0.24em] text-ink-2 uppercase">
                <span class="whitespace-nowrap">{t(COPY.hero.lockup)}</span>
                <Show when={standard()}>
                  <span class="num tracking-[0.12em] text-gold">{standard()}</span>
                </Show>
              </p>
              <Show when={batchId()}>
                <p class="text-[11.5px] tracking-[0.08em] text-ink-3">
                  <span class="uppercase">{t(COPY.batch.label)}</span>
                  <span class="num ml-2 text-ink-2">{batchId()}</span>
                </p>
              </Show>
            </div>
            <h1
              data-hero
              class={
                locale() === 'zh'
                  ? 'display mt-2 text-[min(9.5vw,34px)] leading-[1.1] text-ink sm:text-[min(4.8vw,48px)] select-none'
                  : 'editorial mt-2 text-[min(9.5vw,38px)] leading-[1.04] text-balance text-ink sm:text-[min(4.8vw,54px)] select-none'
              }
            >
              {t(COPY.hero.title)}
            </h1>
            <p data-hero class="mt-4 grid items-center text-[15px] leading-[1.7] text-balance text-ink-2 select-none">
              <span aria-hidden="true" class="invisible col-start-1 row-start-1">{t(COPY.hero.subtitleV2)}</span>
              <span class="col-start-1 row-start-1">
                {t(!standard() ? COPY.hero.intro : standard() === 'v2' ? COPY.hero.subtitleV2 : COPY.hero.subtitle)}
              </span>
            </p>
            <div data-hero class="mt-7 flex items-center gap-6">
              <a
                href={withBatch('#/')}
                onClick={event => {
                  event.preventDefault();
                  scrollToId('leaderboard');
                }}
                class="text-[13.5px] text-ink underline decoration-[rgba(245,242,235,0.28)] underline-offset-[6px] transition-colors hover:decoration-ink"
              >
                {t(COPY.hero.viewBoard)}
              </a>
              <a
                href={scoringHref(standard())}
                target="_blank"
                rel="noreferrer"
                class="link-quiet text-[13.5px]"
              >
                {t(COPY.hero.scoring)} <span aria-hidden="true">↗</span>
              </a>
            </div>
          </div>

          <div
            ref={el => (cue = el)}
            aria-hidden="true"
            class="hero-cue pointer-events-none absolute inset-x-0 bottom-5 flex justify-center select-none"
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
