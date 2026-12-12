import type { Component } from 'solid-js';
import { createMemo, createSignal, For, onSettled, Show } from 'solid-js';
import { DotBar } from '../components/DotBar';
import { FilterGroup, FilterSheet } from '../components/FilterSheet';
import { RecordCell } from '../components/RecordCell';
import { ScoreNumber } from '../components/ScoreNumber';
import { latestBatchId, type BundleSelection } from '../lib/data';
import { formatCompact, formatInt, formatPercent, padRank, totalTokens } from '../lib/format';
import { COPY, GROUP_LABEL, handName, t } from '../lib/i18n';
import { attachHomeScroll } from '../lib/homeScroll';
import { afterFlush, gsap, reducedMotion, revealOnScroll, ScrollTrigger } from '../lib/motion';
import { flagParam, listParam, writeParam } from '../lib/query';
import { navigate, route, scrollToId, setQuery, withBatch } from '../lib/router';
import { rankByScore, roundScore, v2ScoreLadder } from '../lib/scoring';
import { attachStickyHead } from '../lib/sticky';
import type {
  BatchSummary,
  Diagnostics,
  GroupKey,
  Leaderboard,
  LeaderboardModel,
  Manifest,
} from '../lib/types';

type SortKey =
  | 'score'
  | 'outcome'
  | 'strategy'
  | 'execution'
  | 'record'
  | 'best_hand'
  | 'tokens'
  | 'reach'
  | 'floor'
  | 'late';

interface Column {
  key: SortKey;
  label: { zh: string; en: string };
  /** Max points, rendered inline and never on its own line. */
  sub?: string;
  width: number;
}

const GROUP_ORDER: GroupKey[] = ['outcome', 'strategy', 'execution'];
/** Columns off by default; the rest of the board is one toggle away. */
const V1_OPTIONAL_COLUMNS: SortKey[] = ['outcome', 'strategy', 'execution', 'best_hand', 'tokens'];
const V2_OPTIONAL_COLUMNS: SortKey[] = ['reach', 'floor', 'late', 'best_hand', 'tokens'];
/** The overview keeps score, win rate, A8 reach, and floor; the rest are optional. */
const V2_DEFAULT_HIDDEN: SortKey[] = ['late', 'best_hand', 'tokens'];
const PAGE_SIZE = 10;
const V1_SORT_KEYS: SortKey[] = [
  'score',
  'outcome',
  'strategy',
  'execution',
  'record',
  'best_hand',
  'tokens',
];
const V2_SORT_KEYS: SortKey[] = [
  'score',
  'reach',
  'floor',
  'late',
  'record',
  'best_hand',
  'tokens',
];

function groupMax(manifest: Manifest, group: GroupKey): number {
  return Math.round((manifest.groups[group]?.weight ?? 0) * 100);
}

function buildColumns(manifest: Manifest): Column[] {
  if (manifest.standard === 'v2') {
    return [
      { key: 'score', label: COPY.columns.score, width: 12 },
      { key: 'record', label: COPY.columns.winRate, width: 13.5 },
      { key: 'reach', label: COPY.columns.reach, width: 11 },
      { key: 'floor', label: COPY.columns.floor, width: 9 },
      { key: 'late', label: COPY.columns.late, width: 9 },
      { key: 'best_hand', label: COPY.columns.bestHand, width: 11.5 },
      { key: 'tokens', label: COPY.columns.tokens, width: 8.5 },
    ];
  }
  return [
    { key: 'score', label: COPY.columns.score, width: 14.5 },
    { key: 'outcome', label: COPY.columns.outcome, sub: `/${groupMax(manifest, 'outcome')}`, width: 9 },
    { key: 'strategy', label: COPY.columns.strategy, sub: `/${groupMax(manifest, 'strategy')}`, width: 9 },
    { key: 'execution', label: COPY.columns.execution, sub: `/${groupMax(manifest, 'execution')}`, width: 9 },
    { key: 'record', label: COPY.columns.record, width: 13.5 },
    { key: 'best_hand', label: COPY.columns.bestHand, width: 11.5 },
    { key: 'tokens', label: COPY.columns.tokens, width: 9.5 },
  ];
}

const reachCount = (model: LeaderboardModel, ante: number): number => {
  const counts = model.diagnostics?.reach_counts;
  if (!Array.isArray(counts)) return 0;
  const value = counts[ante - 1];
  return typeof value === 'number' ? value : 0;
};

const reachShare = (model: LeaderboardModel): number =>
  model.runs_scored > 0 ? reachCount(model, 8) / model.runs_scored : 0;

const diagnosticsOf = (model: LeaderboardModel): Diagnostics | undefined => model.diagnostics;

/** Runs with B >= 2, i.e. those that reached Ante 3. */
const reachedAnte3 = (model: LeaderboardModel): number | null => {
  const counts = model.diagnostics?.reach_counts;
  return Array.isArray(counts) && typeof counts[2] === 'number' ? counts[2] : null;
};

/** Runs with B <= 1, meaning a loss in Ante 1 or 2. */
const earlyCount = (model: LeaderboardModel): number | null => {
  const reached = reachedAnte3(model);
  return reached === null ? null : Math.max(0, model.runs_scored - reached);
};

/** Runs with B >= 6, meaning those that reached Ante 7. */
const lateDenominator = (model: LeaderboardModel): number => {
  const counts = model.diagnostics?.reach_counts;
  return Array.isArray(counts) && typeof counts[6] === 'number' ? counts[6] : 0;
};

const lateRecord = (model: LeaderboardModel): string => {
  const denominator = lateDenominator(model);
  return denominator > 0 ? `${model.wins}/${denominator}` : '';
};

const lateRate = (model: LeaderboardModel): number | null =>
  lateDenominator(model) > 0 ? (model.diagnostics?.late_conversion ?? null) : null;

const ReachChart: Component<{ counts: number[]; total: number }> = props => {
  const values = () => Array.from({ length: 8 }, (_, i) => props.counts[i] ?? 0);
  const share = (count: number) => (props.total > 0 ? count / props.total : 0);
  return (
    <div class="mt-2">
      <div
        class="flex h-[42px] items-end gap-1"
        role="img"
        aria-label={values()
          .map((count, i) => `A${i + 1} ${count}`)
          .join(' · ')}
      >
        <For each={values()}>
          {(count, i) => (
            <span
              class="block flex-1 rounded-t-[1px] bg-cobalt"
              style={{
                height: `${Math.max(2, share(count) * 38)}px`,
                opacity: String(0.32 + share(count) * 0.68),
              }}
              title={`A${i() + 1} · ${count}/${props.total}`}
            />
          )}
        </For>
      </div>
      <div class="mt-1 flex gap-1">
        <For each={values()}>
          {(_count, i) => (
            <span class="num flex-1 text-center text-[9px] text-ink-3">{i() + 1}</span>
          )}
        </For>
      </div>
    </div>
  );
};

