import type { Component } from 'solid-js';
import { createEffect, createMemo, createSignal, For, onSettled, Show } from 'solid-js';
import { FilterGroup, FilterSheet } from '../components/FilterSheet';
import { manifestSeeds, runsOrigin } from '../lib/data';
import { formatCompact, formatDuration, formatInt, totalTokens } from '../lib/format';
import { COPY, endingLabel, handName, locale, t } from '../lib/i18n';
import { afterFlush, gsap, panelEnter, reducedMotion, revealOnScroll } from '../lib/motion';
import { listParam, writeParam } from '../lib/query';
import { navigate, route, setQuery, withBatch } from '../lib/router';
import { v2Stages } from '../lib/scoring';
import type { Manifest, RunIndexEntry } from '../lib/types';

type View = 'matrix' | 'list';
type Outcome = 'all' | 'won' | 'lost' | 'unscored';
type MinAnte = 0 | 5 | 8;
type MatrixSort = 'seed' | 'score' | 'won';
type ListSort = 'panel' | 'time' | 'score' | 'ante' | 'hand';

const OUTCOMES: Outcome[] = ['all', 'won', 'lost', 'unscored'];
const MIN_ANTES: MinAnte[] = [0, 5, 8];
const MATRIX_SORTS: MatrixSort[] = ['seed', 'score', 'won'];
const LIST_SORTS: ListSort[] = ['panel', 'time', 'score', 'ante', 'hand'];

/** Copy specific to the runs page, so v2 wording does not leak into other pages. */
const RC = {
  matrixV2: { zh: '序列矩阵', en: 'Sequence matrix' },
  panelOrder: { zh: '对局顺序', en: 'Play order' },
  sequence: { zh: '序列', en: 'Sequence' },
  position: { zh: '序列 / 局', en: 'Seq / game' },
  positionSeed: { zh: '序列 / 局 · 种子', en: 'Seq / game · seed' },
  stages: { zh: '已完成阶段', en: 'Stages cleared' },
  notCleared: { zh: '未通关', en: 'Not cleared' },
};

const sequenceLabel = (n: number): string => (locale() === 'zh' ? `序列 ${n}` : `Sequence ${n}`);
const gameLabel = (n: number): string =>
  locale() === 'zh' ? `第 ${String(n).padStart(2, '0')} 局` : `Game ${String(n).padStart(2, '0')}`;
const positionCode = (sequence: number, game: number): string =>
  `S${sequence} · ${String(game).padStart(2, '0')}`;
const positionLabel = (sequence: number, game: number): string =>
  `${sequenceLabel(sequence)} · ${gameLabel(game)}`;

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
  stages: number;
  stageMax: number;
  outcome: string;
  progressLabel: string;
  stacked?: boolean;
}

const SeedCell: Component<SeedCellProps> = props => (
  <button
    type="button"
    class={[
      'group block w-full cursor-pointer text-left',
      props.stacked ? 'hairline-b py-3.5 last:border-b-0' : '',
    ].join(' ')}
    onClick={() => navigate(withBatch(`#/run/${props.run.run_id}`))}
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
        {props.outcome}
      </span>
    </div>
    <div class="mt-2.5 flex items-center gap-[3px]" title={props.progressLabel}>
      <For each={Array.from({ length: props.stageMax }, (_, i) => i)}>
        {i => (
          <span
            class="block h-[4px] w-[10px] rounded-full"
            style={{
              'background-color':
                i < props.stages ? 'var(--color-cobalt)' : 'rgba(245, 242, 235, 0.1)',
            }}
          />
        )}
      </For>
      <span class="num ml-2 text-[11px] text-ink-3">
        {props.stages}/{props.stageMax}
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
  manifest: Manifest;
}

interface PanelSeed {
  seed: string;
  sequence: number | null;
  game: number | null;
  panel: number;
}

interface PanelGroup {
  sequence: number | null;
  seeds: PanelSeed[];
}

interface MatrixRow extends PanelSeed {
  cells: Array<{ key: string; run?: RunIndexEntry }>;
  best: number;
  wins: number;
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

  const isV2 = createMemo(() => props.manifest.standard === 'v2');

