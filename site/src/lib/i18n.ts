import { createSignal } from 'solid-js';
import { HAND_NAMES, JOKER_NAMES, VOUCHER_NAMES } from './gameTerms';

export type Locale = 'zh' | 'en';

const STORAGE_KEY = 'balatro-bench:locale';

/**
 * Chinese is the default. English is chosen only by an explicit switch, which
 * is persisted; the browser language never overrides it.
 */
function initialLocale(): Locale {
  if (typeof window === 'undefined') return 'zh';
  const stored = window.localStorage.getItem(STORAGE_KEY);
  return stored === 'en' ? 'en' : 'zh';
}

const [locale, setLocaleSignal] = createSignal<Locale>(initialLocale());

export { locale };

export function setLocale(next: Locale): void {
  setLocaleSignal(next);
  try {
    window.localStorage.setItem(STORAGE_KEY, next);
  } catch {
    // private mode: keep the in-memory choice
  }
}

export function toggleLocale(): void {
  setLocale(locale() === 'zh' ? 'en' : 'zh');
}

export function applyDocumentLocale(next: Locale, title: string): void {
  document.documentElement.lang = next === 'zh' ? 'zh-CN' : 'en';
  document.title = title;
}

/** Pick the active language from a `{ zh, en }` pair. */
export type Pair = { zh: string; en: string };

export const pick = (pair: Pair): string => pair[locale()];

export const t = (pair: Pair): string => pair[locale()];

/* ------------------------------------------------------------------ */
/* Static copy                                                         */
/* ------------------------------------------------------------------ */

