import type { Component } from 'solid-js';
import type { JSX } from '@solidjs/web';
import { createEffect, For } from 'solid-js';
import { CardRow, PlayingCard } from '../components/replay/PlayingCard';
import { FULL_DECK, RANKS, SUITS } from '../components/replay/pixelDeck';
import type { ReplayCard } from '../components/replay/replayState';
import { applyDocumentLocale, locale } from '../lib/i18n';

const copy = (zh: string, en: string): string => (locale() === 'zh' ? zh : en);

interface Sample {
  zh: string;
  en: string;
  card: ReplayCard;
}

const STATES: Sample[] = [
  {
    zh: '牌背',
    en: 'Face down',
    card: { r: 'K', s: 'H', e: 'm_gold', ed: 'foil', sl: 'Red', f: true },
  },
  { zh: '未知牌', en: 'Unknown', card: { r: '?', s: '?' } },
  { zh: '石头牌', en: 'Stone', card: { r: '?', s: '?', e: 'm_stone' } },
  { zh: '削弱', en: 'Debuffed', card: { r: 'K', s: 'H', d: true } },
  { zh: '奖励牌', en: 'Bonus', card: { r: 'A', s: 'S', e: 'm_bonus' } },
  { zh: '倍率牌', en: 'Mult', card: { r: 'K', s: 'H', e: 'm_mult' } },
  { zh: '万能牌', en: 'Wild', card: { r: 'Q', s: 'C', e: 'm_wild' } },
  { zh: '玻璃牌', en: 'Glass', card: { r: '10', s: 'D', e: 'm_glass' } },
  { zh: '钢铁牌', en: 'Steel', card: { r: '9', s: 'S', e: 'm_steel' } },
  { zh: '黄金牌', en: 'Gold', card: { r: 'J', s: 'D', e: 'm_gold' } },
  { zh: '幸运牌', en: 'Lucky', card: { r: '7', s: 'C', e: 'm_lucky' } },
  { zh: '闪箔', en: 'Foil', card: { r: 'A', s: 'H', ed: 'foil' } },
  { zh: '镭射', en: 'Holographic', card: { r: 'K', s: 'S', ed: 'holo' } },
  { zh: '多彩', en: 'Polychrome', card: { r: 'Q', s: 'D', ed: 'polychrome' } },
  { zh: '负片', en: 'Negative', card: { r: 'J', s: 'C', ed: 'negative' } },
  { zh: '红色蜡封', en: 'Red seal', card: { r: 'A', s: 'D', sl: 'Red' } },
  { zh: '蓝色蜡封', en: 'Blue seal', card: { r: '10', s: 'S', sl: 'Blue' } },
  { zh: '金色蜡封', en: 'Gold seal', card: { r: '8', s: 'H', sl: 'Gold' } },
  { zh: '紫色蜡封', en: 'Purple seal', card: { r: '6', s: 'C', sl: 'Purple' } },
  {
    zh: '叠加状态',
    en: 'Combined state',
    card: { r: 'K', s: 'H', e: 'm_gold', ed: 'polychrome', sl: 'Red', d: true },
  },
];

const HAND: ReplayCard[] = [
  { r: 'K', s: 'H' },
  { r: 'Q', s: 'C' },
  { r: 'J', s: 'D' },
  { r: '10', s: 'S' },
  { r: '9', s: 'H', sl: 'Red' },
  { r: '8', s: 'C', e: 'm_mult' },
  { r: '7', s: 'D', ed: 'foil' },
  { r: '2', s: 'S', f: true },
];

const PLAYED: ReplayCard[] = [
  { r: 'A', s: 'S' },
  { r: 'A', s: 'H' },
  { r: 'K', s: 'C', ed: 'polychrome' },
  { r: '2', s: 'D' },
  { r: '2', s: 'H', e: 'm_gold' },
];

const DISCARD: ReplayCard[] = [
  { r: '?', s: '?', e: 'm_stone' },
  { r: '?', s: '?', f: true },
  { r: 'Q', s: 'S' },
  { r: '6', s: 'H' },
  { r: '4', s: 'D' },
];

const Section: Component<{ title: string; note?: string; children: JSX.Element }> = props => (
  <section class="mt-12">
    <div class="flex flex-wrap items-baseline justify-between gap-2 border-b border-[rgba(245,242,235,0.08)] pb-3">
      <h2 class="display text-[18px] text-ink">{props.title}</h2>
      <span class="text-[11.5px] text-ink-3">{props.note}</span>
    </div>
    <div class="mt-5">{props.children}</div>
  </section>
);

