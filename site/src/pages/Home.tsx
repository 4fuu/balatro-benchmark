import type { Component } from 'solid-js';
import { createMemo, createSignal, For, onSettled, Show } from 'solid-js';
import { DotBar } from '../components/DotBar';
import { RecordCell } from '../components/RecordCell';
import { ScoreNumber } from '../components/ScoreNumber';
import { COPY, GROUP_LABEL, handName, t } from '../lib/i18n';
import { formatCompact, formatInt, padRank, totalTokens } from '../lib/format';
import { afterFlush, gsap, reducedMotion, revealOnScroll, ScrollTrigger } from '../lib/motion';
import { navigate } from '../lib/router';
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

function groupMax(manifest: Manifest, group: GroupKey): number {
  return Math.round((manifest.groups[group]?.weight ?? 0) * 100);
}

function buildColumns(manifest: Manifest): Column[] {
  return [
    { key: 'score', label: COPY.columns.score, width: 15.5 },
    { key: 'outcome', label: COPY.columns.outcome, sub: `/${groupMax(manifest, 'outcome')}`, width: 9.5 },
    { key: 'strategy', label: COPY.columns.strategy, sub: `/${groupMax(manifest, 'strategy')}`, width: 9.5 },
    { key: 'execution', label: COPY.columns.execution, sub: `/${groupMax(manifest, 'execution')}`, width: 9.5 },
    { key: 'record', label: COPY.columns.record, width: 14 },
    { key: 'best_hand', label: COPY.columns.bestHand, width: 11.5 },
    { key: 'tokens', label: COPY.columns.tokens, width: 9.5 },
  ];
}

