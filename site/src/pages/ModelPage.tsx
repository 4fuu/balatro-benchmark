import type { Component } from 'solid-js';
import { createMemo, createSignal, For, onSettled, Show } from 'solid-js';
import { DotBar } from '../components/DotBar';
import { RadarChart } from '../components/RadarChart';
import { ScoreNumber } from '../components/ScoreNumber';
import { AXIS_LABEL, COPY, GROUP_LABEL, RADAR_LABEL, RADAR_ORDER, endingLabel, handName, t } from '../lib/i18n';
import { formatCompact, formatInt, padRank } from '../lib/format';
import { afterFlush, panelEnter, revealOnScroll } from '../lib/motion';
import { navigate } from '../lib/router';
import type { GroupKey, Manifest, ModelDetail } from '../lib/types';

const GROUP_MAX: Record<GroupKey, number> = { outcome: 60, strategy: 28, execution: 12 };
const GROUP_ORDER: GroupKey[] = ['outcome', 'strategy', 'execution'];
const MAX_ANTE = 9;

type Tab = 'axes' | 'runs';

interface Props {
  manifest: Manifest;
  model: ModelDetail;
  rank: number;
}

export const ModelPage: Component<Props> = props => {
  let root: HTMLElement | undefined;
  let panel: HTMLDivElement | undefined;

  onSettled(() => {
    const cleanups: Array<() => void> = [];
    if (root) cleanups.push(revealOnScroll(root));
    return () => cleanups.forEach(fn => fn());
  });

  const [tab, setTab] = createSignal<Tab>('axes');

  const axesByGroup = createMemo(() => {
    const map = new Map<GroupKey, Array<{ key: string; weight: number; value: number; description: string }>>();
    for (const [key, meta] of Object.entries(props.manifest.axes)) {
      const list = map.get(meta.group) ?? [];
      list.push({ key, weight: meta.weight, value: props.model.axes_mean[key] ?? 0, description: meta.description });
      map.set(meta.group, list);
    }
    return map;
  });

  const radar = createMemo(() =>
    RADAR_ORDER.map(key => ({
      key,
      label: t(RADAR_LABEL[key]),
      value: props.model.radar[key] ?? 0,
    })),
  );

  const facts = createMemo(() => [
    {
      label: t(COPY.model.wins),
      value: `${props.model.wins} / ${props.model.runs_scored}`,
    },
    { label: t(COPY.model.meanAnte), value: props.model.mean_ante.toFixed(1) },
    { label: t(COPY.model.maxAnte), value: String(props.model.max_ante) },
    {
      label: t(COPY.model.bestHand),
      value: formatInt(props.model.best_hand),
      sub: handName(props.model.best_hand_type),
    },
    {
      label: t(COPY.model.tokens),
      value: `${formatCompact(props.model.usage.output)} / ${formatCompact(props.model.usage.reasoning)}`,
    },
  ]);

  const runs = createMemo(() =>
    [...props.model.runs].sort((a, b) => (a.seed < b.seed ? -1 : a.seed > b.seed ? 1 : 0)),
  );

  const switchTab = (next: Tab) => {
    if (tab() === next) return;
    setTab(next);
    afterFlush(() => {
      if (panel) panelEnter(panel);
    });
  };

  return (
    <main ref={el => (root = el)} class="shell relative z-10 pt-[96px] pb-8">
      <a href="#/" class="link-quiet text-[12.5px]">
        ← {t(COPY.model.back)}
      </a>

      <header data-reveal class="mt-5 flex flex-col items-start gap-6 md:flex-row md:items-end md:justify-between">
        <div>
          <div class="flex items-center gap-3">
            <span class="num text-[13px] text-ink-3">{padRank(props.rank)}</span>
            <span class="text-[12.5px] text-ink-3">{props.model.provider}</span>
            <Show when={props.model.wins > 0}>
              <span class="rounded-full bg-gold/12 px-1.5 py-[2px] text-[10px] leading-none tracking-[0.04em] text-gold">
                {t(COPY.badge.win)}
              </span>
            </Show>
          </div>
          <h1 class="display mt-2 text-[32px] leading-[1.15] text-ink sm:text-[42px]">{props.model.name}</h1>
          <p class="num mt-2 text-[12.5px] text-ink-3">{props.model.model_id}</p>
        </div>

        <div class="flex items-end gap-3">
          <DotBar value={props.model.score / 100} dots={20} label={`${props.model.score} / 100`} />
          <ScoreNumber value={props.model.score} class="text-[34px] leading-none text-ink" />
        </div>
      </header>

      <section class="mt-10 grid items-start gap-8 lg:grid-cols-[1fr_380px]">
        <div data-reveal-group class="rounded-[14px] bg-elevated px-6 py-2">
          <For each={GROUP_ORDER}>
            {group => (
              <div data-reveal class="hairline-b flex items-center gap-6 py-5 last:border-b-0">
                <div class="w-[140px] shrink-0">
                  <div class="text-[14px] text-ink">{t(GROUP_LABEL[group])}</div>
                  <div class="mt-1.5 text-[24px] leading-none text-ink">
                    <ScoreNumber value={props.model.group_scores[group]} />
                    <span class="num text-[12px] text-ink-3">/{GROUP_MAX[group]}</span>
                  </div>
                </div>
                <div class="flex-1">
                  <DotBar
                    value={props.model.group_scores[group] / GROUP_MAX[group]}
                    dots={24}
                    label={`${props.model.group_scores[group]} / ${GROUP_MAX[group]}`}
                  />
                </div>
              </div>
            )}
          </For>
        </div>

        <div class="flex flex-col gap-6">
          <div data-reveal class="rounded-[14px] bg-elevated px-5 py-4">
            <div class="text-[12px] text-ink-3">{t(COPY.model.behavior)}</div>
            <div class="mx-auto mt-2 max-w-[260px]">
              <RadarChart items={radar().map(r => ({ label: r.label, value: r.value }))} />
            </div>
          </div>

          <div data-reveal class="rounded-[14px] bg-elevated px-5 py-2">
            <For each={facts()}>
              {fact => (
                <div class="hairline-b flex items-baseline justify-between gap-4 py-3 last:border-b-0">
                  <span class="text-[12.5px] text-ink-2">{fact.label}</span>
                  <span class="text-right">
                    <span class="num text-[13.5px] text-ink">{fact.value}</span>
                    <Show when={fact.sub}>
                      <span class="ml-2 text-[11.5px] text-ink-3">{fact.sub}</span>
                    </Show>
                  </span>
                </div>
              )}
            </For>
          </div>
        </div>
      </section>

      <nav class="tabbar mt-12" role="tablist">
        <button
          type="button"
          role="tab"
          data-active={tab() === 'axes' ? 'true' : 'false'}
          onClick={() => switchTab('axes')}
        >
          {t(COPY.model.axesTab)}
        </button>
        <button
          type="button"
          role="tab"
          data-active={tab() === 'runs' ? 'true' : 'false'}
          onClick={() => switchTab('runs')}
        >
          {t(COPY.model.runsTab)}
        </button>
      </nav>

      <div ref={el => (panel = el)} class="mt-7">
        <Show when={tab() === 'axes'}>
          <div class="grid gap-4 lg:grid-cols-3">
            <For each={GROUP_ORDER}>
              {group => (
                <div class="rounded-[14px] bg-elevated p-5">
                  <div class="flex items-baseline justify-between">
                    <span class="text-[14px] text-ink">{t(GROUP_LABEL[group])}</span>
                    <span class="num text-[12px] text-ink-3">/{GROUP_MAX[group]}</span>
                  </div>
                  <div class="mt-3">
                    <For each={axesByGroup().get(group) ?? []}>
                      {axis => (
                        <div class="hairline-b py-3.5 last:border-b-0" title={axis.description}>
                          <div class="flex items-baseline justify-between gap-3">
                            <span class="truncate text-[13px] text-ink">
                              {t(AXIS_LABEL[axis.key] ?? { zh: axis.key, en: axis.key })}
                            </span>
                            <span class="num shrink-0 text-[11px] text-ink-3">
                              {Math.round(axis.weight * 100)}%
                            </span>
                          </div>
                          <div class="mt-2.5 flex items-center justify-between gap-3">
                            <DotBar
                              value={axis.value}
                              dots={12}
                              label={`${Math.round(axis.value * 100)}%`}
                            />
                            <span class="num w-[24px] text-right text-[12.5px] text-ink">
                              {Math.round(axis.value * 100)}
                            </span>
                          </div>
                        </div>
                      )}
                    </For>
                  </div>
                </div>
              )}
            </For>
          </div>
        </Show>

        <Show when={tab() === 'runs'}>
          <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
            <For
              each={runs()}
              fallback={<p class="text-[13px] text-ink-3">{t(COPY.model.noRuns)}</p>}
            >
              {run => (
                <button
                  type="button"
                  class="group cursor-pointer rounded-[12px] bg-elevated p-4 text-left transition-colors hover:bg-hover"
                  onClick={() => navigate(`#/run/${run.run_id}`)}
                >
                  <div class="flex items-center justify-between">
                    <span class="num text-[12px] text-ink-3">{run.seed}</span>
                    <span
                      class={[
                        'rounded-full px-1.5 py-[2px] text-[10px] leading-none tracking-[0.04em]',
                        run.won ? 'bg-gold/12 text-gold' : run.scored ? 'text-ink-3' : 'text-ink-3',
                      ].join(' ')}
                    >
                      {run.scored ? endingLabel('', run.won) : t(COPY.badge.unscored)}
                    </span>
                  </div>

                  <div class="mt-4 flex items-end gap-1">
                    <For each={Array.from({ length: MAX_ANTE }, (_, i) => i)}>
                      {i => (
                        <span
                          class="block w-[8px] rounded-t-[2px]"
                          style={{
                            height: `${10 + i * 3}px`,
                            'background-color':
                              i < run.depth ? 'var(--color-cobalt)' : 'rgba(245, 242, 235, 0.08)',
                          }}
                        />
                      )}
                    </For>
                    <span class="num ml-auto text-[22px] leading-none text-ink transition-colors group-hover:text-cobalt">
                      {run.score === null ? '—' : run.score.toFixed(1)}
                    </span>
                  </div>
                  <div class="mt-3 text-[11.5px] text-ink-3">
                    <span class="num text-ink-2">{run.depth}</span>/{MAX_ANTE}
                  </div>
                </button>
              )}
            </For>
          </div>
        </Show>
      </div>
    </main>
  );
};

