import type { Component } from 'solid-js';
import { createMemo, createSignal, For, onSettled, Show } from 'solid-js';
import { formatCompact, formatDuration, formatInt } from '../lib/format';
import { navigate, route } from '../lib/router';
import { attachStickyHead } from '../lib/sticky';
import type { RunIndexEntry } from '../lib/types';

type Filter = 'all' | 'won' | 'scored';
type SortKey = 'time' | 'score' | 'depth' | 'tokens';

const th = 'px-4 py-3 text-right text-[11.5px] font-normal tracking-[0.06em] whitespace-nowrap text-ink-3';
const td = 'px-4 py-4 text-right align-middle text-[13px] whitespace-nowrap';

interface Props {
  runs: RunIndexEntry[];
  modelNames: Map<string, string>;
}

export const RunsPage: Component<Props> = props => {
  let scroller: HTMLDivElement | undefined;
  onSettled(() => (scroller ? attachStickyHead(scroller) : undefined));

  const [model, setModel] = createSignal<string | null>(null);
  const [filter, setFilter] = createSignal<Filter>('all');
  const [sort, setSort] = createSignal<SortKey>('time');

  const modelFilter = createMemo(() => route().query.get('model'));
  const activeModel = createMemo(() => modelFilter() ?? model());

  const modelKeys = createMemo(() => [...props.modelNames.keys()].sort());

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
      if (key === 'depth') return b.depth - a.depth || (b.score ?? -1) - (a.score ?? -1);
      return b.output + b.reasoning - (a.output + a.reasoning);
    });
  });

  const toggleSort = (key: SortKey) => setSort(key);

  return (
    <main class="shell relative z-10 pt-[96px] pb-8">
      <header class="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 class="display text-[28px] text-ink sm:text-[34px]">对局</h1>
          <p class="num mt-2 text-[12px] text-ink-3">
            <span class="text-ink-2">{rows().length}</span> runs
          </p>
        </div>
      </header>

      <div class="mt-6 flex flex-wrap items-center gap-2">
        <button
          type="button"
          class="pill"
          data-active={activeModel() === null ? 'true' : 'false'}
          onClick={() => {
            setModel(null);
            if (modelFilter()) navigate('#/runs');
          }}
        >
          全部模型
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
          onClick={() => setFilter('all')}
        >
          全部
        </button>
        <button
          type="button"
          class="pill"
          data-active={filter() === 'won' ? 'true' : 'false'}
          onClick={() => setFilter('won')}
        >
          已通关
        </button>
        <button
          type="button"
          class="pill"
          data-active={filter() === 'scored' ? 'true' : 'false'}
          onClick={() => setFilter('scored')}
        >
          已计分
        </button>
      </div>

      <div ref={el => (scroller = el)} class="lb-scroll lb-table mt-5">
        <table class="w-full min-w-[1040px] border-collapse">
          <thead>
            <tr class="hairline-b">
              <th class="px-4 py-3 text-left text-[11.5px] font-normal tracking-[0.06em] text-ink-3">
                对局
              </th>
              <th class="px-4 py-3 text-left text-[11.5px] font-normal tracking-[0.06em] text-ink-3">
                模型
              </th>
              <th class="px-4 py-3 text-left text-[11.5px] font-normal tracking-[0.06em] text-ink-3">
                种子
              </th>
              <th class={th}>
                <button type="button" class="hover:text-ink-2" onClick={() => toggleSort('score')}>
                  得分
                </button>
              </th>
              <th class={th}>
                <button type="button" class="hover:text-ink-2" onClick={() => toggleSort('depth')}>
                  Ante
                </button>
              </th>
              <th class={th}>最佳单手</th>
              <th class={th}>
                <button type="button" class="hover:text-ink-2" onClick={() => toggleSort('tokens')}>
                  输出 / 推理 Token
                </button>
              </th>
              <th class={th}>用时</th>
            </tr>
          </thead>
          <tbody>
            <For
              each={rows()}
              fallback={
                <tr>
                  <td colspan={8} class="px-4 py-12 text-center text-[13px] text-ink-3">
                    没有匹配的对局
                  </td>
                </tr>
              }
            >
              {r => (
                <tr
                  class="hairline-b cursor-pointer transition-colors hover:bg-hover"
                  onClick={() => navigate(`#/run/${r.run_id}`)}
                >
                  <td class="px-4 py-4 align-middle whitespace-nowrap">
                    <span class="num text-[12.5px] text-ink-2">{r.run_id.slice(0, 16)}</span>
                    <Show when={r.won}>
                      <span class="num ml-2 rounded-full bg-gold/12 px-1.5 py-[2px] text-[10px] leading-none tracking-[0.06em] text-gold">
                        WIN
                      </span>
                    </Show>
                    <Show when={!r.scored}>
                      <span class="num ml-2 text-[10.5px] tracking-[0.04em] text-ink-3">未计分</span>
                    </Show>
                  </td>
                  <td class="px-4 py-4 align-middle text-[13px] text-ink">
                    {props.modelNames.get(r.model_key) ?? r.model_key}
                  </td>
                  <td class="num px-4 py-4 align-middle text-[12.5px] text-ink-3">{r.seed}</td>
                  <td class={td}>
                    <span class="num text-ink">{r.score === null ? '—' : r.score.toFixed(1)}</span>
                  </td>
                  <td class={td}>
                    <span class="num text-ink-2">{r.max_ante}</span>
                  </td>
                  <td class={td}>
                    <span class="num text-ink-2">{formatInt(r.best_hand)}</span>
                    <span class="ml-2 text-[11.5px] text-ink-3">{r.best_hand_type}</span>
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
    </main>
  );
};
