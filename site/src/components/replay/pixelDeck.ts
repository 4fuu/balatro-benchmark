/**
 * Original pixel grammar for the replay deck.
 *
 * Everything here is drawn from integer grids and rectangles authored for this
 * project. No sprite, bitmap or SVG from the game or its wiki is used. The
 * 48x68 card viewBox matches the replay card at roughly 1 unit per CSS pixel,
 * so 1-unit rules stay crisp at every replay size.
 */

export const CARD_VIEW = { w: 48, h: 68 } as const;

export const RANKS = ['A', '2', '3', '4', '5', '6', '7', '8', '9', '10', 'J', 'Q', 'K'] as const;
export type Rank = (typeof RANKS)[number];

export const SUITS = ['S', 'H', 'C', 'D'] as const;
export type SuitCode = (typeof SUITS)[number];

export const FULL_DECK: Array<{ r: Rank; s: SuitCode }> = SUITS.flatMap(s =>
  RANKS.map(r => ({ r, s })),
);

export const SUIT_COLOR: Record<SuitCode, string> = {
  S: '#1C2839',
  H: '#B4384A',
  C: '#1E6A50',
  D: '#B5652A',
};

export const SUIT_COLOR_LIGHT: Record<SuitCode, string> = {
  S: '#C8D6EE',
  H: '#FF9AA7',
  C: '#8FE2C0',
  D: '#FFC27D',
};

export const SUIT_DARK: Record<SuitCode, string> = {
  S: '#101827',
  H: '#79232F',
  C: '#124A38',
  D: '#7B421B',
};

function bitmapPath(rows: string[], offsetX = 0, offsetY = 0): string {
  let d = '';
  for (let y = 0; y < rows.length; y++) {
    const row = rows[y];
    let x = 0;
    while (x < row.length) {
      if (row[x] !== '1') {
        x++;
        continue;
      }
      const start = x;
      while (x < row.length && row[x] === '1') x++;
      d += `M${start + offsetX} ${y + offsetY}h${x - start}v1h-${x - start}z`;
    }
  }
  return d;
}

/** 7x9 pixel rank glyphs, deliberately narrow so a fanned hand keeps its rank. */
const RANK_GLYPHS: Record<Exclude<Rank, '10'>, string[]> = {
  A: ['0001000', '0011100', '0110110', '1100011', '1100011', '1111111', '1100011', '1100011', '0000000'],
  '2': ['0111110', '1100011', '0000011', '0000110', '0001100', '0011000', '0110000', '1111111', '0000000'],
  '3': ['1111110', '0000011', '0000011', '0011110', '0000011', '0000011', '0000011', '1111110', '0000000'],
  '4': ['0000110', '0001110', '0011110', '0110110', '1100110', '1111111', '0000110', '0000110', '0000000'],
  '5': ['1111111', '1100000', '1100000', '1111110', '0000011', '0000011', '1100011', '0111110', '0000000'],
  '6': ['0011110', '0110000', '1100000', '1111110', '1100011', '1100011', '1100011', '0111110', '0000000'],
  '7': ['1111111', '1100011', '0000110', '0000110', '0001100', '0001100', '0011000', '0011000', '0000000'],
  '8': ['0111110', '1100011', '1100011', '0111110', '1100011', '1100011', '1100011', '0111110', '0000000'],
  '9': ['0111110', '1100011', '1100011', '1100011', '0111111', '0000011', '0000110', '0111100', '0000000'],
  J: ['0001111', '0000110', '0000110', '0000110', '0000110', '0000110', '1100110', '0111100', '0000000'],
  Q: ['0111110', '1100011', '1100011', '1100011', '1101011', '1100111', '0111110', '0000111', '0000001'],
  K: ['1100011', '1100110', '1101100', '1111000', '1111000', '1101100', '1100110', '1100011', '0000000'],
};

