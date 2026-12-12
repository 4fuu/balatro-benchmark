import type { Component } from 'solid-js';
import { createMemo, createSignal, For, onSettled, Show } from 'solid-js';
import { DotBar } from '../components/DotBar';
import { V2Overview, V2PanelStrip, V2Performance, V2Runs } from '../components/ModelV2';
import { ProviderMark } from '../components/ProviderMark';
import { RadarChart } from '../components/RadarChart';
import { ScoreNumber } from '../components/ScoreNumber';
import { AXIS_LABEL, COPY, GROUP_LABEL, RADAR_LABEL, RADAR_ORDER, endingLabel, handName, t } from '../lib/i18n';
import { formatCompact, formatDuration, formatInt, formatPercent, padRank, totalTokens } from '../lib/format';
import { afterFlush, panelEnter, revealOnScroll } from '../lib/motion';
import { navigate, withBatch } from '../lib/router';
import type { GroupKey, Manifest, ModelDetail } from '../lib/types';

const GROUP_ORDER: GroupKey[] = ['outcome', 'strategy', 'execution'];
const MAX_ANTE = 9;

function groupMax(manifest: Manifest, group: GroupKey): number {
  return Math.round((manifest.groups[group]?.weight ?? 0) * 100);
}

type Tab = 'axes' | 'runs';

interface Props {
  manifest: Manifest;
  model: ModelDetail;
  rank: number;
}

const CardHead: Component<{ title: string; meta?: string }> = props => (
  <div class="flex items-baseline justify-between gap-3">
    <h2 class="text-[12px] tracking-[0.06em] text-ink-3">{props.title}</h2>
    <Show when={props.meta}>
      <span class="num text-[11.5px] text-ink-3">{props.meta}</span>
    </Show>
  </div>
);

