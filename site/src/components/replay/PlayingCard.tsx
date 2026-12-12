/**
 * Replay playing cards.
 *
 * Optional card art comes from the build-only `site/replay-assets/` directory
 * through `ReplayArt`. A missing or unrecognized asset falls back to the
 * compact CSS face below, so the replay stays usable without the image pack.
 * Face-down cards never render a face image or expose face fields.
 */

import type { Component } from 'solid-js';
import { For, Show } from 'solid-js';
import { normRank, normSuit, type ReplayCard } from './replayState';
import { editionLabel, enhancementLabel, RC, sealLabel, suitLabel, t } from './replayI18n';
import { ReplayArt } from './ReplayArt';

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

const ENHANCEMENT_OVERLAY: Record<string, Record<string, string>> = {
  m_bonus: { 'background-color': 'rgba(78,141,245,0.12)' },
  m_mult: { 'background-color': 'rgba(198,47,69,0.13)' },
  m_wild: { background: 'linear-gradient(135deg,rgba(138,99,210,0.20),rgba(62,138,91,0.14))' },
  m_glass: {
    background:
      'linear-gradient(135deg,rgba(78,175,196,0.16),rgba(255,255,255,0.24) 50%,rgba(78,175,196,0.06))',
  },
  m_steel: {
    background:
      'repeating-linear-gradient(90deg,rgba(255,255,255,0.18) 0 1px,rgba(116,133,150,0.10) 1px 8px)',
  },
  m_gold: { 'background-color': 'rgba(199,154,78,0.16)' },
  m_lucky: { 'background-color': 'rgba(62,138,91,0.12)' },
};

const ENHANCEMENT_DOT: Record<string, string> = {
  m_bonus: '#4E8DF5',
  m_mult: '#C62F45',
  m_wild: '#8A63D2',
  m_glass: '#4EAFC4',
  m_steel: '#748596',
  m_stone: '#8B8172',
  m_gold: '#C79A4E',
  m_lucky: '#3E8A5B',
};

const EDITION_RING: Record<string, string> = {
  foil: '0 0 0 1.5px rgba(140,190,255,0.75), 0 0 14px rgba(110,170,255,0.35)',
  holo: '0 0 0 1.5px rgba(190,140,255,0.75), 0 0 14px rgba(170,120,255,0.35)',
  holographic: '0 0 0 1.5px rgba(190,140,255,0.75), 0 0 14px rgba(170,120,255,0.35)',
  polychrome: '0 0 0 1.5px rgba(255,180,120,0.8), 0 0 16px rgba(255,150,200,0.4)',
  negative: '0 0 0 1.5px rgba(245,242,235,0.5), 0 0 14px rgba(0,0,0,0.9)',
};

const EDITION_OVERLAY: Record<string, Record<string, string>> = {
  foil: {
    background:
      'linear-gradient(115deg,transparent 25%,rgba(140,190,255,0.30) 48%,transparent 70%)',
  },
  holo: {
    background:
      'repeating-linear-gradient(0deg,rgba(255,139,200,0.18) 0 1px,rgba(129,231,255,0.16) 1px 2px,transparent 2px 6px)',
  },
  holographic: {
    background:
      'repeating-linear-gradient(0deg,rgba(255,139,200,0.18) 0 1px,rgba(129,231,255,0.16) 1px 2px,transparent 2px 6px)',
  },
  polychrome: {
    background:
      'linear-gradient(90deg,rgba(230,194,122,0.20),rgba(229,72,77,0.18),rgba(78,141,245,0.20),rgba(155,107,232,0.20),rgba(90,200,168,0.18))',
  },
  negative: { 'background-color': 'rgba(18,10,32,0.38)' },
};

const SEAL_DOT: Record<string, string> = {
  red: '#E5484D',
  blue: '#4E8DF5',
  gold: '#E6C27A',
  purple: '#9B6BE8',
};

const RANK_NAME: Record<string, string> = {
  A: 'Ace',
  '2': '2',
  '3': '3',
  '4': '4',
  '5': '5',
  '6': '6',
  '7': '7',
  '8': '8',
  '9': '9',
  '10': '10',
  J: 'Jack',
  Q: 'Queen',
  K: 'King',
};

const SUIT_NAME: Record<string, string> = {
  S: 'Spades',
  H: 'Hearts',
  C: 'Clubs',
  D: 'Diamonds',
};

const BACK_PATH = 'decks/Red Deck.png';
const STONE_PATH = 'card-modifiers/Stone Card.png';
const ART_CLASS = 'pointer-events-none absolute inset-0 h-full w-full object-fill';

type SizeStyle = { w: string; h: string; rank: string; suit: string };

const SIZE: Record<'sm' | 'md' | 'lg', SizeStyle> = {
  sm: { w: 'w-[34px]', h: 'h-[48px]', rank: 'text-[11px]', suit: 'text-[10px]' },
  md: { w: 'w-[46px]', h: 'h-[64px]', rank: 'text-[14px]', suit: 'text-[13px]' },
  lg: { w: 'w-[58px]', h: 'h-[80px]', rank: 'text-[17px]', suit: 'text-[16px]' },
};

