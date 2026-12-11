import type { Component } from 'solid-js';
import { createMemo, For, Show } from 'solid-js';
import { DotBar } from '../components/DotBar';
import {
  GROUP_ZH,
  formatCompact,
  formatDuration,
  formatInt,
  humanizeId,
  toolLabel,
} from '../lib/format';
import type { Manifest, RunDetail } from '../lib/types';

const th = 'px-4 py-3 text-right text-[11.5px] font-normal tracking-[0.06em] whitespace-nowrap text-ink-3';
const td = 'px-4 py-3.5 text-right align-middle text-[12.5px] whitespace-nowrap';

interface Props {
  manifest: Manifest;
  run: RunDetail;
  modelName: string;
}

export const RunPage: Component<Props> = props => {
  const axes = createMemo(() => {
    if (!props.run.axes) return [];
    return Object.entries(props.manifest.axes).map(([key, meta]) => ({
      key,
      ...meta,
      value: props.run.axes?.[key] ?? 0,
    }));
  });

  const board = createMemo(() => {
    const levels = Object.entries(props.run.final_board.hand_levels).filter(([, v]) => v > 1);
    return levels.sort((a, b) => b[1] - a[1]);
  });

  const tools = createMemo(() =>
    Object.entries(props.run.tool_counts).sort((a, b) => b[1] - a[1]),
  );

  const timeline = createMemo(() => props.run.timeline);

  const outcome = createMemo(() => {
    const o = props.run.outcome;
    return [
      { label: '结局', value: o.won ? '通关' : '失败' },
      { label: '最深 Ante', value: String(o.max_ante) },
      { label: '回合数', value: String(o.rounds_played) },
      { label: '最佳单手', value: formatInt(o.best_hand), sub: o.best_hand_type },
      { label: '工具调用', value: `${formatInt(o.tool_calls)}`, sub: `无效 ${o.invalid_tool_calls}` },
      { label: '用时', value: formatDuration(o.wall_time_seconds) },
    ];
  });

  return (
    <main class="shell relative z-10 pt-[96px] pb-8">
      <a href={`#/runs?model=${props.run.model_key}`} class="link-quiet text-[12.5px]">
        ← 对局
      </a>

      <header class="mt-5 flex flex-col items-start gap-6 md:flex-row md:items-end md:justify-between">
        <div>
          <div class="flex items-center gap-3">
            <span class="text-[12.5px] text-ink-3">{props.modelName}</span>
            <span class="num text-[12.5px] text-ink-3">{props.run.seed}</span>
            <Show when={props.run.outcome.won}>
              <span class="num rounded-full bg-gold/12 px-1.5 py-[2px] text-[10px] leading-none tracking-[0.06em] text-gold">
                WIN
              </span>
            </Show>
            <Show when={!props.run.scored}>
              <span class="num text-[11px] text-ink-3">未计分</span>
            </Show>
          </div>
          <h1 class="num mt-2 text-[20px] leading-[1.2] text-ink sm:text-[24px]">{props.run.run_id}</h1>
        </div>

        <Show
          when={props.run.score !== null}
          fallback={<span class="num text-[13px] text-ink-3">未计分</span>}
        >
          <div class="flex items-end gap-3">
            <DotBar value={(props.run.score ?? 0) / 100} dots={20} label={`${props.run.score} / 100`} />
            <span class="num text-[34px] leading-none text-ink">{(props.run.score ?? 0).toFixed(1)}</span>
          </div>
        </Show>
      </header>

      <section class="mt-10 grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-6">
        <For each={outcome()}>
          {item => (
            <div class="rounded-[12px] bg-elevated px-4 py-4 sm:px-5">
              <div class="text-[11.5px] text-ink-3">{item.label}</div>
              <div class="mt-2 flex items-baseline gap-2">
                <span class="num text-[17px] text-ink">{item.value}</span>
                <Show when={item.sub}>
                  <span class="truncate text-[11.5px] text-ink-3">{item.sub}</span>
                </Show>
              </div>
            </div>
          )}
        </For>
      </section>

      <Show when={axes().length > 0}>
        <section class="mt-12">
          <h2 class="display text-[20px] text-ink">10 轴</h2>
          <div class="mt-4">
            <For each={axes()}>
              {axis => (
                <div class="hairline-b grid grid-cols-[1fr_auto] items-center gap-4 py-3.5 md:grid-cols-[320px_1fr_170px]">
                  <div>
                    <span class="text-[13.5px] text-ink">{axis.name}</span>
                    <span class="num ml-2 whitespace-nowrap text-[11.5px] text-ink-3">
                      {axis.key} · {GROUP_ZH[axis.group]}
                    </span>
                  </div>
                  <p class="col-span-2 text-[12.5px] leading-[1.6] text-ink-3 md:col-span-1">
                    {axis.description}
                  </p>
                  <div class="flex items-center justify-end gap-3">
                    <DotBar value={axis.value} dots={12} label={`${Math.round(axis.value * 100)}%`} />
                    <span class="num w-[30px] text-right text-[13px] text-ink">
                      {Math.round(axis.value * 100)}
                    </span>
                  </div>
                </div>
              )}
            </For>
          </div>
        </section>
      </Show>

      <section class="mt-12 grid gap-10 lg:grid-cols-2">
        <div>
          <h2 class="display text-[20px] text-ink">终局牌组</h2>
          <div class="mt-4 space-y-5">
            <div>
              <div class="text-[11.5px] tracking-[0.06em] text-ink-3">小丑牌</div>
              <div class="mt-2 flex flex-wrap gap-2">
                <For
                  each={props.run.final_board.jokers}
                  fallback={<span class="text-[12.5px] text-ink-3">—</span>}
                >
                  {j => (
                    <span class="rounded-full bg-[rgba(245,242,235,0.05)] px-2.5 py-1 text-[12.5px] text-ink-2">
                      {humanizeId(j)}
                    </span>
                  )}
                </For>
              </div>
            </div>
            <div>
              <div class="text-[11.5px] tracking-[0.06em] text-ink-3">优惠券</div>
              <div class="mt-2 flex flex-wrap gap-2">
                <For
                  each={props.run.final_board.vouchers}
                  fallback={<span class="text-[12.5px] text-ink-3">—</span>}
                >
                  {v => (
                    <span class="rounded-full bg-[rgba(245,242,235,0.05)] px-2.5 py-1 text-[12.5px] text-ink-2">
                      {humanizeId(v)}
                    </span>
                  )}
                </For>
              </div>
            </div>
            <div>
              <div class="text-[11.5px] tracking-[0.06em] text-ink-3">牌型等级</div>
              <div class="mt-2">
                <For
                  each={board()}
                  fallback={<span class="text-[12.5px] text-ink-3">全部为初始等级</span>}
                >
                  {([name, level]) => (
                    <div class="hairline-b flex items-center justify-between py-2.5">
                      <span class="text-[13px] text-ink-2">{name}</span>
                      <span class="num text-[13px] text-ink">Lv {level}</span>
                    </div>
                  )}
                </For>
              </div>
            </div>
          </div>
        </div>

        <div>
          <h2 class="display text-[20px] text-ink">Token 用量</h2>
          <div class="mt-4">
            <For each={[
              { label: '输入', value: props.run.usage.input },
              { label: '输出', value: props.run.usage.output },
              { label: '推理', value: props.run.usage.reasoning },
              { label: '缓存读取', value: props.run.usage.cache_read },
              { label: '合计', value: props.run.usage.total },
            ]}>
              {item => (
                <div class="hairline-b flex items-baseline justify-between py-3">
                  <span class="text-[13px] text-ink-2">{item.label}</span>
                  <span class="num text-[13.5px] text-ink">{formatInt(item.value)}</span>
                </div>
              )}
            </For>
          </div>

          <h2 class="display mt-10 text-[20px] text-ink">工具调用</h2>
          <div class="mt-4">
            <For each={tools()}>
              {([name, count]) => (
                <div class="hairline-b flex items-baseline justify-between py-2.5">
                  <span class="text-[13px] text-ink-2">{toolLabel(name)}</span>
                  <span class="num text-[13px] text-ink">{count}</span>
                </div>
              )}
            </For>
          </div>
        </div>
      </section>

      <section class="mt-12">
        <div class="flex items-baseline justify-between">
          <h2 class="display text-[20px] text-ink">时间线</h2>
          <span class="num text-[12px] text-ink-3">{timeline().length} steps</span>
        </div>
        <div class="lb-scroll lb-table mt-4 max-h-[520px] overflow-y-auto">
          <table class="w-full min-w-[720px] border-collapse">
            <thead>
              <tr class="hairline-b">
                <th class="px-4 py-3 text-left text-[11.5px] font-normal tracking-[0.06em] text-ink-3">#</th>
                <th class="px-4 py-3 text-left text-[11.5px] font-normal tracking-[0.06em] text-ink-3">动作</th>
                <th class={th}>Ante</th>
                <th class={th}>回合</th>
                <th class="px-4 py-3 text-left text-[11.5px] font-normal tracking-[0.06em] text-ink-3">牌型</th>
                <th class={th}>累计得分</th>
                <th class={th}>$</th>
              </tr>
            </thead>
            <tbody>
              <For each={timeline()}>
                {e => (
                  <tr class="hairline-b">
                    <td class="num px-4 py-3.5 text-[12px] text-ink-3">{e.seq}</td>
                    <td class="px-4 py-3.5 text-[12.5px] text-ink-2">
                      {toolLabel(e.name)}
                      <Show when={!e.ok}>
                        <span class="num ml-2 text-[10.5px] text-crimson">无效</span>
                      </Show>
                    </td>
                    <td class={td}>
                      <span class="num text-ink-2">{e.ante}</span>
                    </td>
                    <td class={td}>
                      <span class="num text-ink-3">{e.round}</span>
                    </td>
                    <td class="px-4 py-3.5 text-[12.5px] text-ink-3">{e.hand_type ?? '—'}</td>
                    <td class={td}>
                      <span class="num text-ink-2">
                        {e.score_total === null ? '—' : formatCompact(e.score_total)}
                      </span>
                    </td>
                    <td class={td}>
                      <span class="num text-ink-3">{e.dollars}</span>
                    </td>
                  </tr>
                )}
              </For>
            </tbody>
          </table>
        </div>
      </section>
    </main>
  );
};
