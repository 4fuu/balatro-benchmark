/**
 * CSS/SVG playing cards for the replay table. No sprite assets: each card is a
 * small flex box with a rank, a suit glyph and a tint layer driven by the
 * enhancement / edition / seal fields of an enriched frame.
 */

import type { Component } from 'solid-js';
import { For, Show } from 'solid-js';
import { normRank, normSuit, type ReplayCard } from './replayState';
import { editionLabel, enhancementLabel, sealLabel, suitLabel } from './replayI18n';

const SUIT_GLYPH: Record<string, string> = { S: '♠', H: '♥', C: '♣', D: '♦' };
const SUIT_CLASS: Record<string, string> = {
  S: 'text-[#1B2433]',
  H: 'text-[#C62F45]',
  C: 'text-[#0F6B4F]',
  D: 'text-[#C2571B]',
};

const ENHANCEMENT_TINT: Record<string, string> = {
  m_bonus: 'linear-gradient(160deg,#EAF2FF 0%,#C9DCFF 100%)',
  m_mult: 'linear-gradient(160deg,#FFECEF 0%,#FFC4CC 100%)',
  m_wild: 'linear-gradient(160deg,#F3F0FF 0%,#D5CCFF 100%)',
  m_glass: 'linear-gradient(160deg,#F4FBFF 0%,#BFE6F5 100%)',
  m_steel: 'linear-gradient(160deg,#EEF1F4 0%,#B9C2CC 100%)',
  m_stone: 'linear-gradient(160deg,#EFEDE8 0%,#CFC8BB 100%)',
  m_gold: 'linear-gradient(160deg,#FFF7DF 0%,#F0D48A 100%)',
  m_lucky: 'linear-gradient(160deg,#FFF8E8 0%,#FFD9A0 100%)',
};

const EDITION_RING: Record<string, string> = {
  foil: '0 0 0 1.5px rgba(140,190,255,0.75), 0 0 14px rgba(110,170,255,0.35)',
  holo: '0 0 0 1.5px rgba(190,140,255,0.75), 0 0 14px rgba(170,120,255,0.35)',
  holographic: '0 0 0 1.5px rgba(190,140,255,0.75), 0 0 14px rgba(170,120,255,0.35)',
  polychrome: '0 0 0 1.5px rgba(255,180,120,0.8), 0 0 16px rgba(255,150,200,0.4)',
  negative: '0 0 0 1.5px rgba(245,242,235,0.5), 0 0 14px rgba(0,0,0,0.9)',
};

const SEAL_DOT: Record<string, string> = {
  red: '#E5484D',
  blue: '#4E8DF5',
  gold: '#E6C27A',
  purple: '#9B6BE8',
};

interface CardProps {
  card: ReplayCard;
  size?: 'sm' | 'md' | 'lg';
  /** Raised cards sit on the felt with a deeper shadow. */
  raised?: boolean;
  highlight?: boolean;
}

const SIZE: Record<'sm' | 'md' | 'lg', { w: string; h: string; rank: string; suit: string }> = {
  sm: { w: 'w-[34px]', h: 'h-[48px]', rank: 'text-[11px]', suit: 'text-[10px]' },
  md: { w: 'w-[46px]', h: 'h-[64px]', rank: 'text-[14px]', suit: 'text-[13px]' },
  lg: { w: 'w-[58px]', h: 'h-[80px]', rank: 'text-[17px]', suit: 'text-[16px]' },
};