export const COPY = {
  brand: { zh: '小丑牌基准评测', en: 'Balatro Bench' },
  brandTag: { zh: 'v1', en: 'v1' },
  nav: {
    leaderboard: { zh: '总榜', en: 'Leaderboard' },
    runs: { zh: '对局', en: 'Runs' },
    standard: { zh: '标准', en: 'Standard' },
    github: { zh: 'GitHub', en: 'GitHub' },
  },
  hero: {
    kicker: { zh: '小丑牌基准评测 · 标准 v1', en: 'Balatro Benchmark · Standard v1' },
    title: { zh: '小丑牌大模型评测', en: 'Balatro LLM Benchmark' },
    subtitle: {
      zh: '固定种子 · 服务端权威裁决 · 真实牌局水平',
      en: 'Fixed seeds · Server-authoritative rulings · Real play',
    },
    viewBoard: { zh: '查看总榜', en: 'View leaderboard' },
    scoring: { zh: '评分标准', en: 'Scoring standard' },
  },
  meta: {
    models: { zh: '个模型', en: 'models' },
    runs: { zh: '局有效', en: 'runs' },
    seeds: { zh: '组种子', en: 'seeds' },
    standard: { zh: '标准', en: 'standard' },
  },
  board: {
    title: { zh: '总榜', en: 'Leaderboard' },
    search: { zh: '搜索模型', en: 'Search models' },
    cleared: { zh: '已通关', en: 'Cleared' },
    expandAxes: { zh: '展开 10 轴', en: 'Show 10 axes' },
    collapseAxes: { zh: '收起 10 轴', en: 'Hide 10 axes' },
    empty: { zh: '没有匹配的模型', en: 'No matching models' },
    groups: { zh: '分组得分', en: 'Group scores' },
  },
  columns: {
    rank: { zh: '#', en: '#' },
    model: { zh: '模型', en: 'Model' },
    score: { zh: 'v1 总分', en: 'v1 score' },
    outcome: { zh: '结果', en: 'Outcome' },
    strategy: { zh: '策略', en: 'Strategy' },
    execution: { zh: '执行', en: 'Execution' },
    wins: { zh: '胜场', en: 'Wins' },
    meanAnte: { zh: '平均底注', en: 'Mean ante' },
    maxAnte: { zh: '最深底注', en: 'Deepest ante' },
    bestHand: { zh: '最佳单手', en: 'Best hand' },
    tokens: { zh: '输出 / 推理 Token', en: 'Output / reasoning tokens' },
  },
  badge: {
    win: { zh: '通关', en: 'WIN' },
    loss: { zh: '淘汰', en: 'OUT' },
    unscored: { zh: '未计分', en: 'Unscored' },
  },
  model: {
    back: { zh: '总榜', en: 'Leaderboard' },
    overview: { zh: '概览', en: 'Overview' },
    behavior: { zh: '行为画像', en: 'Behaviour' },
    axesTab: { zh: '10 轴明细', en: '10 axes' },
    runsTab: { zh: '全部对局', en: 'All runs' },
    wins: { zh: '胜场', en: 'Wins' },
    meanAnte: { zh: '平均底注', en: 'Mean ante' },
    maxAnte: { zh: '最深底注', en: 'Deepest ante' },
    bestHand: { zh: '最佳单手', en: 'Best hand' },
    tokens: { zh: '输出 / 推理 Token', en: 'Output / reasoning' },
    noRuns: { zh: '暂无对局', en: 'No runs' },
  },
  runs: {
    title: { zh: '对局', en: 'Runs' },
    matrix: { zh: '按种子对比', en: 'Seed matrix' },
    list: { zh: '按列表筛选', en: 'List' },
    allModels: { zh: '全部模型', en: 'All models' },
    all: { zh: '全部', en: 'All' },
    won: { zh: '通关', en: 'Cleared' },
    scored: { zh: '已计分', en: 'Scored' },
    empty: { zh: '没有匹配的对局', en: 'No matching runs' },
    count: { zh: '局', en: 'runs' },
    sortScore: { zh: '分数', en: 'Score' },
    sortAnte: { zh: '底注', en: 'Ante' },
    sortHand: { zh: '单手', en: 'Hand' },
    sortTime: { zh: '时间', en: 'Time' },
    seed: { zh: '种子', en: 'Seed' },
    noCell: { zh: '无对局', en: 'No run' },
    scrollHint: { zh: '左右滑动查看更多', en: 'Swipe for more' },
  },
  run: {
    back: { zh: '对局', en: 'Runs' },
    seed: { zh: '种子', en: 'Seed' },
    ending: { zh: '结局', en: 'Outcome' },
    maxAnte: { zh: '最深底注', en: 'Deepest ante' },
    rounds: { zh: '回合数', en: 'Rounds' },
    bestHand: { zh: '最佳单手', en: 'Best hand' },
    dollars: { zh: '资金', en: 'Bankroll' },
    toolCalls: { zh: '工具调用', en: 'Tool calls' },
    invalid: { zh: '无效', en: 'invalid' },
    duration: { zh: '用时', en: 'Time' },
    tokens: { zh: 'Token', en: 'Tokens' },
    board: { zh: '终局牌桌', en: 'Final table' },
    jokers: { zh: '小丑牌', en: 'Jokers' },
    vouchers: { zh: '优惠券', en: 'Vouchers' },
    handLevels: { zh: '牌型等级', en: 'Hand levels' },
    noUpgrades: { zh: '全部为初始等级', en: 'All at base level' },
    empty: { zh: '无', en: 'None' },
    tabTimeline: { zh: '底注推进', en: 'Ante timeline' },
    tabAxes: { zh: '10 轴评分', en: '10 axes' },
    tabTools: { zh: '操作与 Token', en: 'Actions & tokens' },
    ante: { zh: '底注', en: 'Ante' },
    blinds: { zh: '盲注', en: 'blinds' },
    bestInAnte: { zh: '最高单手', en: 'Top hand' },
    endBankroll: { zh: '期末资金', en: 'End bankroll' },
    events: { zh: '步操作', en: 'actions' },
    build: { zh: '构筑变动', en: 'Build changes' },
    noChanges: { zh: '无构筑变动', en: 'No build changes' },
    added: { zh: '加入', en: 'Added' },
    removed: { zh: '移除', en: 'Removed' },
    redeemed: { zh: '兑换', en: 'Redeemed' },
    leveled: { zh: '升级', en: 'Level up' },
    unscoredNote: {
      zh: '离线回放校验未通过，本局不参与计分，仅展示权威对局结果。',
      en: 'Offline replay verification failed, so this run is unscored. Only the authoritative outcome is shown.',
    },
    tokenInput: { zh: '输入', en: 'Input' },
    tokenOutput: { zh: '输出', en: 'Output' },
    tokenReasoning: { zh: '推理', en: 'Reasoning' },
    tokenCache: { zh: '缓存读取', en: 'Cache read' },
    tokenTotal: { zh: '合计', en: 'Total' },
    toolCounts: { zh: '工具调用次数', en: 'Tool calls' },
    seq: { zh: '序号', en: '#' },
    action: { zh: '动作', en: 'Action' },
    round: { zh: '回合', en: 'Round' },
    handType: { zh: '牌型', en: 'Hand' },
    runningScore: { zh: '累计得分', en: 'Running score' },
    money: { zh: '资金', en: '$' },
  },
  footer: {
    tagline: { zh: '小丑牌基准评测 · 评分标准 v1', en: 'Balatro Bench · Scoring Standard v1' },
  },
  notFound: {
    title: { zh: '没有这一页', en: 'Page not found' },
    back: { zh: '返回总榜', en: 'Back to leaderboard' },
  },
  lang: { zh: '中', en: 'EN' },
} as const;

/* ------------------------------------------------------------------ */
/* Domain vocabulary                                                    */
/* ------------------------------------------------------------------ */

export const GROUP_LABEL: Record<'outcome' | 'strategy' | 'execution', Pair> = {
  outcome: { zh: '结果', en: 'Outcome' },
  strategy: { zh: '策略', en: 'Strategy' },
  execution: { zh: '执行', en: 'Execution' },
};

