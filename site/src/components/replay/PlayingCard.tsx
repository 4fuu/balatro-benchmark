/**
 * Pixel-art playing cards for the replay table.
 *
 * The deck is drawn entirely from integer SVG geometry in this repository:
 * 7x9 rank glyphs, 9x9 suit marks, authored pip layouts, three 17x23 court
 * busts, and a lattice back with no face content. The 48x68 viewBox keeps one
 * unit close to one CSS pixel at the replay sizes, so a card still reads when a
 * long hand overlaps it down to its top-left index.
 */

import type { Component } from 'solid-js';
import { For, Show } from 'solid-js';
import { normRank, normSuit, type ReplayCard } from './replayState';
import { editionLabel, enhancementLabel, RC, sealLabel, suitLabel, t } from './replayI18n';
import {
  CARD_VIEW,
  COURT_ART,
  COURT_TONES,
  EDITION_PATH,
  ENHANCEMENT_PATH,
  MINI_SUIT_PATHS,
  RANK_PATH,
  RANKS,
  SUIT_COLOR,
  SUIT_COLOR_LIGHT,
  SUIT_DARK,
  SUIT_PATHS,
  SUITS,
  UNKNOWN_RANK_PATH,
  UNKNOWN_SUIT_PATH,
  pipLayout,
  type CourtRank,
  type CourtTone,
  type SuitCode,
} from './pixelDeck';

const EDITION_RING: Record<string, string> = {
  foil: '0 0 0 1.5px rgba(140,190,255,0.75), 0 0 14px rgba(110,170,255,0.35)',
  holo: '0 0 0 1.5px rgba(190,140,255,0.75), 0 0 14px rgba(170,120,255,0.35)',
  holographic: '0 0 0 1.5px rgba(190,140,255,0.75), 0 0 14px rgba(170,120,255,0.35)',
  polychrome: '0 0 0 1.5px rgba(255,180,120,0.8), 0 0 16px rgba(255,150,200,0.4)',
  negative: '0 0 0 1.5px rgba(245,242,235,0.5), 0 0 14px rgba(0,0,0,0.9)',
};

const SEAL_COLOR: Record<string, string> = {
  red: '#D94B54',
  blue: '#4E8DF5',
  gold: '#E6C27A',
  purple: '#9B6BE8',
};

const EDITION_COLOR: Record<string, string> = {
  foil: '#8CC0FF',
  holo: '#C49AFF',
  holographic: '#C49AFF',
  polychrome: '#F0A46E',
  negative: '#D7C9FF',
};

const ENHANCEMENT_ACCENT: Record<string, string> = {
  m_bonus: '#4E8DF5',
  m_mult: '#C62F45',
  m_wild: '#8A63D2',
  m_glass: '#4EAFC4',
  m_steel: '#748596',
  m_stone: '#8B8172',
  m_gold: '#C79A4E',
  m_lucky: '#3E8A5B',
};

interface FacePalette {
  paper: string;
  paperDeep: string;
  edge: string;
  ink: string;
  suit: string;
  suitDark: string;
  gold: string;
  accent: string;
  highlight: string;
}

const BASE_PALETTE = {
  paper: '#F5EBD4',
  paperDeep: '#EADBBE',
  edge: '#CFB98F',
  ink: '#1B2433',
  gold: '#C99A4B',
  highlight: '#FFF9EC',
};

