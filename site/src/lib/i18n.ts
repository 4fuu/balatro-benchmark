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

export const formatPair = (pair: Pair, values: Record<string, string | number>): string =>
  t(pair).replace(/\{(\w+)\}/g, (_, key: string) => String(values[key] ?? ''));

export const sequenceCountLabel = (count: number): string =>
  t({ zh: `${count} 条序列`, en: `${count} sequence${count === 1 ? '' : 's'}` });

/* ------------------------------------------------------------------ */
/* Static copy                                                         */
/* ------------------------------------------------------------------ */

export const COPY = {
  brand: { zh: '小丑牌基准评测', en: 'Balatro Bench' },
  nav: {
    leaderboard: { zh: '总榜', en: 'Leaderboard' },
    runs: { zh: '对局', en: 'Runs' },
    compare: { zh: '对比', en: 'Compare' },
    standard: { zh: '标准', en: 'Standard' },
    github: { zh: 'GitHub', en: 'GitHub' },
  },
  hero: {
    lockup: { zh: '大模型评测 · 标准', en: 'LLM Benchmark' },
    title: { zh: '大模型牌局评测', en: 'The LLM card benchmark' },
    intro: { zh: '完整对局 · 游戏引擎判定结果', en: 'Full games · Engine-verified results' },
    subtitle: {
      zh: '完整对局 · 固定种子 · 九轴评分',
      en: 'Full games · Fixed seeds · Nine axes',
    },
    subtitleV2: {
      zh: '完整对局 · 组内保留历史 · 每批新种子',
      en: 'Full games · History within each sequence · New seeds per batch',
    },
    viewBoard: { zh: '查看总榜', en: 'View leaderboard' },
    scoring: { zh: '评分标准', en: 'Scoring standard' },
    logoAlt: { zh: '《小丑牌》官方 Logo', en: 'Official Balatro logo' },
    scroll: { zh: '向下滚动', en: 'Scroll' },
  },
  meta: {
    models: { zh: '个模型', en: 'models' },
    runs: { zh: '局有效', en: 'runs' },
    seeds: { zh: '组种子', en: 'seeds' },
    sequences: { zh: '条序列', en: 'sequences' },
    standard: { zh: '标准', en: 'standard' },
  },
  batch: {
    label: { zh: '批次', en: 'Batch' },
    latest: { zh: '最新官方批次', en: 'Latest official batch' },
    missing: {
      zh: '找不到这个批次，已显示当前榜单。',
      en: 'That batch is unavailable. Showing the current leaderboard.',
    },
    piVersion: { zh: 'Pi 版本', en: 'Pi version' },
    thinking: { zh: '思考强度', en: 'Thinking' },
    maxSteps: { zh: '步数上限', en: 'Step limit' },
    history: { zh: '跨局历史', en: 'Cross-game history' },
    historyOn: { zh: '开启', en: 'On' },
    noLimit: { zh: '不限', en: 'No limit' },
    games: { zh: '局', en: 'games' },
  },
  board: {
    title: { zh: '总榜', en: 'Leaderboard' },
    search: { zh: '搜索模型', en: 'Search models' },
    cleared: { zh: '已通关', en: 'Cleared' },
    empty: { zh: '没有匹配的模型', en: 'No matching models' },
    groups: { zh: '分组得分', en: 'Group scores' },
    tie: { zh: '并列', en: 'Tied' },
    reach: { zh: 'A8 到达率', en: 'A8 reach' },
    floor: { zh: '表现下限', en: 'Floor score' },
    late: { zh: '后期转化', en: 'Late conversion' },
    early: { zh: '早期失败', en: 'Early failure' },
    finalBoss: { zh: '终局 Boss', en: 'Final boss' },
    diagnostics: { zh: '对局表现', en: 'Run Performance' },
    sequences: { zh: '各组均分', en: 'Mean by sequence' },
    history: { zh: '按局次看均分', en: 'Mean by position' },
    providers: { zh: '厂商', en: 'Providers' },
    providersHint: { zh: '筛选厂商', en: 'Filter providers' },
    providersSearch: { zh: '搜索厂商', en: 'Search providers' },
    providersAll: { zh: '全部厂商', en: 'All providers' },
    providersClear: { zh: '清除', en: 'Clear' },
    providersNone: { zh: '没有匹配的厂商', en: 'No matching providers' },
    filters: { zh: '筛选', en: 'Filters' },
    columnsButton: { zh: '列', en: 'Columns' },
    columnsHint: {
      zh: '总分与通关率始终显示；其余列可在这里开关。',
      en: 'Score and win rate always show; toggle the other columns here.',
    },
    showing: { zh: '显示', en: 'Showing' },
    of: { zh: '/', en: 'of' },
    pagination: { zh: '总榜分页', en: 'Leaderboard pages' },
    previousPage: { zh: '上一页', en: 'Previous page' },
    nextPage: { zh: '下一页', en: 'Next page' },
    provisionalNote: {
      zh: '* 星号表示临时成绩：按已完成对局均分参与排名。',
      en: '* An asterisk marks a provisional score: ranked by the mean of completed games.',
    },
    provisionalProgress: {
      zh: '已完成 {done}/{total} 局',
      en: '{done}/{total} games completed',
    },
  },
  performance: {
    scope: {
      zh: '默认取当前筛选总分前五',
      en: 'Defaults to the top five by score in the filter',
    },
    edit: { zh: '调整模型', en: 'Edit models' },
    reset: { zh: '恢复默认', en: 'Reset' },
    search: { zh: '搜索模型或厂商', en: 'Search model or provider' },
    fullHint: {
      zh: '已选满 5 个，选择会替换最后一个',
      en: 'Five selected; choosing another replaces the last',
    },
    empty: {
      zh: '暂未选择模型。点击「调整模型」添加要查看的模型。',
      en: 'No models selected. Choose “Edit models” to add one.',
    },
    detail: { zh: '模型详情', en: 'Model detail' },
    compare: { zh: '详细对比', en: 'Detailed comparison' },
    highlight: { zh: '突出显示', en: 'Highlight' },
    reach: { zh: 'A1–A8 到达率', en: 'A1–A8 reach' },
    history: { zh: '按组内局次看均分', en: 'Mean by position within sequence' },
    historyPooled: {
      zh: '{sequences}同区间共 {games} 局汇总',
      en: '{games} pooled games: same interval across {sequences}',
    },
    historyPooledMixed: {
      zh: '按各模型已发布序列汇总同区间：最多 {sequences}，每段 {games} 局',
      en: 'Pooled by each model’s published sequences: up to {sequences}, {games} games per block',
    },
    floor: { zh: '表现下限 · 最低 20%', en: 'Floor · bottom 20%' },
    win: { zh: '通关率', en: 'Win rate' },
  },
  compare: {
    title: { zh: '模型对比', en: 'Compare models' },
    subtitle: {
      zh: '同一组种子、同一套标准下的逐项对照',
      en: 'Item by item, on the same seed panel and the same standard',
    },
    empty: { zh: '还没有选择模型', en: 'No models selected yet' },
    emptyHint: {
      zh: '在下方搜索并直接添加模型，最多 5 个。',
      en: 'Search and add models below. Up to 5.',
    },
    add: { zh: '添加模型', en: 'Add a model' },
    addPlaceholder: { zh: '搜索并添加模型', en: 'Search to add a model' },
    full: { zh: '已选满 5 个', en: '5 of 5 selected' },
    remove: { zh: '移除', en: 'Remove' },
    score: { zh: '总分', en: 'Score' },
    record: { zh: '牌局战绩', en: 'Record' },
    groups: { zh: '分组得分', en: 'Group scores' },
    axes: { zh: '9 轴明细', en: '9 axes' },
    behavior: { zh: '行为画像', en: 'Behaviour' },
    seeds: { zh: '逐种子对照', en: 'Seed by seed' },
    learning: { zh: '跨局学习', en: 'Cross-run learning' },
    tokens: { zh: 'Token 用量', en: 'Token usage' },
    cost: { zh: '成本与效率', en: 'Cost and efficiency' },
    winner: { zh: '领先', en: 'Leads' },
    bySeed: { zh: '按种子', en: 'By seed' },
    byPlayOrder: { zh: '对局顺序', en: 'Play order' },
    noRun: { zh: '无对局', en: 'No run' },
    lead: { zh: '领先', en: 'lead' },
    early: { zh: '前半', en: 'First half' },
    late: { zh: '后半', en: 'Second half' },
    delta: { zh: '变化', en: 'Change' },
    learningNote: {
      zh: '按对局先后顺序，前半与后半的平均分之差。正值表示笔记积累后表现变好。',
      en: 'Mean of the second half of the run series minus the first half. Positive means the model improved as its notes accumulated.',
    },
    tokensPerRun: { zh: '每局 Token', en: 'Tokens / run' },
    secondsPerRun: { zh: '每局用时', en: 'Time / run' },
    invalidRate: { zh: '无效调用率', en: 'Invalid calls' },
    bestHand: { zh: '最佳单手', en: 'Best hand' },
    share: { zh: '复制链接', en: 'Copy link' },
    copied: { zh: '已复制', en: 'Copied' },
    batchWarn: {
      zh: '这些模型不在同一批次，分数不能直接比较。',
      en: 'These models come from different batches, so their scores are not directly comparable.',
    },
    notFound: { zh: '已跳过本批次找不到的模型：', en: 'Skipped models not found in this batch:' },
    unknownIgnored: {
      zh: '不占对比名额。',
      en: 'They do not use a comparison slot.',
    },
  },
  columns: {
    rank: { zh: '#', en: '#' },
    model: { zh: '模型', en: 'Model' },
    score: { zh: '总分', en: 'Score' },
    winRate: { zh: '通关率', en: 'Win rate' },
    outcome: { zh: '结果', en: 'Outcome' },
    strategy: { zh: '策略', en: 'Strategy' },
    execution: { zh: '执行', en: 'Execution' },
    record: { zh: '牌局战绩', en: 'Record' },
    bestHand: { zh: '最佳单手', en: 'Best Hand' },
    tokens: { zh: '总 Token', en: 'Total Tokens' },
    maxAnte: { zh: '最深底注', en: 'Deepest ante' },
    reach: { zh: 'A8 到达率', en: 'A8 reach' },
    floor: { zh: '表现下限', en: 'Floor' },
    late: { zh: '后期转化', en: 'Late conv.' },
  },
  badge: {
    win: { zh: '通关', en: 'WIN' },
    loss: { zh: '淘汰', en: 'OUT' },
    unscored: { zh: '未计分', en: 'Unscored' },
    winCount: { zh: '胜', en: 'W' },
  },
  record: {
    summary: { zh: '{mean} · 最深 {max}', en: 'A{mean} · Max {max}' },
    wins: { zh: '胜场 / 胜率', en: 'Wins / rate' },
    meanAnte: { zh: '平均底注', en: 'Mean ante' },
    maxAnte: { zh: '最深底注', en: 'Deepest ante' },
    worstDepth: { zh: '保底底注', en: 'Floor ante' },
    scoredRuns: { zh: '计分局数', en: 'Scored runs' },
    invalidRate: { zh: '无效调用率', en: 'Invalid calls' },
  },
  model: {
    back: { zh: '总榜', en: 'Leaderboard' },
    overview: { zh: '概览', en: 'Overview' },
    behavior: { zh: '行为画像', en: 'Behaviour' },
    axesTab: { zh: '9 轴明细', en: '9 axes' },
    runsTab: { zh: '全部对局', en: 'All runs' },
    wins: { zh: '胜场', en: 'Wins' },
    meanAnte: { zh: '平均底注', en: 'Mean ante' },
    maxAnte: { zh: '最深底注', en: 'Deepest ante' },
    bestHand: { zh: '最佳单手', en: 'Best hand' },
    tokens: { zh: '总 Token', en: 'Total tokens' },
    seedStrip: { zh: '底注分布', en: 'Ante depth' },
    noRuns: { zh: '暂无对局', en: 'No runs' },
  },
  runs: {
    title: { zh: '对局', en: 'Runs' },
    matrix: { zh: '按种子对比', en: 'Seed matrix' },
    list: { zh: '按列表筛选', en: 'List' },
    allModels: { zh: '全部模型', en: 'All models' },
    all: { zh: '全部', en: 'All' },
    won: { zh: '通关', en: 'Cleared' },
    lost: { zh: '淘汰', en: 'Eliminated' },
    unscored: { zh: '未计分', en: 'Unscored' },
    scored: { zh: '已计分', en: 'Scored' },
    empty: { zh: '没有匹配的对局', en: 'No matching runs' },
    count: { zh: '局', en: 'runs' },
    search: { zh: '搜索种子或模型', en: 'Search seed or model' },
    models: { zh: '模型', en: 'Models' },
    modelSearch: { zh: '搜索模型', en: 'Search models' },
    modelNone: { zh: '没有匹配的模型', en: 'No matching models' },
    outcome: { zh: '结果', en: 'Outcome' },
    minAnte: { zh: '最低底注', en: 'Min ante' },
    anteAll: { zh: '全部底注', en: 'Any ante' },
    ante5: { zh: '底注 ≥ 5', en: 'Ante ≥ 5' },
    ante8: { zh: '底注 ≥ 8', en: 'Ante ≥ 8' },
    sort: { zh: '排序', en: 'Sort' },
    sortSeed: { zh: '种子顺序', en: 'Seed order' },
    sortScore: { zh: '最高分', en: 'Top score' },
    sortWon: { zh: '通关优先', en: 'Cleared first' },
    listSortScore: { zh: '分数', en: 'Score' },
    listSortAnte: { zh: '底注', en: 'Ante' },
    listSortHand: { zh: '最佳单手', en: 'Best hand' },
    listSortTime: { zh: '时间', en: 'Time' },
    active: { zh: '项筛选', en: 'filters' },
    reset: { zh: '重置', en: 'Reset' },
    seed: { zh: '种子', en: 'Seed' },
    noCell: { zh: '无对局', en: 'No run' },
    scrollHint: { zh: '左右滑动查看更多', en: 'Swipe for more' },
    loading: { zh: '正在加载数据', en: 'Loading data' },
    loadingHint: {
      zh: '首次进入需要加载全部对局数据，之后在本页内不再重复加载。',
      en: 'The first visit loads every run record; it is not loaded again while you stay on the site.',
    },
    loadedFrom: { zh: '数据来源', en: 'Data source' },
    fromBundle: { zh: '压缩包', en: 'Compressed pack' },
    fromFiles: { zh: '逐个文件', en: 'Individual files' },
    searchModel: { zh: '搜索模型', en: 'Search models' },
    noModel: { zh: '没有匹配的模型', en: 'No matching models' },
    filterAll: { zh: '全部', en: 'All' },
    done: { zh: '完成', en: 'Done' },
    view: { zh: '视图', en: 'View' },
  },
  run: {
    back: { zh: '对局', en: 'Runs' },
    backModel: { zh: '模型概览', en: 'Model overview' },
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
    tabAxes: { zh: '9 轴评分', en: '9 axes' },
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
    tokenOutputIncl: { zh: '输出（含推理）', en: 'Output (incl. reasoning)' },
    tokenReasoning: { zh: '其中推理', en: 'of which reasoning' },
    tokenCache: { zh: '缓存读取', en: 'Cache read' },
    tokenCacheWrite: { zh: '缓存写入', en: 'Cache write' },
    tokenTotal: { zh: '合计', en: 'Total' },
    tokenScope: { zh: 'Token 显示范围', en: 'Token scope' },
    tokenParts: { zh: 'Token 用量分段', en: 'Token usage breakdown' },
    tokenAll: { zh: '全部', en: 'All' },
    tokenNoCache: { zh: '不含缓存', en: 'Excl. cache' },
    tokenNoCacheHint: {
      zh: '占比按输入 + 输出计算，总 Token 不变',
      en: 'Shares use input + output; the total is unchanged',
    },
    tokenDirect: { zh: '输入 + 输出', en: 'Input + output' },
    tokenOfTotal: { zh: '占总量', en: 'of total' },
    tokenOfDirect: { zh: '占输入+输出', en: 'of input + output' },
    tokenExcluded: { zh: '不计入', en: 'Not counted' },
    tokenEmpty: { zh: '无 Token 记录', en: 'No tokens recorded' },
    toolCounts: { zh: '工具调用次数', en: 'Tool calls' },
    seq: { zh: '序号', en: '#' },
    action: { zh: '动作', en: 'Action' },
    round: { zh: '回合', en: 'Round' },
    handType: { zh: '牌型', en: 'Hand' },
    runningScore: { zh: '累计得分', en: 'Running score' },
    money: { zh: '资金', en: '$' },
  },
  footer: {
    tagline: {
      zh: '小丑牌基准评测 · 大模型的实战智力与长程推理',
      en: 'Balatro Bench · Applied intelligence and long-horizon reasoning',
    },
    disclaimer: {
      zh: '《小丑牌》Logo 仅作展示用途，版权及商标归属 LocalThunk 与 Playstack 制作团队所有，本项目为非官方评测。',
      en: 'Balatro logo is shown for display only; all rights belong to LocalThunk and Playstack. Unofficial benchmark.',
    },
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
  boss_adapt: { zh: 'Boss 应变', en: 'Boss Adaptation' },
  build_iq: { zh: '构筑智商', en: 'Build IQ' },
  economy: { zh: '经济纪律', en: 'Economy Discipline' },
  clear_eff: { zh: '出牌效率', en: 'Clear Efficiency' },
  validity: { zh: '执行合规', en: 'Execution Validity' },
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