const PositionBars: Component<{ values: number[]; labels: string[]; label: string }> = props => (
  <div
    class="mt-2 grid gap-1"
    style={{
      'grid-template-columns': `repeat(${Math.max(1, props.values.length)}, minmax(0, 1fr))`,
    }}
    role="img"
    aria-label={`${props.label}: ${props.values
      .map((value, i) => `${props.labels[i] ?? i + 1} ${value.toFixed(1)}`)
      .join(', ')}`}
  >
    <For each={props.values}>
      {(value, i) => (
        <div class="flex min-w-0 flex-col items-center gap-1">
          <span class="num text-[10px] leading-none text-ink-2">{value.toFixed(1)}</span>
          <span class="flex h-[30px] w-full items-end">
            <span
              class="block w-full rounded-t-[1px] bg-gold/70"
              style={{ height: `${Math.max(2, Math.max(0, Math.min(100, value)) * 0.28)}px` }}
            />
          </span>
          <span class="num w-full truncate text-center text-[9px] text-ink-3">
            {props.labels[i()] ?? i() + 1}
          </span>
        </div>
      )}
    </For>
  </div>
);

const RANK_W = 4.5;
const NAME_W = 16;

const TH =
  'px-3 py-3 text-right align-bottom text-[11.5px] leading-none font-normal tracking-[0.06em] whitespace-nowrap text-ink-3';
const TH_LEFT =
  'px-3 py-3 text-left align-bottom text-[11.5px] leading-none font-normal tracking-[0.06em] whitespace-nowrap text-ink-3';
const TD = 'px-3 py-[16px] text-right align-middle text-[13px] whitespace-nowrap';
const PAGER_BUTTON =
  'inline-flex h-6 min-w-6 shrink-0 cursor-pointer items-center justify-center rounded-full bg-[rgba(245,242,235,0.04)] px-1.5 text-[11px] leading-none whitespace-nowrap text-ink-2 transition-colors hover:bg-[rgba(245,242,235,0.08)] hover:text-ink focus-visible:outline-1 focus-visible:outline-offset-2 focus-visible:outline-cobalt/60 disabled:cursor-default disabled:opacity-40 sm:h-7 sm:min-w-7 sm:px-3 sm:text-[12.5px]';

function sortValue(m: LeaderboardModel, key: SortKey, v2: boolean): number {
  switch (key) {
    case 'score':
      // Sorting follows the displayed precision, so a one-decimal tie stays a tie.
      return roundScore(m.score);
    case 'outcome':
      return m.group_scores?.outcome ?? 0;
    case 'strategy':
      return m.group_scores?.strategy ?? 0;
    case 'execution':
      return m.group_scores?.execution ?? 0;
    case 'record':
      return v2 ? m.win_rate : m.mean_ante;
    case 'best_hand':
      return m.best_hand;
    case 'tokens':
      return totalTokens(m.usage);
    case 'reach':
      return reachShare(m);
    case 'floor':
      return m.diagnostics?.floor_score ?? 0;
    case 'late':
      return lateRate(m) ?? -1;
  }
}

interface Props {
  manifest: Manifest;
  leaderboard: Leaderboard;
  batches: BatchSummary[];
  selection: BundleSelection;
}