const ONE_GLYPH = [
  '0001100',
  '0011100',
  '0111100',
  '0001100',
  '0001100',
  '0001100',
  '0001100',
  '0111110',
  '0000000',
];

const ZERO_GLYPH = [
  '0111110',
  '1100011',
  '1100011',
  '1100011',
  '1100011',
  '1100011',
  '1100011',
  '0111110',
  '0000000',
];

const UNKNOWN_GLYPH = [
  '0111110',
  '1100011',
  '0000011',
  '0000110',
  '0001100',
  '0011000',
  '0011000',
  '0000000',
  '0011000',
];

/** 9x9 suit marks: pointed spade, twin-lobed heart, three-lobed club, rhombus. */
const SUIT_GLYPHS: Record<SuitCode, string[]> = {
  S: [
    '000010000',
    '000111000',
    '001111100',
    '011111110',
    '111111111',
    '111111111',
    '001111100',
    '000111000',
    '000111000',
  ],
  H: [
    '000000000',
    '011000110',
    '111101111',
    '111111111',
    '111111111',
    '011111110',
    '001111100',
    '000111000',
    '000010000',
  ],
  C: [
    '001000100',
    '011101110',
    '111111111',
    '111111111',
    '011111110',
    '001111100',
    '000111000',
    '000111000',
    '000000000',
  ],
  D: [
    '000010000',
    '000111000',
    '001111100',
    '011111110',
    '111111111',
    '011111110',
    '001111100',
    '000111000',
    '000010000',
  ],
};

/** 5x5 corner marks, small enough for the folded edge of a long hand. */
const MINI_SUIT_GLYPHS: Record<SuitCode, string[]> = {
  S: ['00100', '01110', '11111', '01110', '01110'],
  H: ['01010', '11111', '11111', '01110', '00100'],
  C: ['00100', '11011', '11111', '01110', '00100'],
  D: ['00100', '01110', '11111', '01110', '00100'],
};

export const UNKNOWN_SUIT_PATH = bitmapPath(UNKNOWN_GLYPH);
export const SUIT_PATHS: Record<SuitCode, string> = {
  S: bitmapPath(SUIT_GLYPHS.S),
  H: bitmapPath(SUIT_GLYPHS.H),
  C: bitmapPath(SUIT_GLYPHS.C),
  D: bitmapPath(SUIT_GLYPHS.D),
};
export const MINI_SUIT_PATHS: Record<SuitCode, string> = {
  S: bitmapPath(MINI_SUIT_GLYPHS.S),
  H: bitmapPath(MINI_SUIT_GLYPHS.H),
  C: bitmapPath(MINI_SUIT_GLYPHS.C),
  D: bitmapPath(MINI_SUIT_GLYPHS.D),
};

export const RANK_PATH: Record<string, string> = {};
for (const rank of RANKS) {
  RANK_PATH[rank] =
    rank === '10' ? bitmapPath(ONE_GLYPH) + bitmapPath(ZERO_GLYPH, 8) : bitmapPath(RANK_GLYPHS[rank]);
}
export const UNKNOWN_RANK_PATH = bitmapPath(UNKNOWN_GLYPH);

export interface Pip {
  x: number;
  y: number;
  /** Lower-half pips are turned 180 degrees, as on a standard deck. */
  flip?: boolean;
}

/**
 * Two columns plus the centre column, positioned so a centre pip never touches
 * a side pip. The top-left index panel covers x < 24, so the play starts at 26.
 */
