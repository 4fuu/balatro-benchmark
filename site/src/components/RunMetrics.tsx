import type { Component } from 'solid-js';
import { createMemo, Errored, For, Loading, Show } from 'solid-js';
import { compareColor, formatSigned } from '../lib/compare';
import { COPY, formatPair, t } from '../lib/i18n';
import { summarizeRuns, type RunMetricGroup } from '../lib/runMetrics';
import type { ModelDetail, RunIndexEntry } from '../lib/types';
import { toneOf } from './LineChart';

interface Props {
  samples: Pick<ModelDetail, 'key' | 'name' | 'runs'>[];
  runIndex: () => RunIndexEntry[];
}

const change = (value: number | null, base: number | null) =>
  value === null || !base ? '—' : `${formatSigned(Math.round((value / base - 1) * 1000) / 10)}%`;

const Detail: Component<{ group: RunMetricGroup }> = (props) => (
  <article class="rounded-[14px] bg-elevated px-5 py-4">
    <h3 class="text-[15px] font-medium">{t(props.group.title)}</h3>
    <dl class="mt-3">
      <For each={props.group.rows}>
        {(row, i) => (
          <div
            class={
              i() === 0
                ? 'mb-1 flex flex-col-reverse gap-1 pb-3'
                : 'flex items-baseline justify-between gap-3 border-t border-hairline py-2.5 last:pb-0'
            }
          >
            <dt class="text-[12.5px] text-ink-2">{t(row.label)}</dt>
            <dd
              class={
                i() === 0 ? 'num text-[26px] tracking-tight text-gold' : 'num text-[13px] whitespace-nowrap'
              }
            >
              {row.value === null ? '—' : row.format(row.value)}
            </dd>
          </div>
        )}
      </For>
    </dl>
  </article>
);

const MetricsBody: Component<Props & { family: string }> = (props) => {
  const summaries = createMemo(() => props.samples.map((sample) => summarizeRuns(sample, props.runIndex())));
  const groups = createMemo(() => summaries().find((summary) => summary !== null) ?? []);
  const pair = () => props.samples.length === 2;
  const layout = () =>
    props.samples.length === 1 ? 'md:grid-cols-2 xl:grid-cols-4' : pair() ? 'lg:grid-cols-2' : '';

  return (
    <div class={`grid gap-4 ${layout()}`}>
      <For
        each={groups()}
        fallback={<p>{t({ zh: '逐局数据不全，暂时无法计算。', en: 'Incomplete game data.' })}</p>}
      >
        {(group, g) => (
          <Show when={props.samples.length > 1} fallback={<Detail group={group} />}>
            <article class="min-w-0 rounded-[14px] bg-elevated px-3 py-2 sm:px-5">
              <div class="overflow-x-auto">
                <table
                  class="w-full table-fixed border-collapse text-right"
                  style={{ 'min-width': pair() ? undefined : `${155 + props.samples.length * 155}px` }}
                >
                  <thead>
                    <tr class="align-bottom">
                      <th
                        scope="col"
                        class={`sticky left-0 bg-elevated py-3 text-left text-[14px] font-medium sm:text-[15px] ${pair() ? 'w-[36%] sm:w-[30%]' : 'w-[124px] sm:w-[174px]'}`}
                      >
                        {t(group.title)}
                      </th>
                      <For each={props.samples}>
                        {(sample, i) => (
                          <th
                            scope="col"
                            aria-label={sample.name}
                            class="py-3 pl-1 text-[12px] leading-snug font-normal wrap-anywhere sm:text-[13px]"
                            style={{ color: toneOf(compareColor(i())) }}
                          >
                            <span class="legend-mark mr-1.5 inline-block" aria-hidden="true" />
                            {sample.name.slice(props.family.length)}
                            <Show when={!summaries()[i()]}>
                              <span class="block">{t({ zh: '数据不全', en: 'Incomplete' })}</span>
                            </Show>
                          </th>
                        )}
                      </For>
                      <Show when={pair()}>
                        <th
                          scope="col"
                          class="hidden w-[18%] py-3 text-[12px] font-normal text-ink-2 sm:table-cell"
                        >
                          {t({ zh: '变化', en: 'Change' })}
                        </th>
                      </Show>
                    </tr>
                  </thead>
                  <tbody>
                    <For each={group.rows}>
                      {(row, r) => {
                        const values = createMemo(() =>
                          summaries().map((summary) => summary?.[g()].rows[r()].value ?? null),
                        );
                        return (
                          <tr class="border-t border-hairline">
                            <th
                              scope="row"
                              class="sticky left-0 bg-elevated py-2 pr-1 text-left text-[12px] leading-snug font-normal text-ink-2 sm:py-2.5 sm:text-[13px]"
                            >
                              {t(row.label)}
                            </th>
                            <For each={values()}>
                              {(value, i) => (
                                <td class="num py-2 align-top text-[12px] whitespace-nowrap sm:py-2.5 sm:text-[13px]">
                                  {value === null ? '—' : row.format(value)}
                                  <Show when={i() > 0}>
                                    <span class={`block text-[11px] text-ink-2 ${pair() ? 'sm:hidden' : ''}`}>
                                      {change(value, values()[0])}
                                    </span>
                                  </Show>
                                </td>
                              )}
                            </For>
                            <Show when={pair()}>
                              <td class="num hidden text-[12px] text-gold sm:table-cell">
                                {change(values()[1], values()[0])}
                              </td>
                            </Show>
                          </tr>
                        );
                      }}
                    </For>
                  </tbody>
                </table>
              </div>
            </article>
          </Show>
        )}
      </For>
    </div>
  );
};

