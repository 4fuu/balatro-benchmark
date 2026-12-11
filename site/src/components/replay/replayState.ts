/**
 * Client-side replay reconstructor.
 *
 * Turns `run.timeline` + `run.build_changes` (+ the optional enriched frame
 * fields the publisher is adding) into one indexed array of replay frames, so
 * every UI surface can ask "what did the table look like at step i?" in O(1).
 *
 * Everything here is pure and runs once per run in O(N + B).
 */

import type { BuildChange, RunDetail, TimelineEntry } from '../../lib/types';
import { blindTypeFromKey } from './replayI18n';

export type BlindType = 'small' | 'big' | 'boss' | 'none';

export interface ReplayCard {
  r: string;
  s: string;
  e?: string;
  ed?: string;
  sl?: string;
  d?: boolean;
  f?: boolean;
}

export interface ReplayJoker {
  k: string;
  n: string;
  ed?: string;
}

export interface ReplayConsumable {
  k: string;
  n: string;
}

export interface ReplayShopItem {
  k: string;
  n: string;
  cost?: number;
  ed?: string;
}

export interface ReplayShop {
  cards?: ReplayShopItem[];
  boosters?: ReplayShopItem[];
  vouchers?: ReplayShopItem[];
}

/** The timeline entry as published, plus the optional enriched frame fields. */
export interface ReplayEvent extends TimelineEntry {
  blind_key?: string;
  blind_name?: string;
  blind_target?: number;
  round_chips?: number;
  score_chips?: number;
  score_mult?: number;
  played?: string[];
  hand?: ReplayCard[];
  jokers?: ReplayJoker[];
  consumables?: ReplayConsumable[];
  shop?: ReplayShop;
  tags?: string[];
}

export interface PlayedHand {
  frameIndex: number;
  seq: number;
  ante: number;
  round: number;
  blindType: BlindType;
  score: number;
  handType: string | null;
  dollars: number;
  isBest: boolean;
  /** Score of the previous played hand, or null for the first one. */
  prevScore: number | null;
}

export interface Milestone {
  frameIndex: number;
  kind: 'start' | 'boss' | 'build' | 'best' | 'final';
}

export interface ReplayFrame {
  index: number;
  seq: number;
  name: string;
  ok: boolean;
  ante: number;
  round: number;
  blindType: BlindType;
  phase: string;
  dollars: number;
  scoreTotal: number | null;
  handType: string | null;
  /** Round index within the ante, 1..3, or 0 before the first blind. */
  blindSlot: number;
  /** Running chips banked in this round: the frame's own value, else the sum
   *  of the played hands since the round began. */
  roundChips: number | null;
  /** True when roundChips came from the timeline rather than the frame. */
  roundChipsEstimated: boolean;
  blindTarget: number | null;
  blindKey: string | null;
  blindName: string | null;
  scoreChips: number | null;
  scoreMult: number | null;
  jokers: string[];
  justAddedJokers: string[];
  justRemovedJokers: string[];
  vouchers: string[];
  justAddedVouchers: string[];
  /** Only hands above level 1, sorted by level. */
  handLevels: Array<[string, number]>;
  leveledUpHands: Array<[string, number]>;
  isBest: boolean;
  isPlay: boolean;
  isDiscard: boolean;
  /** Level of the hand type this frame scored, 1 when unknown. */
  handLevel: number;
  /** Raw enriched payload, forwarded to the table without re-deriving. */
  hand: ReplayCard[] | null;
  played: string[] | null;
  enrichedJokers: ReplayJoker[] | null;
  consumables: ReplayConsumable[] | null;
  shop: ReplayShop | null;
  tags: string[] | null;
  /** Previous played hand score for the delta readout. */
  prevHandScore: number | null;
}