const ENHANCEMENT_PAPER: Record<string, Partial<FacePalette>> = {
  m_bonus: { paper: '#EAF1FA', paperDeep: '#DCE8F8', edge: '#B5CBE6', accent: '#4E8DF5' },
  m_mult: { paper: '#FBE9E7', paperDeep: '#F5DAD7', edge: '#E3B2AC', accent: '#C62F45' },
  m_wild: { paper: '#F1ECFA', paperDeep: '#E7DDF5', edge: '#CDBDE4', accent: '#8A63D2' },
  m_glass: { paper: '#E8F7F8', paperDeep: '#D8EEF0', edge: '#A9D4DB', accent: '#4EAFC4' },
  m_steel: { paper: '#E4E8EC', paperDeep: '#D8DEE4', edge: '#B0BBC5', accent: '#748596' },
  m_stone: { paper: '#D9D3C6', paperDeep: '#CBC3B3', edge: '#A99E8C', accent: '#8B8172' },
  m_gold: { paper: '#FBF1D2', paperDeep: '#F3E3B6', edge: '#DFC283', accent: '#C79A4E' },
  m_lucky: { paper: '#F6F3DC', paperDeep: '#ECE8C6', edge: '#C6D3A6', accent: '#3E8A5B' },
};

function facePalette(suit: SuitCode, enhancement: string, negative: boolean): FacePalette {
  const enhancementStyle = ENHANCEMENT_PAPER[enhancement] ?? {};
  const palette: FacePalette = {
    ...BASE_PALETTE,
    suit: negative ? SUIT_COLOR_LIGHT[suit] : SUIT_COLOR[suit],
    suitDark: negative ? '#342650' : SUIT_DARK[suit],
    accent: negative ? SUIT_COLOR_LIGHT[suit] : SUIT_COLOR[suit],
    ...enhancementStyle,
  };
  if (negative) {
    palette.paper = '#1A142B';
    palette.paperDeep = '#241C3B';
    palette.edge = '#4B3B6E';
    palette.ink = '#EDE6FF';
    palette.gold = '#D8B86A';
    palette.highlight = '#8C7BB8';
  }
  return palette;
}

const OUTER_PATH = 'M2 0H46V2H48V66H46V68H2V66H0V2H2Z';
const INNER_PATH = 'M3 1H45V2H47V66H45V67H3V66H1V2H3Z';
const INNER_RULE_PATH = 'M3 2H45V3H46V65H45V66H3V65H1V3H3Z';
const SEAL_PATH = 'M1 0H4V1H5V4H4V5H1V4H0V1H1Z';

/** A dotted diagonal lattice, authored as one path so a back is a few nodes. */
const BACK_LATTICE = (() => {
  let gold = '';
  let blue = '';
  let i = 0;
  for (let y = 6; y < 63; y += 4) {
    for (let x = 5; x < 44; x += 4) {
      const dot = `M${x} ${y}h1v1h-1z`;
      if (i % 3 === 0) gold += dot;
      else blue += dot;
      i++;
    }
  }
  return { gold, blue };
})();

const CourtFigure: Component<{
  rank: CourtRank;
  palette: FacePalette;
}> = props => {
  const color = (tone: CourtTone): string => {
    if (tone === 's') return props.palette.suit;
    if (tone === 'd') return props.palette.suitDark;
    return COURT_TONES[tone];
  };
  return (
    <g transform="translate(8 35)">
      <For each={COURT_ART[props.rank]}>
        {part => <rect x={part.x} y={part.y} width={part.w} height={part.h} fill={color(part.tone)} />}
      </For>
    </g>
  );
};

