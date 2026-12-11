import type { Component } from 'solid-js';
import { createMemo, createSignal, For, onSettled, Show } from 'solid-js';
import { DotBar } from '../components/DotBar';
import { ScoreNumber } from '../components/ScoreNumber';
import { AXIS_LABEL, COPY, GROUP_LABEL, handName, t } from '../lib/i18n';
import { formatCompact, formatInt, padRank } from '../lib/format';
import { afterFlush, gsap, reducedMotion, revealOnScroll } from '../lib/motion';
import { navigate } from '../lib/router';
import { attachStickyHead } from '../lib/sticky';
import type { GroupKey, Leaderboard, LeaderboardModel, Manifest, ModelDetail } from '../lib/types';

type SortKey =
  | 'score'
  | 'outcome'
  | 'strategy'
  | 'execution'
  | 'wins'
  | 'mean_ante'
  | 'max_ante'
  | 'best_hand'
  | 'tokens';

interface Column {
  key: SortKey;
  label: { zh: string; en: string };
  sub?: string;
  width: number;
}

// Widths are exact: the table uses a fixed layout so the pinned columns and
// the horizontal scroll behave the same at every viewport.
const BASE_COLUMNS: Column[] = [
  { key: 'score', label: COPY.columns.score, width: 204 },
  { key: 'outcome', label: COPY.columns.outcome, sub: '/60', width: 80 },
  { key: 'strategy', label: COPY.columns.strategy, sub: '/28', width: 80 },
  { key: 'execution', label: COPY.columns.execution, sub: '/12', width: 80 },
  { key: 'wins', label: COPY.columns.wins, width: 64 },
  { key: 'mean_ante', label: COPY.columns.meanAnte, width: 96 },
  { key: 'max_ante', label: COPY.columns.maxAnte, width: 96 },
  { key: 'best_hand', label: COPY.columns.bestHand, width: 140 },
  { key: 'tokens', label: COPY.columns.tokens, width: 140 },
];

const GROUP_MAX: Record<GroupKey, number> = { outcome: 60, strategy: 28, execution: 12 };
const GROUP_ORDER: GroupKey[] = ['outcome', 'strategy', 'execution'];

const RANK_W = 60;
const NAME_W = 224;
const AXIS_W = 168;
const TABLE_W = RANK_W + NAME_W + BASE_COLUMNS.reduce((n, c) => n + c.width, 0);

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
    case 'wins':
      return m.wins;
    case 'mean_ante':
      return m.mean_ante;
    case 'max_ante':
      return m.max_ante;
    case 'best_hand':
      return m.best_hand;
    case 'tokens':
      return m.usage.output;
  }
}

const th = 'px-3 py-3 text-right align-bottom text-[11.5px] leading-[1.35] font-normal tracking-[0.06em] text-ink-3';
const thAxis = 'px-4 py-3 text-right text-[11px] font-normal tracking-[0.04em] text-ink-3';
const td = 'px-3 py-[18px] text-right align-middle text-[13px] whitespace-nowrap';

interface Props {
  manifest: Manifest;
  leaderboard: Leaderboard;
  models: ModelDetail[];
}

