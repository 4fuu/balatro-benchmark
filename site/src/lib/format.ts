import type { GroupKey, Usage } from './types';

export const GROUPS: Array<{ key: GroupKey; zh: string; en: string; max: number }> = [
  { key: 'outcome', zh: '结果', en: 'Outcome', max: 60 },
  { key: 'strategy', zh: '策略', en: 'Strategy', max: 28 },
  { key: 'execution', zh: '执行', en: 'Execution', max: 12 },
];

export const GROUP_ZH: Record<GroupKey, string> = {
  outcome: '结果',
  strategy: '策略',
  execution: '执行',
};

export const RADAR: Array<{ key: string; zh: string; short: string; en: string }> = [
  { key: 'discard_share', zh: '弃牌占比', short: '弃牌', en: 'Discard share' },
  { key: 'skip_rate', zh: '跳盲注率', short: '跳盲', en: 'Skip rate' },
  { key: 'shop_activity', zh: '商店活跃度', short: '商店', en: 'Shop activity' },
  { key: 'wiki_lookup', zh: '查维基率', short: '维基', en: 'Wiki lookup' },
  { key: 'hand_focus', zh: '主牌型集中度', short: '集中', en: 'Hand focus' },
  { key: 'cards_per_play', zh: '每次出牌张数', short: '张数', en: 'Cards per play' },
];

const nf = new Intl.NumberFormat('en-US');

export const formatInt = (n: number): string => nf.format(Math.round(n));

export function formatScore(n: number | null | undefined): string {
  if (n === null || n === undefined) return '—';
  return n.toFixed(1);
}

export function formatCompact(n: number): string {
  if (n >= 1e9) return `${(n / 1e9).toFixed(2)}B`;
  if (n >= 1e6) return `${(n / 1e6).toFixed(1)}M`;
  if (n >= 1e3) return `${(n / 1e3).toFixed(1)}K`;
  return String(Math.round(n));
}

/**
 * The canonical token total for a model or a run.
 *
 * `input` already excludes cached tokens and `reasoning` is already inside
 * `output`, so the sum below counts every token exactly once. The vendor
 * `total` field is never trusted for display.
 */
export function totalTokens(u: Usage): number {
  return (u.input || 0) + (u.output || 0) + (u.cache_read || 0) + (u.cache_write || 0);
}

export function formatDuration(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds <= 0) return '—';
  const total = Math.round(seconds);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  if (h > 0) return `${h}h ${String(m).padStart(2, '0')}m`;
  if (m > 0) return `${m}m ${String(s).padStart(2, '0')}s`;
  return `${s}s`;
}

export function formatPercent(n: number, digits = 0): string {
  return `${(n * 100).toFixed(digits)}%`;
}

export function padRank(n: number): string {
  return String(n).padStart(2, '0');
}

/** `j_gros_michel` -> `Gros Michel`, `v_clearance_sale` -> `Clearance Sale`. */
export function humanizeId(id: string): string {
  return id
    .replace(/^[a-z]_/, '')
    .split('_')
    .filter(Boolean)
    .map(w => w.charAt(0).toUpperCase() + w.slice(1))
    .join(' ');
}

const TOOL_ZH: Record<string, string> = {
  balatro_play_hand: '出牌',
  balatro_discard_hand: '弃牌',
  balatro_select_blind: '选盲注',
  balatro_next_round: '下一回合',
  balatro_cash_out: '结算',
  balatro_pick_pack_card: '选包牌',
  balatro_open_booster: '开卡包',
  balatro_buy_card: '购买',
  balatro_reroll_shop: '重掷商店',
  balatro_wiki_search: '查维基',
  balatro_sell_card: '出售',
  balatro_use_consumable: '用消耗牌',
  balatro_reorder_hand: '理手牌',
  balatro_buy_and_use: '购买并使用',
  balatro_skip_pack: '跳过卡包',
  balatro_reorder_jokers: '调整小丑',
  balatro_skip_blind: '跳盲注',
  balatro_redeem_voucher: '兑换券',
  balatro_sort_hand: '排序手牌',
  balatro_reroll_boss: '重掷 Boss',
};

export const toolLabel = (name: string): string => TOOL_ZH[name] ?? humanizeId(name);
