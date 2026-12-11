import type { Component } from 'solid-js';
import { createMemo, createSignal, For, onSettled, Show } from 'solid-js';
import { COPY, endingLabel, handName, t } from '../lib/i18n';
import { formatCompact, formatDuration, formatInt } from '../lib/format';
import { afterFlush, gsap, panelEnter, reducedMotion, revealOnScroll } from '../lib/motion';
import { navigate, route } from '../lib/router';
import type { RunIndexEntry } from '../lib/types';

type View = 'matrix' | 'list';
type Filter = 'all' | 'won' | 'scored';
type SortKey = 'time' | 'score' | 'ante' | 'hand';

const th = 'px-4 py-3 text-right text-[11.5px] font-normal tracking-[0.06em] whitespace-nowrap text-ink-3';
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
  const [model, setModel] = createSignal<string | null>(null);
  const [filter, setFilter] = createSignal<Filter>('all');
  const [sort, setSort] = createSignal<SortKey>('time');

  const modelFilter = createMemo(() => route().query.get('model'));
  const activeModel = createMemo(() => modelFilter() ?? model());
  const modelKeys = createMemo(() => [...props.modelNames.keys()]);

  const bySeed = createMemo(() => {
    const map = new Map<string, Map<string, RunIndexEntry>>();
    for (const r of props.runs) {
      const row = map.get(r.seed) ?? new Map<string, RunIndexEntry>();
      row.set(r.model_key, r);
      map.set(r.seed, row);
    }
    return map;
  });

  const seedRows = createMemo(() =>
    props.seeds.map(seed => ({
      seed,
      cells: modelKeys().map(key => ({ key, run: bySeed().get(seed)?.get(key) })),
    })),
  );

  const rows = createMemo(() => {
    const m = activeModel();
    const f = filter();
    const filtered = props.runs.filter(r => {
      if (m && r.model_key !== m) return false;
      if (f === 'won') return r.won;
      if (f === 'scored') return r.scored;
      return true;
    });
    const key = sort();
    return [...filtered].sort((a, b) => {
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
              <span class="text-ink-2">{props.seeds.length}</span> {t(COPY.meta.seeds)}
              <span class="mx-2 opacity-40">·</span>
              <span class="text-ink-2">{props.runs.length}</span> {t(COPY.runs.count)}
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

      <div ref={el => (panel = el)} class="mt-8">
        <Show when={view() === 'matrix'}>
          {/* Wide screens: one row per seed, one column per model. */}
          <div class="lb-scroll hidden md:block">
            <table class="w-full min-w-[920px] border-collapse">
              <thead>
                <tr class="hairline-b">
                  <th class="px-4 py-3 text-left text-[11.5px] font-normal tracking-[0.06em] text-ink-3">
                    {t(COPY.runs.seed)}
                  </th>
                  <For each={modelKeys()}>
                    {key => (
                      <th class="px-4 py-3 text-left text-[11.5px] font-normal tracking-[0.06em] text-ink-3">
                        {props.modelNames.get(key)}
                      </th>
                    )}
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
          <div class="flex flex-wrap items-center gap-2">
            <button
              type="button"
              class="pill"
              data-active={activeModel() === null ? 'true' : 'false'}
              onClick={() => {
                setModel(null);
                if (modelFilter()) navigate('#/runs');
                animateRows();
              }}
            >
              {t(COPY.runs.allModels)}
            </button>
            <For each={modelKeys()}>
              {key => (
                <button
                  type="button"
                  class="pill"
                  data-active={activeModel() === key ? 'true' : 'false'}
                  onClick={() => {
                    setModel(key);
                    navigate(`#/runs?model=${key}`);
                    animateRows();
                  }}
                >
                  {props.modelNames.get(key)}
                </button>
              )}
            </For>

            <span class="mx-1 h-4 w-px bg-[rgba(245,242,235,0.08)]" />

            <button
              type="button"
              class="pill"
              data-active={filter() === 'all' ? 'true' : 'false'}
              onClick={() => {
                setFilter('all');
                animateRows();
              }}
            >
              {t(COPY.runs.all)}
            </button>
            <button
              type="button"
              class="pill"
              data-active={filter() === 'won' ? 'true' : 'false'}
              onClick={() => {
                setFilter('won');
                animateRows();
              }}
            >
              {t(COPY.runs.won)}
            </button>
            <button
              type="button"
              class="pill"
              data-active={filter() === 'scored' ? 'true' : 'false'}
              onClick={() => {
                setFilter('scored');
                animateRows();
              }}
            >
              {t(COPY.runs.scored)}
            </button>

            <div class="seg ml-auto">
              <button
                type="button"
                data-active={sort() === 'time' ? 'true' : 'false'}
                onClick={() => {
                  setSort('time');
                  animateRows();
                }}
              >
                {t(COPY.runs.sortTime)}
              </button>
              <button
                type="button"
                data-active={sort() === 'score' ? 'true' : 'false'}
                onClick={() => {
                  setSort('score');
                  animateRows();
                }}
              >
                {t(COPY.runs.sortScore)}
              </button>
              <button
                type="button"
                data-active={sort() === 'ante' ? 'true' : 'false'}
                onClick={() => {
                  setSort('ante');
                  animateRows();
                }}
              >
                {t(COPY.runs.sortAnte)}
              </button>
              <button
                type="button"
                data-active={sort() === 'hand' ? 'true' : 'false'}
                onClick={() => {
                  setSort('hand');
                  animateRows();
                }}
              >
                {t(COPY.runs.sortHand)}
              </button>
            </div>
          </div>

          <div class="mt-5 md:hidden">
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

          <div class="lb-scroll mt-5 hidden md:block">
            <table class="w-full min-w-[1000px] border-collapse">
              <thead>
                <tr class="hairline-b">
                  <th class="px-4 py-3 text-left text-[11.5px] font-normal tracking-[0.06em] text-ink-3">
                    {t(COPY.columns.model)}
                  </th>
                  <th class="px-4 py-3 text-left text-[11.5px] font-normal tracking-[0.06em] text-ink-3">
                    {t(COPY.runs.seed)}
                  </th>
                  <th class="px-4 py-3 text-left text-[11.5px] font-normal tracking-[0.06em] text-ink-3">
                    {t(COPY.run.ending)}
                  </th>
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
                        <span class="num text-ink-2">{formatCompact(r.output)}</span>
                        <span class="mx-1.5 text-ink-3">/</span>
                        <span class="num text-ink-3">{formatCompact(r.reasoning)}</span>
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