export const Home: Component<Props> = props => {
  let scroller: HTMLDivElement | undefined;
  let root: HTMLElement | undefined;

  onSettled(() => {
    const cleanups: Array<() => void> = [];
    if (scroller) cleanups.push(attachStickyHead(scroller));
    if (root) cleanups.push(revealOnScroll(root));
    return () => cleanups.forEach(fn => fn());
  });

  const [query, setQuery] = createSignal('');
  const [provider, setProvider] = createSignal<string | null>(null);
  const [wonOnly, setWonOnly] = createSignal(false);
  const [axesOpen, setAxesOpen] = createSignal(false);
  const [sortKey, setSortKey] = createSignal<SortKey>('score');
  const [asc, setAsc] = createSignal(false);

  const axisList = createMemo(() =>
    Object.entries(props.manifest.axes).map(([key, meta]) => ({ key, ...meta })),
  );

  const axesByKey = createMemo(() => {
    const map = new Map<string, Record<string, number>>();
    for (const m of props.models) map.set(m.key, m.axes_mean);
    return map;
  });

  const providers = createMemo(() => {
    const set = new Set<string>();
    for (const m of props.leaderboard.models) set.add(m.provider);
    return [...set].sort();
  });

  const rows = createMemo(() => {
    const q = query().trim().toLowerCase();
    const p = provider();
    const won = wonOnly();
    const filtered = props.leaderboard.models.filter(m => {
      if (p && m.provider !== p) return false;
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

  const toggleSort = (key: SortKey) => {
    if (sortKey() === key) {
      setAsc(a => !a);
      return;
    }
    setSortKey(key);
    setAsc(false);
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

  return (
    <main ref={el => (root = el)} class="shell">
      {/* The stacking context lives on this wrapper, not on <main>: a
          positioned, z-indexed <main> hides the fixed 3D stage on narrow
          viewports. */}
      <div
        class="relative z-10"
        style={{
          background:
            'linear-gradient(to bottom, rgba(6, 7, 10, 0) 0px, rgba(6, 7, 10, 0.92) 150px, rgba(6, 7, 10, 0.92) 100%)',
        }}
      >
      <section id="leaderboard" class="scroll-mt-[84px]">
        <div class="flex flex-wrap items-end justify-between gap-4">
          <h2 data-reveal class="display text-[24px] text-ink sm:text-[28px]">
            {t(COPY.board.title)}
          </h2>
          <p data-reveal class="num text-[12px] text-ink-3">
            <For each={metaStrip()}>
              {(item, i) => (
                <>
                  <Show when={i() > 0}>
                    <span class="mx-2">·</span>
                  </Show>
                  <Show
                    when={item.lead}
                    fallback={
                      <>
                        <span class="text-ink-2">{item.value}</span>
                        <span class="ml-1">{item.label}</span>
                      </>
                    }
                  >
                    <span>{item.label}</span>
                    <span class="ml-1 text-ink-2">{item.value}</span>
                  </Show>
                </>
              )}
            </For>
          </p>
        </div>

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
              value={query()}
              placeholder={t(COPY.board.search)}
              aria-label={t(COPY.board.search)}
              onInput={e => {
                setQuery(e.currentTarget.value);
                animateRows();
              }}
              class="h-[28px] w-[190px] rounded-full bg-[rgba(245,242,235,0.04)] pr-3 pl-8 text-[12.5px] text-ink placeholder:text-ink-3 focus:outline-1 focus:outline-cobalt/60"
            />
          </label>

          <For each={providers()}>
            {p => (
              <button
                type="button"
                class="pill"
                data-active={provider() === p ? 'true' : 'false'}
                onClick={() => {
                  setProvider(provider() === p ? null : p);
                  animateRows();
                }}
              >
                {p}
              </button>
            )}
          </For>

          <button
            type="button"
            class="pill"
            data-active={wonOnly() ? 'true' : 'false'}
            onClick={() => {
              setWonOnly(v => !v);
              animateRows();
            }}
          >
            {t(COPY.board.cleared)}
          </button>

          <button
            type="button"
            class="pill ml-auto"
            data-active={axesOpen() ? 'true' : 'false'}
            aria-expanded={axesOpen() ? 'true' : 'false'}
            onClick={() => {
              setAxesOpen(v => !v);
              afterFlush(() => {
                const el = scroller;
                if (!el) return;
                const extra = el.querySelectorAll('thead th').length - (BASE_COLUMNS.length + 2);
                if (!axesOpen() || extra <= 0) return;
                gsap.fromTo(
                  gsap.utils.toArray<HTMLElement>('thead th', el).slice(-extra),
                  { opacity: 0, x: 14 },
                  { opacity: 1, x: 0, duration: 0.32, ease: 'power2.out', stagger: 0.02 },
                );
              });
            }}
          >
            {axesOpen() ? t(COPY.board.collapseAxes) : t(COPY.board.expandAxes)}
          </button>
        </div>

        <div ref={el => (scroller = el)} class="lb-scroll lb-table mt-5">
          <table
            class="w-full border-collapse"
            style={{
              'table-layout': 'fixed',
              'min-width': `${TABLE_W}px`,
              width: `${TABLE_W}px`,
            }}
          >
            <thead>
              <tr class="hairline-b">
                <th
                  class="sticky-col px-4 py-3 text-left text-[11.5px] font-normal tracking-[0.06em] text-ink-3"
                  style={{ left: '0px', width: `${RANK_W}px` }}
                >
                  {t(COPY.columns.rank)}
                </th>
                <th
                  class="sticky-col px-4 py-3 text-left text-[11.5px] font-normal tracking-[0.06em] text-ink-3"
                  style={{ width: `${NAME_W}px` }}
                >
                  {t(COPY.columns.model)}
                </th>
                <For each={BASE_COLUMNS}>
                  {col => (
                    <th class={th} style={{ width: `${col.width}px` }}>
                      <button
                        type="button"
                        class={[
                          'inline-flex flex-wrap items-baseline justify-end gap-x-1.5 transition-colors',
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
                        <Show when={sortKey() === col.key}>
                          <span aria-hidden="true" class="text-[9px] text-cobalt">
                            {asc() ? '▲' : '▼'}
                          </span>
                        </Show>
                      </button>
                    </th>
                  )}
                </For>
                <Show when={axesOpen()}>
                  <For each={axisList()}>
                    {axis => (
                      <th class={thAxis} style={{ width: `${AXIS_W}px` }} title={axis.description}>
                        <span class="block truncate text-ink-2">{t(AXIS_LABEL[axis.key] ?? { zh: axis.key, en: axis.key })}</span>
                        <span class="num block text-[10px] text-ink-3">
                          {Math.round(axis.weight * 100)}%
                        </span>
                      </th>
                    )}
                  </For>
                </Show>
              </tr>
            </thead>
            <tbody>
              <For
                each={rows()}
                fallback={
                  <tr>
                    <td colspan={BASE_COLUMNS.length + 2} class="px-4 py-12 text-center text-[13px] text-ink-3">
                      {t(COPY.board.empty)}
                    </td>
                  </tr>
                }
              >
                {m => {
                  const rank = () => rankOf(m.key);
                  const axes = () => axesByKey().get(m.key);
                  return (
                    <tr class="hairline-b cursor-pointer" onClick={() => navigate(`#/model/${m.key}`)}>
                      <td class="sticky-col px-4 py-[18px] align-middle" style={{ left: '0px' }}>
                        <span class={['num text-[13px]', rank() === 1 ? 'text-gold' : 'text-ink-2'].join(' ')}>
                          {padRank(rank())}
                        </span>
                      </td>
                      <td class="sticky-col px-4 py-[18px] align-middle">
                        <div class="truncate text-[14px] text-ink" title={m.name}>
                          {m.name}
                        </div>
                        <div class="mt-1 flex items-center gap-2">
                          <span class="truncate text-[12px] text-ink-3">{m.provider}</span>
                          <Show when={m.wins > 0}>
                            <span class="shrink-0 rounded-full bg-gold/12 px-1.5 py-[2px] text-[10px] leading-none tracking-[0.04em] text-gold">
                              {t(COPY.badge.win)}
                            </span>
                          </Show>
                        </div>
                      </td>
                      <td class={td}>
                        <div class="flex items-center justify-end gap-3">
                          <DotBar value={m.score / 100} label={`${m.score} / 100`} />
                          <ScoreNumber value={m.score} class="w-[44px] text-[15px] text-ink" />
                        </div>
                      </td>
                      <td class={td}>
                        <span class="num text-ink">{m.group_scores.outcome.toFixed(1)}</span>
                      </td>
                      <td class={td}>
                        <span class="num text-ink">{m.group_scores.strategy.toFixed(1)}</span>
                      </td>
                      <td class={td}>
                        <span class="num text-ink">{m.group_scores.execution.toFixed(1)}</span>
                      </td>
                      <td class={td}>
                        <span class={['num', m.wins > 0 ? 'text-gold' : 'text-ink-2'].join(' ')}>{m.wins}</span>
                      </td>
                      <td class={td}>
                        <span class="num text-ink-2">{m.mean_ante.toFixed(1)}</span>
                      </td>
                      <td class={td}>
                        <span class="num text-ink-2">{m.max_ante}</span>
                      </td>
                      <td class={td}>
                        <span class="num text-ink-2">{formatInt(m.best_hand)}</span>
                        <span class="ml-2 text-[11.5px] text-ink-3">{handName(m.best_hand_type)}</span>
                      </td>
                      <td class={td}>
                        <span class="num text-ink-2">{formatCompact(m.usage.output)}</span>
                        <span class="mx-1.5 text-ink-3">/</span>
                        <span class="num text-ink-3">{formatCompact(m.usage.reasoning)}</span>
                      </td>
                      <Show when={axesOpen()}>
                        <For each={axisList()}>
                          {axis => (
                            <td class={td}>
                              <div class="flex items-center justify-end gap-2.5">
                                <DotBar
                                  value={axes()?.[axis.key] ?? 0}
                                  dots={10}
                                  label={`${Math.round((axes()?.[axis.key] ?? 0) * 100)}%`}
                                />
                                <span class="num w-[22px] text-[12.5px] text-ink-2">
                                  {Math.round((axes()?.[axis.key] ?? 0) * 100)}
                                </span>
                              </div>
                            </td>
                          )}
                        </For>
                      </Show>
                    </tr>
                  );
                }}
              </For>
            </tbody>
          </table>
        </div>
      </section>

      <section class="mt-16">
        <h2 data-reveal class="display text-[20px] text-ink sm:text-[22px]">
          {t(COPY.board.groups)}
        </h2>
        <div data-reveal-group class="mt-5 grid gap-4 md:grid-cols-3">
          <For each={GROUP_ORDER}>
            {group => (
              <div data-reveal class="rounded-[14px] bg-elevated p-6">
                <div class="flex items-baseline justify-between">
                  <span class="text-[15px] text-ink">{t(GROUP_LABEL[group])}</span>
                  <span class="num text-[12px] text-ink-3">/{GROUP_MAX[group]}</span>
                </div>
                <div class="mt-5 space-y-4">
                  <For each={rows().slice(0, 6)}>
                    {m => (
                      <div class="flex items-center justify-between gap-3">
                        <span class="truncate text-[13px] text-ink-2">{m.name}</span>
                        <span class="flex shrink-0 items-center gap-3">
                          <DotBar
                            value={m.group_scores[group] / GROUP_MAX[group]}
                            dots={12}
                            label={`${m.group_scores[group]} / ${GROUP_MAX[group]}`}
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
            )}
          </For>
        </div>
      </section>
      </div>
    </main>
  );
};