const EnhancementBackdrop: Component<{ enhancement: string; palette: FacePalette }> = props => {
  const accent = () => ENHANCEMENT_ACCENT[props.enhancement] ?? props.palette.accent;
  return (
    <g aria-hidden="true">
      <Show when={props.enhancement === 'm_bonus'}>
        <g fill={accent()} opacity="0.5">
          <path d="M7 38h1v1h-1z M6 39h3v1h-3z M7 40h1v1h-1z" />
          <path d="M40 14h1v1h-1z M39 15h3v1h-3z M40 16h1v1h-1z" />
          <path d="M40 50h1v1h-1z M39 51h3v1h-3z M40 52h1v1h-1z" />
        </g>
      </Show>
      <Show when={props.enhancement === 'm_mult'}>
        <g fill={accent()} opacity="0.42">
          <path d="M4 57h3v2h-3z M9 57h3v2h-3z M5 60h3v2h-3z M10 60h3v2h-3z" />
          <path d="M38 38h3v2h-3z M43 38h3v2h-3z M39 41h3v2h-3z" />
        </g>
      </Show>
      <Show when={props.enhancement === 'm_wild'}>
        <g opacity="0.75">
          <rect x="39" y="38" width="2" height="2" fill={SUIT_COLOR.S} />
          <rect x="42" y="38" width="2" height="2" fill={SUIT_COLOR.H} />
          <rect x="39" y="41" width="2" height="2" fill={SUIT_COLOR.C} />
          <rect x="42" y="41" width="2" height="2" fill={SUIT_COLOR.D} />
        </g>
      </Show>
      <Show when={props.enhancement === 'm_glass'}>
        <g stroke="#FFFFFF" stroke-width="1" opacity="0.6">
          <path d="M8 64L22 50M14 66L30 50M21 66L37 50" />
        </g>
      </Show>
      <Show when={props.enhancement === 'm_steel'}>
        <g opacity="0.35">
          <rect x="27" y="34" width="1" height="24" fill="#FFFFFF" />
          <rect x="30" y="34" width="1" height="24" fill={props.palette.ink} />
          <rect x="34" y="34" width="1" height="24" fill="#FFFFFF" />
          <rect x="39" y="34" width="1" height="24" fill={props.palette.ink} />
          <rect x="44" y="34" width="1" height="24" fill="#FFFFFF" />
        </g>
      </Show>
      <Show when={props.enhancement === 'm_stone'}>
        <g fill={props.palette.ink} opacity="0.16">
          <path d="M5 40h4v3h-4z M12 43h5v3h-5z M39 12h4v3h-4z M41 50h5v3h-5z M8 58h3v2h-3z" />
        </g>
      </Show>
      <Show when={props.enhancement === 'm_gold'}>
        <g fill={accent()} opacity="0.55">
          <path d="M40 8h1v1h-1z M43 14h1v1h-1z M39 21h1v1h-1z M43 28h1v1h-1z M40 35h1v1h-1z M43 44h1v1h-1z" />
        </g>
      </Show>
      <Show when={props.enhancement === 'm_lucky'}>
        <g fill={accent()} opacity="0.55">
          <path d="M6 56h1v1h-1z M5 57h3v1h-3z M6 58h1v1h-1z" />
          <path d="M41 9h1v1h-1z M40 10h3v1h-3z M41 11h1v1h-1z" />
        </g>
      </Show>
    </g>
  );
};

const EditionGlaze: Component<{ edition: string; palette: FacePalette }> = props => {
  const color = () => EDITION_COLOR[props.edition] ?? props.palette.accent;
  return (
    <g aria-hidden="true">
      <Show when={props.edition === 'foil'}>
        <g stroke={color()} stroke-width="1" opacity="0.24">
          <path d="M3 55L17 69M9 50L31 72M19 47L40 68M30 44L46 60" />
        </g>
      </Show>
      <Show when={props.edition === 'holo' || props.edition === 'holographic'}>
        <g opacity="0.22">
          <rect x="3" y="8" width="42" height="1" fill="#FF8BC8" />
          <rect x="3" y="18" width="42" height="1" fill="#81E7FF" />
          <rect x="3" y="28" width="42" height="1" fill="#FF8BC8" />
          <rect x="3" y="38" width="42" height="1" fill="#81E7FF" />
          <rect x="3" y="48" width="42" height="1" fill="#FF8BC8" />
          <rect x="3" y="58" width="42" height="1" fill="#81E7FF" />
        </g>
      </Show>
      <Show when={props.edition === 'polychrome'}>
        <g opacity="0.2">
          <rect x="6" y="3" width="1" height="62" fill="#E6C27A" />
          <rect x="13" y="3" width="1" height="62" fill="#E5484D" />
          <rect x="20" y="3" width="1" height="62" fill="#4E8DF5" />
          <rect x="27" y="3" width="1" height="62" fill="#9B6BE8" />
          <rect x="34" y="3" width="1" height="62" fill="#5AC8A8" />
          <rect x="41" y="3" width="1" height="62" fill="#E6C27A" />
        </g>
      </Show>
      <Show when={props.edition === 'negative'}>
        <path
          d={INNER_RULE_PATH}
          fill="none"
          stroke={color()}
          stroke-width="1"
          opacity="0.8"
        />
      </Show>
    </g>
  );
};

