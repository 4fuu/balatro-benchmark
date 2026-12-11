import type { Component } from 'solid-js';
import { createEffect, createMemo, createSignal, For, onSettled, Show } from 'solid-js';
import { COPY, endingLabel, handName, t } from '../lib/i18n';
import { formatCompact, formatDuration, formatInt, totalTokens } from '../lib/format';
import { afterFlush, gsap, panelEnter, reducedMotion, revealOnScroll } from '../lib/motion';
import { navigate, route } from '../lib/router';
import type { RunIndexEntry } from '../lib/types';

type View = 'matrix' | 'list';
type Outcome = 'all' | 'won' | 'lost' | 'unscored';
type MinAnte = 0 | 5 | 8;
type MatrixSort = 'seed' | 'score' | 'won';
type ListSort = 'time' | 'score' | 'ante' | 'hand';

const th = 'px-4 py-3 text-right text-[11.5px] font-normal tracking-[0.06em] whitespace-nowrap text-ink-3';
const thLeft =
  'px-4 py-3 text-left text-[11.5px] font-normal tracking-[0.06em] whitespace-nowrap text-ink-3';
const td = 'px-4 py-4 text-right align-middle text-[13px] whitespace-nowrap';
const MAX_ANTE = 9;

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

  const [view, setView] = createSignal<View>('matrix');
  const [query, setQuery] = createSignal('');
  const [model, setModel] = createSignal<string | null>(null);
  const [modelsOpen, setModelsOpen] = createSignal(false);
  const [modelQuery, setModelQuery] = createSignal('');
  const [outcome, setOutcome] = createSignal<Outcome>('all');
  const [minAnte, setMinAnte] = createSignal<MinAnte>(0);
  const [matrixSort, setMatrixSort] = createSignal<MatrixSort>('seed');
  const [listSort, setListSort] = createSignal<ListSort>('time');

  const modelFilter = createMemo(() => route().query.get('model'));
  const activeModel = createMemo(() => modelFilter() ?? model());
  const modelKeys = createMemo(() => [...props.modelNames.keys()]);

  const visibleModels = createMemo(() => {
    const q = modelQuery().trim().toLowerCase();
    const list = modelKeys().map(key => ({ key, name: props.modelNames.get(key) ?? key }));
    if (!q) return list;
    return list.filter(m => m.name.toLowerCase().includes(q) || m.key.toLowerCase().includes(q));
  });

  const matches = (r: RunIndexEntry): boolean => {
    const m = activeModel();
    if (m && r.model_key !== m) return false;
    const o = outcome();
    if (o === 'won' && !r.won) return false;
    if (o === 'lost' && (r.won || !r.scored)) return false;
    if (o === 'unscored' && r.scored) return false;
    if (r.max_ante < minAnte()) return false;
    const q = query().trim().toLowerCase();
    if (!q) return true;
    const name = props.modelNames.get(r.model_key) ?? r.model_key;
    return (
      r.seed.toLowerCase().includes(q) || name.toLowerCase().includes(q) || r.run_id.toLowerCase().includes(q)
    );
  };

  const filteredRuns = createMemo(() => props.runs.filter(matches));

  const activeFilters = createMemo(() => {
    let n = 0;
    if (query().trim()) n += 1;
    if (activeModel()) n += 1;
    if (outcome() !== 'all') n += 1;
    if (minAnte() > 0) n += 1;
    return n;
  });

  const reset = () => {
    setQuery('');
    setModel(null);
    setModelQuery('');
    setOutcome('all');
    setMinAnte(0);
    if (modelFilter()) navigate('#/runs');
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
      const cells = modelKeys().map(key => ({ key, run: bySeed().get(seed)?.get(key) }));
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

  /** Expand a drawer in place instead of popping it into existence. */
  const revealPanel = (el: HTMLElement) => {
    if (reducedMotion()) return;
    afterFlush(() => {
      gsap.fromTo(
        el,
        { opacity: 0, y: -6 },
        { opacity: 1, y: 0, duration: 0.24, ease: 'power2.out', overwrite: true },
      );
    });
  };

  // The model query parameter is owned by the URL; any other filter change has
  // to redraw the rows too.
  createEffect(
    () => [query(), outcome(), minAnte(), listSort(), matrixSort()],
    () => animateRows(),
  );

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

      <div data-reveal class="dock mt-6 p-3">
        <div class="flex flex-wrap items-center gap-2">
          <label class="relative flex min-w-0 flex-1 items-center sm:flex-none">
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
              value={query()}
              placeholder={t(COPY.runs.search)}
              aria-label={t(COPY.runs.search)}
              onInput={e => setQuery(e.currentTarget.value)}
              class="dock-control w-full pl-8 pr-3 placeholder:text-ink-3 focus:outline-1 focus:outline-cobalt/60 sm:w-[210px]"
            />
          </label>

          <button
            type="button"
            class="dock-control inline-flex items-center gap-2 px-3"
            data-active={modelsOpen() || activeModel() !== null ? 'true' : 'false'}
            aria-expanded={modelsOpen() ? 'true' : 'false'}
            aria-haspopup="dialog"
            onClick={() => setModelsOpen(v => !v)}
          >
            {activeModel() ? (props.modelNames.get(activeModel()!) ?? activeModel()) : t(COPY.runs.allModels)}
            <span
              aria-hidden="true"
              class="text-[9px] text-ink-3 transition-transform duration-200"
              style={{ transform: modelsOpen() ? 'rotate(180deg)' : 'none' }}
            >
              ▾
            </span>
          </button>

          <div class="seg" role="group" aria-label={t(COPY.runs.outcome)}>
            <For each={['all', 'won', 'lost', 'unscored'] as const}>
              {value => (
                <button
                  type="button"
                  data-active={outcome() === value ? 'true' : 'false'}
                  onClick={() => setOutcome(value)}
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

          <div class="seg" role="group" aria-label={t(COPY.runs.minAnte)}>
            <For each={[0, 5, 8] as const}>
              {value => (
                <button
                  type="button"
                  data-active={minAnte() === value ? 'true' : 'false'}
                  onClick={() => setMinAnte(value)}
                >
                  {value === 0 ? t(COPY.runs.anteAll) : value === 5 ? t(COPY.runs.ante5) : t(COPY.runs.ante8)}
                </button>
              )}
            </For>
          </div>

          <div class="seg ml-auto" role="group" aria-label={t(COPY.runs.sort)}>
            <Show
              when={view() === 'matrix'}
              fallback={
                <For each={['time', 'score', 'ante', 'hand'] as const}>
                  {value => (
                    <button
                      type="button"
                      data-active={listSort() === value ? 'true' : 'false'}
                      onClick={() => setListSort(value)}
                    >
                      {value === 'time'
                        ? t(COPY.runs.listSortTime)
                        : value === 'score'
                          ? t(COPY.runs.listSortScore)
                          : value === 'ante'
                            ? t(COPY.runs.listSortAnte)
                            : t(COPY.runs.listSortHand)}
                    </button>
                  )}
                </For>
              }
            >
              <For each={['seed', 'score', 'won'] as const}>
                {value => (
                  <button
                    type="button"
                    data-active={matrixSort() === value ? 'true' : 'false'}
                    onClick={() => setMatrixSort(value)}
                  >
                    {value === 'seed'
                      ? t(COPY.runs.sortSeed)
                      : value === 'score'
                        ? t(COPY.runs.sortScore)
                        : t(COPY.runs.sortWon)}
                  </button>
                )}
              </For>
            </Show>
          </div>
        </div>

        <Show when={modelsOpen()}>
          <div ref={el => revealPanel(el)} class="mt-3 border-t border-[rgba(245,242,235,0.08)] pt-3">
            <div class="flex flex-wrap items-center gap-2">
              <input
                type="search"
                value={modelQuery()}
                placeholder={t(COPY.runs.modelSearch)}
                aria-label={t(COPY.runs.modelSearch)}
                onInput={e => setModelQuery(e.currentTarget.value)}
                class="dock-control w-full px-3 placeholder:text-ink-3 focus:outline-1 focus:outline-cobalt/60 sm:w-[210px]"
              />
              <button
                type="button"
                class="dock-control px-3"
                data-active={activeModel() === null ? 'true' : 'false'}
                onClick={() => {
                  setModel(null);
                  if (modelFilter()) navigate('#/runs');
                  animateRows();
                }}
              >
                {t(COPY.runs.allModels)}
              </button>
            </div>
            <div class="mt-2.5 flex max-h-[168px] flex-wrap gap-2 overflow-y-auto">
              <For
                each={visibleModels()}
                fallback={<span class="px-1 text-[12.5px] text-ink-3">{t(COPY.runs.modelNone)}</span>}
              >
                {m => (
                  <button
                    type="button"
                    class="dock-control px-3"
                    data-active={activeModel() === m.key ? 'true' : 'false'}
                    onClick={() => {
                      setModel(m.key);
                      navigate(`#/runs?model=${m.key}`);
                      animateRows();
                    }}
                  >
                    {m.name}
                  </button>
                )}
              </For>
            </div>
          </div>
        </Show>

        <Show when={activeFilters() > 0}>
          <div class="mt-3 flex items-center gap-3 border-t border-[rgba(245,242,235,0.08)] pt-3">
            <span class="num text-[11.5px] text-ink-3">
              <span class="text-ink-2">{activeFilters()}</span> {t(COPY.runs.active)}
            </span>
            <button type="button" class="dock-control ml-auto px-3" onClick={reset}>
              {t(COPY.runs.reset)}
            </button>
          </div>
        </Show>
      </div>

      <div ref={el => (panel = el)} class="mt-8">
        <Show when={view() === 'matrix'}>
          {/* Wide screens: one row per seed, one column per model. */}
          <div class="lb-scroll hidden md:block">
            <table class="w-full min-w-[920px] border-collapse">
              <thead>
                <tr class="hairline-b">
                  <th class={thLeft}>{t(COPY.runs.seed)}</th>
                  <For each={modelKeys()}>
                    {key => <th class={thLeft}>{props.modelNames.get(key)}</th>}
                  </For>
                </tr>
              </thead>
              <tbody>
                <For each={seedRows()}>
                  {row => (
                    <tr data-row class="hairline-b align-top">
                      <td class="num px-4 py-4 text-[12.5px] text-ink-3">{row.seed}</td>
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

          {/* Narrow screens: one card per seed, models stacked so nothing is cut. */}
          <div class="md:hidden">
            <For each={seedRows()}>
              {row => (
                <section data-row class="hairline-b py-5">
                  <h2 class="num text-[13px] tracking-[0.06em] text-ink-2">{row.seed}</h2>
                  <div class="mt-2">
                    <For each={row.cells}>
                      {cell => (
                        <Show
                          when={cell.run}
                          fallback={
                            <div class="hairline-b flex items-center justify-between py-3 last:border-b-0">
                              <span class="text-[12.5px] text-ink-3">
                                {props.modelNames.get(cell.key) ?? cell.key}
                              </span>
                              <span class="text-[12px] text-ink-3">{t(COPY.runs.noCell)}</span>
                            </div>
                          }
                        >
                          {run => (
                            <SeedCell
                              run={run()}
                              name={props.modelNames.get(cell.key) ?? cell.key}
                              stacked
                            />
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