export const PlayingCard: Component<CardProps> = props => {
  const rank = () => normRank(props.card.r ?? '');
  const suit = () => normSuit(props.card.s ?? 'S');
  const size = () => SIZE[props.size ?? 'md'];
  const enhancement = () => (props.card.e ?? '').toLowerCase();
  const edition = () => (props.card.ed ?? '').toLowerCase();
  const seal = () => (props.card.sl ?? '').toLowerCase();
  const faceDown = () => props.card.f === true;
  const debuffed = () => props.card.d === true;

  const face = () =>
    faceDown()
      ? 'repeating-linear-gradient(135deg,#1A2233 0px,#1A2233 4px,#232D42 4px,#232D42 8px)'
      : (ENHANCEMENT_TINT[enhancement()] ?? 'linear-gradient(160deg,#FBF8F1 0%,#E7E1D4 100%)');

  const label = () =>
    `${rank()}${suitLabel(suit())}${enhancement() ? ` ${enhancementLabel(props.card.e)}` : ''}${
      edition() ? ` ${editionLabel(props.card.ed)}` : ''
    }${seal() ? ` ${sealLabel(props.card.sl)}` : ''}`;

  return (
    <div
      class={[
        'relative flex shrink-0 select-none flex-col justify-between overflow-hidden rounded-[7px] p-[4px] transition-transform duration-200',
        size().w,
        size().h,
        props.raised && '-translate-y-[6px]',
        debuffed() && 'opacity-90',
      ]}
      style={{
        background: face(),
        'box-shadow': [
          props.highlight ? '0 0 0 1.5px rgba(230,194,122,0.9)' : '0 0 0 1px rgba(6,7,10,0.55)',
          edition() ? EDITION_RING[edition()] : '',
          props.raised ? '0 14px 22px -10px rgba(0,0,0,0.85)' : '0 6px 12px -6px rgba(0,0,0,0.7)',
        ]
          .filter(Boolean)
          .join(', '),
      }}
      role="img"
      aria-label={label()}
      title={label()}
    >
      <Show
        when={!faceDown()}
        fallback={
          <span class="pointer-events-none absolute inset-[5px] rounded-[4px] shadow-[inset_0_0_0_1px_rgba(230,194,122,0.35)]" />
        }
      >
        <div class={['flex flex-col items-start leading-none', SUIT_CLASS[suit()] ?? 'text-ink']}>
          <span class={['num font-medium', size().rank]}>{rank()}</span>
          <span class={['mt-[1px]', size().suit]}>{SUIT_GLYPH[suit()] ?? '?'}</span>
        </div>
        <div class={['self-end leading-none', SUIT_CLASS[suit()] ?? 'text-ink', size().suit]}>
          {SUIT_GLYPH[suit()] ?? '?'}
        </div>
        <div class="flex items-center justify-between">
          <Show when={enhancement()}>
            <span class="h-[5px] w-[5px] rounded-full bg-[#1B2433]/60" title={enhancementLabel(props.card.e)} />
          </Show>
          <Show when={seal()}>
            <span
              class="h-[7px] w-[7px] rounded-full"
              style={{ 'background-color': SEAL_DOT[seal()] ?? '#E6C27A' }}
              title={sealLabel(props.card.sl)}
            />
          </Show>
        </div>
      </Show>

      <Show when={debuffed()}>
        <span
          aria-hidden="true"
          class="pointer-events-none absolute inset-0 flex items-center justify-center text-[18px] text-crimson"
        >
          ✕
        </span>
      </Show>
    </div>
  );
};

interface RowProps {
  cards: ReplayCard[];
  size?: 'sm' | 'md' | 'lg';
  raised?: boolean;
  highlight?: boolean;
}

/** A fanned row of cards; overlap tightens when the hand is long. */
export const CardRow: Component<RowProps> = props => {
  const overlap = () => {
    const n = props.cards.length;
    if (props.size === 'lg') return n >= 5 ? '-ml-[18px]' : '-ml-[6px]';
    if (props.size === 'sm') return n > 8 ? '-ml-[16px]' : n > 5 ? '-ml-[10px]' : '-ml-[6px]';
    return n > 8 ? '-ml-[24px]' : n > 6 ? '-ml-[21px]' : n > 5 ? '-ml-[14px]' : '-ml-[6px]';
  };
  return (
    <div class="flex w-full flex-wrap items-end justify-center">
      <For each={props.cards}>
        {(card, i) => (
          <div class={i() === 0 ? '' : overlap()}>
            <PlayingCard
              card={card}
              size={props.size ?? 'md'}
              raised={props.raised}
              highlight={props.highlight}
            />
          </div>
        )}
      </For>
    </div>
  );
};