const CardIndex: Component<{
  rank: string;
  suit: SuitCode | null;
  enhancement: string;
  edition: string;
  seal: string;
  palette: FacePalette;
}> = props => {
  const rankPath = () => RANK_PATH[props.rank] ?? UNKNOWN_RANK_PATH;
  const suitPath = () => (props.suit ? SUIT_PATHS[props.suit] : UNKNOWN_SUIT_PATH);
  const badgeInk = () => (props.palette.ink === '#EDE6FF' ? '#0E0A18' : props.palette.ink);
  return (
    <g>
      <rect x="3" y="3" width="21" height="29" fill={props.palette.paperDeep} />
      <rect
        x="3"
        y="3"
        width="21"
        height="29"
        fill="none"
        stroke={props.palette.edge}
        stroke-width="1"
      />
      <rect
        x="4"
        y="4"
        width="19"
        height="27"
        fill="none"
        stroke={props.palette.accent}
        stroke-opacity="0.45"
        stroke-width="1"
      />
      <g transform="translate(4 5)">
        <path d={rankPath()} fill={props.suit ? props.palette.suit : props.palette.ink} />
      </g>
      <g transform="translate(7 16)">
        <path d={suitPath()} fill={props.suit ? props.palette.suit : props.palette.ink} />
      </g>
      <Show when={props.seal}>
        <g transform="translate(3 26)">
          <path d={SEAL_PATH} fill={SEAL_COLOR[props.seal] ?? props.palette.gold} />
          <rect x="2" y="1" width="1" height="1" fill="#FFFFFF" opacity="0.65" />
        </g>
      </Show>
      <Show when={props.enhancement && ENHANCEMENT_PATH[props.enhancement]}>
        <g transform="translate(9 26)">
          <rect width="5" height="5" fill={badgeInk()} />
          <path
            d={ENHANCEMENT_PATH[props.enhancement]}
            fill={ENHANCEMENT_ACCENT[props.enhancement] ?? props.palette.highlight}
          />
        </g>
      </Show>
      <Show when={props.edition && EDITION_PATH[props.edition]}>
        <g transform="translate(15 26)">
          <rect width="5" height="5" fill={badgeInk()} />
          <path d={EDITION_PATH[props.edition]} fill={EDITION_COLOR[props.edition] ?? props.palette.gold} />
        </g>
      </Show>
    </g>
  );
};

const CourtFace: Component<{
  rank: CourtRank;
  suit: SuitCode;
  palette: FacePalette;
}> = props => (
  <>
    <rect x="4" y="33" width="26" height="31" fill={props.palette.paperDeep} />
    <rect
      x="4"
      y="33"
      width="26"
      height="31"
      fill="none"
      stroke={props.palette.accent}
      stroke-opacity="0.55"
      stroke-width="1"
    />
    <rect
      x="5"
      y="34"
      width="24"
      height="29"
      fill="none"
      stroke={props.palette.edge}
      stroke-opacity="0.65"
      stroke-width="1"
    />
    <g transform="translate(32 33)">
      <rect width="13" height="31" fill={props.palette.paperDeep} opacity="0.55" />
      <rect x="0" y="0" width="1" height="31" fill={props.palette.gold} opacity="0.65" />
    </g>
    <CourtFigure rank={props.rank} palette={props.palette} />
    <rect x="32" y="40" width="13" height="13" fill="none" stroke={props.palette.gold} />
    <rect x="33" y="41" width="11" height="11" fill="none" stroke={props.palette.edge} opacity="0.6" />
    <g transform="translate(34 42)">
      <path d={SUIT_PATHS[props.suit]} fill={props.palette.suit} />
    </g>
    <g fill={props.palette.gold} opacity="0.8">
      <rect x="37" y="36" width="1" height="2" />
      <rect x="39" y="36" width="1" height="2" />
      <rect x="37" y="57" width="1" height="2" />
      <rect x="39" y="57" width="1" height="2" />
    </g>
    <rect x="9" y="60" width="16" height="1" fill={props.palette.gold} opacity="0.6" />
  </>
);