export interface ReplayModel {
  frames: ReplayFrame[];
  plays: PlayedHand[];
  milestones: Milestone[];
  bestHandFrameIndex: number;
  bestHandAnte: number;
  bestHandRound: number;
  bestHandBlind: BlindType;
  bestHandType: string | null;
  bestHandScore: number;
  bestHandJokers: string[];
  bestHandSeq: number;
  roundStarts: number[];
  bossStarts: number[];
  maxDollars: number;
  hasEnriched: boolean;
}

/** Small blind is the first of every three rounds; round 0 is pre-round. */
export function blindTypeOf(round: number): BlindType {
  if (round <= 0) return 'none';
  const slot = (round - 1) % 3;
  return slot === 0 ? 'small' : slot === 1 ? 'big' : 'boss';
}

const PLAY = 'balatro_play_hand';
const DISCARD = 'balatro_discard_hand';

function mergeLevels(
  into: Map<string, number>,
  levels: Record<string, number> | undefined,
  changed: Array<[string, number]> | null,
): void {
  if (!levels) return;
  for (const [hand, level] of Object.entries(levels)) {
    const before = into.get(hand);
    if (before === undefined || before !== level) {
      if (changed && level > 1) changed.push([hand, level]);
      else if (changed && before !== undefined && level <= 1) changed.push([hand, level]);
    }
    into.set(hand, level);
  }
}

function sortedLevels(levels: Map<string, number>): Array<[string, number]> {
  return [...levels.entries()].filter(([, v]) => v > 1).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
}

/**
 * Build the whole replay model for a run. Tolerant of every optional field:
 * an unenriched run (no hand / shop / joker snapshots) still yields a full
 * frame list, just with those slots empty.
 */
