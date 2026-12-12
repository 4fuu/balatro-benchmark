import type { Component } from 'solid-js';
import { createMemo, createSignal, For, onSettled, Show } from 'solid-js';
import { DotBar } from '../components/DotBar';
import { FilterGroup, FilterSheet } from '../components/FilterSheet';
import { RecordCell } from '../components/RecordCell';
import { ScoreNumber } from '../components/ScoreNumber';
import { formatCompact, formatInt, padRank, totalTokens } from '../lib/format';
import { COPY, GROUP_LABEL, handName, t } from '../lib/i18n';
import { attachHomeScroll } from '../lib/homeScroll';
import { afterFlush, gsap, reducedMotion, revealOnScroll, ScrollTrigger } from '../lib/motion';
import { flagParam, listParam, writeParam } from '../lib/query';
import { navigate, route, setQuery } from '../lib/router';
import { attachStickyHead } from '../lib/sticky';
import type { GroupKey, Leaderboard, LeaderboardModel, Manifest } from '../lib/types';

type SortKey =
  | 'score'
  | 'outcome'
  | 'strategy'
  | 'execution'
  | 'record'
  | 'best_hand'
  | 'tokens';

interface Column {
  key: SortKey;
  label: { zh: string; en: string };
  /** Max points, rendered inline and never on its own line. */
  sub?: string;
  width: number;
}

const GROUP_ORDER: GroupKey[] = ['outcome', 'strategy', 'execution'];
/** Columns off by default; the rest of the board is one toggle away. */
const OPTIONAL_COLUMNS: SortKey[] = ['outcome', 'strategy', 'execution', 'best_hand', 'tokens'];
const SORT_KEYS: SortKey[] = ['score', 'outcome', 'strategy', 'execution', 'record', 'best_hand', 'tokens'];

function groupMax(manifest: Manifest, group: GroupKey): number {
  return Math.round((manifest.groups[group]?.weight ?? 0) * 100);
}

