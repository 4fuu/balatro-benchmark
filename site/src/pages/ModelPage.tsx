import type { Component } from 'solid-js';
import { createMemo, For, Show } from 'solid-js';
import { DotBar } from '../components/DotBar';
import { RadarChart } from '../components/RadarChart';
import { GROUPS, GROUP_ZH, RADAR, formatInt, padRank } from '../lib/format';
import type { Manifest, ModelDetail } from '../lib/types';

interface Props {
  manifest: Manifest;
  model: ModelDetail;
  rank: number;
}

export const ModelPage: Component<Props> = props => {
  const axes = createMemo(() =>
    Object.entries(props.manifest.axes).map(([key, meta]) => ({
      key,
      ...meta,
      value: props.model.axes_mean[key] ?? 0,
    })),
  );

  const radar = createMemo(() =>
    RADAR.map(r => ({ ...r, value: props.model.radar[r.key] ?? 0 })),
  );

  const stats = createMemo(() => [
    { label: '胜场', value: `${props.model.wins} / ${props.model.runs_scored}` },
    { label: '平均 Ante', value: props.model.mean_ante.toFixed(1) },
    { label: '最深 Ante', value: String(props.model.max_ante) },
    { label: '最佳单手', value: formatInt(props.model.best_hand), sub: props.model.best_hand_type },
  ]);

  return (
    <main class="shell relative z-10 pt-[96px] pb-8">
      <a href="#/" class="link-quiet text-[12.5px]">
        ← 总榜
      </a>

      <header class="mt-5 flex flex-col items-start gap-6 md:flex-row md:items-end md:justify-between">
        <div>
          <div class="flex items-center gap-3">
            <span class="num text-[13px] text-ink-3">{padRank(props.rank)}</span>
            <span class="text-[12.5px] text-ink-3">{props.model.provider}</span>
            <Show when={props.model.wins > 0}>
              <span class="num rounded-full bg-gold/12 px-1.5 py-[2px] text-[10px] leading-none tracking-[0.06em] text-gold">
                WIN
              </span>
            </Show>
          </div>
          <h1 class="display mt-2 text-[32px] leading-[1.15] text-ink sm:text-[42px]">
            {props.model.name}
          </h1>
          <p class="num mt-2 text-[12.5px] text-ink-3">{props.model.model_id}</p>
        </div>

        <div class="flex items-end gap-3">
          <DotBar value={props.model.score / 100} dots={20} label={`${props.model.score} / 100`} />
          <span class="num text-[34px] leading-none text-ink">{props.model.score.toFixed(1)}</span>
        </div>
      </header>

      <section class="mt-10 grid gap-3 sm:gap-4 md:grid-cols-3">
        <For each={GROUPS}>
          {group => (
            <div class="rounded-[14px] bg-elevated p-6">
              <div class="flex items-baseline justify-between">
                <div>
                  <span class="text-[15px] text-ink">{group.zh}</span>
                  <span class="editorial ml-2 text-[15px] text-ink-3">{group.en}</span>
                </div>
                <span class="num text-[20px] text-ink">
                  {props.model.group_scores[group.key].toFixed(1)}
                  <span class="text-[12px] text-ink-3">/{group.max}</span>
                </span>
              </div>
              <div class="mt-4">
                <DotBar
                  value={props.model.group_scores[group.key] / group.max}
                  dots={16}
                  label={`${props.model.group_scores[group.key]} / ${group.max}`}
                />
              </div>
            </div>
          )}
        </For>
      </section>

      <section class="mt-12">
        <h2 class="display text-[20px] text-ink">10 轴</h2>
        <div class="mt-4">
          <For each={axes()}>
            {axis => (
              <div class="hairline-b grid grid-cols-[1fr_auto] items-center gap-6 py-4 md:grid-cols-[320px_1fr_180px]">
                <div>
                  <div class="text-[13.5px] text-ink">{axis.name}</div>
                  <div class="num mt-1 text-[11.5px] text-ink-3">
                    {axis.key} · {GROUP_ZH[axis.group]} · w {axis.weight}
                  </div>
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

      <section class="mt-12 grid gap-10 lg:grid-cols-2">
        <div>
          <h2 class="display text-[20px] text-ink">行为画像</h2>
          <div class="mt-6 mb-8 max-w-[300px]">
            <RadarChart items={radar().map(r => ({ label: r.short, value: r.value }))} />
          </div>
          <div>
            <For each={radar()}>
              {item => (
                <div class="hairline-b flex items-center justify-between gap-4 py-3.5">
                  <div>
                    <span class="text-[13.5px] text-ink">{item.zh}</span>
                    <span class="editorial ml-2 text-[13px] text-ink-3">{item.en}</span>
                  </div>
                  <div class="flex items-center gap-3">
                    <DotBar value={item.value} dots={12} label={`${Math.round(item.value * 100)}%`} />
                    <span class="num w-[30px] text-right text-[13px] text-ink-2">
                      {Math.round(item.value * 100)}
                    </span>
                  </div>
                </div>
              )}
            </For>
          </div>
        </div>

        <div>
          <h2 class="display text-[20px] text-ink">概览</h2>
          <div class="mt-4">
            <For each={stats()}>
              {stat => (
                <div class="hairline-b flex items-baseline justify-between gap-4 py-3.5">
                  <span class="text-[13.5px] text-ink-2">{stat.label}</span>
                  <span class="text-right">
                    <span class="num text-[14px] text-ink">{stat.value}</span>
                    <Show when={stat.sub}>
                      <span class="ml-2 text-[12px] text-ink-3">{stat.sub}</span>
                    </Show>
                  </span>
                </div>
              )}
            </For>
          </div>
          <a
            href={`#/runs?model=${props.model.key}`}
            class="mt-6 inline-flex items-center gap-2 text-[13.5px] text-ink underline decoration-[rgba(245,242,235,0.28)] underline-offset-[6px] transition-colors hover:decoration-ink"
          >
            查看该模型的对局
          </a>
        </div>
      </section>
    </main>
  );
};
