import type { Component } from 'solid-js';
import { createMemo, createSignal, For, onSettled, Show } from 'solid-js';
import { DotBar } from '../components/DotBar';
import { GROUPS, formatCompact, formatInt, padRank } from '../lib/format';
import { navigate } from '../lib/router';
import { attachStickyHead } from '../lib/sticky';
import type { Leaderboard, LeaderboardModel, Manifest, ModelDetail } from '../lib/types';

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
  label: string;
  sub?: string;
  width: string;
}

const BASE_COLUMNS: Column[] = [
  { key: 'score', label: 'v1 总分', width: 'w-[200px]' },
  { key: 'outcome', label: '结果', sub: '/60', width: 'w-[84px]' },
  { key: 'strategy', label: '策略', sub: '/28', width: 'w-[84px]' },
  { key: 'execution', label: '执行', sub: '/12', width: 'w-[84px]' },
  { key: 'wins', label: '胜场', width: 'w-[72px]' },
  { key: 'mean_ante', label: '平均 Ante', width: 'w-[104px]' },
  { key: 'max_ante', label: '最深 Ante', width: 'w-[104px]' },
  { key: 'best_hand', label: '最佳单手', width: 'w-[164px]' },
  { key: 'tokens', label: '输出 / 推理 Token', width: 'w-[170px]' },
];

const RANK_W = 60;
const NAME_W = 250;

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

const th = 'px-4 py-3 text-right text-[11.5px] font-normal tracking-[0.06em] whitespace-nowrap text-ink-3';
const thAxis = 'px-4 py-3 text-right text-[11px] font-normal tracking-[0.04em] text-ink-3';
const td = 'px-4 py-[18px] text-right align-middle text-[13px] whitespace-nowrap';

interface Props {
  manifest: Manifest;
  leaderboard: Leaderboard;
  models: ModelDetail[];
}

