/**
 * Replay-only copy. Kept out of `src/lib/i18n.ts` so the replay viewer and the
 * page polish can ship independently; every string is a `{ zh, en }` pair and
 * is resolved through the shared `locale()` signal, so switching language
 * re-renders the whole stage live.
 */

import { jokerName, locale, phaseLabel, t, voucherName } from '../../lib/i18n';
import { humanizeId } from '../../lib/format';
import {
  BLIND_NAMES,
  CONSUMABLE_NAMES,
  EXTRA_JOKER_NAMES,
  EXTRA_VOUCHER_NAMES,
  PACK_NAMES,
  TAG_NAMES,
} from './gameTermsReplay';

export type ReplayPair = { zh: string; en: string };

export const RC = {
  metrics: {
    tokens: { zh: '总 Token', en: 'Total tokens' },
    jump: { zh: '定位回放', en: 'Jump to replay' },
    bestAt: { zh: '最佳单手出现于', en: 'Best hand landed on' },
  },
  header: {
    jumpBest: { zh: '跳到最佳单手', en: 'Jump to best hand' },
    stage: { zh: '牌桌回放', en: 'Table replay' },
  },
  hud: {
    blind: { zh: '盲注', en: 'Blind' },
    target: { zh: '目标', en: 'Target' },
    roundChips: { zh: '回合累计', en: 'Round chips' },
    cleared: { zh: '已击破', en: 'Cleared' },
    hand: { zh: '牌型', en: 'Hand' },
    chips: { zh: '筹码', en: 'Chips' },
    mult: { zh: '倍率', en: 'Mult' },
    total: { zh: '本手得分', en: 'Hand score' },
    best: { zh: '★ 本局最佳单手', en: '★ Best hand of the run' },
    bankroll: { zh: '资金', en: 'Bankroll' },
    ante: { zh: '底注', en: 'Ante' },
    round: { zh: '回合', en: 'Round' },
    phase: { zh: '阶段', en: 'Phase' },
    noScore: { zh: '尚未出牌', en: 'No hand yet' },
  },
  card: {
    faceDown: { zh: '牌背朝下', en: 'Face-down card' },
    unknown: { zh: '未知牌', en: 'Unknown card' },
    debuffed: { zh: '已削弱', en: 'Debuffed' },
  },
  table: {
    jokers: { zh: '小丑牌', en: 'Jokers' },
    consumables: { zh: '消耗牌', en: 'Consumables' },
    vouchers: { zh: '优惠券', en: 'Vouchers' },
    added: { zh: '新增', en: 'New' },
    removed: { zh: '移除', en: 'Removed' },
    noJokers: { zh: '尚未持有小丑牌', en: 'No jokers held yet' },
    played: { zh: '出牌', en: 'Played' },
    discarded: { zh: '弃牌', en: 'Discarded' },
    handTray: { zh: '当前手牌', en: 'Hand' },
    noHandTitle: { zh: '牌型等级与构筑', en: 'Hand levels & build' },
    noHandNote: { zh: '这一步没有手牌快照，显示当前构筑', en: 'No hand snapshot for this step, showing the build' },
    shopTitle: { zh: '商店柜台', en: 'Shop counter' },
    shopCards: { zh: '卡牌', en: 'Cards' },
    shopBoosters: { zh: '补充包', en: 'Boosters' },
    shopVouchers: { zh: '优惠券', en: 'Vouchers' },
    shopEmpty: { zh: '货架已空', en: 'Shelves are empty' },
    blindSelect: { zh: '盲注选择', en: 'Blind select' },
    roundEval: { zh: '回合结算', en: 'Round clear' },
    cashOut: { zh: '结算奖金', en: 'Cash out' },
    tags: { zh: '标签', en: 'Tags' },
    invalid: { zh: '无效调用', en: 'Invalid call' },
    delta: { zh: '较上一手', en: 'vs previous hand' },
    firstHand: { zh: '本局第一手', en: 'First hand of the run' },
    action: { zh: '动作', en: 'Action' },
    noCards: { zh: '这一步没有牌面快照', en: 'No card snapshot for this step' },
  },
  playback: {
    play: { zh: '播放', en: 'Play' },
    pause: { zh: '暂停', en: 'Pause' },
    prev: { zh: '上一步', en: 'Prev step' },
    next: { zh: '下一步', en: 'Next step' },
    prevRound: { zh: '上一回合', en: 'Prev round' },
    nextRound: { zh: '下一回合', en: 'Next round' },
    speed: { zh: '速度', en: 'Speed' },
    step: { zh: '步', en: 'Step' },
    best: { zh: '★ 最佳单手', en: '★ Best hand' },
    start: { zh: '开局', en: 'Start' },
    boss: { zh: 'Boss 盲注', en: 'Boss blind' },
    final: { zh: '终局', en: 'Final' },
    hint: { zh: '← → 步进 · 空格 播放 / 暂停', en: '← → step · Space play / pause' },
  },
  chart: {
    title: { zh: '得分与资金轨迹', en: 'Score & bankroll trajectory' },
    score: { zh: '单手得分', en: 'Hand score' },
    money: { zh: '资金', en: 'Bankroll' },
    logAxis: { zh: '对数刻度', en: 'Log scale' },
    interest: { zh: '$25 利息线', en: '$25 interest line' },
    hint: { zh: '点击任意一手，直接回放这一步', en: 'Click any hand to replay that exact step' },
    best: { zh: '最佳单手', en: 'Best hand' },
    noPlays: { zh: '本局没有出牌记录', en: 'This run has no played hands' },
  },
  log: {
    title: { zh: '底注与回合复盘', en: 'Ante & round log' },
    preRound: { zh: '开局准备', en: 'Pre-round' },
    blinds: { zh: '盲注', en: 'blinds' },
    hands: { zh: '手', en: 'hands' },
    steps: { zh: '步', en: 'steps' },
    topHand: { zh: '最高单手', en: 'Top hand' },
    bankroll: { zh: '期末资金', en: 'End bankroll' },
    build: { zh: '构筑变动', en: 'Build changes' },
    noChanges: { zh: '无构筑变动', en: 'No build changes' },
    replayFrom: { zh: '从此处回放', en: 'Replay from here' },
    seq: { zh: '序号', en: '#' },
    action: { zh: '动作', en: 'Action' },
    handType: { zh: '牌型', en: 'Hand' },
    score: { zh: '得分', en: 'Score' },
    money: { zh: '资金', en: '$' },
  },
  tabs: {
    log: { zh: '底注与回合复盘', en: 'Ante & round log' },
    axes: { zh: '9 轴评分', en: '9 axes' },
    build: { zh: '终局构筑', en: 'Final build' },
    tokens: { zh: '操作与 Token', en: 'Actions & tokens' },
  },
  build: {
    jokers: { zh: '小丑牌', en: 'Jokers' },
    vouchers: { zh: '优惠券', en: 'Vouchers' },
    levels: { zh: '牌型等级', en: 'Hand levels' },
    allBase: { zh: '全部为初始等级', en: 'All at base level' },
    none: { zh: '无', en: 'None' },
    dollars: { zh: '终局资金', en: 'Final bankroll' },
  },
  tokens: {
    total: { zh: '总 Token', en: 'Total tokens' },
    input: { zh: '输入', en: 'Input' },
    output: { zh: '输出（含推理）', en: 'Output (incl. reasoning)' },
    reasoning: { zh: '其中推理', en: 'of which reasoning' },
    cacheRead: { zh: '缓存读取', en: 'Cache read' },
    cacheWrite: { zh: '缓存写入', en: 'Cache write' },
    formula: {
      zh: '总 Token = 输入 + 输出 + 缓存读取 + 缓存写入',
      en: 'Total = input + output + cache read + cache write',
    },
    tools: { zh: '工具调用次数', en: 'Tool calls' },
    wallTime: { zh: '对局用时', en: 'Wall time' },
    invalidRate: { zh: '无效调用率', en: 'Invalid call rate' },
    calls: { zh: '工具调用', en: 'Tool calls' },
  },
};