export const AXIS_LABEL: Record<string, Pair> = {
  depth: { zh: '推进深度', en: 'Progression Depth' },
  win: { zh: '通关率', en: 'Win Rate' },
  scaling: { zh: '得分成长', en: 'Score Scaling' },
  level_growth: { zh: '牌型升级', en: 'Hand Leveling' },
  boss_clear: { zh: 'Boss 盲注通过', en: 'Boss Blinds Cleared' },
  debuff_avoid: { zh: '避开削弱', en: 'Debuff Avoidance' },
  economy: { zh: '经济纪律', en: 'Economy Discipline' },
  build_craft: { zh: '阵容构筑', en: 'Build Craft' },
  clear_eff: { zh: '出牌效率', en: 'Clear Efficiency' },
  stability: { zh: '执行稳定', en: 'Execution Stability' },
};

export const RADAR_LABEL: Record<string, Pair> = {
  discard_share: { zh: '弃牌占比', en: 'Discard share' },
  skip_rate: { zh: '跳盲注率', en: 'Skip rate' },
  shop_activity: { zh: '商店活跃', en: 'Shop use' },
  wiki_lookup: { zh: '维基查询', en: 'Wiki lookup' },
  hand_focus: { zh: '牌型专注', en: 'Hand focus' },
  cards_per_play: { zh: '单手张数', en: 'Cards / play' },
};

export const RADAR_ORDER = [
  'discard_share',
  'skip_rate',
  'shop_activity',
  'wiki_lookup',
  'hand_focus',
  'cards_per_play',
] as const;

export const TOOL_LABEL: Record<string, Pair> = {
  balatro_play_hand: { zh: '出牌', en: 'Play hand' },
  balatro_discard_hand: { zh: '弃牌', en: 'Discard' },
  balatro_select_blind: { zh: '选择盲注', en: 'Select blind' },
  balatro_skip_blind: { zh: '跳过盲注', en: 'Skip blind' },
  balatro_next_round: { zh: '下一回合', en: 'Next round' },
  balatro_cash_out: { zh: '结算奖金', en: 'Cash out' },
  balatro_open_booster: { zh: '打开补充包', en: 'Open booster' },
  balatro_pick_pack_card: { zh: '挑选卡牌', en: 'Pick card' },
  balatro_skip_pack: { zh: '跳过补充包', en: 'Skip booster' },
  balatro_buy_card: { zh: '购入卡牌', en: 'Buy card' },
  balatro_buy_and_use: { zh: '购入并使用', en: 'Buy and use' },
  balatro_sell_card: { zh: '出售卡牌', en: 'Sell card' },
  balatro_reroll_shop: { zh: '刷新商店', en: 'Reroll shop' },
  balatro_reroll_boss: { zh: '重掷 Boss', en: 'Reroll boss' },
  balatro_redeem_voucher: { zh: '兑换优惠券', en: 'Redeem voucher' },
  balatro_use_consumable: { zh: '使用消耗牌', en: 'Use consumable' },
  balatro_reorder_hand: { zh: '整理手牌', en: 'Reorder hand' },
  balatro_reorder_jokers: { zh: '调整小丑牌', en: 'Reorder jokers' },
  balatro_sort_hand: { zh: '排序手牌', en: 'Sort hand' },
  balatro_wiki_search: { zh: '查阅维基', en: 'Search wiki' },
};

export const PHASE_LABEL: Record<string, Pair> = {
  blind_select: { zh: '选择盲注', en: 'Blind select' },
  selecting_hand: { zh: '出牌中', en: 'Playing' },
  round_eval: { zh: '回合结算', en: 'Round eval' },
  shop: { zh: '商店', en: 'Shop' },
  pack_opening: { zh: '开包', en: 'Pack' },
  game_over: { zh: '对局结束', en: 'Game over' },
};

/* ------------------------------------------------------------------ */
/* Data-driven labels                                                   */
/* ------------------------------------------------------------------ */

const humanize = (id: string): string =>
  id
    .replace(/^[a-z]_/, '')
    .split('_')
    .filter(Boolean)
    .map(w => w.charAt(0).toUpperCase() + w.slice(1))
    .join(' ');

export function jokerName(id: string): string {
  const entry = JOKER_NAMES[id];
  if (entry) return entry[locale()];
  return humanize(id);
}

export function voucherName(id: string): string {
  const entry = VOUCHER_NAMES[id];
  if (entry) return entry[locale()];
  return humanize(id);
}

export function handName(name: string | null | undefined): string {
  if (!name) return '—';
  const entry = HAND_NAMES[name];
  return entry ? entry[locale()] : name;
}

export function toolLabel(name: string): string {
  const entry = TOOL_LABEL[name];
  return entry ? entry[locale()] : humanize(name);
}

export function phaseLabel(name: string): string {
  const entry = PHASE_LABEL[name];
  return entry ? entry[locale()] : humanize(name);
}

export function endingLabel(ending: string, won: boolean): string {
  if (won || ending === 'won') return t(COPY.badge.win);
  return t(COPY.badge.loss);
}

export const titleFor = (name: string): string =>
  locale() === 'zh'
    ? `小丑牌基准评测 · ${name}`
    : `Balatro Bench · ${name}`;