export const DeckPreview: Component = () => {
  createEffect(
    () => locale(),
    lang => {
      applyDocumentLocale(
        lang,
        lang === 'zh' ? '像素牌面预览 · 小丑牌基准评测' : 'Pixel deck preview · Balatro Bench',
      );
    },
  );

  return (
    <main class="shell relative z-10 pt-[96px] pb-24">
      <a href="#/" class="link-quiet text-[12.5px]">
        ← {copy('返回首页', 'Back home')}
      </a>
      <h1 class="display mt-5 text-[28px] text-ink sm:text-[34px]">
        {copy('像素牌面预览', 'Pixel deck preview')}
      </h1>
      <p class="mt-3 max-w-[720px] text-[13px] leading-[1.7] text-ink-2">
        {copy(
          '回放牌桌的原创 52 张扑克牌。数字、花色、点阵布局与 J/Q/K 图案均由整数网格代码绘制；未使用游戏或 Wiki 图片。',
          'The replay table’s original 52-card deck. Ranks, suits, pip layouts and J/Q/K figures are code-drawn on an integer grid; no game or wiki images are used.',
        )}
      </p>

      <Section
        title={copy('52 张映射', '52-card mapping')}
        note={`${SUITS.length} ${copy('花色', 'suits')} × ${RANKS.length} ${copy('点数', 'ranks')}`}
      >
        <div class="grid grid-cols-4 justify-items-center gap-x-2 gap-y-4 sm:grid-cols-7 lg:grid-cols-13">
          <For each={FULL_DECK}>
            {card => (
              <div class="flex flex-col items-center gap-1.5">
                <PlayingCard card={card} size="md" />
                <span class="num text-[10px] text-ink-3">
                  {card.r}
                  {card.s}
                </span>
              </div>
            )}
          </For>
        </div>
      </Section>

      <Section
        title={copy('增强、版本、蜡封与状态', 'Enhancements, editions, seals and states')}
        note={copy('含牌背与未知牌', 'Including back and unknown')}
      >
        <div class="grid grid-cols-3 justify-items-center gap-x-3 gap-y-5 sm:grid-cols-5 lg:grid-cols-10">
          <For each={STATES}>
            {sample => (
              <div class="flex w-full flex-col items-center gap-2">
                <PlayingCard card={sample.card} size="lg" />
                <span class="text-center text-[10.5px] leading-tight text-ink-3">
                  {copy(sample.zh, sample.en)}
                </span>
              </div>
            )}
          </For>
        </div>
      </Section>

      <Section
        title={copy('叠放检查', 'Overlap check')}
        note={copy('手牌、出牌、弃牌', 'Hand, played, discard')}
      >
        <div class="grid gap-4 lg:grid-cols-3">
          <div class="rounded-[10px] bg-[#0B0D14]/80 p-4 shadow-[inset_0_0_0_1px_rgba(245,242,235,0.07)]">
            <div class="text-[10.5px] tracking-[0.08em] text-ink-3">{copy('手牌 · md', 'Hand · md')}</div>
            <div class="mt-4 flex justify-center">
              <CardRow cards={HAND} size="md" />
            </div>
          </div>
          <div class="rounded-[10px] bg-[#0B0D14]/80 p-4 shadow-[inset_0_0_0_1px_rgba(245,242,235,0.07)]">
            <div class="text-[10.5px] tracking-[0.08em] text-ink-3">{copy('出牌 · lg', 'Played · lg')}</div>
            <div class="mt-4 flex justify-center">
              <CardRow cards={PLAYED} size="lg" raised highlight />
            </div>
          </div>
          <div class="rounded-[10px] bg-[#0B0D14]/80 p-4 shadow-[inset_0_0_0_1px_rgba(245,242,235,0.07)]">
            <div class="text-[10.5px] tracking-[0.08em] text-ink-3">{copy('弃牌 · md', 'Discard · md')}</div>
            <div class="mt-4 flex justify-center">
              <CardRow cards={DISCARD} size="md" />
            </div>
          </div>
        </div>
      </Section>

      <Section
        title={copy('小尺寸', 'Small size')}
        note={copy('长手牌 · sm', 'Long hand · sm')}
      >
        <div class="rounded-[10px] bg-[#0B0D14]/80 p-4 shadow-[inset_0_0_0_1px_rgba(245,242,235,0.07)]">
          <div class="flex justify-center">
            <CardRow cards={HAND} size="sm" />
          </div>
        </div>
      </Section>
    </main>
  );
};
