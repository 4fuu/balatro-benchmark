/**
 * Replay-only copy. Kept out of `src/lib/i18n.ts` so the replay viewer and the
 * page polish can ship independently; every string is a `{ zh, en }` pair and
 * is resolved through the shared `locale()` signal, so switching language
 * re-renders the whole stage live.
 */

import { jokerName, locale, phaseLabel, t, voucherName } from '../../lib/i18n';
import { humanizeId } from '../../lib/format';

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
    axes: { zh: '10 轴评分', en: '10 axes' },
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

const BOSS_NAMES: Record<string, ReplayPair> = {
  the_hook: { zh: '钩子', en: 'The Hook' },
  the_wall: { zh: '高墙', en: 'The Wall' },
  the_needle: { zh: '针', en: 'The Needle' },
  the_manacle: { zh: '手铐', en: 'The Manacle' },
  the_water: { zh: '水', en: 'The Water' },
  the_psychic: { zh: '通灵', en: 'The Psychic' },
  the_eye: { zh: '眼', en: 'The Eye' },
  the_mouth: { zh: '嘴', en: 'The Mouth' },
  the_plant: { zh: '植物', en: 'The Plant' },
  the_sword: { zh: '剑', en: 'The Sword' },
  the_flint: { zh: '燧石', en: 'The Flint' },
  the_hierophant: { zh: '教皇', en: 'The Hierophant' },
  the_club: { zh: '梅花', en: 'The Club' },
  the_goad: { zh: '刺棒', en: 'The Goad' },
  the_head: { zh: '头', en: 'The Head' },
  the_window: { zh: '窗', en: 'The Window' },
  the_arm: { zh: '手臂', en: 'The Arm' },
  the_tooth: { zh: '牙齿', en: 'The Tooth' },
  the_wheel: { zh: '轮', en: 'The Wheel' },
  the_bell: { zh: '钟', en: 'The Bell' },
  the_final: { zh: '终局', en: 'The Final' },
  cerulean_bell: { zh: '天蓝之钟', en: 'Cerulean Bell' },
  crimson_heart: { zh: '深红之心', en: 'Crimson Heart' },
  verdant_leaf: { zh: '翠绿之叶', en: 'Verdant Leaf' },
  violet_vessel: { zh: '紫色容器', en: 'Violet Vessel' },
  amber_acorn: { zh: '琥珀橡果', en: 'Amber Acorn' },
};

const ENHANCEMENT_LABEL: Record<string, ReplayPair> = {
  m_bonus: { zh: '奖励', en: 'Bonus' },
  m_mult: { zh: '倍率', en: 'Mult' },
  m_wild: { zh: '万能', en: 'Wild' },
  m_glass: { zh: '玻璃', en: 'Glass' },
  m_steel: { zh: '钢铁', en: 'Steel' },
  m_stone: { zh: '石头', en: 'Stone' },
  m_gold: { zh: '黄金', en: 'Gold' },
  m_lucky: { zh: '幸运', en: 'Lucky' },
};

const EDITION_LABEL: Record<string, ReplayPair> = {
  foil: { zh: '闪箔', en: 'Foil' },
  holo: { zh: '全息', en: 'Holographic' },
  holographic: { zh: '全息', en: 'Holographic' },
  polychrome: { zh: '多彩', en: 'Polychrome' },
  negative: { zh: '负片', en: 'Negative' },
};

const SEAL_LABEL: Record<string, ReplayPair> = {
  red: { zh: '红封', en: 'Red seal' },
  blue: { zh: '蓝封', en: 'Blue seal' },
  gold: { zh: '金封', en: 'Gold seal' },
  purple: { zh: '紫封', en: 'Purple seal' },
};

const SUIT_LABEL: Record<string, ReplayPair> = {
  S: { zh: '黑桃', en: 'Spades' },
  H: { zh: '红心', en: 'Hearts' },
  C: { zh: '梅花', en: 'Clubs' },
  D: { zh: '方片', en: 'Diamonds' },
};

const slug = (key: string): string =>
  key
    .toLowerCase()
    .replace(/^(bl|b|blind)_/, '')
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_|_$/g, '');

const BOSS_KEYS = new Set(Object.keys(BOSS_NAMES));

export const blindLabel = (type: 'small' | 'big' | 'boss' | 'none'): string => t(BLIND_LABEL[type]);

export const isBossKey = (key: string): boolean => BOSS_KEYS.has(slug(key));

/** Blind type from an engine blind key, or `undefined` when the key is unknown. */
export function blindTypeFromKey(key: string | undefined): 'small' | 'big' | 'boss' | undefined {
  if (!key) return undefined;
  const k = slug(key);
  if (BOSS_KEYS.has(k) || k.includes('boss')) return 'boss';
  if (k.includes('small')) return 'small';
  if (k.includes('big')) return 'big';
  return undefined;
}

/**
 * Prefer the localized name for a known blind key; fall back to the engine's
 * own `blind_name`, then to the positional blind type.
 */
export function blindName(
  key: string | undefined,
  name: string | undefined,
  type: 'small' | 'big' | 'boss' | 'none',
): string {
  if (key) {
    const hit = BOSS_NAMES[slug(key)];
    if (hit) return t(hit);
  }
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

/** Localized name for a joker / voucher / consumable / shop entry. */
export function itemName(key: string, fallback?: string): string {
  if (!key) return fallback ?? '';
  if (key.startsWith('j_')) return jokerName(key);
  if (key.startsWith('v_')) return voucherName(key);
  return fallback && locale() === 'en' ? fallback : humanizeId(key);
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