export const Home: Component<Props> = props => {
  let root: HTMLElement | undefined;
  let tableWrap: HTMLDivElement | undefined;

  onSettled(() => {
    const el = root;
    if (!el) return;
    const cleanups: Array<() => void> = [revealOnScroll(el), attachHomeScroll()];
    if (tableWrap) cleanups.push(attachStickyHead(tableWrap, 76));

    if (!reducedMotion()) {
      // Leaderboard rows rise in one after another as the table scrolls in.
      const ctx = gsap.context(() => {
        const rows = gsap.utils.toArray<HTMLElement>('.lb-table tbody tr', el);
        if (rows.length === 0) return;
        gsap.set(rows, { opacity: 0, y: 16 });
        ScrollTrigger.create({
          trigger: el.querySelector('.lb-table') ?? el,
          start: 'top 92%',
          once: true,
          onEnter: () => {
            gsap.to(rows, {
              opacity: 1,
              y: 0,
              duration: 0.5,
              ease: 'power3.out',
              stagger: 0.07,
              overwrite: 'auto',
            });
          },
        });
      }, el);
      cleanups.push(() => ctx.revert());
    }

    return () => cleanups.forEach(fn => fn());
  });

  const [filtersOpen, setFiltersOpen] = createSignal(false);
  const [columnsOpen, setColumnsOpen] = createSignal(false);
  const [providerQuery, setProviderQuery] = createSignal('');

  const isV2 = createMemo(() => props.manifest.standard === 'v2');
  const latest = createMemo(() => latestBatchId(props.batches));

  // Every filter lives in the URL, so a filtered board is a link.
  const query = createMemo(() => route().query);
  const search = createMemo(() => query().get('q') ?? '');
  const picked = createMemo(() => listParam(query(), 'p'));
  const wonOnly = createMemo(() => flagParam(query(), 'won'));
  const sortKeys = createMemo(() => (isV2() ? V2_SORT_KEYS : V1_SORT_KEYS));
  const sortKey = createMemo<SortKey>(() => {
    const value = query().get('sort');
    return sortKeys().includes(value as SortKey) ? (value as SortKey) : 'score';
  });
  const asc = createMemo(() => flagParam(query(), 'asc'));
  const hidden = createMemo(() => {
    // The v2 overview starts with its default columns. An explicit `hide`
    // value, including an empty one, replaces that default so the columns stay
    // a link.
    if (query().get('hide') === null) return isV2() ? V2_DEFAULT_HIDDEN : [];
    return listParam(query(), 'hide') as SortKey[];
  });

  const columns = createMemo(() => buildColumns(props.manifest));
  const optionalColumns = createMemo(() => (isV2() ? V2_OPTIONAL_COLUMNS : V1_OPTIONAL_COLUMNS));
  const visibleColumns = createMemo(() =>
    columns().filter(col => col.key === 'score' || col.key === 'record' || !hidden().includes(col.key)),
  );
  const customHidden = createMemo(() =>
    hidden().filter(key => !isV2() || !V2_DEFAULT_HIDDEN.includes(key)),
  );
  const colSpan = () => 2 + visibleColumns().length;

  const update = (mutate: (params: URLSearchParams) => void) =>
    setQuery(
      params => {
        mutate(params);
        params.delete('page');
      },
      { replace: true },
    );

  const selectBatch = (value: string) => {
    setFiltersOpen(false);
    setColumnsOpen(false);
    setQuery(params => {
      if (value) params.set('batch', value);
      else params.delete('batch');
      // Sort, column, and page keys differ between standards; a carried-over
      // key would either be ignored or hide the wrong v2 column.
      for (const key of ['sort', 'asc', 'hide', 'page']) params.delete(key);
    }, { replace: true });
  };

  const providers = createMemo(() => {
    const map = new Map<string, number>();
    for (const m of props.leaderboard.models) map.set(m.provider, (map.get(m.provider) ?? 0) + 1);
    return [...map.entries()].sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1));
  });

  const visibleProviders = createMemo(() => {
    const q = providerQuery().trim().toLowerCase();
    if (!q) return providers();
    return providers().filter(([name]) => name.toLowerCase().includes(q));
  });

  const rows = createMemo(() => {
    const q = search().trim().toLowerCase();
    const chosen = picked();
    const won = wonOnly();
    const filtered = props.leaderboard.models.filter(m => {
      if (chosen.length > 0 && !chosen.includes(m.provider)) return false;
      if (won && m.wins === 0) return false;
      if (!q) return true;
      return (
        m.name.toLowerCase().includes(q) ||
        m.provider.toLowerCase().includes(q) ||
        m.model_id.toLowerCase().includes(q) ||
        m.key.toLowerCase().includes(q)
      );
    });
    const key = sortKey();
    const dir = asc() ? 1 : -1;
    return [...filtered].sort((a, b) => (sortValue(a, key, isV2()) - sortValue(b, key, isV2())) * dir);
  });

  // Pagination only slices the finished result; ranks stay global.
  const pageCount = createMemo(() => Math.max(1, Math.ceil(rows().length / PAGE_SIZE)));
  const requestedPage = createMemo(() => {
    const value = Number.parseInt(query().get('page') ?? '1', 10);
    return Number.isInteger(value) && value > 0 ? value : 1;
  });
  const page = createMemo(() => Math.min(requestedPage(), pageCount()));
  const pageRows = createMemo(() =>
    isV2()
      ? rows().slice((page() - 1) * PAGE_SIZE, page() * PAGE_SIZE)
      : rows(),
  );
  const pageStart = createMemo(() => (rows().length === 0 ? 0 : (page() - 1) * PAGE_SIZE + 1));
  const pageEnd = createMemo(() => Math.min(rows().length, page() * PAGE_SIZE));
  const showPager = createMemo(() => isV2() && rows().length > PAGE_SIZE);
  const pageItems = createMemo<Array<number | 'gap'>>(() => {
    const total = pageCount();
    const current = page();
    if (total <= 7) return Array.from({ length: total }, (_, i) => i + 1);
    const picks = [...new Set([1, total, current - 1, current, current + 1])]
      .filter(value => value >= 1 && value <= total)
      .sort((a, b) => a - b);
    const items: Array<number | 'gap'> = [];
    let previous = 0;
    for (const value of picks) {
      if (previous > 0 && value - previous > 1) items.push('gap');
      items.push(value);
      previous = value;
    }
    return items;
  });
  const pageLabel = (value: number) =>
    t({ zh: `第 ${value} 页`, en: `Page ${value}` });

  const ranks = createMemo(() => rankByScore(props.leaderboard.models));
  const tiedScores = createMemo(() => {
    const counts = new Map<number, number>();
    for (const model of props.leaderboard.models) {
      const score = roundScore(model.score);
      counts.set(score, (counts.get(score) ?? 0) + 1);
    }
    return counts;
  });
  const rankOf = (key: string) => ranks().get(key) ?? 0;
  const tied = (model: LeaderboardModel) => (tiedScores().get(roundScore(model.score)) ?? 0) > 1;

  const activeFilters = createMemo(() => {
    let n = picked().length;
    if (wonOnly()) n += 1;
    if (search().trim()) n += 1;
    return n;
  });

  const toggleSort = (key: SortKey) => {
    if (sortKey() === key) {
      update(params => writeParam(params, 'asc', !asc()));
      return;
    }
    update(params => {
      writeParam(params, 'sort', key === 'score' ? null : key);
      writeParam(params, 'asc', false);
    });
  };

  const toggleProvider = (name: string) => {
    const next = picked().includes(name) ? picked().filter(item => item !== name) : [...picked(), name];
    update(params => writeParam(params, 'p', next));
  };

  const toggleColumn = (key: SortKey) => {
    const next = hidden().includes(key) ? hidden().filter(item => item !== key) : [...hidden(), key];
    setQuery(
      params => {
        if (isV2()) {
          // An explicit empty value means "all optional columns on"; deleting
          // the key would fall back to the compact overview defaults.
          if (next.length > 0) params.set('hide', next.join(','));
          else params.set('hide', '');
          return;
        }
        writeParam(params, 'hide', next);
      },
      { replace: true },
    );
  };

  const reset = () => {
    setProviderQuery('');
    update(params => {
      for (const key of ['q', 'p', 'won']) params.delete(key);
    });
  };

  /** Filters animate the row list rather than snapping it. */
  const animateRows = () => {
    afterFlush(() => {
      const el = root;
      if (!el) return;
      const trs = gsap.utils.toArray<HTMLElement>('tbody tr', el);
      if (trs.length === 0) return;
      if (reducedMotion()) {
        gsap.set(trs, { opacity: 1, y: 0 });
        return;
      }
      gsap.fromTo(
        trs,
        { opacity: 0, y: 8 },
        { opacity: 1, y: 0, duration: 0.3, ease: 'power2.out', stagger: 0.035, overwrite: true },
      );
    });
  };

  const goPage = (next: number) => {
    const target = Math.max(1, Math.min(pageCount(), next));
    if (target === page()) return;
    setQuery(
      params => writeParam(params, 'page', target === 1 ? null : String(target)),
      { replace: true },
    );
    afterFlush(() => {
      animateRows();
      scrollToId('leaderboard');
    });
  };

  const metaStrip = createMemo(() => {
    const runs = props.leaderboard.models.reduce((n, model) => n + model.runs_scored, 0);
    const models = {
      value: String(props.leaderboard.models.length),
      label: t(COPY.meta.models),
      lead: false,
    };
    if (isV2()) {
      return [
        { value: String(runs), label: t(COPY.meta.runs), lead: false },
        {
          value: String(props.manifest.sequences?.length ?? 0),
          label: t(COPY.meta.sequences),
          lead: false,
        },
      ];
    }
    return [
      models,
      { value: String(runs), label: t(COPY.meta.runs), lead: false },
      { value: String(props.manifest.seeds.length), label: t(COPY.meta.seeds), lead: false },
      { value: props.manifest.standard, label: t(COPY.meta.standard), lead: true },
    ];
  });

  const currentBatchValue = createMemo(() =>
    props.selection.id === latest() ? '' : props.selection.id,
  );
  const selectedBatch = createMemo(() =>
    props.batches.find(batch => batch.id === props.selection.id),
  );
  const batchFacts = createMemo(() => {
    const manifest = props.manifest;
    if (manifest.standard !== 'v2') return [];
    const facts: Array<{ label: string; value: string }> = [];
    if (manifest.pi_version) {
      facts.push({ label: t(COPY.batch.piVersion), value: manifest.pi_version });
    }
    if (manifest.thinking) {
      facts.push({ label: t(COPY.batch.thinking), value: manifest.thinking });
    }
    if (typeof manifest.max_steps === 'number') {
      facts.push({ label: t(COPY.batch.maxSteps), value: String(manifest.max_steps) });
    }
    return facts;
  });
  const batchDate = createMemo(() => {
    const stamp = selectedBatch()?.generated_at ?? props.manifest.generated_at;
    const date = new Date(stamp);
    return Number.isNaN(date.getTime()) ? '' : date.toISOString().slice(0, 10);
  });
  const ladder = createMemo(() => v2ScoreLadder());
  const diagnosticRows = createMemo(() => rows().slice(0, 6));

  const sortMark = (key: SortKey) => (
    <Show when={sortKey() === key}>
      <span aria-hidden="true" class="text-[9px] text-cobalt">
        {asc() ? '▲' : '▼'}
      </span>
    </Show>
  );

  const cell = (m: LeaderboardModel, key: SortKey) => {
    switch (key) {
      case 'score':
        return (
          <td class={TD}>
            <div class="flex items-center justify-end gap-3">
              <Show when={!isV2()}>
                <DotBar value={m.score / 100} dots={14} label={`${m.score} / 100`} />
              </Show>
              <Show when={isV2()}>
                <span class="hidden xl:inline-flex">
                  <DotBar value={m.score / 100} dots={6} label={`${m.score} / 100`} />
                </span>
              </Show>
              <ScoreNumber
                value={m.score}
                class={isV2() ? 'w-[52px] text-[16px] text-ink' : 'w-[44px] text-[15px] text-ink'}
              />
            </div>
          </td>
        );
      case 'outcome':
      case 'strategy':
      case 'execution':
        return (
          <td class={TD}>
            <span class="num text-ink">{(m.group_scores?.[key] ?? 0).toFixed(1)}</span>
          </td>
        );
      case 'record':
        return (
          <td class={TD}>
            <Show when={isV2()} fallback={<RecordCell model={m} />}>
              <span class="num text-[14px] text-ink">{formatPercent(m.win_rate, 0)}</span>
              <span class="num ml-1.5 text-[11px] text-ink-3">
                {m.wins}/{m.runs_scored}
              </span>
            </Show>
          </td>
        );
      case 'reach':
        return (
          <td class={TD}>
            <span class="num text-ink">{formatPercent(reachShare(m), 0)}</span>
            <span class="num ml-1.5 text-[11px] text-ink-3">
              {reachCount(m, 8)}/{m.runs_scored}
            </span>
          </td>
        );
      case 'floor':
        return (
          <td class={TD}>
            <span class="num text-ink">
              {diagnosticsOf(m) ? diagnosticsOf(m)!.floor_score.toFixed(1) : '—'}
            </span>
          </td>
        );
      case 'late': {
        const rate = lateRate(m);
        const record = lateRecord(m);
        return (
          <td class={TD}>
            <span class="num text-ink">{rate === null ? '' : formatPercent(rate, 0)}</span>
            <Show when={record}>
              <span class="num ml-1.5 text-[11px] text-ink-3">{record}</span>
            </Show>
          </td>
        );
      }
      case 'best_hand':
        return (
          <td class={TD}>
            <span class="num text-ink-2">{formatInt(m.best_hand)}</span>
            <span class="ml-2 text-[11.5px] text-ink-3">{handName(m.best_hand_type)}</span>
          </td>
        );
      case 'tokens':
        return (
          <td class={TD}>
            <span class="num text-ink-2">{formatCompact(totalTokens(m.usage))}</span>
          </td>
        );
    }
  };

  return (
    <div
      class="relative z-20 pt-10"
      style={{ background: 'linear-gradient(to bottom, transparent, var(--color-void) 56px)' }}
    >
      <main ref={el => (root = el)} class="shell">
        <section id="leaderboard" class="mx-auto max-w-[1140px] scroll-mt-[84px]">
          <div class="flex flex-wrap items-end justify-between gap-4">
            <h2 data-reveal class="display text-[24px] text-ink sm:text-[28px]">
              {t(COPY.board.title)}
            </h2>
            <p data-reveal class="flex flex-wrap gap-y-1 font-sans text-[12px] font-medium text-ink-3">
              <For each={metaStrip()}>
                {(item, i) => (
                  <span class="whitespace-nowrap">
                    <Show when={i() > 0}>
                      <span class="mx-1 opacity-60 sm:mx-2">·</span>
                    </Show>
                    <Show
                      when={item.lead}
                      fallback={
                        <>
                          <span class="num font-medium text-ink-2">{item.value}</span>
                          <span class="ml-1">{item.label}</span>
                        </>
                      }
                    >
                      <span>{item.label}</span>
                      <span class="num ml-1 font-medium text-ink-2">{item.value}</span>
                    </Show>
                  </span>
                )}
              </For>
            </p>
          </div>

          <div data-reveal class="mt-4 flex flex-wrap items-center gap-x-3 gap-y-2">
            <Show
              when={props.batches.length > 0}
              fallback={
                <span class="inline-flex items-center gap-2 text-[12px] text-ink-3">
                  <span class="uppercase tracking-[0.08em]">{t(COPY.batch.label)}</span>
                  <span class="rounded-full bg-[rgba(245,242,235,0.06)] px-2.5 py-1 text-ink-2">
                    {t(COPY.batch.archive)}
                  </span>
                </span>
              }
            >
              <label for="batch-select" class="text-[11px] tracking-[0.08em] text-ink-3 uppercase">
                {t(COPY.batch.label)}
              </label>
              <span class="relative inline-flex max-w-full items-center">
                <select
                  id="batch-select"
                  value={currentBatchValue()}
                  aria-label={t(COPY.batch.label)}
                  onChange={event => selectBatch(event.currentTarget.value)}
                  class="dock-control h-[30px] min-w-0 appearance-none truncate border border-[rgba(245,242,235,0.1)] bg-[#10131A] pr-8 pl-3 text-[12px] text-ink [color-scheme:dark] focus:outline-1 focus:outline-cobalt/60"
                >
                  <option value="" selected={currentBatchValue() === ''}>
                    {t(COPY.batch.latest)} · {latest()}
                  </option>
                  <For each={props.batches.filter(batch => batch.id !== latest())}>
                    {batch => (
                      <option value={batch.id} selected={currentBatchValue() === batch.id}>
                        {batch.id} · {batch.runs_scored} {t(COPY.batch.games)}
                      </option>
                    )}
                  </For>
                  <option value="v1" selected={currentBatchValue() === 'v1'}>
                    {t(COPY.batch.archive)}
                  </option>
                </select>
                <span
                  aria-hidden="true"
                  class="pointer-events-none absolute right-2.5 text-[9px] text-ink-3"
                >
                  ▼
                </span>
              </span>
            </Show>

            <Show when={batchDate()}>
              <span class="text-[11.5px] text-ink-3">
                {t(COPY.batch.generated)}{' '}
                <span class="num text-ink-2">{batchDate()}</span>
              </span>
            </Show>
            <For each={batchFacts()}>
              {fact => (
                <span class="text-[11.5px] text-ink-3">
                  {fact.label} <span class="num text-ink-2">{fact.value}</span>
                </span>
              )}
            </For>
          </div>

          <Show when={props.selection.fallback}>
            <p class="mt-3 rounded-[10px] bg-gold/8 px-3 py-2 text-[12.5px] text-gold">
              {t(COPY.batch.missing)}
              <Show when={props.selection.requested}>
                <span class="num ml-2 text-[11px]">{props.selection.requested}</span>
              </Show>
            </p>
          </Show>

          <Show when={!isV2() && props.batches.length > 0}>
            <p class="mt-3 rounded-[10px] bg-[rgba(245,242,235,0.04)] px-3 py-2 text-[12px] leading-[1.6] text-ink-2">
              {t(COPY.batch.archiveNote)}
              <button
                type="button"
                class="ml-2 text-gold underline decoration-gold/40 underline-offset-4 hover:decoration-gold"
                onClick={() => selectBatch('')}
              >
                {t(COPY.batch.latestLink)}
              </button>
            </p>
          </Show>

          {/* One row of controls: search, a filter button with its count, the
              column picker, and the live result count. */}
          <div data-reveal class="mt-6 flex flex-wrap items-center gap-2">
            <label class="relative flex items-center">
              <svg
                class="pointer-events-none absolute left-3 h-3.5 w-3.5 text-ink-3"
                viewBox="0 0 16 16"
                fill="none"
                aria-hidden="true"
              >
                <circle cx="7" cy="7" r="4.6" stroke="currentColor" stroke-width="1.2" />
                <path d="M10.6 10.6 14 14" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" />
              </svg>
              <input
                type="search"
                value={search()}
                placeholder={t(COPY.board.search)}
                aria-label={t(COPY.board.search)}
                onInput={e => {
                  const value = e.currentTarget.value;
                  update(params => writeParam(params, 'q', value));
                  animateRows();
                }}
                class="h-[28px] w-[190px] rounded-full bg-[rgba(245,242,235,0.04)] pr-3 pl-8 text-[12.5px] text-ink placeholder:text-ink-3 focus:outline-1 focus:outline-cobalt/60"
              />
            </label>

            <button
              type="button"
              class="pill"
              data-active={activeFilters() > 0 ? 'true' : 'false'}
              aria-expanded={filtersOpen() ? 'true' : 'false'}
              aria-haspopup="dialog"
              onClick={() => {
                setColumnsOpen(false);
                setFiltersOpen(v => !v);
              }}
            >
              {t(COPY.board.filters)}
              <Show when={activeFilters() > 0}>
                <span class="num text-[10.5px] text-cobalt">{activeFilters()}</span>
              </Show>
            </button>

            <span class="hidden md:inline-flex">
            <button
              type="button"
              class="pill"
              data-active={columnsOpen() || customHidden().length > 0 ? 'true' : 'false'}
              aria-expanded={columnsOpen() ? 'true' : 'false'}
              aria-haspopup="dialog"
              onClick={() => {
                setFiltersOpen(false);
                setColumnsOpen(v => !v);
              }}
            >
              {t(COPY.board.columnsButton)}
              <Show when={customHidden().length > 0}>
                <span class="num text-[10.5px] text-cobalt">{customHidden().length}</span>
              </Show>
            </button>
            </span>

            <span class="num ml-auto text-[12px] text-ink-3">
              <span class="text-ink-2">{rows().length}</span>
              {` ${t(COPY.board.of)} `}
              {props.leaderboard.models.length} {t(COPY.meta.models)}
            </span>
          </div>

          <Show when={activeFilters() > 0}>
            <div class="mt-3 flex flex-wrap items-center gap-2">
              <Show when={wonOnly()}>
                <button
                  type="button"
                  class="pill"
                  data-active="true"
                  onClick={() => update(params => writeParam(params, 'won', false))}
                >
                  {t(COPY.board.cleared)} ✕
                </button>
              </Show>
              <For each={picked()}>
                {name => (
                  <button type="button" class="pill" data-active="true" onClick={() => toggleProvider(name)}>
                    {name} ✕
                  </button>
                )}
              </For>
              <button type="button" class="pill" onClick={reset}>
                {t(COPY.board.providersClear)}
              </button>
            </div>
          </Show>

          <FilterSheet open={filtersOpen()} onClose={() => setFiltersOpen(false)} title={t(COPY.board.filters)}>
            <FilterGroup label={t(COPY.board.cleared)}>
              <div class="flex flex-wrap gap-2">
                <button
                  type="button"
                  class="pill"
                  data-active={!wonOnly() ? 'true' : 'false'}
                  onClick={() => update(params => writeParam(params, 'won', false))}
                >
                  {t(COPY.runs.all)}
                </button>
                <button
                  type="button"
                  class="pill"
                  data-active={wonOnly() ? 'true' : 'false'}
                  onClick={() => update(params => writeParam(params, 'won', !wonOnly()))}
                >
                  {t(COPY.board.cleared)}
                </button>
              </div>
            </FilterGroup>

            <FilterGroup label={t(COPY.board.providers)}>
              <input
                type="search"
                value={providerQuery()}
                placeholder={t(COPY.board.providersSearch)}
                aria-label={t(COPY.board.providersSearch)}
                onInput={e => setProviderQuery(e.currentTarget.value)}
                class="dock-control w-full px-3 placeholder:text-ink-3 focus:outline-1 focus:outline-cobalt/60"
              />
              <div class="mt-2.5 flex max-h-[220px] flex-wrap gap-2 overflow-y-auto">
                <button
                  type="button"
                  class="pill"
                  data-active={picked().length === 0 ? 'true' : 'false'}
                  onClick={() => update(params => writeParam(params, 'p', null))}
                >
                  {t(COPY.board.providersAll)}
                </button>
                <For
                  each={visibleProviders()}
                  fallback={<span class="px-1 text-[12.5px] text-ink-3">{t(COPY.board.providersNone)}</span>}
                >
                  {([name, count]) => (
                    <button
                      type="button"
                      class="pill"
                      data-active={picked().includes(name) ? 'true' : 'false'}
                      onClick={() => toggleProvider(name)}
                    >
                      {name}
                      <span class="num text-[10.5px] text-ink-3">{count}</span>
                    </button>
                  )}
                </For>
              </div>
            </FilterGroup>
          </FilterSheet>

          <FilterSheet open={columnsOpen()} onClose={() => setColumnsOpen(false)} title={t(COPY.board.columnsButton)}>
            <FilterGroup label={t(COPY.board.columnsButton)}>
              <div class="flex flex-wrap gap-2">
                <For each={columns().filter(col => optionalColumns().includes(col.key))}>
                  {col => (
                    <button
                      type="button"
                      class="pill"
                      data-active={!hidden().includes(col.key) ? 'true' : 'false'}
                      onClick={() => toggleColumn(col.key)}
                    >
                      {t(col.label)}
                    </button>
                  )}
                </For>
              </div>
              <p class="mt-3 text-[11.5px] leading-[1.6] text-ink-3">
                {isV2()
                  ? t(COPY.board.columnsHint)
                  : `${t(COPY.columns.score)} · ${t(COPY.columns.record)}`}
              </p>
            </FilterGroup>
          </FilterSheet>

          {/* Desktop: the table. The two leading columns stay put while the
              rest scrolls sideways, so a name is never lost. */}
          <div ref={el => (tableWrap = el)} class="lb-table lb-scroll mt-5 hidden md:block">
            <table
              class="w-full border-collapse"
              style={{
                'table-layout': 'fixed',
                'min-width': !isV2()
                  ? '1000px'
                  : visibleColumns().length > 5
                    ? '900px'
                    : '100%',
              }}
            >
              <thead>
                <tr class="hairline-b">
                  <th class={`${TH_LEFT} sticky-col`} style={{ width: `${RANK_W}%` }}>
                    {t(COPY.columns.rank)}
                  </th>
                  <th class={`${TH_LEFT} sticky-col`} style={{ width: `${NAME_W}%` }}>
                    {t(COPY.columns.model)}
                  </th>
                  <For each={visibleColumns()}>
                    {col => (
                      <th class={TH} style={{ width: `${col.width}%` }}>
                        <button
                          type="button"
                          class={[
                            'inline-flex items-baseline justify-end gap-x-1.5 whitespace-nowrap transition-colors',
                            sortKey() === col.key ? 'text-ink' : 'text-ink-3 hover:text-ink-2',
                          ].join(' ')}
                          onClick={() => {
                            toggleSort(col.key);
                            animateRows();
                          }}
                        >
                          <span>{t(col.label)}</span>
                          <Show when={col.sub}>
                            <span class="num whitespace-nowrap text-ink-3">{col.sub}</span>
                          </Show>
                          {sortMark(col.key)}
                        </button>
                      </th>
                    )}
                  </For>
                </tr>
              </thead>
              <tbody>
                <For
                  each={pageRows()}
                  fallback={
                    <tr>
                      <td colspan={colSpan()} class="px-4 py-12 text-center text-[13px] text-ink-3">
                        {t(COPY.board.empty)}
                      </td>
                    </tr>
                  }
                >
                  {m => {
                    const rank = () => rankOf(m.key);
                    return (
                      <tr
                        class="hairline-b cursor-pointer"
                        onClick={() => navigate(withBatch(`#/model/${m.key}`))}
                      >
                        <td class="sticky-col px-3 py-[16px] align-middle">
                          <span class={['num text-[13px]', rank() === 1 ? 'text-gold' : 'text-ink-2'].join(' ')}>
                            {padRank(rank())}
                          </span>
                          <Show when={tied(m)}>
                            <span class="ml-1 text-[10px] text-ink-3" title={t(COPY.board.tie)}>
                              =
                            </span>
                          </Show>
                        </td>
                        <td class="sticky-col px-3 py-[16px] align-middle">
                          <Show
                            when={isV2()}
                            fallback={
                              <div class="truncate text-[13.5px] leading-[1.3] text-ink" title={m.name}>
                                {m.name}
                              </div>
                            }
                          >
                            <a
                              href={withBatch(`#/model/${m.key}`)}
                              title={m.name}
                              onClick={event => event.stopPropagation()}
                              class="block max-w-full truncate rounded-[2px] text-[13.5px] leading-[1.3] text-ink underline decoration-transparent underline-offset-4 transition-colors hover:decoration-[rgba(245,242,235,0.32)] focus-visible:outline-1 focus-visible:outline-offset-2 focus-visible:outline-cobalt/60"
                            >
                              {m.name}
                            </a>
                          </Show>
                          <div class="mt-1 truncate text-[12px] text-ink-3">{m.provider}</div>
                        </td>
                        <For each={visibleColumns()}>{col => cell(m, col.key)}</For>
                      </tr>
                    );
                  }}
                </For>
              </tbody>
            </table>
          </div>

          {/* Phones: one card per model, sorted by the same key. */}
          <div class="mt-5 md:hidden">
            <div class={isV2()
              ? 'flex flex-wrap items-center gap-1.5 pb-1'
              : 'flex items-center gap-2 overflow-x-auto pb-1 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden'}>
              <span class="dock-label shrink-0">{t(COPY.runs.sort)}</span>
              <For each={columns()}>
                {col => (
                  <button
                    type="button"
                    class="pill shrink-0"
                    data-active={sortKey() === col.key ? 'true' : 'false'}
                    onClick={() => toggleSort(col.key)}
                  >
                    {t(col.label)}
                    {sortMark(col.key)}
                  </button>
                )}
              </For>
            </div>
            <Show when={isV2()}>
              <For
                each={pageRows()}
                fallback={<p class="py-10 text-center text-[13px] text-ink-3">{t(COPY.board.empty)}</p>}
              >
                {m => {
                  const rank = () => rankOf(m.key);
                  return (
                    <article class="hairline-b py-3.5">
                      <div class="flex items-start gap-3">
                        <div class="flex shrink-0 items-baseline gap-1 pt-[2px]">
                          <span
                            class={[
                              'num text-[12px]',
                              rank() === 1 ? 'text-gold' : 'text-ink-3',
                            ].join(' ')}
                          >
                            {padRank(rank())}
                          </span>
                          <Show when={tied(m)}>
                            <span class="text-[10px] text-ink-3" title={t(COPY.board.tie)}>
                              =
                            </span>
                          </Show>
                        </div>
                        <div class="min-w-0 flex-1">
                          <a
                            href={withBatch(`#/model/${m.key}`)}
                            title={m.name}
                            class="block max-w-full truncate rounded-[2px] text-[14px] leading-[1.3] text-ink underline decoration-transparent underline-offset-4 transition-colors focus-visible:outline-1 focus-visible:outline-offset-2 focus-visible:outline-cobalt/60"
                          >
                            {m.name}
                          </a>
                          <div class="mt-0.5 truncate text-[11.5px] text-ink-3">{m.provider}</div>
                        </div>
                        <span class="num shrink-0 text-[20px] leading-none text-ink">
                          {m.score.toFixed(1)}
                        </span>
                      </div>
                      <dl class="mt-3 grid grid-cols-3 gap-2">
                        <div>
                          <dt class="text-[10.5px] text-ink-3">{t(COPY.columns.winRate)}</dt>
                          <dd class="num mt-1 text-[13px] text-ink">
                            {formatPercent(m.win_rate, 0)}
                            <span class="ml-1 text-[10px] text-ink-3">
                              {m.wins}/{m.runs_scored}
                            </span>
                          </dd>
                        </div>
                        <div>
                          <dt class="text-[10.5px] text-ink-3">{t(COPY.columns.reach)}</dt>
                          <dd class="num mt-1 text-[13px] text-ink">
                            {formatPercent(reachShare(m), 0)}
                            <span class="ml-1 text-[10px] text-ink-3">
                              {reachCount(m, 8)}/{m.runs_scored}
                            </span>
                          </dd>
                        </div>
                        <div>
                          <dt class="text-[10.5px] text-ink-3">{t(COPY.columns.floor)}</dt>
                          <dd class="num mt-1 text-[13px] text-ink">
                            {m.diagnostics ? m.diagnostics.floor_score.toFixed(1) : '—'}
                          </dd>
                        </div>
                      </dl>
                    </article>
                  );
                }}
              </For>
            </Show>

            <Show when={!isV2()}>
              <For
                each={pageRows()}
                fallback={<p class="py-10 text-center text-[13px] text-ink-3">{t(COPY.board.empty)}</p>}
              >
                {m => {
                  const rank = () => rankOf(m.key);
                  return (
                    <article class="hairline-b py-4">
                      <a href={withBatch(`#/model/${m.key}`)} class="block">
                        <div class="flex items-start gap-3">
                          <div class="min-w-0 flex-1">
                            <div class="flex items-baseline gap-2">
                              <span class={['num text-[12px]', rank() === 1 ? 'text-gold' : 'text-ink-3'].join(' ')}>
                                {padRank(rank())}
                              </span>
                              <Show when={tied(m)}>
                                <span class="text-[10px] text-ink-3" title={t(COPY.board.tie)}>
                                  =
                                </span>
                              </Show>
                              <span class="truncate text-[14px] leading-[1.3] text-ink">{m.name}</span>
                            </div>
                            <div class="mt-1 text-[12px] text-ink-3">{m.provider}</div>
                          </div>
                          <span class="num shrink-0 text-[20px] leading-none text-ink">{m.score.toFixed(1)}</span>
                        </div>
                        <div class="mt-3">
                          <DotBar value={m.score / 100} dots={28} label={`${m.score} / 100`} />
                        </div>
                        <dl class="mt-3 grid grid-cols-3 gap-3">
                          <div>
                            <dt class="text-[11px] text-ink-3">{t(GROUP_LABEL.outcome)}</dt>
                            <dd class="num mt-1 text-[13px] text-ink">
                              {(m.group_scores?.outcome ?? 0).toFixed(1)}
                            </dd>
                          </div>
                          <div>
                            <dt class="text-[11px] text-ink-3">{t(GROUP_LABEL.strategy)}</dt>
                            <dd class="num mt-1 text-[13px] text-ink">
                              {(m.group_scores?.strategy ?? 0).toFixed(1)}
                            </dd>
                          </div>
                          <div>
                            <dt class="text-[11px] text-ink-3">{t(GROUP_LABEL.execution)}</dt>
                            <dd class="num mt-1 text-[13px] text-ink">
                              {(m.group_scores?.execution ?? 0).toFixed(1)}
                            </dd>
                          </div>
                        </dl>
                        <div class="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-[11.5px] text-ink-3">
                          <span>
                            {t(COPY.model.wins)}{' '}
                            <span class="num text-ink-2">
                              {m.wins}/{m.runs_scored}
                            </span>
                          </span>
                          <span>
                            {t(COPY.record.meanAnte)}{' '}
                            <span class="num text-ink-2">{m.mean_ante.toFixed(2)}</span>
                          </span>
                          <span>
                            {t(COPY.columns.bestHand)}{' '}
                            <span class="num text-ink-2">{formatCompact(m.best_hand)}</span>
                          </span>
                        </div>
                      </a>
                    </article>
                  );
                }}
              </For>
            </Show>
          </div>

          <Show when={showPager()}>
            <nav
              aria-label={t(COPY.board.pagination)}
              class="mt-4 flex flex-wrap items-center justify-between gap-3"
            >
              <p class="num text-[11.5px] text-ink-3" aria-live="polite">
                {t(COPY.board.showing)}{' '}
                <span class="text-ink-2">
                  {pageStart()}–{pageEnd()}
                </span>{' '}
                / <span class="text-ink-2">{rows().length}</span> {t(COPY.meta.models)}
              </p>
              <div class="ml-auto flex max-w-full flex-wrap items-center gap-1 sm:gap-1.5">
                <button
                  type="button"
                  class={PAGER_BUTTON}
                  disabled={page() === 1}
                  aria-label={t(COPY.board.previousPage)}
                  onClick={() => goPage(page() - 1)}
                >
                  <span aria-hidden="true">←</span>
                </button>
                <For each={pageItems()}>
                  {item =>
                    item === 'gap' ? (
                      <span class="num px-1 text-[11px] text-ink-3">…</span>
                    ) : (
                      <button
                        type="button"
                        class={`${PAGER_BUTTON} num`}
                        data-active={item === page() ? 'true' : 'false'}
                        style={
                          item === page()
                            ? {
                                'background-color': 'rgba(78, 141, 245, 0.16)',
                                color: 'var(--color-ink)',
                              }
                            : undefined
                        }
                        aria-label={pageLabel(item)}
                        aria-current={item === page() ? 'page' : undefined}
                        onClick={() => goPage(item)}
                      >
                        {item}
                      </button>
                    )
                  }
                </For>
                <button
                  type="button"
                  class={PAGER_BUTTON}
                  disabled={page() === pageCount()}
                  aria-label={t(COPY.board.nextPage)}
                  onClick={() => goPage(page() + 1)}
                >
                  <span aria-hidden="true">→</span>
                </button>
              </div>
            </nav>
          </Show>
        </section>

        <Show
          when={!isV2()}
          fallback={
            <section class="mx-auto mt-16 max-w-[1140px]">
              <div class="flex flex-wrap items-end justify-between gap-3">
                <h2 data-reveal class="display text-[20px] text-ink sm:text-[22px]">
                  {t(COPY.board.diagnostics)}
                </h2>
                <p data-reveal class="text-[12px] leading-[1.6] text-ink-2">
                  {t(COPY.board.diagnosticsNote)}
                </p>
              </div>
              <p data-reveal class="mt-2 text-[12px] leading-[1.6] text-ink-2">
                {t(COPY.board.diagnosticsProtocol)}
              </p>

              <div data-reveal class="mt-5 rounded-[14px] bg-elevated p-4 sm:p-5">
                <div class="flex flex-wrap items-baseline justify-between gap-2">
                  <h3 class="text-[14px] text-ink">{t(COPY.board.scoreLadder)}</h3>
                  <p class="max-w-[680px] text-[11.5px] leading-[1.6] text-ink-3">
                    {t(COPY.board.scoreLadderNote)}
                  </p>
                </div>
                <div class="mt-4 grid grid-cols-3 gap-2 sm:grid-cols-9">
                  <For each={ladder()}>
                    {row => (
                      <div class="rounded-[8px] bg-[rgba(245,242,235,0.035)] px-2 py-2 text-center">
                        <div class="text-[10.5px] text-ink-3">
                          {row.won ? t(COPY.badge.win) : `A${row.ante}`}
                        </div>
                        <div class="num mt-1 text-[13px] text-ink">{row.score.toFixed(2)}</div>
                      </div>
                    )}
                  </For>
                </div>
              </div>

              <div data-reveal-group class="mt-4 grid grid-cols-1 gap-4">
                <For each={diagnosticRows()}>
                  {m => {
                    const diagnostics = () => diagnosticsOf(m);
                    return (
                      <article data-reveal class="rounded-[14px] bg-elevated p-5 lg:grid lg:grid-cols-2 lg:gap-x-6">
                        <div class="flex items-center justify-between gap-3 lg:col-span-2">
                          <div class="min-w-0">
                            <div class="flex items-baseline gap-2">
                              <span class="num text-[11.5px] text-ink-3">
                                {padRank(rankOf(m.key))}
                              </span>
                              <span class="truncate text-[14px] text-ink">{m.name}</span>
                            </div>
                            <div class="mt-1 text-[11.5px] text-ink-3">{m.provider}</div>
                          </div>
                          <span class="num shrink-0 text-[20px] leading-none text-ink">
                            {m.score.toFixed(1)}
                          </span>
                        </div>

                        <Show when={diagnostics()} fallback={<p class="mt-4 text-[12px] text-ink-3">—</p>}>
                          {d => (
                            <>
                              <div class="mt-4 grid gap-4 sm:grid-cols-[1.05fr_0.95fr]">
                                <div>
                                  <div class="flex items-baseline justify-between gap-2">
                                    <span class="text-[11px] tracking-[0.06em] text-ink-2">
                                      {t(COPY.board.reach)}
                                    </span>
                                    <span class="num text-[11.5px] text-ink-2">
                                      {formatPercent(reachShare(m), 0)}
                                    </span>
                                  </div>
                                  <ReachChart counts={d().reach_counts} total={m.runs_scored} />
                                </div>
                                <dl class="grid grid-cols-2 gap-x-3 gap-y-2 text-[11px] text-ink-2">
                                  <div>
                                    <dt>{t(COPY.board.floor)}</dt>
                                    <dd class="num mt-0.5 text-[13px] text-ink">
                                      {d().floor_score.toFixed(1)}
                                    </dd>
                                  </div>
                                  <div>
                                    <dt>{t(COPY.board.early)}</dt>
                                    <dd class="num mt-0.5 text-[13px] text-ink">
                                      {earlyCount(m)}/{m.runs_scored}
                                      <span class="ml-1 text-[10.5px] text-ink-2">
                                        {formatPercent(d().early_failure_rate, 0)}
                                      </span>
                                    </dd>
                                  </div>
                                  <div>
                                    <dt>{t(COPY.board.late)}</dt>
                                    <dd class="num mt-0.5 text-[13px] text-ink">
                                      {lateRecord(m)}
                                      <Show when={lateRate(m) !== null}>
                                        <span class="ml-1 text-[10.5px] text-ink-2">
                                          {formatPercent(lateRate(m)!, 0)}
                                        </span>
                                      </Show>
                                    </dd>
                                  </div>
                                  <div>
                                    <dt>{t(COPY.board.finalBoss)}</dt>
                                    <dd class="num mt-0.5 text-[13px] text-ink">
                                      {d().final_boss_count}/{m.runs_scored}
                                    </dd>
                                  </div>
                                </dl>
                              </div>

                              <div class="mt-4 grid gap-4 border-t border-[rgba(245,242,235,0.08)] pt-3 sm:grid-cols-2 lg:gap-6 lg:border-t-0 lg:border-l lg:pt-0 lg:pl-6">
                                <div>
                                  <div class="text-[11px] tracking-[0.06em] text-ink-2">
                                    {t(COPY.board.sequences)}
                                  </div>
                                  <PositionBars
                                    values={d().sequence_scores}
                                    labels={d().sequence_scores.map((_, i) => `S${i + 1}`)}
                                    label={t(COPY.board.sequences)}
                                  />
                                </div>
                                <div>
                                  <div class="text-[11px] tracking-[0.06em] text-ink-2">
                                    {t(COPY.board.history)}
                                  </div>
                                  <PositionBars
                                    values={d().history_scores}
                                    labels={d().history_scores.map(
                                      (_, i) => `${i * 5 + 1}-${i * 5 + 5}`,
                                    )}
                                    label={t(COPY.board.history)}
                                  />
                                </div>
                              </div>
                            </>
                          )}
                        </Show>
                      </article>
                    );
                  }}
                </For>
              </div>
            </section>
          }
        >
          <section class="mx-auto mt-16 max-w-[1140px]">
            <h2 data-reveal class="display text-[20px] text-ink sm:text-[22px]">
              {t(COPY.board.groups)}
            </h2>
            <div data-reveal-group class="mt-5 grid gap-4 md:grid-cols-3">
              <For each={GROUP_ORDER}>
                {group => {
                  const max = () => groupMax(props.manifest, group);
                  return (
                    <div data-reveal class="min-w-0 rounded-[14px] bg-elevated p-6">
                      <div class="flex items-baseline justify-between">
                        <span class="text-[15px] text-ink">{t(GROUP_LABEL[group])}</span>
                        <span class="num text-[12px] text-ink-3">/{max()}</span>
                      </div>
                      <div class="mt-5 space-y-4">
                        <For each={rows().slice(0, 6)}>
                          {m => (
                            <div class="flex items-center justify-between gap-3">
                              <span class="truncate text-[13px] text-ink-2">{m.name}</span>
                              <span class="flex shrink-0 items-center gap-3">
                                <DotBar
                                  value={(m.group_scores?.[group] ?? 0) / max()}
                                  dots={12}
                                  label={`${m.group_scores?.[group] ?? 0} / ${max()}`}
                                />
                                <span class="num w-[32px] text-right text-[13px] text-ink">
                                  {(m.group_scores?.[group] ?? 0).toFixed(1)}
                                </span>
                              </span>
                            </div>
                          )}
                        </For>
                      </div>
                    </div>
                  );
                }}
              </For>
            </div>
          </section>
        </Show>
      </main>
    </div>
  );
};
