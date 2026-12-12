import type { Component } from 'solid-js';
import { createEffect, createMemo, createSignal, For, onSettled, Show } from 'solid-js';
import { FilterGroup, FilterSheet } from '../components/FilterSheet';
import { runsOrigin } from '../lib/data';
import { formatCompact, formatDuration, formatInt, totalTokens } from '../lib/format';
import { COPY, endingLabel, handName, t } from '../lib/i18n';
import { afterFlush, gsap, panelEnter, reducedMotion, revealOnScroll } from '../lib/motion';
import { listParam, writeParam } from '../lib/query';
import { navigate, route, setQuery } from '../lib/router';
import type { RunIndexEntry } from '../lib/types';

type View = 'matrix' | 'list';
type Outcome = 'all' | 'won' | 'lost' | 'unscored';
type MinAnte = 0 | 5 | 8;
type MatrixSort = 'seed' | 'score' | 'won';
type ListSort = 'time' | 'score' | 'ante' | 'hand';

const OUTCOMES: Outcome[] = ['all', 'won', 'lost', 'unscored'];
const MIN_ANTES: MinAnte[] = [0, 5, 8];
const MATRIX_SORTS: MatrixSort[] = ['seed', 'score', 'won'];
const LIST_SORTS: ListSort[] = ['time', 'score', 'ante', 'hand'];

const th = 'px-4 py-3 text-right text-[11.5px] font-normal tracking-[0.06em] whitespace-nowrap text-ink-3';
const thLeft =
  'px-4 py-3 text-left text-[11.5px] font-normal tracking-[0.06em] whitespace-nowrap text-ink-3';
const td = 'px-4 py-4 text-right align-middle text-[13px] whitespace-nowrap';
const MAX_ANTE = 9;

const formatBytes = (n: number): string =>
  n >= 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`;

interface SeedCellProps {
  run: RunIndexEntry;
  name: string;
  stacked?: boolean;
}

const SeedCell: Component<SeedCellProps> = props => (
  <button
    type="button"
    class={[
      'group block w-full cursor-pointer text-left',
      props.stacked ? 'hairline-b py-3.5 last:border-b-0' : '',
    ].join(' ')}
    onClick={() => navigate(`#/run/${props.run.run_id}`)}
  >
    <Show when={props.stacked}>
      <div class="mb-2 truncate text-[12.5px] text-ink-3">{props.name}</div>
    </Show>
    <div class="flex items-center justify-between gap-3">
      <span class="num text-[14px] text-ink transition-colors group-hover:text-cobalt">
        {props.run.score === null ? '—' : props.run.score.toFixed(1)}
      </span>
      <span
        class={[
          'shrink-0 rounded-full px-1.5 py-[2px] text-[10px] leading-none tracking-[0.04em]',
          props.run.won
            ? 'bg-gold/12 text-gold'
            : props.run.scored
              ? 'bg-[rgba(245,242,235,0.06)] text-ink-3'
              : 'text-ink-3',
        ].join(' ')}
      >
        {props.run.scored ? endingLabel('', props.run.won) : t(COPY.badge.unscored)}
      </span>
    </div>
    <div class="mt-2.5 flex items-center gap-[3px]">
      <For each={Array.from({ length: MAX_ANTE }, (_, i) => i)}>
        {i => (
          <span
            class="block h-[4px] w-[10px] rounded-full"
            style={{
              'background-color':
                i < props.run.max_ante ? 'var(--color-cobalt)' : 'rgba(245, 242, 235, 0.1)',
            }}
          />
        )}
      </For>
      <span class="num ml-2 text-[11px] text-ink-3">
        {props.run.max_ante}/{MAX_ANTE}
      </span>
    </div>
    <div class="mt-2.5 text-[11.5px] text-ink-3">
      <span class="num text-ink-2">{formatInt(props.run.best_hand)}</span>
      <span class="ml-1.5">{handName(props.run.best_hand_type)}</span>
    </div>
  </button>
);