  /** V2 progress is completed stages, not the Ante a run died in. */
  const stagesOf = (run: RunIndexEntry): number =>
    isV2() ? v2Stages(run.max_ante, run.won) : run.max_ante;
  const stageMax = (): number => (isV2() ? 8 : MAX_ANTE);
  const runOutcome = (run: RunIndexEntry): string => {
    if (!run.scored) return t(COPY.badge.unscored);
    if (run.won) return endingLabel('', true);
    return isV2() ? t(RC.notCleared) : endingLabel('', false);
  };
  const outcomeFilterLabel = (value: Outcome): string => {
    if (value === 'all') return t(COPY.runs.all);
    if (value === 'won') return t(COPY.runs.won);
    if (value === 'lost') return t(isV2() ? RC.notCleared : COPY.runs.lost);
    return t(COPY.runs.unscored);
  };

  /**
   * V2 keeps the five sequences intact: each group is 20 games in the order
   * they were played. V1 keeps its single flat seed panel.
   */
  const panelGroups = createMemo<PanelGroup[]>(() => {
    if (isV2()) {
      const sequences = (props.manifest.sequences ?? [])
        .filter((sequence): sequence is string[] => Array.isArray(sequence))
        .map(sequence => sequence.filter((seed): seed is string => typeof seed === 'string'));
      if (sequences.length > 0) {
        let panelIndex = 0;
        return sequences.map((seeds, sequenceIndex) => ({
          sequence: sequenceIndex + 1,
          seeds: seeds.map((seed, gameIndex) => ({
            seed,
            sequence: sequenceIndex + 1,
            game: gameIndex + 1,
            panel: ++panelIndex,
          })),
        }));
      }
    }
    return [
      {
        sequence: null,
        seeds: manifestSeeds(props.manifest).map((seed, index) => ({
          seed,
          sequence: null,
          game: null,
          panel: index + 1,
        })),
      },
    ];
  });

  const seedMeta = createMemo(() => {
    const map = new Map<string, PanelSeed>();
    for (const group of panelGroups()) {
      for (const seed of group.seeds) {
        if (!map.has(seed.seed)) map.set(seed.seed, seed);
      }
    }
    return map;
  });

  const maxSequence = createMemo(
    () => panelGroups().filter(group => group.sequence !== null).length,
  );
  const sequenceOptions = createMemo(() =>
    Array.from({ length: maxSequence() + 1 }, (_, index) => index),
  );
  const batchId = createMemo(() => props.manifest.batches?.[0]?.id ?? '');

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
  const sequenceFilter = createMemo(() => {
    const value = Number(query().get('seq'));
    return Number.isInteger(value) && value >= 1 && value <= maxSequence() ? value : 0;
  });
  const matrixSort = createMemo<MatrixSort>(() => {
    const value = query().get('sort');
    return MATRIX_SORTS.includes(value as MatrixSort) ? (value as MatrixSort) : 'seed';
  });
  const listSort = createMemo<ListSort>(() => {
    const value = query().get('sort');
    const fallback: ListSort = isV2() ? 'panel' : 'time';
    if (!LIST_SORTS.includes(value as ListSort)) return fallback;
    if (isV2() && value === 'time') return fallback;
    if (!isV2() && value === 'panel') return fallback;
    return value as ListSort;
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
    if (sequenceFilter() > 0 && seedMeta().get(r.seed)?.sequence !== sequenceFilter()) return false;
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
    if (sequenceFilter() > 0) n += 1;
    return n;
  });

  const filtering = createMemo(() => activeFilters() > 0);