export const BLIND_LABEL: Record<'small' | 'big' | 'boss' | 'none', ReplayPair> = {
  small: { zh: '小盲注', en: 'Small blind' },
  big: { zh: '大盲注', en: 'Big blind' },
  boss: { zh: 'Boss 盲注', en: 'Boss blind' },
  none: { zh: '开局', en: 'Pre-round' },
};

const EXTRA_ITEM_NAMES: Record<string, ReplayPair> = {
  face_down: { zh: '背面朝下', en: 'Face down' },
  m_stone: { zh: '石头牌', en: 'Stone card' },
};

const ENHANCEMENT_LABEL: Record<string, ReplayPair> = {
  m_bonus: { zh: '奖励牌', en: 'Bonus card' },
  m_mult: { zh: '倍率牌', en: 'Mult card' },
  m_wild: { zh: '万能牌', en: 'Wild card' },
  m_glass: { zh: '玻璃牌', en: 'Glass card' },
  m_steel: { zh: '钢铁牌', en: 'Steel card' },
  m_stone: { zh: '石头牌', en: 'Stone card' },
  m_gold: { zh: '黄金牌', en: 'Gold card' },
  m_lucky: { zh: '幸运牌', en: 'Lucky card' },
};

const EDITION_LABEL: Record<string, ReplayPair> = {
  foil: { zh: '闪箔', en: 'Foil' },
  holo: { zh: '镭射', en: 'Holographic' },
  holographic: { zh: '镭射', en: 'Holographic' },
  polychrome: { zh: '多彩', en: 'Polychrome' },
  negative: { zh: '负片', en: 'Negative' },
};