const RANK_W = 4.5;
const NAME_W = 17;
const COL_SPAN = 9;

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

  onSettled(() => {
    const el = root;
    if (!el) return;
    const cleanups: Array<() => void> = [revealOnScroll(el)];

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

  const [query, setQuery] = createSignal('');
  const [provider, setProvider] = createSignal<string | null>(null);
  const [wonOnly, setWonOnly] = createSignal(false);
  const [providersOpen, setProvidersOpen] = createSignal(false);
  const [providerQuery, setProviderQuery] = createSignal('');
  const [sortKey, setSortKey] = createSignal<SortKey>('score');
  const [asc, setAsc] = createSignal(false);

  const providers = createMemo(() => {
    const map = new Map<string, number>();
    for (const m of props.leaderboard.models) map.set(m.provider, (map.get(m.provider) ?? 0) + 1);
    return [...map.entries()].sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1));
  });

  /** The first few stay inline; the rest live behind the Providers button. */
  const inlineProviders = createMemo(() => providers().slice(0, 4));

  const visibleProviders = createMemo(() => {
    const q = providerQuery().trim().toLowerCase();
    if (!q) return providers();
    return providers().filter(([name]) => name.toLowerCase().includes(q));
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

  /** Expand the provider drawer in place instead of popping it into existence. */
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
          viewports. z-20 lifts the leaderboard smoothly over the unpinning hero. */}
      <div
        class="relative z-20 pt-10"
        style={{
          background:
            'linear-gradient(to bottom, rgba(6, 7, 10, 0) 0px, rgba(6, 7, 10, 0.78) 120px, rgba(6, 7, 10, 0.95) 220px, rgba(6, 7, 10, 0.96) 100%)',
        }}
      >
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

          <div data-reveal class="mt-6">
            <div class="flex flex-wrap items-center gap-2">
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

              <For each={inlineProviders()}>
                {([name]) => (
                  <button
                    type="button"
                    class="pill"
                    data-active={provider() === name ? 'true' : 'false'}
                    onClick={() => {
                      setProvider(provider() === name ? null : name);
                      animateRows();
                    }}
                  >
                    {name}
                  </button>
                )}
              </For>

              <button
                type="button"
                class="pill"
                data-active={providersOpen() || provider() !== null ? 'true' : 'false'}
                aria-expanded={providersOpen() ? 'true' : 'false'}
                aria-haspopup="dialog"
                onClick={() => setProvidersOpen(v => !v)}
              >
                {t(COPY.board.providers)}
                <Show when={provider()}>
                  <span class="num text-[10.5px] text-cobalt">1</span>
                </Show>
                <span
                  aria-hidden="true"
                  class="text-[9px] text-ink-3 transition-transform duration-200"
                  style={{ transform: providersOpen() ? 'rotate(180deg)' : 'none' }}
                >
                  ▾
                </span>
              </button>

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

              <Show when={provider()}>
                <button
                  type="button"
                  class="pill ml-auto"
                  onClick={() => {
                    setProvider(null);
                    animateRows();
                  }}
                >
                  {t(COPY.board.providersClear)}
                </button>
              </Show>
            </div>

            <Show when={providersOpen()}>
              <div ref={el => revealPanel(el)} class="dock mt-3 p-3">
                <div class="flex flex-wrap items-center gap-2">
                  <input
                    type="search"
                    value={providerQuery()}
                    placeholder={t(COPY.board.providersSearch)}
                    aria-label={t(COPY.board.providersSearch)}
                    onInput={e => setProviderQuery(e.currentTarget.value)}
                    class="h-[28px] w-[170px] rounded-full bg-[rgba(245,242,235,0.05)] px-3 text-[12.5px] text-ink placeholder:text-ink-3 focus:outline-1 focus:outline-cobalt/60"
                  />
                  <button
                    type="button"
                    class="pill"
                    data-active={provider() === null ? 'true' : 'false'}
                    onClick={() => {
                      setProvider(null);
                      animateRows();
                    }}
                  >
                    {t(COPY.board.providersAll)}
                  </button>
                </div>
                <div class="mt-2.5 flex max-h-[168px] flex-wrap gap-2 overflow-y-auto">
                  <For
                    each={visibleProviders()}
                    fallback={<span class="px-1 text-[12.5px] text-ink-3">{t(COPY.board.providersNone)}</span>}
                  >
                    {([name, count]) => (
                      <button
                        type="button"
                        class="pill"
                        data-active={provider() === name ? 'true' : 'false'}
                        onClick={() => {
                          setProvider(provider() === name ? null : name);
                          animateRows();
                        }}
                      >
                        {name}
                        <span class="num text-[10.5px] text-ink-3">{count}</span>
                      </button>
                    )}
                  </For>
                </div>
              </div>
            </Show>
          </div>

          <div class="lb-table lb-scroll mt-5">
            <table
              class="w-full min-w-[1000px] border-collapse"
              style={{ 'table-layout': 'fixed' }}
            >
              <thead>
                <tr class="hairline-b">
                  <th class={TH_LEFT} style={{ width: `${RANK_W}%` }}>
                    {t(COPY.columns.rank)}
                  </th>
                  <th class={TH_LEFT} style={{ width: `${NAME_W}%` }}>
                    {t(COPY.columns.model)}
                  </th>
                  <For each={buildColumns(props.manifest)}>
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
                          <Show when={sortKey() === col.key}>
                            <span aria-hidden="true" class="text-[9px] text-cobalt">
                              {asc() ? '▲' : '▼'}
                            </span>
                          </Show>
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
                      <td colspan={COL_SPAN} class="px-4 py-12 text-center text-[13px] text-ink-3">
                        {t(COPY.board.empty)}
                      </td>
                    </tr>
                  }
                >
                  {m => {
                    const rank = () => rankOf(m.key);
                    return (
                      <tr class="hairline-b cursor-pointer" onClick={() => navigate(`#/model/${m.key}`)}>
                        <td class="px-3 py-[16px] align-middle">
                          <span class={['num text-[13px]', rank() === 1 ? 'text-gold' : 'text-ink-2'].join(' ')}>
                            {padRank(rank())}
                          </span>
                        </td>
                        <td class="px-3 py-[16px] align-middle">
                          <div class="truncate text-[13.5px] leading-[1.3] text-ink" title={m.name}>
                            {m.name}
                          </div>
                          <div class="mt-1 truncate text-[12px] text-ink-3">{m.provider}</div>
                        </td>
                        <td class={TD}>
                          <div class="flex items-center justify-end gap-3">
                            <DotBar value={m.score / 100} dots={14} label={`${m.score} / 100`} />
                            <ScoreNumber value={m.score} class="w-[44px] text-[15px] text-ink" />
                          </div>
                        </td>
                        <td class={TD}>
                          <span class="num text-ink">{m.group_scores.outcome.toFixed(1)}</span>
                        </td>
                        <td class={TD}>
                          <span class="num text-ink">{m.group_scores.strategy.toFixed(1)}</span>
                        </td>
                        <td class={TD}>
                          <span class="num text-ink">{m.group_scores.execution.toFixed(1)}</span>
                        </td>
                        <td class={TD}>
                          <RecordCell model={m} />
                        </td>
                        <td class={TD}>
                          <span class="num text-ink-2">{formatInt(m.best_hand)}</span>
                          <span class="ml-2 text-[11.5px] text-ink-3">{handName(m.best_hand_type)}</span>
                        </td>
                        <td class={TD}>
                          <span class="num text-ink-2">{formatCompact(totalTokens(m.usage))}</span>
                        </td>
                      </tr>
                    );
                  }}
                </For>
              </tbody>
            </table>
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
    </main>
  );
};