const PIPS: Record<string, Pip[]> = {
  A: [],
  '2': [
    { x: 31, y: 9 },
    { x: 31, y: 49, flip: true },
  ],
  '3': [
    { x: 31, y: 9 },
    { x: 31, y: 29 },
    { x: 31, y: 49, flip: true },
  ],
  '4': [
    { x: 26, y: 9 },
    { x: 37, y: 9 },
    { x: 26, y: 49, flip: true },
    { x: 37, y: 49, flip: true },
  ],
  '5': [
    { x: 26, y: 9 },
    { x: 37, y: 9 },
    { x: 31, y: 29 },
    { x: 26, y: 49, flip: true },
    { x: 37, y: 49, flip: true },
  ],
  '6': [
    { x: 26, y: 9 },
    { x: 37, y: 9 },
    { x: 26, y: 29 },
    { x: 37, y: 29 },
    { x: 26, y: 49, flip: true },
    { x: 37, y: 49, flip: true },
  ],
  '7': [
    { x: 26, y: 9 },
    { x: 37, y: 9 },
    { x: 31, y: 19 },
    { x: 26, y: 29 },
    { x: 37, y: 29 },
    { x: 26, y: 49, flip: true },
    { x: 37, y: 49, flip: true },
  ],
  '8': [
    { x: 26, y: 9 },
    { x: 37, y: 9 },
    { x: 31, y: 19 },
    { x: 26, y: 29 },
    { x: 37, y: 29 },
    { x: 31, y: 39 },
    { x: 26, y: 49, flip: true },
    { x: 37, y: 49, flip: true },
  ],
  '9': [
    { x: 26, y: 7 },
    { x: 37, y: 7 },
    { x: 26, y: 18 },
    { x: 37, y: 18 },
    { x: 31, y: 28 },
    { x: 26, y: 39 },
    { x: 37, y: 39 },
    { x: 26, y: 50, flip: true },
    { x: 37, y: 50, flip: true },
  ],
  '10': [
    { x: 26, y: 7 },
    { x: 37, y: 7 },
    { x: 26, y: 16 },
    { x: 37, y: 16 },
    { x: 26, y: 25 },
    { x: 37, y: 25 },
    { x: 26, y: 34 },
    { x: 37, y: 34 },
    { x: 26, y: 43 },
    { x: 37, y: 43 },
  ],
  J: [],
  Q: [],
  K: [],
};

export const pipLayout = (rank: string): Pip[] => PIPS[rank] ?? [];

export type CourtRank = 'J' | 'Q' | 'K';
export type CourtTone = 'o' | 'p' | 'w' | 'g' | 's' | 'd';

export interface CourtPart {
  x: number;
  y: number;
  w: number;
  h: number;
  tone: CourtTone;
}

/**
 * Three 17x23 busts built from integer blocks. The silhouettes carry the rank:
 * the king's spiked crown and sword, the queen's tall tiara and veil, and the
 * jack's feathered cap and diagonal dagger.
 */