export const RunMetrics: Component<Props> = (props) => {
  const family = createMemo(() => {
    if (props.samples.length !== 2) return '';
    const [first, second] = props.samples;
    const prefix = first.name.slice(0, first.name.lastIndexOf(' ') + 1);
    return second.name.slice(0, second.name.lastIndexOf(' ') + 1) === prefix ? prefix : '';
  });
  return (
    <section data-run-metrics class="mt-10">
      <div class="mb-4 flex flex-wrap items-baseline justify-between gap-2">
        <h2 class="display text-[20px] sm:text-[22px]">{t({ zh: '对局指标', en: 'Run metrics' })}</h2>
        <p class="text-[12px] text-ink-2">
          <Show when={family()}>{family()} · </Show>
          {formatPair(
            props.samples.length > 1
              ? { zh: '同种子 {n} 局 · 相对首列变化', en: '{n} matched games · Change vs first model' }
              : { zh: '已计分 {n} 局', en: '{n} scored games' },
            { n: props.samples[0]?.runs.length ?? 0 },
          )}
        </p>
      </div>
      <Show when={props.samples.length > 2}>
        <p class="mb-2 text-xs text-ink-2 md:hidden">{t(COPY.runs.scrollHint)}</p>
      </Show>
      <Loading
        fallback={
          <p role="status" class="text-sm text-ink-2">
            {t({ zh: '正在加载对局指标…', en: 'Loading metrics…' })}
          </p>
        }
      >
        <Errored
          fallback={() => (
            <p role="alert">
              {t({ zh: '指标加载失败，请稍后重试。', en: 'Could not load metrics. Please try again.' })}
            </p>
          )}
        >
          <MetricsBody samples={props.samples} runIndex={props.runIndex} family={family()} />
        </Errored>
      </Loading>
      <p class="mt-3 text-[12px] leading-relaxed text-ink-2">
        {t({
          zh: '输出 Token 含推理，输入不含缓存。整局吞吐按输出量除以总耗时计算，包括工具调用和等待时间。',
          en: 'Output includes reasoning. Input excludes cache. Throughput uses output tokens over full game time, including tool calls and waits.',
        })}
      </p>
    </section>
  );
};