const SimpleFace: Component<{ rank: string; suit: string; size: SizeStyle }> = props => {
  const glyph = () => SUIT_GLYPH[props.suit] ?? '?';
  const suitClass = () => SUIT_CLASS[props.suit] ?? 'text-[#1B2433]';
  return (
    <>
      <div class={['flex flex-col items-start leading-none', suitClass()]}>
        <span class={['num font-medium', props.size.rank]}>{props.rank}</span>
        <span class={['mt-[1px]', props.size.suit]}>{glyph()}</span>
      </div>
      <div class={['self-end leading-none', suitClass(), props.size.suit]}>{glyph()}</div>
      <div class="h-[7px]" aria-hidden="true" />
    </>
  );
};

interface CardProps {
  card: ReplayCard;
  size?: 'sm' | 'md' | 'lg';
  /** Raised cards sit on the felt with a deeper shadow. */
  raised?: boolean;
  highlight?: boolean;
}

export const PlayingCard: Component<CardProps> = props => {
  const rank = () => normRank(props.card.r ?? '');
  const suit = () => normSuit(props.card.s ?? 'S');
  const size = () => SIZE[props.size ?? 'md'];
  const enhancement = () => (props.card.e ?? '').toLowerCase();
  const edition = () => (props.card.ed ?? '').toLowerCase();
  const seal = () => (props.card.sl ?? '').toLowerCase();
  const faceDown = () => props.card.f === true;
  const debuffed = () => props.card.d === true;
  const stone = () => enhancement() === 'm_stone';
  const known = () => RANK_NAME[rank()] !== undefined && SUIT_NAME[suit()] !== undefined;

  const artPath = () => {
    const rankName = RANK_NAME[rank()];
    const suitName = SUIT_NAME[suit()];
    return rankName && suitName ? `playing-cards/${rankName} of ${suitName}.png` : undefined;
  };

  const face = () =>
    faceDown()
      ? 'repeating-linear-gradient(135deg,#1A2233 0px,#1A2233 4px,#232D42 4px,#232D42 8px)'
      : (ENHANCEMENT_TINT[enhancement()] ?? 'linear-gradient(160deg,#FBF8F1 0%,#E7E1D4 100%)');

  const label = () => {
    if (faceDown()) {
      return [t(RC.card.faceDown), debuffed() ? t(RC.card.debuffed) : '']
        .filter(Boolean)
        .join(' · ');
    }
    const base = stone()
      ? enhancementLabel('m_stone')
      : known()
        ? `${rank()} ${suitLabel(suit())}`
        : t(RC.card.unknown);
    return [
      base,
      enhancement() && !stone() ? enhancementLabel(props.card.e) : '',
      edition() ? editionLabel(props.card.ed) : '',
      seal() ? sealLabel(props.card.sl) : '',
      debuffed() ? t(RC.card.debuffed) : '',
    ]
      .filter(Boolean)
      .join(' · ');
  };

  const fallbackFace = () => (
    <SimpleFace
      rank={stone() ? '?' : rank()}
      suit={stone() ? '?' : suit()}
      size={size()}
    />
  );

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
          <>
            <ReplayArt
              path={BACK_PATH}
              class={ART_CLASS}
              fallback={
                <span class="pointer-events-none absolute inset-[5px] rounded-[4px] shadow-[inset_0_0_0_1px_rgba(230,194,122,0.35)]" />
              }
            />
            <Show when={debuffed()}>
              <span
                aria-hidden="true"
                class="pointer-events-none absolute inset-0 ring-1 ring-crimson/60 ring-inset"
              />
              <span
                aria-hidden="true"
                class="pointer-events-none absolute inset-0 flex items-center justify-center text-[18px] text-crimson"
              >
                ✕
              </span>
            </Show>
          </>
        }
      >
        <ReplayArt
          path={stone() ? STONE_PATH : artPath()}
          class={ART_CLASS}
          fallback={fallbackFace()}
        />

        <Show when={enhancement() && !stone() && ENHANCEMENT_OVERLAY[enhancement()]}>
          <span
            aria-hidden="true"
            class="pointer-events-none absolute inset-0"
            style={ENHANCEMENT_OVERLAY[enhancement()]}
          />
        </Show>

        <Show when={edition() && EDITION_OVERLAY[edition()]}>
          <span
            aria-hidden="true"
            class="pointer-events-none absolute inset-0"
            style={EDITION_OVERLAY[edition()]}
          />
        </Show>

        <Show when={enhancement()}>
          <span
            class="absolute bottom-[4px] left-[4px] h-[5px] w-[5px] rounded-[1px] ring-1 ring-black/40"
            style={{ 'background-color': ENHANCEMENT_DOT[enhancement()] ?? '#E6C27A' }}
            title={enhancementLabel(props.card.e)}
          />
        </Show>

        <Show when={seal()}>
          <span
            class="absolute bottom-[4px] h-[7px] w-[7px] rounded-full ring-1 ring-black/30"
            style={{
              'background-color': SEAL_DOT[seal()] ?? '#E6C27A',
              left: enhancement() ? '10px' : '4px',
            }}
            title={sealLabel(props.card.sl)}
          />
        </Show>

        <Show when={debuffed()}>
          <span
            aria-hidden="true"
            class="pointer-events-none absolute inset-0 ring-1 ring-crimson/60 ring-inset"
          />
          <span
            aria-hidden="true"
            class="pointer-events-none absolute inset-0 flex items-center justify-center text-[18px] text-crimson"
          >
            ✕
          </span>
        </Show>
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