export const COURT_ART: Record<CourtRank, CourtPart[]> = {
  K: [
    { x: 3, y: 1, w: 2, h: 3, tone: 'g' },
    { x: 8, y: 0, w: 1, h: 4, tone: 'g' },
    { x: 12, y: 1, w: 2, h: 3, tone: 'g' },
    { x: 2, y: 3, w: 13, h: 2, tone: 'o' },
    { x: 3, y: 3, w: 11, h: 1, tone: 'g' },
    { x: 4, y: 3, w: 1, h: 1, tone: 'w' },
    { x: 8, y: 3, w: 1, h: 1, tone: 'w' },
    { x: 12, y: 3, w: 1, h: 1, tone: 'w' },
    { x: 3, y: 5, w: 2, h: 5, tone: 'o' },
    { x: 12, y: 5, w: 2, h: 5, tone: 'o' },
    { x: 4, y: 5, w: 9, h: 9, tone: 'o' },
    { x: 5, y: 6, w: 7, h: 7, tone: 'p' },
    { x: 6, y: 8, w: 1, h: 1, tone: 'o' },
    { x: 10, y: 8, w: 1, h: 1, tone: 'o' },
    { x: 8, y: 9, w: 1, h: 2, tone: 'd' },
    { x: 7, y: 11, w: 3, h: 1, tone: 'd' },
    { x: 4, y: 13, w: 9, h: 3, tone: 'o' },
    { x: 5, y: 13, w: 7, h: 2, tone: 'd' },
    { x: 6, y: 15, w: 5, h: 1, tone: 'o' },
    { x: 6, y: 16, w: 5, h: 2, tone: 'g' },
    { x: 7, y: 16, w: 3, h: 1, tone: 'p' },
    { x: 2, y: 17, w: 3, h: 2, tone: 'o' },
    { x: 12, y: 17, w: 3, h: 2, tone: 'o' },
    { x: 2, y: 17, w: 2, h: 1, tone: 's' },
    { x: 13, y: 17, w: 2, h: 1, tone: 's' },
    { x: 1, y: 18, w: 15, h: 5, tone: 'o' },
    { x: 2, y: 18, w: 13, h: 4, tone: 's' },
    { x: 8, y: 18, w: 1, h: 4, tone: 'g' },
    { x: 4, y: 19, w: 1, h: 3, tone: 'g' },
    { x: 12, y: 19, w: 1, h: 3, tone: 'g' },
    { x: 14, y: 8, w: 1, h: 10, tone: 'w' },
    { x: 15, y: 8, w: 1, h: 10, tone: 'o' },
    { x: 12, y: 10, w: 4, h: 1, tone: 'g' },
    { x: 14, y: 18, w: 1, h: 1, tone: 'g' },
  ],
  Q: [
    { x: 4, y: 3, w: 9, h: 1, tone: 'g' },
    { x: 4, y: 1, w: 1, h: 3, tone: 'g' },
    { x: 8, y: 0, w: 1, h: 4, tone: 'g' },
    { x: 12, y: 1, w: 1, h: 3, tone: 'g' },
    { x: 4, y: 0, w: 1, h: 1, tone: 'w' },
    { x: 8, y: 0, w: 1, h: 1, tone: 'w' },
    { x: 12, y: 0, w: 1, h: 1, tone: 'w' },
    { x: 2, y: 5, w: 3, h: 11, tone: 'o' },
    { x: 12, y: 5, w: 3, h: 11, tone: 'o' },
    { x: 3, y: 6, w: 2, h: 9, tone: 'd' },
    { x: 12, y: 6, w: 2, h: 9, tone: 'd' },
    { x: 5, y: 5, w: 7, h: 9, tone: 'o' },
    { x: 6, y: 6, w: 5, h: 7, tone: 'p' },
    { x: 7, y: 8, w: 1, h: 1, tone: 'o' },
    { x: 9, y: 8, w: 1, h: 1, tone: 'o' },
    { x: 8, y: 10, w: 1, h: 1, tone: 'd' },
    { x: 7, y: 12, w: 3, h: 1, tone: 'd' },
    { x: 5, y: 14, w: 7, h: 1, tone: 'g' },
    { x: 8, y: 15, w: 1, h: 1, tone: 'g' },
    { x: 3, y: 16, w: 2, h: 1, tone: 'o' },
    { x: 12, y: 16, w: 2, h: 1, tone: 'o' },
    { x: 1, y: 17, w: 15, h: 6, tone: 'o' },
    { x: 2, y: 17, w: 13, h: 5, tone: 's' },
    { x: 6, y: 18, w: 5, h: 1, tone: 'g' },
    { x: 8, y: 19, w: 1, h: 3, tone: 'p' },
    { x: 14, y: 12, w: 1, h: 6, tone: 'g' },
    { x: 16, y: 13, w: 1, h: 5, tone: 'g' },
    { x: 15, y: 14, w: 1, h: 4, tone: 'w' },
    { x: 13, y: 16, w: 1, h: 2, tone: 'g' },
  ],
  J: [
    { x: 4, y: 2, w: 10, h: 2, tone: 'd' },
    { x: 3, y: 4, w: 12, h: 1, tone: 'o' },
    { x: 4, y: 3, w: 9, h: 1, tone: 's' },
    { x: 12, y: 0, w: 1, h: 2, tone: 'g' },
    { x: 13, y: 1, w: 1, h: 3, tone: 'g' },
    { x: 14, y: 2, w: 1, h: 2, tone: 'g' },
    { x: 4, y: 5, w: 9, h: 9, tone: 'o' },
    { x: 5, y: 6, w: 7, h: 7, tone: 'p' },
    { x: 4, y: 6, w: 1, h: 4, tone: 'd' },
    { x: 12, y: 6, w: 1, h: 4, tone: 'd' },
    { x: 6, y: 8, w: 1, h: 1, tone: 'o' },
    { x: 10, y: 8, w: 1, h: 1, tone: 'o' },
    { x: 8, y: 10, w: 1, h: 1, tone: 'd' },
    { x: 7, y: 12, w: 3, h: 1, tone: 'd' },
    { x: 4, y: 14, w: 9, h: 2, tone: 'g' },
    { x: 6, y: 14, w: 1, h: 1, tone: 's' },
    { x: 8, y: 15, w: 1, h: 1, tone: 's' },
    { x: 10, y: 14, w: 1, h: 1, tone: 's' },
    { x: 2, y: 16, w: 2, h: 1, tone: 'o' },
    { x: 13, y: 16, w: 2, h: 1, tone: 'o' },
    { x: 1, y: 17, w: 15, h: 6, tone: 'o' },
    { x: 2, y: 17, w: 13, h: 5, tone: 's' },
    { x: 6, y: 19, w: 5, h: 1, tone: 'g' },
    { x: 12, y: 10, w: 1, h: 1, tone: 'w' },
    { x: 11, y: 11, w: 1, h: 1, tone: 'w' },
    { x: 10, y: 12, w: 1, h: 1, tone: 'w' },
    { x: 9, y: 13, w: 1, h: 1, tone: 'w' },
    { x: 8, y: 14, w: 1, h: 1, tone: 'w' },
    { x: 7, y: 15, w: 1, h: 1, tone: 'w' },
    { x: 6, y: 16, w: 1, h: 1, tone: 'w' },
    { x: 11, y: 9, w: 3, h: 1, tone: 'g' },
    { x: 13, y: 8, w: 1, h: 1, tone: 'g' },
  ],
};