const AceFace: Component<{ suit: SuitCode; palette: FacePalette }> = props => (
  <>
    <rect
      x="21"
      y="22"
      width="21"
      height="22"
      fill="none"
      stroke={props.palette.accent}
      stroke-opacity="0.45"
      stroke-width="1"
    />
    <path
      d={SUIT_PATHS[props.suit]}
      transform="translate(23 24) scale(2)"
      fill={props.palette.suit}
    />
    <g fill={props.palette.gold}>
      <rect x="22" y="23" width="1" height="1" />
      <rect x="40" y="23" width="1" height="1" />
      <rect x="22" y="41" width="1" height="1" />
      <rect x="40" y="41" width="1" height="1" />
      <rect x="31" y="18" width="1" height="2" />
      <rect x="31" y="46" width="1" height="2" />
    </g>
  </>
);

const StoneFace: Component<{ palette: FacePalette }> = props => (
  <>
    <g fill={props.palette.edge} opacity="0.9">
      <path d="M14 26h6v-2h8v2h6v4h2v10h-2v4h-6v2h-8v-2h-4v-4h-2V30h2v-4z" />
    </g>
    <g fill={props.palette.paperDeep} opacity="0.8">
      <path d="M18 29h4v3h-4z M28 27h4v2h-4z M22 38h6v3h-6z M31 37h3v4h-3z" />
    </g>
    <g stroke={props.palette.ink} stroke-width="1" opacity="0.45">
      <path d="M22 33h4v1h-4z M26 34h1v3h-1z M30 31h1v4h-1z" />
    </g>
  </>
);

const UnknownFace: Component<{ palette: FacePalette }> = props => (
  <>
    <rect
      x="19"
      y="19"
      width="25"
      height="28"
      fill="none"
      stroke={props.palette.gold}
      stroke-opacity="0.65"
      stroke-dasharray="2 2"
      stroke-width="1"
    />
    <g transform="translate(23 25) scale(2)">
      <path d={UNKNOWN_RANK_PATH} fill={props.palette.gold} opacity="0.9" />
    </g>
  </>
);