export function buildReplay(run: RunDetail): ReplayModel {
  const timeline = (run.timeline ?? []) as ReplayEvent[];
  const changes = [...(run.build_changes ?? [])].sort((a, b) => a.seq - b.seq);
  const bySeq = new Map<number, BuildChange[]>();
  for (const bc of changes) {
    const list = bySeq.get(bc.seq);
    if (list) list.push(bc);
    else bySeq.set(bc.seq, [bc]);
  }

  // The best hand is the authoritative outcome figure, located on the frame
  // that actually scored it; the timeline maximum is the fallback when the
  // outcome is missing.
  const scoredPlays = timeline.filter(e => e.name === PLAY && typeof e.score_total === 'number');
  const maxScore = scoredPlays.reduce((m, e) => Math.max(m, e.score_total ?? 0), 0);
  const outcomeBest = run.outcome?.best_hand ?? 0;
  const bestScoreFinal =
    outcomeBest > 0 && scoredPlays.some(e => e.score_total === outcomeBest) ? outcomeBest : maxScore;

  const jokers = new Set<string>();
  const vouchers = new Set<string>();
  const levels = new Map<string, number>();

  const frames: ReplayFrame[] = [];
  const plays: PlayedHand[] = [];
  const roundStarts: number[] = [];
  const bossStarts: number[] = [];
  let bestHandFrameIndex = -1;
  let bestHandJokers: string[] = [];
  let prevPlayScore: number | null = null;
  let prevRound = Number.NaN;
  let roundChipSum = 0;
  // The engine only reports the blind on some frames of a round (selecting it,
  // playing inside it), so the last known blind of the round is carried forward.
  let roundBlindKey: string | null = null;
  let roundBlindName: string | null = null;
  let roundBlindTarget: number | null = null;
  let hasEnriched = false;
  let maxDollars = 0;

  for (let i = 0; i < timeline.length; i++) {
    const e = timeline[i];
    const seq = e.seq;
    const frameChanges = bySeq.get(seq) ?? [];

    if (e.round !== prevRound) {
      roundStarts.push(i);
      prevRound = e.round;
      roundChipSum = 0;
      roundBlindKey = null;
      roundBlindName = null;
      roundBlindTarget = null;
    }

    if (e.blind_key) roundBlindKey = e.blind_key;
    if (e.blind_name) roundBlindName = e.blind_name;
    if (typeof e.blind_target === 'number') roundBlindTarget = e.blind_target;

    const blindType = blindTypeFromKey(roundBlindKey ?? undefined) ?? blindTypeOf(e.round);
    if (roundStarts[roundStarts.length - 1] === i && blindType === 'boss') bossStarts.push(i);

    const justAddedJokers: string[] = [];
    const justRemovedJokers: string[] = [];
    const justAddedVouchers: string[] = [];
    const leveledUpHands: Array<[string, number]> = [];

    for (const bc of frameChanges) {
      for (const j of bc.added_jokers ?? []) {
        jokers.add(j);
        justAddedJokers.push(j);
      }
      for (const j of bc.removed_jokers ?? []) {
        jokers.delete(j);
        justRemovedJokers.push(j);
      }
      for (const v of bc.added_vouchers ?? []) {
        vouchers.add(v);
        justAddedVouchers.push(v);
      }
      mergeLevels(levels, bc.hand_levels, leveledUpHands);
    }

    const isPlay = e.name === PLAY;
    const isDiscard = e.name === DISCARD;
    const scoreTotal = typeof e.score_total === 'number' ? e.score_total : null;
    const isBest = isPlay && bestScoreFinal > 0 && scoreTotal === bestScoreFinal;


    const prevHandScore = isPlay ? prevPlayScore : null;
    if (isPlay && scoreTotal !== null) {
      plays.push({
        frameIndex: i,
        seq,
        ante: e.ante,
        round: e.round,
        blindType,
        score: scoreTotal,
        handType: e.hand_type ?? null,
        dollars: e.dollars,
        isBest,
        prevScore: prevPlayScore,
      });
      prevPlayScore = scoreTotal;
      roundChipSum += scoreTotal;
    }

    if (isBest && bestHandFrameIndex < 0) {
      bestHandFrameIndex = i;
      bestHandJokers = [...jokers];
    }

    if (e.hand || e.played || e.jokers || e.shop || e.consumables) hasEnriched = true;
    maxDollars = Math.max(maxDollars, e.dollars ?? 0);

    frames.push({
      index: i,
      seq,
      name: e.name,
      ok: e.ok,
      ante: e.ante,
      round: e.round,
      blindType,
      phase: e.phase ?? '',
      dollars: e.dollars ?? 0,
      scoreTotal,
      handType: e.hand_type ?? null,
      blindSlot: e.round > 0 ? ((e.round - 1) % 3) + 1 : 0,
      roundChips: typeof e.round_chips === 'number' ? e.round_chips : roundChipSum,
      roundChipsEstimated: typeof e.round_chips !== 'number',
      blindTarget: typeof e.blind_target === 'number' ? e.blind_target : roundBlindTarget,
      blindKey: e.blind_key ?? roundBlindKey,
      blindName: e.blind_name ?? roundBlindName,
      scoreChips: typeof e.score_chips === 'number' ? e.score_chips : null,
      scoreMult: typeof e.score_mult === 'number' ? e.score_mult : null,
      jokers: [...jokers],
      justAddedJokers,
      justRemovedJokers,
      vouchers: [...vouchers],
      justAddedVouchers,
      handLevels: sortedLevels(levels),
      leveledUpHands,
      isBest,
      isPlay,
      isDiscard,
      handLevel: e.hand_type ? (levels.get(e.hand_type) ?? 1) : 1,
      hand: e.hand ?? null,
      played: e.played ?? null,
      enrichedJokers: e.jokers ?? null,
      consumables: e.consumables ?? null,
      shop: e.shop ?? null,
      tags: e.tags ?? null,
      prevHandScore,
    });
  }

  const milestones: Milestone[] = [];
  if (frames.length > 0) milestones.push({ frameIndex: 0, kind: 'start' });
  for (const i of bossStarts) milestones.push({ frameIndex: i, kind: 'boss' });
  for (const f of frames) {
    if (f.justAddedJokers.length > 0 || f.justRemovedJokers.length > 0 || f.justAddedVouchers.length > 0) {
      milestones.push({ frameIndex: f.index, kind: 'build' });
    }
  }
  if (bestHandFrameIndex >= 0) milestones.push({ frameIndex: bestHandFrameIndex, kind: 'best' });
  if (frames.length > 1) milestones.push({ frameIndex: frames.length - 1, kind: 'final' });
  milestones.sort((a, b) => a.frameIndex - b.frameIndex);

  const best = frames[bestHandFrameIndex];

  return {
    frames,
    plays,
    milestones,
    bestHandFrameIndex,
    bestHandAnte: best?.ante ?? 0,
    bestHandRound: best?.round ?? 0,
    bestHandBlind: best?.blindType ?? 'none',
    bestHandType: best?.handType ?? run.outcome?.best_hand_type ?? null,
    bestHandScore: bestScoreFinal,
    bestHandJokers,
    bestHandSeq: best?.seq ?? 0,
    roundStarts,
    bossStarts,
    maxDollars,
    hasEnriched,
  };
}