  const reset = () => {
    setModelQuery('');
    update(params => {
      for (const key of ['q', 'm', 'o', 'ante', 'seq']) params.delete(key);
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

  const matrixGroups = createMemo(() => {
    const sort = matrixSort();
    const filtered = filtering();
    return panelGroups()
      .filter(group => sequenceFilter() === 0 || group.sequence === sequenceFilter())
      .map(group => {
        const rows: MatrixRow[] = group.seeds
          .map(seed => {
            const cells = columnKeys().map(key => ({ key, run: bySeed().get(seed.seed)?.get(key) }));
            const present = cells.flatMap(cell => (cell.run ? [cell.run] : []));
            const best = present.reduce((n, run) => Math.max(n, run.score ?? -1), -1);
            const wins = present.filter(run => run.won).length;
            return { ...seed, cells, best, wins };
          })
          .filter(row => !filtered || row.cells.some(cell => cell.run));

        if (sort !== 'seed') {
          rows.sort((a, b) => {
            if (sort === 'won') return b.wins - a.wins || b.best - a.best || a.panel - b.panel;
            return b.best - a.best || b.wins - a.wins || a.panel - b.panel;
          });
        }
        return { sequence: group.sequence, total: group.seeds.length, rows };
      })
      .filter(group => !filtered || group.rows.length > 0);
  });

  const seedRowCount = createMemo(() =>
    matrixGroups().reduce((total, group) => total + group.rows.length, 0),
  );

  const rows = createMemo(() => {
    const key = listSort();
    const meta = seedMeta();
    const panelOf = (run: RunIndexEntry) => meta.get(run.seed)?.panel ?? 0;
    return [...filteredRuns()].sort((a, b) => {
      if (key === 'panel') return panelOf(a) - panelOf(b) || a.run_id.localeCompare(b.run_id);
      if (key === 'time') return a.run_id < b.run_id ? 1 : -1;
      if (key === 'score') return (b.score ?? -1) - (a.score ?? -1) || panelOf(a) - panelOf(b);
      if (key === 'ante') {
        return b.max_ante - a.max_ante || (b.score ?? -1) - (a.score ?? -1) || panelOf(a) - panelOf(b);
      }
      return b.best_hand - a.best_hand || panelOf(a) - panelOf(b);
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
      // Hidden desktop/mobile variants are still in the DOM; animating them
      // would delay the first visible row by the other layout's row count.
      const targets = gsap.utils
        .toArray<HTMLElement>('[data-row]', el)
        .filter(target => target.getClientRects().length > 0);
      if (targets.length === 0) return;
      if (reducedMotion()) {
        gsap.set(targets, { opacity: 1, y: 0 });
        return;
      }
      const stagger = Math.min(0.02, 0.35 / targets.length);
      gsap.fromTo(
        targets,
        { opacity: 0, y: 8 },
        { opacity: 1, y: 0, duration: 0.28, ease: 'power2.out', stagger, overwrite: true },
      );
    });
  };

  // Any filter change redraws the rows.
  createEffect(
    () =>
      [
        search(),
        models().join(','),
        outcome(),
        minAnte(),
        sequenceFilter(),
        listSort(),
        matrixSort(),
      ],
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
      onClick={() =>
        update(params =>
          writeParam(
            params,
            'sort',
            value === 'seed' || value === 'time' || value === 'panel' ? null : value,
          ),
        )
      }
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
              <Show when={isV2()}>
                <span class="text-ink-2">{matrixGroups().length}</span> {t(COPY.meta.sequences)}
                <span class="mx-2 opacity-40">·</span>
              </Show>
              <span class="text-ink-2">{seedRowCount()}</span> {t(COPY.meta.seeds)}
              <span class="mx-2 opacity-40">·</span>
              <span class="text-ink-2">{filteredRuns().length}</span> {t(COPY.runs.count)}
            </Show>
            <Show when={isV2() && batchId()}>
              <span class="ml-2 opacity-60">
                · {t(COPY.batch.label)} <span class="text-ink-2">{batchId()}</span>
              </span>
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
            {t(isV2() ? RC.matrixV2 : COPY.runs.matrix)}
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

        <div
          class="seg seg-wrap w-full sm:ml-auto sm:w-auto"
          data-cols={view() === 'matrix' ? 3 : 2}
          role="group"
          aria-label={t(COPY.runs.sort)}
        >
          <Show
            when={view() === 'matrix'}
            fallback={
              <>
                <Show when={isV2()} fallback={sortButton('time', t(COPY.runs.listSortTime))}>
                  {sortButton('panel', t(RC.panelOrder))}
                </Show>
                {sortButton('score', t(COPY.runs.listSortScore))}
                {sortButton('ante', t(COPY.runs.listSortAnte))}
                {sortButton('hand', t(COPY.runs.listSortHand))}
              </>
            }
          >
            {sortButton(
              'seed',
              t(isV2() ? RC.panelOrder : COPY.runs.sortSeed),
            )}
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
              {t(COPY.runs.outcome)}: {outcomeFilterLabel(outcome())} ✕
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
          <Show when={sequenceFilter() > 0}>
            <button
              type="button"
              class="pill"
              data-active="true"
              onClick={() => update(params => writeParam(params, 'seq', null))}
            >
              {sequenceLabel(sequenceFilter())} ✕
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
                  {outcomeFilterLabel(value)}
                </button>
              )}
            </For>
          </div>
        </FilterGroup>

        <Show when={isV2()}>
          <FilterGroup label={t(RC.sequence)}>
            <div class="seg" role="group" aria-label={t(RC.sequence)}>
              <For each={sequenceOptions()}>
                {value => (
                  <button
                    type="button"
                    data-active={sequenceFilter() === value ? 'true' : 'false'}
                    onClick={() =>
                      update(params => writeParam(params, 'seq', value === 0 ? null : String(value)))
                    }
                  >
                    {value === 0 ? t(COPY.runs.all) : `S${value}`}
                  </button>
                )}
              </For>
            </div>
          </FilterGroup>
        </Show>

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
          <Show
            when={seedRowCount() > 0}
            fallback={<p class="py-10 text-center text-[13px] text-ink-3">{t(COPY.runs.empty)}</p>}
          >
          {/* Wide screens: one row per seed, one column per model. V2 keeps
              each 20-game sequence as its own table body. */}
          <div class="lb-scroll hidden md:block">
            <table class="w-full min-w-[920px] border-collapse">
              <thead>
                <tr class="hairline-b">
                  <th class={`${thLeft} sticky-col`}>
                    {t(isV2() ? RC.positionSeed : COPY.runs.seed)}
                  </th>
                  <For each={columnKeys()}>
                    {key => <th class={thLeft}>{props.modelNames.get(key)}</th>}
                  </For>
                </tr>
              </thead>
              <For each={matrixGroups()}>
                {group => (
                  <tbody>
                    <Show when={group.sequence !== null}>
                      <tr class="hairline-b bg-[rgba(245,242,235,0.025)]">
                        <th
                          colspan={columnKeys().length + 1}
                          scope="colgroup"
                          class="px-4 py-2.5 text-left text-[11px] font-normal tracking-[0.06em] text-ink-2"
                        >
                          {sequenceLabel(group.sequence!)}
                          <span class="num ml-2 text-[10.5px] text-ink-3">
                            ·{' '}
                            {group.rows.length < group.total
                              ? `${group.rows.length} / ${group.total}`
                              : group.rows.length}{' '}
                            {t(COPY.batch.games)}
                          </span>
                        </th>
                      </tr>
                    </Show>
                    <For each={group.rows}>
                      {row => (
                        <tr data-row class="hairline-b align-top">
                          <td class="sticky-col px-4 py-4 align-top">
                            <Show when={row.sequence !== null}>
                              <div class="num text-[10.5px] tracking-[0.04em] text-ink-3">
                                {positionCode(row.sequence!, row.game!)}
                              </div>
                            </Show>
                            <div class="num mt-0.5 text-[12.5px] text-ink-3">{row.seed}</div>
                          </td>
                          <For each={row.cells}>
                            {cell => (
                              <td class="px-4 py-4">
                                <Show
                                  when={cell.run}
                                  fallback={<span class="text-[12.5px] text-ink-3">{t(COPY.runs.noCell)}</span>}
                                >
                                  {run => (
                                    <SeedCell
                                      run={run()}
                                      name={props.modelNames.get(cell.key) ?? cell.key}
                                      stages={stagesOf(run())}
                                      stageMax={stageMax()}
                                      outcome={runOutcome(run())}
                                      progressLabel={t(isV2() ? RC.stages : COPY.columns.maxAnte)}
                                    />
                                  )}
                                </Show>
                              </td>
                            )}
                          </For>
                        </tr>
                      )}
                    </For>
                  </tbody>
                )}
              </For>
            </table>
          </div>

          {/* Narrow screens: one model per line under a seed row that stays
              pinned while its runs scroll past. */}
          <div class="seed-stack md:hidden">
            <For each={matrixGroups()}>
              {group => (
                <>
                  <Show when={group.sequence !== null}>
                    <div class="flex items-baseline justify-between gap-3 border-b border-hairline px-1 pt-7 pb-2 first:pt-0">
                      <span class="text-[11px] tracking-[0.08em] text-ink-2 uppercase">
                        {sequenceLabel(group.sequence!)}
                      </span>
                      <span class="num text-[10.5px] text-ink-3">
                        ·{' '}
                        {group.rows.length < group.total
                          ? `${group.rows.length} / ${group.total}`
                          : group.rows.length}{' '}
                        {t(COPY.batch.games)}
                      </span>
                    </div>
                  </Show>
                  <For each={group.rows}>
                    {row => (
                      <section data-row class="seed-group">
                        <h2 class="seed-head flex items-baseline justify-between gap-3 px-1 py-2.5 text-[13px] tracking-[0.06em] text-ink-2">
                          <span class="flex min-w-0 flex-col">
                            <span class="num text-ink-2">{row.seed}</span>
                            <Show when={row.sequence !== null}>
                              <span class="mt-0.5 text-[10px] font-normal tracking-normal text-ink-3">
                                {positionLabel(row.sequence!, row.game!)}
                              </span>
                            </Show>
                          </span>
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
                                    class="block w-full cursor-pointer px-1 py-3 text-left"
                                    onClick={() => navigate(withBatch(`#/run/${run().run_id}`))}
                                  >
                                    <div class="flex items-center justify-between gap-2">
                                      <span class="min-w-0 truncate text-[12.5px] text-ink-2">
                                        {props.modelNames.get(cell.key) ?? cell.key}
                                      </span>
                                      <span
                                        class={[
                                          'shrink-0 rounded-full px-1.5 py-[2px] text-[10px] leading-none tracking-[0.04em]',
                                          run().won ? 'bg-gold/12 text-gold' : 'text-ink-3',
                                        ].join(' ')}
                                      >
                                        {runOutcome(run())}
                                      </span>
                                    </div>
                                    <div class="mt-2 flex items-center gap-3">
                                      <span class="num w-[46px] shrink-0 text-[13.5px] text-ink">
                                        {run().score === null ? '—' : run().score!.toFixed(1)}
                                      </span>
                                      <span
                                        class="flex shrink-0 items-center gap-[2px]"
                                        title={t(isV2() ? RC.stages : COPY.columns.maxAnte)}
                                      >
                                        <For each={Array.from({ length: stageMax() }, (_, i) => i)}>
                                          {i => (
                                            <span
                                              class="block h-[4px] w-[7px] rounded-full"
                                              style={{
                                                'background-color':
                                                  i < stagesOf(run())
                                                    ? 'var(--color-cobalt)'
                                                    : 'rgba(245, 242, 235, 0.1)',
                                              }}
                                            />
                                          )}
                                        </For>
                                      </span>
                                      <Show when={isV2()}>
                                        <span class="num text-[10.5px] text-ink-3">
                                          {stagesOf(run())}/{stageMax()}
                                        </span>
                                      </Show>
                                    </div>
                                  </button>
                                )}
                              </Show>
                            )}
                          </For>
                        </div>
                      </section>
                    )}
                  </For>
                </>
              )}
            </For>
          </div>
          </Show>
        </Show>

        <Show when={view() === 'list'}>
          <div class="md:hidden">
            <For
              each={rows()}
              fallback={<p class="py-10 text-center text-[13px] text-ink-3">{t(COPY.runs.empty)}</p>}
            >
              {r => {
                const meta = seedMeta().get(r.seed);
                return (
                  <button
                    type="button"
                    data-row
                    class="hairline-b block w-full cursor-pointer py-4 text-left"
                    onClick={() => navigate(withBatch(`#/run/${r.run_id}`))}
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
                        {runOutcome(r)}
                      </span>
                    </div>
                    <div class="mt-1.5 flex flex-wrap items-center gap-x-2 text-[10.5px] text-ink-3">
                      <Show when={meta?.sequence != null}>
                        <span class="shrink-0">{positionLabel(meta!.sequence!, meta!.game!)}</span>
                        <span class="opacity-40">·</span>
                      </Show>
                      <span class="num">{r.seed}</span>
                    </div>
                    <div class="num mt-0.5 truncate text-[10px] text-ink-3">{r.run_id}</div>
                    <div class="mt-3 flex items-center gap-4">
                      <span class="num text-[15px] text-ink">
                        {r.score === null ? '—' : r.score.toFixed(1)}
                      </span>
                      <span
                        class="flex items-center gap-[3px]"
                        title={t(isV2() ? RC.stages : COPY.columns.maxAnte)}
                      >
                        <For each={Array.from({ length: stageMax() }, (_, i) => i)}>
                          {i => (
                            <span
                              class="block h-[4px] w-[7px] rounded-full"
                              style={{
                                'background-color':
                                  i < stagesOf(r) ? 'var(--color-cobalt)' : 'rgba(245, 242, 235, 0.1)',
                              }}
                            />
                          )}
                        </For>
                      </span>
                      <Show when={isV2()}>
                        <span class="num text-[10.5px] text-ink-3">
                          {stagesOf(r)}/{stageMax()}
                        </span>
                      </Show>
                      <span class="num text-[11.5px] text-ink-3">
                        {formatInt(r.best_hand)} {handName(r.best_hand_type)}
                      </span>
                    </div>
                  </button>
                );
              }}
            </For>
          </div>

          <div class="lb-scroll hidden md:block">
            <table class="w-full min-w-[1000px] border-collapse">
              <thead>
                <tr class="hairline-b">
                  <th class={thLeft}>{t(COPY.columns.model)}</th>
                  <Show when={isV2()}>
                    <th class={thLeft}>{t(RC.position)}</th>
                  </Show>
                  <th class={thLeft}>{t(COPY.runs.seed)}</th>
                  <th class={thLeft}>{t(COPY.run.ending)}</th>
                  <th class={th}>{t(COPY.columns.score)}</th>
                  <th class={th}>{t(isV2() ? RC.stages : COPY.columns.maxAnte)}</th>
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
                      <td colspan={isV2() ? 9 : 8} class="px-4 py-12 text-center text-[13px] text-ink-3">
                        {t(COPY.runs.empty)}
                      </td>
                    </tr>
                  }
                >
                  {r => (
                    <tr
                      data-row
                      class="hairline-b cursor-pointer transition-colors hover:bg-[rgba(245,242,235,0.035)]"
                      onClick={() => navigate(withBatch(`#/run/${r.run_id}`))}
                    >
                      <td class="px-4 py-4 align-middle">
                        <div class="text-[13.5px] text-ink">{props.modelNames.get(r.model_key) ?? r.model_key}</div>
                        <div class="num mt-1 text-[10.5px] text-ink-3">{r.run_id}</div>
                      </td>
                      <Show when={isV2()}>
                        <td class="num px-4 py-4 align-middle text-[11.5px] text-ink-3">
                          <Show
                            when={seedMeta().get(r.seed)?.sequence != null}
                            fallback="—"
                          >
                            {positionCode(
                              seedMeta().get(r.seed)!.sequence!,
                              seedMeta().get(r.seed)!.game!,
                            )}
                          </Show>
                        </td>
                      </Show>
                      <td class="num px-4 py-4 align-middle text-[12.5px] text-ink-2">{r.seed}</td>
                      <td class="px-4 py-4 align-middle">
                        <span
                          class={[
                            'rounded-full px-1.5 py-[2px] text-[10px] leading-none tracking-[0.04em]',
                            r.won ? 'bg-gold/12 text-gold' : 'text-ink-3',
                          ].join(' ')}
                        >
                          {runOutcome(r)}
                        </span>
                      </td>
                      <td class={td}>
                        <span class="num text-ink">{r.score === null ? '—' : r.score.toFixed(1)}</span>
                      </td>
                      <td class={td}>
                        <div
                          class="flex items-center justify-end gap-[3px]"
                          title={t(isV2() ? RC.stages : COPY.columns.maxAnte)}
                        >
                          <For each={Array.from({ length: stageMax() }, (_, i) => i)}>
                            {i => (
                              <span
                                class="block h-[4px] w-[7px] rounded-full"
                                style={{
                                  'background-color':
                                    i < stagesOf(r) ? 'var(--color-cobalt)' : 'rgba(245, 242, 235, 0.1)',
                                }}
                              />
                            )}
                          </For>
                          <span class="num ml-2 w-[28px] text-right text-ink-2">
                            {isV2() ? `${stagesOf(r)}/${stageMax()}` : stagesOf(r)}
                          </span>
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