interface Props {
  runs: RunIndexEntry[];
  modelNames: Map<string, string>;
  seeds: string[];
}

export const RunsPage: Component<Props> = props => {
  let root: HTMLElement | undefined;
  let panel: HTMLDivElement | undefined;

  onSettled(() => {
    const cleanups: Array<() => void> = [];
    if (root) cleanups.push(revealOnScroll(root));
    return () => cleanups.forEach(fn => fn());
  });

  const [filtersOpen, setFiltersOpen] = createSignal(false);
  const [modelQuery, setModelQuery] = createSignal('');

  // Every filter lives in the URL, so a filtered view is a link.
  const query = createMemo(() => route().query);
  const view = createMemo<View>(() => (query().get('view') === 'list' ? 'list' : 'matrix'));
  const search = createMemo(() => query().get('q') ?? '');
  const models = createMemo(() => listParam(query(), 'm'));
  const outcome = createMemo<Outcome>(() => {
    const value = query().get('o');
    return OUTCOMES.includes(value as Outcome) ? (value as Outcome) : 'all';
  });
  const minAnte = createMemo<MinAnte>(() => {
    const value = Number(query().get('ante'));
    return MIN_ANTES.includes(value as MinAnte) ? (value as MinAnte) : 0;
  });
  const matrixSort = createMemo<MatrixSort>(() => {
    const value = query().get('sort');
    return MATRIX_SORTS.includes(value as MatrixSort) ? (value as MatrixSort) : 'seed';
  });
  const listSort = createMemo<ListSort>(() => {
    const value = query().get('sort');
    return LIST_SORTS.includes(value as ListSort) ? (value as ListSort) : 'time';
  });

  const update = (mutate: (params: URLSearchParams) => void) => setQuery(mutate, { replace: true });
  const setView = (next: View) => update(params => writeParam(params, 'view', next === 'matrix' ? null : next));

  const modelKeys = createMemo(() => [...props.modelNames.keys()]);
  /** Matrix columns follow the model filter, so a board of 20 models narrows to the chosen few. */
  const columnKeys = createMemo(() => {
    const chosen = models();
    return chosen.length > 0 ? modelKeys().filter(key => chosen.includes(key)) : modelKeys();
  });

  const visibleModels = createMemo(() => {
    const q = modelQuery().trim().toLowerCase();
    const list = modelKeys().map(key => ({ key, name: props.modelNames.get(key) ?? key }));
    if (!q) return list;
    return list.filter(m => m.name.toLowerCase().includes(q) || m.key.toLowerCase().includes(q));
  });

  const matches = (r: RunIndexEntry): boolean => {
    const chosen = models();
    if (chosen.length > 0 && !chosen.includes(r.model_key)) return false;
    const o = outcome();
    if (o === 'won' && !r.won) return false;
    if (o === 'lost' && (r.won || !r.scored)) return false;
    if (o === 'unscored' && r.scored) return false;
    if (r.max_ante < minAnte()) return false;
    const q = search().trim().toLowerCase();
    if (!q) return true;
    const name = props.modelNames.get(r.model_key) ?? r.model_key;
    return (
      r.seed.toLowerCase().includes(q) || name.toLowerCase().includes(q) || r.run_id.toLowerCase().includes(q)
    );
  };

  const filteredRuns = createMemo(() => props.runs.filter(matches));

  const activeFilters = createMemo(() => {
    let n = models().length;
    if (search().trim()) n += 1;
    if (outcome() !== 'all') n += 1;
    if (minAnte() > 0) n += 1;
    return n;
  });

  const reset = () => {
    setModelQuery('');
    update(params => {
      for (const key of ['q', 'm', 'o', 'ante']) params.delete(key);
    });
    animateRows();
  };

  const bySeed = createMemo(() => {
    const map = new Map<string, Map<string, RunIndexEntry>>();
    for (const r of filteredRuns()) {
      const row = map.get(r.seed) ?? new Map<string, RunIndexEntry>();
      row.set(r.model_key, r);
      map.set(r.seed, row);
    }
    return map;
  });

  const seedRows = createMemo(() => {
    const rows = props.seeds.map(seed => {
      const cells = columnKeys().map(key => ({ key, run: bySeed().get(seed)?.get(key) }));
      const present = cells.flatMap(c => (c.run ? [c.run] : []));
      const best = present.reduce((n, r) => Math.max(n, r.score ?? -1), -1);
      const wins = present.filter(r => r.won).length;
      return { seed, cells, best, wins };
    });

    const sort = matrixSort();
    if (sort === 'seed') return rows;
    return [...rows].sort((a, b) => {
      if (sort === 'won') return b.wins - a.wins || b.best - a.best;
      return b.best - a.best || b.wins - a.wins;
    });
  });

  const rows = createMemo(() => {
    const key = listSort();
    return [...filteredRuns()].sort((a, b) => {
      if (key === 'time') return a.run_id < b.run_id ? 1 : -1;
      if (key === 'score') return (b.score ?? -1) - (a.score ?? -1);
      if (key === 'ante') return b.max_ante - a.max_ante || (b.score ?? -1) - (a.score ?? -1);
      return b.best_hand - a.best_hand;
    });
  });

  const switchView = (next: View) => {
    if (view() === next) return;
    setView(next);
    afterFlush(() => {
      if (panel) panelEnter(panel);
    });
  };

  const animateRows = () => {
    afterFlush(() => {
      const el = panel;
      if (!el) return;
      const targets = gsap.utils.toArray<HTMLElement>('[data-row]', el);
      if (targets.length === 0) return;
      if (reducedMotion()) {
        gsap.set(targets, { opacity: 1, y: 0 });
        return;
      }
      gsap.fromTo(
        targets,
        { opacity: 0, y: 8 },
        { opacity: 1, y: 0, duration: 0.28, ease: 'power2.out', stagger: 0.02, overwrite: true },
      );
    });
  };

  // Any filter change redraws the rows.
  createEffect(
    () => [search(), models().join(','), outcome(), minAnte(), listSort(), matrixSort()],
    () => animateRows(),
  );

  const toggleModel = (key: string) => {
    const next = models().includes(key) ? models().filter(item => item !== key) : [...models(), key];
    update(params => writeParam(params, 'm', next));
  };

  const sortButton = (value: MatrixSort | ListSort, label: string) => (
    <button
      type="button"
      data-active={(view() === 'matrix' ? matrixSort() : listSort()) === value ? 'true' : 'false'}
      onClick={() => update(params => writeParam(params, 'sort', value === 'seed' || value === 'time' ? null : value))}
    >
      {label}
    </button>
  );

  const origin = () => runsOrigin();

  return (
    <main ref={el => (root = el)} class="shell relative z-10 pt-[96px] pb-8">
      <header class="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 data-reveal class="display text-[28px] text-ink sm:text-[34px]">
            {t(COPY.runs.title)}
          </h1>
          <p data-reveal class="num mt-2 text-[12px] text-ink-3">
            <Show
              when={view() === 'matrix'}
              fallback={
                <>
                  <span class="text-ink-2">{rows().length}</span> {t(COPY.runs.count)}
                </>
              }
            >
              <span class="text-ink-2">{seedRows().length}</span> {t(COPY.meta.seeds)}
              <span class="mx-2 opacity-40">·</span>
              <span class="text-ink-2">{filteredRuns().length}</span> {t(COPY.runs.count)}
            </Show>
            <Show when={origin()}>
              {o => (
                <span class="ml-2 opacity-60">
                  · {t(COPY.runs.loadedFrom)}{' '}
                  {o().source === 'files'
                    ? t(COPY.runs.fromFiles)
                    : `${t(COPY.runs.fromBundle)} ${formatBytes(o().bytes)}`}
                </span>
              )}
            </Show>
          </p>
        </div>

        <div data-reveal class="seg" role="tablist">
          <button
            type="button"
            role="tab"
            data-active={view() === 'matrix' ? 'true' : 'false'}
            onClick={() => switchView('matrix')}
          >
            {t(COPY.runs.matrix)}
          </button>
          <button
            type="button"
            role="tab"
            data-active={view() === 'list' ? 'true' : 'false'}
            onClick={() => switchView('list')}
          >
            {t(COPY.runs.list)}
          </button>
        </div>
      </header>

      {/* One row of controls instead of four wrapped rows. */}
      <div data-reveal class="mt-6 flex flex-wrap items-center gap-2">
        <label class="relative flex min-w-[150px] flex-1 items-center sm:flex-none">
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
            placeholder={t(COPY.runs.search)}
            aria-label={t(COPY.runs.search)}
            onInput={e => {
              const value = e.currentTarget.value;
              update(params => writeParam(params, 'q', value));
            }}
            class="dock-control w-full pl-8 pr-3 placeholder:text-ink-3 focus:outline-1 focus:outline-cobalt/60 sm:w-[210px]"
          />
        </label>

        <button
          type="button"
          class="dock-control inline-flex items-center gap-2 px-3"
          data-active={filtersOpen() || activeFilters() > 0 ? 'true' : 'false'}
          aria-expanded={filtersOpen() ? 'true' : 'false'}
          aria-haspopup="dialog"
          onClick={() => setFiltersOpen(v => !v)}
        >
          {t(COPY.board.filters)}
          <Show when={activeFilters() > 0}>
            <span class="num text-[10.5px] text-cobalt">{activeFilters()}</span>
          </Show>
        </button>

        <div class="seg w-full overflow-x-auto sm:ml-auto sm:w-auto" role="group" aria-label={t(COPY.runs.sort)}>
          <Show
            when={view() === 'matrix'}
            fallback={
              <>
                {sortButton('time', t(COPY.runs.listSortTime))}
                {sortButton('score', t(COPY.runs.listSortScore))}
                {sortButton('ante', t(COPY.runs.listSortAnte))}
                {sortButton('hand', t(COPY.runs.listSortHand))}
              </>
            }
          >
            {sortButton('seed', t(COPY.runs.sortSeed))}
            {sortButton('score', t(COPY.runs.sortScore))}
            {sortButton('won', t(COPY.runs.sortWon))}
          </Show>
        </div>
      </div>

      <Show when={activeFilters() > 0}>
        <div class="mt-3 flex flex-wrap items-center gap-2">
          <For each={models()}>
            {key => (
              <button type="button" class="pill" data-active="true" onClick={() => toggleModel(key)}>
                {props.modelNames.get(key) ?? key} ✕
              </button>
            )}
          </For>
          <Show when={outcome() !== 'all'}>
            <button
              type="button"
              class="pill"
              data-active="true"
              onClick={() => update(params => writeParam(params, 'o', null))}
            >
              {t(COPY.runs.outcome)}: {outcome() === 'won' ? t(COPY.runs.won) : outcome() === 'lost' ? t(COPY.runs.lost) : t(COPY.runs.unscored)} ✕
            </button>
          </Show>
          <Show when={minAnte() > 0}>
            <button
              type="button"
              class="pill"
              data-active="true"
              onClick={() => update(params => writeParam(params, 'ante', null))}
            >
              {minAnte() === 5 ? t(COPY.runs.ante5) : t(COPY.runs.ante8)} ✕
            </button>
          </Show>
          <button type="button" class="pill" onClick={reset}>
            {t(COPY.runs.reset)}
          </button>
        </div>
      </Show>

      <FilterSheet open={filtersOpen()} onClose={() => setFiltersOpen(false)} title={t(COPY.board.filters)}>
        <FilterGroup label={t(COPY.runs.outcome)}>
          <div class="seg" role="group" aria-label={t(COPY.runs.outcome)}>
            <For each={OUTCOMES}>
              {value => (
                <button
                  type="button"
                  data-active={outcome() === value ? 'true' : 'false'}
                  onClick={() => update(params => writeParam(params, 'o', value === 'all' ? null : value))}
                >
                  {value === 'all'
                    ? t(COPY.runs.all)
                    : value === 'won'
                      ? t(COPY.runs.won)
                      : value === 'lost'
                        ? t(COPY.runs.lost)
                        : t(COPY.runs.unscored)}
                </button>
              )}
            </For>
          </div>
        </FilterGroup>

        <FilterGroup label={t(COPY.runs.minAnte)}>
          <div class="seg" role="group" aria-label={t(COPY.runs.minAnte)}>
            <For each={MIN_ANTES}>
              {value => (
                <button
                  type="button"
                  data-active={minAnte() === value ? 'true' : 'false'}
                  onClick={() => update(params => writeParam(params, 'ante', value === 0 ? null : String(value)))}
                >
                  {value === 0 ? t(COPY.runs.anteAll) : value === 5 ? t(COPY.runs.ante5) : t(COPY.runs.ante8)}
                </button>
              )}
            </For>
          </div>
        </FilterGroup>

        <FilterGroup label={t(COPY.runs.models)}>
          <input
            type="search"
            value={modelQuery()}
            placeholder={t(COPY.runs.modelSearch)}
            aria-label={t(COPY.runs.modelSearch)}
            onInput={e => setModelQuery(e.currentTarget.value)}
            class="dock-control w-full px-3 placeholder:text-ink-3 focus:outline-1 focus:outline-cobalt/60"
          />
          <div class="mt-2.5 flex max-h-[220px] flex-wrap gap-2 overflow-y-auto">
            <button
              type="button"
              class="dock-control px-3"
              data-active={models().length === 0 ? 'true' : 'false'}
              onClick={() => update(params => writeParam(params, 'm', null))}
            >
              {t(COPY.runs.allModels)}
            </button>
            <For
              each={visibleModels()}
              fallback={<span class="px-1 text-[12.5px] text-ink-3">{t(COPY.runs.modelNone)}</span>}
            >
              {m => (
                <button
                  type="button"
                  class="dock-control px-3"
                  data-active={models().includes(m.key) ? 'true' : 'false'}
                  onClick={() => toggleModel(m.key)}
                >
                  {m.name}
                </button>
              )}
            </For>
          </div>
        </FilterGroup>
      </FilterSheet>

      <div ref={el => (panel = el)} class="mt-8">
        <Show when={view() === 'matrix'}>
          {/* Wide screens: one row per seed, one column per model. */}
          <div class="lb-scroll hidden md:block">
            <table class="w-full min-w-[920px] border-collapse">
              <thead>
                <tr class="hairline-b">
                  <th class={`${thLeft} sticky-col`}>{t(COPY.runs.seed)}</th>
                  <For each={columnKeys()}>
                    {key => <th class={thLeft}>{props.modelNames.get(key)}</th>}
                  </For>
                </tr>
              </thead>
              <tbody>
                <For each={seedRows()}>
                  {row => (
                    <tr data-row class="hairline-b align-top">
                      <td class="num sticky-col px-4 py-4 text-[12.5px] text-ink-3">{row.seed}</td>
                      <For each={row.cells}>
                        {cell => (
                          <td class="px-4 py-4">
                            <Show
                              when={cell.run}
                              fallback={<span class="text-[12.5px] text-ink-3">{t(COPY.runs.noCell)}</span>}
                            >
                              {run => <SeedCell run={run()} name={props.modelNames.get(cell.key) ?? cell.key} />}
                            </Show>
                          </td>
                        )}
                      </For>
                    </tr>
                  )}
                </For>
              </tbody>
            </table>
          </div>

          {/* Narrow screens: one model per line under a seed row that stays
              pinned while its runs scroll past. */}
          <div class="seed-stack md:hidden">
            <For each={seedRows()}>
              {row => (
                <section data-row class="seed-group">
                  <h2 class="seed-head num flex items-baseline justify-between gap-3 px-1 py-2.5 text-[13px] tracking-[0.06em] text-ink-2">
                    <span>{row.seed}</span>
                    <span class="text-[11px] tracking-normal text-ink-3">
                      {row.wins > 0 ? `${row.wins} ${t(COPY.badge.win)}` : ''}
                    </span>
                  </h2>
                  <div class="hairline-b">
                    <For each={row.cells}>
                      {cell => (
                        <Show
                          when={cell.run}
                          fallback={
                            <div class="flex items-center justify-between px-1 py-2.5 text-[12.5px] text-ink-3">
                              <span class="truncate">{props.modelNames.get(cell.key) ?? cell.key}</span>
                              <span class="text-[12px]">{t(COPY.runs.noCell)}</span>
                            </div>
                          }
                        >
                          {run => (
                            <button
                              type="button"
                              class="flex w-full cursor-pointer items-center gap-3 px-1 py-2.5 text-left"
                              onClick={() => navigate(`#/run/${run().run_id}`)}
                            >
                              <span class="w-[38%] shrink-0 truncate text-[12.5px] text-ink-2">
                                {props.modelNames.get(cell.key) ?? cell.key}
                              </span>
                              <span class="num w-[46px] shrink-0 text-right text-[13.5px] text-ink">
                                {run().score === null ? '—' : run().score!.toFixed(1)}
                              </span>
                              <span class="flex shrink-0 items-center gap-[2px]">
                                <For each={Array.from({ length: MAX_ANTE }, (_, i) => i)}>
                                  {i => (
                                    <span
                                      class="block h-[4px] w-[7px] rounded-full"
                                      style={{
                                        'background-color':
                                          i < run().max_ante ? 'var(--color-cobalt)' : 'rgba(245, 242, 235, 0.1)',
                                      }}
                                    />
                                  )}
                                </For>
                              </span>
                              <span
                                class={[
                                  'ml-auto shrink-0 rounded-full px-1.5 py-[2px] text-[10px] leading-none tracking-[0.04em]',
                                  run().won ? 'bg-gold/12 text-gold' : 'text-ink-3',
                                ].join(' ')}
                              >
                                {run().scored ? endingLabel('', run().won) : t(COPY.badge.unscored)}
                              </span>
                            </button>
                          )}
                        </Show>
                      )}
                    </For>
                  </div>
                </section>
              )}
            </For>
          </div>
        </Show>

        <Show when={view() === 'list'}>
          <div class="md:hidden">
            <For
              each={rows()}
              fallback={<p class="py-10 text-center text-[13px] text-ink-3">{t(COPY.runs.empty)}</p>}
            >
              {r => (
                <button
                  type="button"
                  data-row
                  class="hairline-b block w-full cursor-pointer py-4 text-left"
                  onClick={() => navigate(`#/run/${r.run_id}`)}
                >
                  <div class="flex items-start justify-between gap-3">
                    <span class="text-[13.5px] text-ink">
                      {props.modelNames.get(r.model_key) ?? r.model_key}
                    </span>
                    <span
                      class={[
                        'shrink-0 rounded-full px-1.5 py-[2px] text-[10px] leading-none tracking-[0.04em]',
                        r.won ? 'bg-gold/12 text-gold' : 'text-ink-3',
                      ].join(' ')}
                    >
                      {r.scored ? endingLabel('', r.won) : t(COPY.badge.unscored)}
                    </span>
                  </div>
                  <div class="num mt-1.5 text-[10.5px] text-ink-3">{r.run_id}</div>
                  <div class="mt-3 flex items-center gap-4">
                    <span class="num text-[15px] text-ink">
                      {r.score === null ? '—' : r.score.toFixed(1)}
                    </span>
                    <span class="flex items-center gap-[3px]">
                      <For each={Array.from({ length: MAX_ANTE }, (_, i) => i)}>
                        {i => (
                          <span
                            class="block h-[4px] w-[7px] rounded-full"
                            style={{
                              'background-color':
                                i < r.max_ante ? 'var(--color-cobalt)' : 'rgba(245, 242, 235, 0.1)',
                            }}
                          />
                        )}
                      </For>
                    </span>
                    <span class="num text-[11.5px] text-ink-3">
                      {formatInt(r.best_hand)} {handName(r.best_hand_type)}
                    </span>
                  </div>
                </button>
              )}
            </For>
          </div>

          <div class="lb-scroll hidden md:block">
            <table class="w-full min-w-[1000px] border-collapse">
              <thead>
                <tr class="hairline-b">
                  <th class={thLeft}>{t(COPY.columns.model)}</th>
                  <th class={thLeft}>{t(COPY.runs.seed)}</th>
                  <th class={thLeft}>{t(COPY.run.ending)}</th>
                  <th class={th}>{t(COPY.columns.score)}</th>
                  <th class={th}>{t(COPY.columns.maxAnte)}</th>
                  <th class={th}>{t(COPY.columns.bestHand)}</th>
                  <th class={th}>{t(COPY.columns.tokens)}</th>
                  <th class={th}>{t(COPY.run.duration)}</th>
                </tr>
              </thead>
              <tbody>
                <For
                  each={rows()}
                  fallback={
                    <tr>
                      <td colspan={8} class="px-4 py-12 text-center text-[13px] text-ink-3">
                        {t(COPY.runs.empty)}
                      </td>
                    </tr>
                  }
                >
                  {r => (
                    <tr
                      data-row
                      class="hairline-b cursor-pointer transition-colors hover:bg-[rgba(245,242,235,0.035)]"
                      onClick={() => navigate(`#/run/${r.run_id}`)}
                    >
                      <td class="px-4 py-4 align-middle">
                        <div class="text-[13.5px] text-ink">{props.modelNames.get(r.model_key) ?? r.model_key}</div>
                        <div class="num mt-1 text-[10.5px] text-ink-3">{r.run_id}</div>
                      </td>
                      <td class="num px-4 py-4 align-middle text-[12.5px] text-ink-2">{r.seed}</td>
                      <td class="px-4 py-4 align-middle">
                        <span
                          class={[
                            'rounded-full px-1.5 py-[2px] text-[10px] leading-none tracking-[0.04em]',
                            r.won ? 'bg-gold/12 text-gold' : 'text-ink-3',
                          ].join(' ')}
                        >
                          {r.scored ? endingLabel('', r.won) : t(COPY.badge.unscored)}
                        </span>
                      </td>
                      <td class={td}>
                        <span class="num text-ink">{r.score === null ? '—' : r.score.toFixed(1)}</span>
                      </td>
                      <td class={td}>
                        <div class="flex items-center justify-end gap-[3px]">
                          <For each={Array.from({ length: MAX_ANTE }, (_, i) => i)}>
                            {i => (
                              <span
                                class="block h-[4px] w-[7px] rounded-full"
                                style={{
                                  'background-color':
                                    i < r.max_ante ? 'var(--color-cobalt)' : 'rgba(245, 242, 235, 0.1)',
                                }}
                              />
                            )}
                          </For>
                          <span class="num ml-2 w-[16px] text-ink-2">{r.max_ante}</span>
                        </div>
                      </td>
                      <td class={td}>
                        <span class="num text-ink-2">{formatInt(r.best_hand)}</span>
                        <span class="ml-2 text-[11.5px] text-ink-3">{handName(r.best_hand_type)}</span>
                      </td>
                      <td class={td}>
                        <span class="num text-ink-2">{formatCompact(totalTokens(r.usage))}</span>
                      </td>
                      <td class={td}>
                        <span class="num text-ink-3">{formatDuration(r.wall_time_seconds)}</span>
                      </td>
                    </tr>
                  )}
                </For>
              </tbody>
            </table>
          </div>
        </Show>
      </div>
    </main>
  );
};