/** Step index of the round that starts at or before `frameIndex`. */
export function roundStartAt(model: ReplayModel, frameIndex: number): number {
  let found = 0;
  for (const start of model.roundStarts) {
    if (start <= frameIndex) found = start;
    else break;
  }
  return found;
}

export function nextRoundStart(model: ReplayModel, frameIndex: number): number | null {
  for (const start of model.roundStarts) if (start > frameIndex) return start;
  return null;
}

export function prevRoundStart(model: ReplayModel, frameIndex: number): number | null {
  let found: number | null = null;
  for (const start of model.roundStarts) {
    if (start < frameIndex) found = start;
    else break;
  }
  return found;
}

/** Canonical total-token figure: reasoning already lives inside output. */
export function totalTokens(usage: {
  input?: number;
  output?: number;
  cache_read?: number;
  cache_write?: number;
}): number {
  return (usage.input || 0) + (usage.output || 0) + (usage.cache_read || 0) + (usage.cache_write || 0);
}

const RANK_ALIASES: Record<string, string> = { T: '10', t: '10' };
const SUIT_ALIASES: Record<string, string> = {
  spades: 'S',
  hearts: 'H',
  clubs: 'C',
  diamonds: 'D',
  s: 'S',
  h: 'H',
  c: 'C',
  d: 'D',
};
const SUIT_GLYPHS: Record<string, string> = { '♠': 'S', '♥': 'H', '♣': 'C', '♦': 'D' };

export function normRank(r: string): string {
  return RANK_ALIASES[r] ?? r;
}

export function normSuit(s: string): string {
  return SUIT_GLYPHS[s] ?? SUIT_ALIASES[s.toLowerCase()] ?? s.toUpperCase();
}

/**
 * Parse one played-card token. The engine renders them suit-first with a
 * glyph (`♥4`, `♣K`, `♦10`), but rank-first tokens (`K♠`, `10H`) and bare
 * labels (`face down`, `m_stone`) also occur, so all three are accepted.
 */
export function parseCardToken(token: string): ReplayCard {
  const raw = token.trim();
  const lower = raw.toLowerCase();
  if (lower === 'face down' || lower === 'face_down') return { r: '?', s: '?', f: true };
  if (lower.startsWith('m_')) return { r: '?', s: '?', e: lower };

  const head = raw.slice(0, 1);
  const tail = raw.slice(-1);
  if (SUIT_GLYPHS[head]) return { r: normRank(raw.slice(1)), s: normSuit(head) };
  if (SUIT_GLYPHS[tail]) return { r: normRank(raw.slice(0, -1)), s: normSuit(tail) };
  return { r: normRank(raw.slice(0, -1)), s: normSuit(tail) };
}

export function parseCardTokens(tokens: string[] | null): ReplayCard[] {
  if (!tokens) return [];
  return tokens.filter(Boolean).map(parseCardToken);
}