export const Home: Component<Props> = props => {
  let scroller: HTMLDivElement | undefined;
  onSettled(() => (scroller ? attachStickyHead(scroller) : undefined));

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

  const metaStrip = createMemo(() => {
    const runs = props.manifest.batches.reduce((n, b) => n + b.runs_total, 0);
    return [
      { value: String(props.leaderboard.models.length), label: 'models' },
      { value: String(runs), label: 'runs' },
      { value: String(props.manifest.seeds.length), label: 'seeds' },
      { value: props.manifest.standard, label: '' },
    ];
  });

  return (
    <main
      class="shell relative z-10"
      style={{
        background:
          'linear-gradient(to bottom, rgba(6, 7, 10, 0) 0px, rgba(6, 7, 10, 0.92) 150px, rgba(6, 7, 10, 0.92) 100%)',
      }}
    >
      <section id="leaderboard" class="scroll-mt-[84px]">
        <div class="flex flex-wrap items-end justify-between gap-4">
          <h2 class="display text-[24px] text-ink sm:text-[28px]">总榜</h2>
          <p class="num text-[12px] text-ink-3">
            <For each={metaStrip()}>
              {(item, i) => (
                <>
                  <Show when={i() > 0}>
                    <span class="mx-2">·</span>
                  </Show>
                  <span class="text-ink-2">{item.value}</span>
                  <Show when={item.label}>
                    <span class="ml-1">{item.label}</span>
                  </Show>
                </>
              )}
            </For>
          </p>
        </div>

        <div class="mt-6 flex flex-wrap items-center gap-2">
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
              placeholder="搜索模型"
              aria-label="搜索模型"
              onInput={e => setQuery(e.currentTarget.value)}
              class="h-[28px] w-[190px] rounded-full bg-[rgba(245,242,235,0.04)] pr-3 pl-8 text-[12.5px] text-ink placeholder:text-ink-3 focus:outline-1 focus:outline-cobalt/60"
            />
          </label>

          <For each={providers()}>
            {p => (
              <button
                type="button"
                class="pill"
                data-active={provider() === p ? 'true' : 'false'}
                onClick={() => setProvider(provider() === p ? null : p)}
              >
                {p}
              </button>
            )}
          </For>

          <button
            type="button"
            class="pill"
            data-active={wonOnly() ? 'true' : 'false'}
            onClick={() => setWonOnly(v => !v)}
          >
            已通关
          </button>

          <button
            type="button"
            class="pill ml-auto"
            data-active={axesOpen() ? 'true' : 'false'}
            aria-expanded={axesOpen() ? "true" : "false"}
            onClick={() => setAxesOpen(v => !v)}
          >
            {axesOpen() ? '收起 10 轴' : '展开 10 轴'}
          </button>
        </div>

        <div ref={el => (scroller = el)} class="lb-scroll lb-table mt-5">
          <table class="w-full min-w-[1160px] border-collapse">
            <thead>
              <tr class="hairline-b">
                <th
                  class="sticky-col px-4 py-3 text-left text-[11.5px] font-normal tracking-[0.06em] text-ink-3"
                  style={{ left: '0px', width: `${RANK_W}px` }}
                >
                  #
                </th>
                <th
                  class="sticky-col px-4 py-3 text-left text-[11.5px] font-normal tracking-[0.06em] text-ink-3"
                  style={{ width: `${NAME_W}px` }}
                >
                  模型
                </th>
                <For each={BASE_COLUMNS}>
                  {col => (
                    <th class={`${th} bg-void`} style={{ width: col.width }}>
                      <button
                        type="button"
                        class={[
                          'inline-flex items-center gap-1.5 transition-colors',
                          sortKey() === col.key ? 'text-ink' : 'text-ink-3 hover:text-ink-2',
                        ].join(' ')}
                        onClick={() => toggleSort(col.key)}
                      >
                        <span>{col.label}</span>
                        <Show when={col.sub}>
                          <span class="num text-ink-3">{col.sub}</span>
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
                      <th class={`${thAxis} w-[168px]`} title={axis.name}>
                        <span class="block truncate text-ink-2">{axis.name}</span>
                        <span class="num block text-[10px] text-ink-3">w {axis.weight}</span>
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
                      没有匹配的模型
                    </td>
                  </tr>
                }
              >
                {m => {
                  const rank = () => rankOf(m.key);
                  const axes = () => axesByKey().get(m.key);
                  return (
                    <tr
                      class="hairline-b cursor-pointer transition-colors hover:bg-hover"
                      onClick={() => navigate(`#/model/${m.key}`)}
                    >
                      <td class="sticky-col px-4 py-[18px] align-middle" style={{ left: '0px' }}>
                        <span class={['num text-[13px]', rank() === 1 ? 'text-gold' : 'text-ink-2'].join(' ')}>
                          {padRank(rank())}
                        </span>
                      </td>
                      <td class="sticky-col px-4 py-[18px] align-middle">
                        <div class="flex items-center gap-2.5">
                          <span class="truncate text-[14px] text-ink">{m.name}</span>
                          <Show when={m.wins > 0}>
                            <span class="num shrink-0 rounded-full bg-gold/12 px-1.5 py-[2px] text-[10px] leading-none tracking-[0.06em] text-gold">
                              WIN
                            </span>
                          </Show>
                        </div>
                        <div class="mt-1 truncate text-[12px] text-ink-3">{m.provider}</div>
                      </td>
                      <td class={td}>
                        <div class="flex items-center justify-end gap-3">
                          <DotBar value={m.score / 100} label={`${m.score} / 100`} />
                          <span class="num w-[44px] text-[15px] text-ink">{m.score.toFixed(1)}</span>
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
                        <span class="ml-2 text-[11.5px] text-ink-3">{m.best_hand_type}</span>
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
                                  label={`${axis.name} ${Math.round((axes()?.[axis.key] ?? 0) * 100)}%`}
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
        <h2 class="display text-[20px] text-ink sm:text-[22px]">分组得分</h2>
        <div class="mt-5 grid gap-4 md:grid-cols-3">
          <For each={GROUPS}>
            {group => (
              <div class="rounded-[14px] bg-elevated p-6">
                <div class="flex items-baseline justify-between">
                  <div>
                    <span class="text-[15px] text-ink">{group.zh}</span>
                    <span class="editorial ml-2 text-[15px] text-ink-3">{group.en}</span>
                  </div>
                  <span class="num text-[12px] text-ink-3">/{group.max}</span>
                </div>
                <div class="mt-5 space-y-4">
                  <For each={rows().slice(0, 6)}>
                    {m => (
                      <div class="flex items-center justify-between gap-3">
                        <span class="truncate text-[13px] text-ink-2">{m.name}</span>
                        <span class="flex shrink-0 items-center gap-3">
                          <DotBar
                            value={m.group_scores[group.key] / group.max}
                            dots={12}
                            label={`${m.group_scores[group.key]} / ${group.max}`}
                          />
                          <span class="num w-[32px] text-right text-[13px] text-ink">
                            {m.group_scores[group.key].toFixed(1)}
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
    </main>
  );
};