export const ModelPage: Component<Props> = props => {
  let root: HTMLElement | undefined;
  let panel: HTMLDivElement | undefined;

  onSettled(() => {
    const cleanups: Array<() => void> = [];
    if (root) cleanups.push(revealOnScroll(root));
    return () => cleanups.forEach(fn => fn());
  });

  const [tab, setTab] = createSignal<Tab>('axes');
  const isV2 = createMemo(() => props.manifest.standard === 'v2');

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

  const tokenTotal = createMemo(() => totalTokens(props.model.usage));

  const tokenParts = createMemo(() => {
    const u = props.model.usage;
    const total = tokenTotal();
    return [
      { label: t(COPY.run.tokenInput), value: u.input, share: u.input / total, nested: false },
      { label: t(COPY.run.tokenOutputIncl), value: u.output, share: u.output / total, nested: false },
      { label: t(COPY.run.tokenReasoning), value: u.reasoning, share: u.reasoning / total, nested: true },
      { label: t(COPY.run.tokenCache), value: u.cache_read, share: u.cache_read / total, nested: false },
    ];
  });

  const facts = createMemo(() => [
    {
      label: t(COPY.model.wins),
      value: `${props.model.wins} / ${props.model.runs_scored}`,
      sub: formatPercent(props.model.win_rate, 0),
      gold: props.model.wins > 0,
    },
    { label: t(COPY.model.meanAnte), value: props.model.mean_ante.toFixed(2) },
    { label: t(COPY.model.maxAnte), value: String(props.model.max_ante) },
    {
      label: t(COPY.model.bestHand),
      value: formatInt(props.model.best_hand),
      sub: handName(props.model.best_hand_type),
    },
    { label: t(COPY.record.invalidRate), value: formatPercent(props.model.invalid_rate, 2) },
    { label: t(COPY.run.duration), value: formatDuration(props.model.wall_time_seconds) },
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
      <a href={withBatch('#/')} class="link-quiet text-[12.5px]">
        ← {t(COPY.model.back)}
      </a>

      <header data-reveal class="mt-5 flex flex-col items-start gap-6 md:flex-row md:items-end md:justify-between">
        <div class="w-full min-w-0 md:flex-1">
          <div class="flex min-w-0 flex-wrap items-center gap-3">
            <span class="num text-[13px] text-ink-3">{padRank(props.rank)}</span>
            <ProviderMark provider={props.model.provider} />
            <Show when={props.model.wins > 0}>
              <span class="rounded-full bg-gold/12 px-1.5 py-[2px] text-[10px] leading-none tracking-[0.04em] text-gold">
                {t(COPY.badge.win)}
              </span>
            </Show>
          </div>
          <h1 class="display mt-2 break-words text-[32px] leading-[1.15] text-ink sm:text-[42px]">
            {props.model.name}
          </h1>
          <p class="num mt-2 break-all text-[12.5px] text-ink-3">{props.model.model_id}</p>
        </div>

        <div class="flex shrink-0 items-end gap-3">
          <DotBar value={props.model.score / 100} dots={20} label={`${props.model.score} / 100`} />
          <ScoreNumber value={props.model.score} class="text-[34px] leading-none text-ink" />
        </div>
      </header>

      <section data-reveal-group class="bento mt-10">
        {/* Top left: v1 groups, or the v2 diagnostics that explain the score */}
        <article data-reveal class="bento-card">
          <Show when={isV2()}>
            <V2Overview model={props.model} />
          </Show>
          <Show when={!isV2()}>
            <CardHead
              title={t(COPY.model.overview)}
              meta={`${props.model.score.toFixed(1)} / 100`}
            />
            <div class="mt-4 flex flex-1 flex-col">
              <For each={GROUP_ORDER}>
                {group => (
                  <div class="hairline-b flex flex-1 items-center gap-6 py-4 last:border-b-0">
                    <div class="w-[112px] shrink-0">
                      <div class="text-[14px] text-ink">{t(GROUP_LABEL[group])}</div>
                      <div class="mt-1.5 text-[22px] leading-none text-ink">
                        <ScoreNumber value={props.model.group_scores[group]} />
                        <span class="num text-[12px] text-ink-3">
                          /{groupMax(props.manifest, group)}
                        </span>
                      </div>
                    </div>
                    <div class="w-0 min-w-0 flex-1">
                      <DotBar
                        value={props.model.group_scores[group] / groupMax(props.manifest, group)}
                        dots={24}
                        label={`${props.model.group_scores[group]} / ${groupMax(
                          props.manifest,
                          group,
                        )}`}
                      />
                    </div>
                  </div>
                )}
              </For>
            </div>
          </Show>
        </article>

        {/* Top right: behaviour radar */}
        <article data-reveal class="bento-card">
          <CardHead title={t(COPY.model.behavior)} />
          <div class="flex flex-1 items-center justify-center">
            <div class="w-full max-w-[300px]">
              <RadarChart items={radar().map(r => ({ label: r.label, value: r.value }))} />
            </div>
          </div>
        </article>

        {/* Bottom left: token breakdown and the per-seed depth strip */}
        <article data-reveal class="bento-card">
          <CardHead title={t(COPY.model.tokens)} meta={formatCompact(tokenTotal())} />
          <div class="mt-3">
            <For each={tokenParts()}>
              {part => (
                <div class={['hairline-b py-2.5 last:border-b-0', part.nested ? 'pl-3' : ''].join(' ')}>
                  <div class="flex items-baseline justify-between gap-3">
                    <span class={['text-[12.5px]', part.nested ? 'text-ink-3' : 'text-ink-2'].join(' ')}>
                      {part.nested ? `↳ ${part.label}` : part.label}
                    </span>
                    <span class="flex items-baseline gap-2">
                      <span class="num text-[10.5px] text-ink-3">{formatPercent(part.share, 1)}</span>
                      <span class={['num text-[13px]', part.nested ? 'text-ink-3' : 'text-ink'].join(' ')}>
                        {formatInt(part.value)}
                      </span>
                    </span>
                  </div>
                  <div class="mt-2 h-[2px] w-full bg-[rgba(245,242,235,0.06)]">
                    <div
                      class={['h-[2px]', part.nested ? 'bg-gold/50' : 'bg-cobalt'].join(' ')}
                      style={{ width: `${Math.max(1.5, part.share * 100)}%` }}
                    />
                  </div>
                </div>
              )}
            </For>
          </div>

          <Show when={isV2()}>
            <div class="mt-5">
              <V2PanelStrip model={props.model} />
            </div>
          </Show>
          <Show when={!isV2()}>
            <div class="mt-5">
              <CardHead
                title={t(COPY.model.seedStrip)}
                meta={`${props.model.runs_scored} / ${runs().length}`}
              />
              <div class="mt-3 grid grid-cols-10 gap-1.5">
                <For each={runs()}>
                  {run => (
                    <button
                      type="button"
                      title={`${run.seed} · ${run.depth}/${MAX_ANTE}`}
                      aria-label={`${run.seed} · ${run.depth}/${MAX_ANTE}`}
                      class="group flex cursor-pointer flex-col items-center gap-1.5"
                      onClick={() => navigate(withBatch(`#/run/${run.run_id}`))}
                    >
                      <span class="flex h-[62px] w-full flex-col-reverse gap-[2px]">
                        <For each={Array.from({ length: MAX_ANTE }, (_, i) => i)}>
                          {i => (
                            <span
                              class="block w-full flex-1 rounded-[1px] transition-colors"
                              style={{
                                'background-color':
                                  i < run.depth
                                    ? run.won
                                      ? 'var(--color-gold)'
                                      : run.scored
                                        ? 'var(--color-cobalt)'
                                        : 'rgba(245, 242, 235, 0.22)'
                                    : 'rgba(245, 242, 235, 0.07)',
                              }}
                            />
                          )}
                        </For>
                      </span>
                      <span class="num text-[10.5px] text-ink-2 transition-colors group-hover:text-ink">
                        {run.depth}
                      </span>
                      <span class="num w-full truncate text-center text-[9px] tracking-tighter text-ink-3">
                        {run.seed}
                      </span>
                    </button>
                  )}
                </For>
              </div>
            </div>
          </Show>
        </article>

        {/* Bottom right: the core record */}
        <article data-reveal class="bento-card">
          <CardHead title={t(COPY.columns.record)} />
          <div class="mt-3 flex flex-1 flex-col">
            <For each={facts()}>
              {fact => (
                <div class="hairline-b flex flex-1 items-baseline justify-between gap-4 py-3 last:border-b-0">
                  <span class="text-[12.5px] text-ink-2">{fact.label}</span>
                  <span class="flex items-baseline gap-2 text-right">
                    <Show when={fact.sub}>
                      <span class="text-[11.5px] text-ink-3">{fact.sub}</span>
                    </Show>
                    <span class={['num text-[13.5px]', fact.gold ? 'text-gold' : 'text-ink'].join(' ')}>
                      {fact.value}
                    </span>
                  </span>
                </div>
              )}
            </For>
          </div>
        </article>
      </section>

      <nav class="tabbar mt-12" role="tablist">
        <button
          type="button"
          role="tab"
          data-active={tab() === 'axes' ? 'true' : 'false'}
          onClick={() => switchTab('axes')}
        >
          {t(isV2() ? COPY.board.diagnostics : COPY.model.axesTab)}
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
          <Show when={isV2()}>
            <V2Performance model={props.model} />
          </Show>
          <Show when={!isV2()}>
            <div class="grid gap-4 lg:grid-cols-3">
              <For each={GROUP_ORDER}>
                {group => (
                  <div class="rounded-[14px] bg-elevated p-5">
                    <div class="flex items-baseline justify-between">
                      <span class="text-[14px] text-ink">{t(GROUP_LABEL[group])}</span>
                      <span class="num text-[12px] text-ink-3">
                        /{groupMax(props.manifest, group)}
                      </span>
                    </div>
                    <div class="mt-3">
                      <For each={axesByGroup().get(group) ?? []}>
                        {axis => (
                          <div
                            class="hairline-b py-3.5 last:border-b-0"
                            title={axis.description}
                          >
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
        </Show>

        <Show when={tab() === 'runs'}>
          <Show when={isV2()}>
            <V2Runs model={props.model} />
          </Show>
          <Show when={!isV2()}>
            <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
              <For
                each={runs()}
                fallback={<p class="text-[13px] text-ink-3">{t(COPY.model.noRuns)}</p>}
              >
                {run => (
                  <button
                    type="button"
                    class="group cursor-pointer rounded-[12px] bg-elevated p-4 text-left transition-colors hover:bg-hover"
                    onClick={() => navigate(withBatch(`#/run/${run.run_id}`))}
                  >
                    <div class="flex items-center justify-between">
                      <span class="num text-[12px] text-ink-3">{run.seed}</span>
                      <span
                        class={[
                          'rounded-full px-1.5 py-[2px] text-[10px] leading-none tracking-[0.04em]',
                          run.won
                            ? 'bg-gold/12 text-gold'
                            : run.scored
                              ? 'text-ink-3'
                              : 'text-ink-3',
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
                                i < run.depth
                                  ? 'var(--color-cobalt)'
                                  : 'rgba(245, 242, 235, 0.08)',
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
        </Show>
      </div>
    </main>
  );
};