function buildColumns(manifest: Manifest): Column[] {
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

const RANK_W = 4.5;
const NAME_W = 16;

const TH =
  'px-3 py-3 text-right align-bottom text-[11.5px] leading-none font-normal tracking-[0.06em] whitespace-nowrap text-ink-3';
const TH_LEFT =
  'px-3 py-3 text-left align-bottom text-[11.5px] leading-none font-normal tracking-[0.06em] whitespace-nowrap text-ink-3';
const TD = 'px-3 py-[16px] text-right align-middle text-[13px] whitespace-nowrap';

function sortValue(m: LeaderboardModel, key: SortKey): number {
  switch (key) {
    case 'score':
      return m.score;
    case 'outcome':
      return m.group_scores.outcome;
    case 'strategy':
      return m.group_scores.strategy;
    case 'execution':
      return m.group_scores.execution;
    case 'record':
      return m.mean_ante;
    case 'best_hand':
      return m.best_hand;
    case 'tokens':
      return totalTokens(m.usage);
  }
}

interface Props {
  manifest: Manifest;
  leaderboard: Leaderboard;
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

  // Every filter lives in the URL, so a filtered board is a link.
  const query = createMemo(() => route().query);
  const search = createMemo(() => query().get('q') ?? '');
  const picked = createMemo(() => listParam(query(), 'p'));
  const wonOnly = createMemo(() => flagParam(query(), 'won'));
  const sortKey = createMemo<SortKey>(() => {
    const value = query().get('sort');
    return SORT_KEYS.includes(value as SortKey) ? (value as SortKey) : 'score';
  });
  const asc = createMemo(() => flagParam(query(), 'asc'));
  const hidden = createMemo(() => listParam(query(), 'hide'));

  const columns = createMemo(() => buildColumns(props.manifest));
  const visibleColumns = createMemo(() =>
    columns().filter(col => col.key === 'score' || col.key === 'record' || !hidden().includes(col.key)),
  );
  const colSpan = () => 2 + visibleColumns().length;

  const update = (mutate: (params: URLSearchParams) => void) => setQuery(mutate, { replace: true });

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
    return [...filtered].sort((a, b) => (sortValue(a, key) - sortValue(b, key)) * dir);
  });

  const rankOf = (key: string) => props.leaderboard.models.findIndex(m => m.key === key) + 1;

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
    update(params => writeParam(params, 'hide', next));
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

  const metaStrip = createMemo(() => {
    const runs = props.manifest.batches.reduce((n, b) => n + b.runs_total, 0);
    return [
      { value: String(props.leaderboard.models.length), label: t(COPY.meta.models), lead: false },
      { value: String(runs), label: t(COPY.meta.runs), lead: false },
      { value: String(props.manifest.seeds.length), label: t(COPY.meta.seeds), lead: false },
      { value: props.manifest.standard, label: t(COPY.meta.standard), lead: true },
    ];
  });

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
              <DotBar value={m.score / 100} dots={14} label={`${m.score} / 100`} />
              <ScoreNumber value={m.score} class="w-[44px] text-[15px] text-ink" />
            </div>
          </td>
        );
      case 'outcome':
      case 'strategy':
      case 'execution':
        return (
          <td class={TD}>
            <span class="num text-ink">{m.group_scores[key].toFixed(1)}</span>
          </td>
        );
      case 'record':
        return (
          <td class={TD}>
            <RecordCell model={m} />
          </td>
        );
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
    <main ref={el => (root = el)}>
      {/* The stacking context lives on this wrapper, not on <main>: a
          positioned, z-indexed <main> hides the fixed 3D stage on narrow
          viewports. z-20 lifts the leaderboard smoothly over the unpinning hero.
          The sheet background spans the viewport; .shell keeps its content
          inside the same measure as the rest of the page. */}
      <div
        class="relative z-20 pt-10"
        style={{
          background:
            'linear-gradient(to bottom, rgba(6, 7, 10, 0) 0px, rgba(6, 7, 10, 1) 120px, rgba(6, 7, 10, 1) 100%)',
        }}
      >
        <div class="shell">
        <section id="leaderboard" class="mx-auto max-w-[1140px] scroll-mt-[84px]">
          <div class="flex flex-wrap items-end justify-between gap-4">
            <h2 data-reveal class="display text-[24px] text-ink sm:text-[28px]">
              {t(COPY.board.title)}
            </h2>
            <p data-reveal class="font-sans text-[12px] font-medium text-ink-3">
              <For each={metaStrip()}>
                {(item, i) => (
                  <>
                    <Show when={i() > 0}>
                      <span class="mx-2 opacity-60">·</span>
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
                  </>
                )}
              </For>
            </p>
          </div>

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
              data-active={columnsOpen() || hidden().length > 0 ? 'true' : 'false'}
              aria-expanded={columnsOpen() ? 'true' : 'false'}
              aria-haspopup="dialog"
              onClick={() => {
                setFiltersOpen(false);
                setColumnsOpen(v => !v);
              }}
            >
              {t(COPY.board.columnsButton)}
              <Show when={hidden().length > 0}>
                <span class="num text-[10.5px] text-cobalt">{hidden().length}</span>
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
                <For each={columns().filter(col => OPTIONAL_COLUMNS.includes(col.key))}>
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
                {t(COPY.columns.score)} · {t(COPY.columns.record)}
              </p>
            </FilterGroup>
          </FilterSheet>

          {/* Desktop: the table. The two leading columns stay put while the
              rest scrolls sideways, so a name is never lost. */}
          <div ref={el => (tableWrap = el)} class="lb-table lb-scroll mt-5 hidden md:block">
            <table
              class="w-full min-w-[1000px] border-collapse"
              style={{ 'table-layout': 'fixed' }}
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
                  each={rows()}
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
                      <tr class="hairline-b cursor-pointer" onClick={() => navigate(`#/model/${m.key}`)}>
                        <td class="sticky-col px-3 py-[16px] align-middle">
                          <span class={['num text-[13px]', rank() === 1 ? 'text-gold' : 'text-ink-2'].join(' ')}>
                            {padRank(rank())}
                          </span>
                        </td>
                        <td class="sticky-col px-3 py-[16px] align-middle">
                          <div class="truncate text-[13.5px] leading-[1.3] text-ink" title={m.name}>
                            {m.name}
                          </div>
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
            <div class="flex items-center gap-2 overflow-x-auto pb-1 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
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
            <For
              each={rows()}
              fallback={<p class="py-10 text-center text-[13px] text-ink-3">{t(COPY.board.empty)}</p>}
            >
              {m => {
                const rank = () => rankOf(m.key);
                return (
                  <article class="hairline-b py-4">
                    <a href={`#/model/${m.key}`} class="block">
                      <div class="flex items-start gap-3">
                        <div class="min-w-0 flex-1">
                          <div class="flex items-baseline gap-2">
                            <span class={['num text-[12px]', rank() === 1 ? 'text-gold' : 'text-ink-3'].join(' ')}>
                              {padRank(rank())}
                            </span>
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
                          <dd class="num mt-1 text-[13px] text-ink">{m.group_scores.outcome.toFixed(1)}</dd>
                        </div>
                        <div>
                          <dt class="text-[11px] text-ink-3">{t(GROUP_LABEL.strategy)}</dt>
                          <dd class="num mt-1 text-[13px] text-ink">{m.group_scores.strategy.toFixed(1)}</dd>
                        </div>
                        <div>
                          <dt class="text-[11px] text-ink-3">{t(GROUP_LABEL.execution)}</dt>
                          <dd class="num mt-1 text-[13px] text-ink">{m.group_scores.execution.toFixed(1)}</dd>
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
          </div>
        </section>

        <section class="mx-auto mt-16 max-w-[1140px]">
          <h2 data-reveal class="display text-[20px] text-ink sm:text-[22px]">
            {t(COPY.board.groups)}
          </h2>
          <div data-reveal-group class="mt-5 grid gap-4 md:grid-cols-3">
            <For each={GROUP_ORDER}>
              {group => {
                const max = () => groupMax(props.manifest, group);
                return (
                  <div data-reveal class="rounded-[14px] bg-elevated p-6">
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
                                value={m.group_scores[group] / max()}
                                dots={12}
                                label={`${m.group_scores[group]} / ${max()}`}
                              />
                              <span class="num w-[32px] text-right text-[13px] text-ink">
                                {m.group_scores[group].toFixed(1)}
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
        </div>
      </div>
    </main>
  );
};
