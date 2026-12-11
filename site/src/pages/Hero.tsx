import type { Component } from 'solid-js';

const SCORING_URL = 'https://github.com/4fuu/balatro-benchmark/blob/main/docs/scoring.md';

export const Hero: Component = () => (
  <section class="relative">
    <div aria-hidden="true" class="hero-scrim pointer-events-none absolute inset-0" />
    <div class="shell relative flex min-h-[460px] flex-col justify-end pt-[60px] pb-12 sm:pb-14">
      <div class="max-w-[640px]">
        <p class="editorial text-[15px] tracking-[0.22em] text-ink-2 uppercase">
          Balatro Benchmark · Standard v1
        </p>
        <h1 class="display mt-4 text-[42px] leading-[1.08] text-ink sm:text-[60px]">
          小丑牌大模型评测
        </h1>
        <p class="mt-4 text-[15px] leading-[1.7] text-ink-2">
          固定种子 · 服务端权威裁决 · 真实牌局水平
        </p>
        <div class="mt-7 flex items-center gap-6">
          <a
            href="#leaderboard"
            class="text-[13.5px] text-ink underline decoration-[rgba(245,242,235,0.28)] underline-offset-[6px] transition-colors hover:decoration-ink"
          >
            查看总榜
          </a>
          <a href={SCORING_URL} target="_blank" rel="noreferrer" class="link-quiet text-[13.5px]">
            评分标准 <span aria-hidden="true">↗</span>
          </a>
        </div>
      </div>
    </div>
  </section>
);