const SEAL_LABEL: Record<string, ReplayPair> = {
  red: { zh: '红色蜡封', en: 'Red seal' },
  blue: { zh: '蓝色蜡封', en: 'Blue seal' },
  gold: { zh: '金色蜡封', en: 'Gold seal' },
  purple: { zh: '紫色蜡封', en: 'Purple seal' },
};

const SUIT_LABEL: Record<string, ReplayPair> = {
  S: { zh: '黑桃', en: 'Spades' },
  H: { zh: '红桃', en: 'Hearts' },
  C: { zh: '梅花', en: 'Clubs' },
  D: { zh: '方片', en: 'Diamonds' },
};

const BLIND_TYPE_BY_KEY: Record<string, 'small' | 'big' | 'boss'> = {
  bl_small: 'small',
  bl_big: 'big',
};

export const blindLabel = (type: 'small' | 'big' | 'boss' | 'none'): string => t(BLIND_LABEL[type]);

/** Blind type from an engine blind key; every key that is not a plain blind is a boss. */
export function blindTypeFromKey(key: string | undefined): 'small' | 'big' | 'boss' | undefined {
  if (!key) return undefined;
  if (BLIND_TYPE_BY_KEY[key]) return BLIND_TYPE_BY_KEY[key];
  return key.startsWith('bl_') ? 'boss' : undefined;
}

/** Localized blind name: the game's own table first, then the engine label. */
export function blindName(
  key: string | undefined,
  name: string | undefined,
  type: 'small' | 'big' | 'boss' | 'none',
): string {
  if (key && BLIND_NAMES[key]) return t(BLIND_NAMES[key]);
  if (name) return name;
  return t(BLIND_LABEL[type]);
}

export const enhancementLabel = (key: string | undefined): string =>
  key && ENHANCEMENT_LABEL[key.toLowerCase()] ? t(ENHANCEMENT_LABEL[key.toLowerCase()]) : '';

export const editionLabel = (key: string | undefined): string =>
  key && EDITION_LABEL[key.toLowerCase()] ? t(EDITION_LABEL[key.toLowerCase()]) : '';

export const sealLabel = (key: string | undefined): string =>
  key && SEAL_LABEL[key.toLowerCase()] ? t(SEAL_LABEL[key.toLowerCase()]) : '';

export const suitLabel = (suit: string): string =>
  SUIT_LABEL[suit] ? t(SUIT_LABEL[suit]) : suit;

const ITEM_TABLES = [CONSUMABLE_NAMES, PACK_NAMES, TAG_NAMES, BLIND_NAMES];

/** Localized name for a joker / voucher / consumable / booster / tag / blind id. */
export function itemName(key: string, fallback?: string): string {
  if (!key) return fallback ?? '';
  if (key.startsWith('j_')) {
    if (EXTRA_JOKER_NAMES[key]) return t(EXTRA_JOKER_NAMES[key]);
    return jokerName(key);
  }
  if (key.startsWith('v_')) {
    if (EXTRA_VOUCHER_NAMES[key]) return t(EXTRA_VOUCHER_NAMES[key]);
    return voucherName(key);
  }
  for (const table of ITEM_TABLES) {
    const hit = table[key];
    if (hit) return t(hit);
  }
  if (EXTRA_ITEM_NAMES[key]) return t(EXTRA_ITEM_NAMES[key]);
  // Booster keys carry a trailing card count (`p_arcana_normal_4`).
  const pack = key.match(/^(p_[a-z]+_[a-z]+)_\d+$/);
  if (pack && PACK_NAMES[pack[1]]) return t(PACK_NAMES[pack[1]]);
  if (fallback && fallback !== key && locale() === 'en') return fallback;
  return humanizeId(key);
}

export const isZh = (): boolean => locale() === 'zh';

const PHASE_EXTRA: Record<string, ReplayPair> = {
  won: { zh: '胜利', en: 'Victory' },
  victory: { zh: '胜利', en: 'Victory' },
  run_won: { zh: '胜利', en: 'Victory' },
  ended: { zh: '对局结束', en: 'Run over' },
};

export function phaseText(phase: string): string {
  if (PHASE_EXTRA[phase]) return t(PHASE_EXTRA[phase]);
  return phaseLabel(phase);
}

export { t } from '../../lib/i18n';