const CardFace: Component<{
  rank: string;
  suit: SuitCode | null;
  enhancement: string;
  edition: string;
  seal: string;
}> = props => {
  const palette = () =>
    facePalette(props.suit ?? 'S', props.enhancement, props.edition === 'negative');
  const known = () => props.suit !== null && props.rank !== '';
  const court = () => known() && (props.rank === 'J' || props.rank === 'Q' || props.rank === 'K');
  const ace = () => known() && props.rank === 'A';
  const pips = () => (known() ? pipLayout(props.rank) : []);
  const stone = () => props.enhancement === 'm_stone';
  const wild = () => props.enhancement === 'm_wild';
  const pipColor = (index: number) => {
    if (!props.suit) return palette().ink;
    if (!wild()) return palette().suit;
    const cycle: SuitCode[] = ['S', 'H', 'C', 'D'];
    return SUIT_COLOR[cycle[index % cycle.length]];
  };
  return (
    <svg
      viewBox={`0 0 ${CARD_VIEW.w} ${CARD_VIEW.h}`}
      class="block h-full w-full"
      preserveAspectRatio="xMidYMid meet"
      shape-rendering="crispEdges"
      aria-hidden="true"
    >
      <path d={OUTER_PATH} fill={palette().ink} />
      <path d={INNER_PATH} fill={palette().paper} />
      <rect x="3" y="1" width="42" height="1" fill="#FFFFFF" opacity="0.5" />
      <rect x="1" y="3" width="1" height="62" fill="#FFFFFF" opacity="0.3" />
      <rect x="3" y="66" width="42" height="1" fill={palette().edge} opacity="0.7" />
      <rect x="46" y="3" width="1" height="62" fill={palette().edge} opacity="0.7" />
      <path d={INNER_RULE_PATH} fill="none" stroke={palette().edge} stroke-width="1" opacity="0.65" />

      <Show when={props.enhancement && !stone()}>
        <EnhancementBackdrop enhancement={props.enhancement} palette={palette()} />
      </Show>
      <Show when={props.edition && props.edition !== 'negative'}>
        <EditionGlaze edition={props.edition} palette={palette()} />
      </Show>

      <Show when={stone()}>
        <StoneFace palette={palette()} />
      </Show>
      <Show when={!stone() && !known()}>
        <UnknownFace palette={palette()} />
      </Show>
      <Show when={!stone() && court()}>
        <CourtFace rank={props.rank as CourtRank} suit={props.suit as SuitCode} palette={palette()} />
      </Show>
      <Show when={!stone() && ace()}>
        <AceFace suit={props.suit as SuitCode} palette={palette()} />
      </Show>
      <Show when={!stone() && known() && !court() && !ace()}>
        <For each={pips()}>
          {(pip, index) => (
            <g transform={`translate(${pip.x} ${pip.y})`}>
              <g transform={pip.flip ? 'rotate(180 4.5 4.5)' : undefined}>
                <path d={props.suit ? SUIT_PATHS[props.suit] : UNKNOWN_SUIT_PATH} fill={pipColor(index())} />
              </g>
            </g>
          )}
        </For>
      </Show>

      <CardIndex
        rank={props.rank}
        suit={props.suit}
        enhancement={props.enhancement}
        edition={props.edition}
        seal={props.seal}
        palette={palette()}
      />
      <Show when={props.suit}>
        {suit => (
          <g transform="translate(39 60)">
            <path d={MINI_SUIT_PATHS[suit()]} fill={palette().suit} />
          </g>
        )}
      </Show>

      <Show when={props.edition === 'negative'}>
        <EditionGlaze edition={props.edition} palette={palette()} />
      </Show>
    </svg>
  );
};

const CardBack: Component = () => (
  <svg
    viewBox={`0 0 ${CARD_VIEW.w} ${CARD_VIEW.h}`}
    class="block h-full w-full"
    preserveAspectRatio="xMidYMid meet"
    shape-rendering="crispEdges"
    aria-hidden="true"
  >
    <path d={OUTER_PATH} fill="#0B0F1A" />
    <path d={INNER_PATH} fill="#142033" />
    <path d={BACK_LATTICE.blue} fill="#25405F" />
    <path d={BACK_LATTICE.gold} fill="#8F7440" opacity="0.8" />
    <rect x="3" y="3" width="42" height="62" fill="none" stroke="#C7A45E" stroke-opacity="0.55" stroke-width="1" />
    <rect x="5" y="5" width="38" height="58" fill="none" stroke="#2E4B6B" stroke-width="1" />
    <g fill="none" stroke="#E6C27A" stroke-width="1" opacity="0.9">
      <path d="M24 21h2v2h2v2h2v14h-2v2h-2v2h-2v2h-2v-2h-2v-2h-2v-2h-2V25h2v-2h2v-2h2v-2z" />
    </g>
    <g fill="#4E8DF5" opacity="0.55">
      <rect x="23" y="27" width="2" height="12" />
      <rect x="21" y="29" width="2" height="8" />
      <rect x="25" y="29" width="2" height="8" />
    </g>
    <g fill="#E6C27A">
      <rect x="23" y="17" width="2" height="2" />
      <rect x="23" y="45" width="2" height="2" />
      <rect x="19" y="33" width="2" height="2" />
      <rect x="27" y="33" width="2" height="2" />
    </g>
    <rect x="3" y="1" width="42" height="1" fill="#FFFFFF" opacity="0.18" />
  </svg>
);