export const COURT_TONES: Record<Exclude<CourtTone, 's' | 'd'>, string> = {
  o: '#1B2433',
  p: '#F7EEDB',
  w: '#FFFDF6',
  g: '#C99A4B',
};

const ENHANCEMENT_MARKS: Record<string, string[]> = {
  m_bonus: ['00100', '01110', '11111', '01110', '00100'],
  m_mult: ['00100', '00100', '11111', '00100', '00100'],
  m_wild: ['11011', '11011', '00000', '11011', '11011'],
  m_glass: ['10000', '01000', '00100', '00010', '00001'],
  m_steel: ['11111', '10001', '11111', '10001', '11111'],
  m_stone: ['01110', '11011', '10101', '11011', '01110'],
  m_gold: ['01110', '11111', '10101', '11111', '01110'],
  m_lucky: ['01010', '11111', '01110', '11111', '01010'],
};

const EDITION_MARKS: Record<string, string[]> = {
  foil: ['10001', '01010', '00100', '01010', '10001'],
  holo: ['10101', '01010', '10101', '01010', '10101'],
  holographic: ['10101', '01010', '10101', '01010', '10101'],
  polychrome: ['10101', '11111', '10101', '11111', '10101'],
  negative: ['11111', '10001', '10001', '10001', '11111'],
};

export const ENHANCEMENT_PATH: Record<string, string> = Object.fromEntries(
  Object.entries(ENHANCEMENT_MARKS).map(([key, rows]) => [key, bitmapPath(rows)]),
);

export const EDITION_PATH: Record<string, string> = Object.fromEntries(
  Object.entries(EDITION_MARKS).map(([key, rows]) => [key, bitmapPath(rows)]),
);