interface CardProps {
  card: ReplayCard;
  size?: 'sm' | 'md' | 'lg';
  /** Raised cards sit on the felt with a deeper shadow. */
  raised?: boolean;
  highlight?: boolean;
}

const SIZE: Record<'sm' | 'md' | 'lg', { w: string; h: string }> = {
  sm: { w: 'w-[34px]', h: 'h-[48px]' },
  md: { w: 'w-[46px]', h: 'h-[64px]' },
  lg: { w: 'w-[58px]', h: 'h-[80px]' },
};

export const PlayingCard: Component<CardProps> = props => {
  const rank = () => normRank(props.card.r ?? '');
  const suit = () => normSuit(props.card.s ?? 'S');
  const knownSuit = (): SuitCode | null =>
    (SUITS as readonly string[]).includes(suit()) ? (suit() as SuitCode) : null;
  const knownRank = () => (RANKS as readonly string[]).includes(rank()) ? rank() : '';
  const size = () => SIZE[props.size ?? 'md'];
  const enhancement = () => (props.card.e ?? '').toLowerCase();
  const edition = () => (props.card.ed ?? '').toLowerCase();
  const seal = () => (props.card.sl ?? '').toLowerCase();
  const faceDown = () => props.card.f === true;
  const debuffed = () => props.card.d === true;

  const label = () => {
    if (faceDown()) {
      return [t(RC.card.faceDown), debuffed() ? t(RC.card.debuffed) : ''].filter(Boolean).join(' · ');
    }
    const base =
      enhancement() === 'm_stone'
        ? enhancementLabel('m_stone')
        : knownRank() && knownSuit()
          ? `${knownRank()} ${suitLabel(knownSuit() as string)}`
          : t(RC.card.unknown);
    return [
      base,
      enhancement() && enhancement() !== 'm_stone' ? enhancementLabel(enhancement()) : '',
      edition() ? editionLabel(edition()) : '',
      seal() ? sealLabel(seal()) : '',
      debuffed() ? t(RC.card.debuffed) : '',
    ]
      .filter(Boolean)
      .join(' · ');
  };

  const faceBackground = () => {
    if (faceDown()) return '#142033';
    return facePalette(knownSuit() ?? 'S', enhancement(), edition() === 'negative').paper;
  };

  return (
    <div
      class={[
        'relative shrink-0 select-none overflow-hidden rounded-[3px] transition-transform duration-200',
        size().w,
        size().h,
        props.raised && '-translate-y-[6px]',
        debuffed() && 'opacity-90',
      ]}
      style={{
        'background-color': faceBackground(),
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
            <CardBack />
            <Show when={debuffed()}>
              <span
                aria-hidden="true"
                class="pointer-events-none absolute inset-0 ring-2 ring-crimson/70 ring-inset"
              />
            </Show>
          </>
        }
      >
        <CardFace
          rank={knownRank()}
          suit={knownSuit()}
          enhancement={enhancement()}
          edition={edition()}
          seal={seal()}
        />
      </Show>

      <Show when={debuffed() && !faceDown()}>
        <svg
          viewBox={`0 0 ${CARD_VIEW.w} ${CARD_VIEW.h}`}
          class="pointer-events-none absolute inset-0 h-full w-full"
          preserveAspectRatio="xMidYMid meet"
          aria-hidden="true"
        >
          <rect x="1" y="1" width="46" height="66" fill="none" stroke="#E5484D" stroke-width="2" opacity="0.7" />
          <path d="M3 3L45 65" stroke="#E5484D" stroke-width="2" opacity="0.55" />
        </svg>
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
