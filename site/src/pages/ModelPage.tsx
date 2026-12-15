import type { Component } from 'solid-js';
import { createMemo, createSignal, For, onSettled, Show } from 'solid-js';
import { AxisMeters } from '../components/AxisMeters';
import { DitherMeter } from '../components/DitherMeter';
import { V2Overview, V2PanelStrip, V2Performance, V2Runs } from '../components/ModelV2';
import { ProvisionalMark } from '../components/ProvisionalMark';
import { ProviderMark } from '../components/ProviderMark';
import { RadarChart } from '../components/RadarChart';
import { RunMetrics } from '../components/RunMetrics';
import { ScoreNumber } from '../components/ScoreNumber';
import { StageBars } from '../components/StageBars';
import { TokenUsage } from '../components/TokenUsage';
import { manifestGameCount } from '../lib/sequences';
import { COPY, GROUP_LABEL, RADAR_LABEL, RADAR_ORDER, endingLabel, handName, t } from '../lib/i18n';
import { entrySource, entryView, rememberEntryView, restoreEntryScroll } from '../lib/entry';
import { formatDuration, formatInt, formatPercent, padRank, totalTokens } from '../lib/format';
import { barDelay, ditherBarTexture } from '../lib/dither';
import { afterFlush, createDitherReveal, ditherDelay, panelEnter, revealOnScroll } from '../lib/motion';
import { isPlainClick, navigate, returnToSource, withBatch } from '../lib/router';
import type { GroupKey, Manifest, ModelDetail, RunIndexEntry } from '../lib/types';

const GROUP_ORDER: GroupKey[] = ['outcome', 'strategy', 'execution'];
const MAX_ANTE = 9;
const TESTED_LABEL = { zh: '测试月份', en: 'Tested' };
const TESTED_TITLE = { zh: '计分对局开局所在的 UTC 月份', en: 'UTC months of scored run starts' };
const RUN_START_PREFIX = /^(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})(\d{2})Z-.+/;

function testedMonthRange(runs: ModelDetail['runs']): string | null {
  const months = new Set<string>();
  for (const run of runs) {
    if (!run.scored) continue;
    const match = RUN_START_PREFIX.exec(run.run_id);
    if (!match) continue;
    const [, year, month, day, hour, minute, second] = match;
    const stamp = `${year}-${month}-${day}T${hour}:${minute}:${second}.000Z`;
    const start = new Date(stamp);
    if (Number.isFinite(start.getTime()) && start.toISOString() === stamp) {
      months.add(`${year}-${month}`);
    }
  }
  const sorted = [...months].sort();
  if (!sorted.length) return null;
  return sorted.length === 1 ? sorted[0] : `${sorted[0]} – ${sorted.at(-1)}`;
}

function groupMax(manifest: Manifest, group: GroupKey): number {
  return Math.round((manifest.groups[group]?.weight ?? 0) * 100);
}

type Tab = 'axes' | 'runs';

interface Props {
  manifest: Manifest;
  model: ModelDetail;
  rank: number;
  runIndex: () => RunIndexEntry[];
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
  const revealBars = createDitherReveal();
  const revealRuns = createDitherReveal();
  const source = entrySource();
  const backHref = () => (source?.kind === 'home' ? source.href : withBatch('#/'));

  onSettled(() => {
    const cleanups: Array<() => void> = [];
    restoreEntryScroll();
    if (root) cleanups.push(revealOnScroll(root));
    return () => cleanups.forEach(fn => fn());
  });

  const savedTab = entryView()?.tab;
  const [tab, setTab] = createSignal<Tab>(savedTab === 'runs' ? 'runs' : 'axes');
  const isV2 = createMemo(() => props.manifest.standard === 'v2');
  const tested = createMemo(() => testedMonthRange(props.model.runs));

  const radar = createMemo(() =>
    RADAR_ORDER.map(key => ({
      key,
      label: t(RADAR_LABEL[key]),
      value: props.model.radar[key] ?? 0,
    })),
  );

  const tokenTotal = createMemo(() => totalTokens(props.model.usage));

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

  const metricsSamples = createMemo<Array<Pick<ModelDetail, 'key' | 'name' | 'runs'>>>(() => [
    {
      key: props.model.key,
      name: props.model.name,
      runs: props.model.runs.filter(run => run.scored),
    },
  ]);

  const switchTab = (next: Tab) => {
    if (tab() === next) return;
    setTab(next);
    rememberEntryView('model', { tab: next });
    afterFlush(() => {
      if (panel) panelEnter(panel);
    });
  };

  return (
    <main ref={el => (root = el)} class="shell relative z-10 pt-[96px] pb-8">
      <a
        href={backHref()}
        onClick={event => {
          if (!isPlainClick(event) || source?.kind !== 'home') return;
          event.preventDefault();
          if (!returnToSource()) navigate(source.href);
        }}
        class="link-quiet text-[12.5px]"
      >
        ← {t(COPY.model.back)}
      </a>

      <header data-reveal class="mt-5 flex flex-col items-start gap-6 md:flex-row md:items-end md:justify-between">
        <div class="w-full min-w-0 md:flex-1">
          <div class="flex min-w-0 flex-wrap items-center gap-3">
            <span class="num text-[13px] text-ink-3">{padRank(props.rank)}</span>
            <ProviderMark provider={props.model.provider} />
            <Show when={props.model.wins > 0}>
              <span class="outcome" data-won>
                {t(COPY.badge.win)}
              </span>
            </Show>
          </div>
          <h1 class="display mt-2 break-words text-[32px] leading-[1.15] text-ink sm:text-[42px]">
            {props.model.name}
          </h1>
          <p class="num mt-2 break-all text-[12.5px] text-ink-3">{props.model.model_id}</p>
          <Show when={tested()}>
            <p
              class="mt-1.5 flex flex-wrap items-baseline gap-x-1.5 gap-y-0.5 text-[11.5px] leading-[1.5] text-ink-3"
              title={t(TESTED_TITLE)}
            >
              <span>{t(TESTED_LABEL)}</span>
              <span class="num whitespace-nowrap text-ink-2">{tested()}</span>
            </p>
          </Show>
        </div>

        <div class="solo-score flex shrink-0 items-center gap-3">
          <span class="block w-[160px]">
            <DitherMeter value={props.model.score / 100} label={`${props.model.score} / 100`} />
          </span>
          <ScoreNumber value={props.model.score} class="text-[34px] leading-none text-ink">
            <ProvisionalMark model={props.model} totalGames={manifestGameCount(props.manifest)} />
          </ScoreNumber>
        </div>
      </header>

      <section data-reveal-group class="bento mt-10">
        {/* Top left: v1 groups, or the v2 diagnostics that explain the score */}
        <article data-reveal class="bento-card">
          <Show when={isV2()}>
            <V2Overview model={props.model} totalGames={manifestGameCount(props.manifest)} />
          </Show>
          <Show when={!isV2()}>
            <CardHead
              title={t(COPY.model.overview)}
              meta={`${props.model.score.toFixed(1)} / 100`}
            />
            <div class="mt-4 flex flex-1 flex-col" data-dither-group>
              <For each={GROUP_ORDER}>
                {(group, index) => (
                  <div data-dither-row class="hairline-b flex flex-1 items-center gap-6 py-4 last:border-b-0">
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
                      <DitherMeter
                        delay={ditherDelay(index())}
                        value={props.model.group_scores[group] / groupMax(props.manifest, group)}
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
              <RadarChart
                label={t(COPY.model.behavior)}
                items={radar().map(r => ({ label: r.label, value: r.value }))}
              />
            </div>
          </div>
        </article>

        {/* Bottom left: token breakdown and the per-seed depth strip */}
        <article data-reveal class="bento-card">
          <CardHead title={t(COPY.model.tokens)} meta={formatInt(tokenTotal())} />
          <div class="mt-3">
            <TokenUsage usage={props.model.usage} />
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
              <div
                ref={revealBars}
                data-bar-group
                class="mt-3 grid grid-cols-10 gap-1.5"
              >
                <For each={runs()}>
                  {(run, runIndex) => (
                    <button
                      type="button"
                      data-bar-item={run.depth > 0 ? 'true' : undefined}
                      title={`${run.seed} · ${run.depth}/${MAX_ANTE}`}
                      aria-label={`${run.seed} · ${run.depth}/${MAX_ANTE}`}
                      class="group flex cursor-pointer flex-col items-center gap-1.5"
                      onClick={() => navigate(withBatch(`#/run/${run.run_id}`))}
                    >
                      <span class="flex h-[62px] w-full flex-col-reverse gap-[2px]">
                        <For each={Array.from({ length: MAX_ANTE }, (_, i) => i)}>
                          {i =>
                            i < run.depth ? (
                              <span
                                class="dither-bar block w-full flex-1 rounded-[1px] transition-colors"
                                style={{
                                  '--dither-color': run.won
                                    ? 'var(--color-gold)'
                                    : run.scored
                                      ? 'var(--color-cobalt)'
                                      : 'rgba(245, 242, 235, 0.22)',
                                  '--dither-mask': ditherBarTexture(5),
                                  '--bar-delay': barDelay(
                                    runIndex() * MAX_ANTE + i,
                                    runs().length * MAX_ANTE,
                                  ),
                                }}
                              />
                            ) : (
                              <span class="block w-full flex-1 rounded-[1px] bg-[rgba(245,242,235,0.07)] transition-colors" />
                            )
                          }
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
            <>
              <V2Performance model={props.model} />
              <RunMetrics samples={metricsSamples()} runIndex={props.runIndex} />
            </>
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
                    <AxisMeters axes={props.manifest.axes} group={group} scores={props.model.axes_mean} />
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
            <div ref={revealRuns} data-bar-group class="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
              <For
                each={runs()}
                fallback={<p class="text-[13px] text-ink-3">{t(COPY.model.noRuns)}</p>}
              >
                {(run, index) => (
                  <button
                    type="button"
                    data-bar-item={run.depth > 0 ? 'true' : undefined}
                    class="group cursor-pointer rounded-[12px] bg-elevated p-4 text-left transition-colors hover:bg-hover"
                    onClick={() => navigate(withBatch(`#/run/${run.run_id}`))}
                  >
                    <div class="flex items-center justify-between">
                      <span class="num text-[12px] text-ink-3">{run.seed}</span>
                      <span class="outcome" data-won={run.won}>
                        {run.scored ? endingLabel('', run.won) : t(COPY.badge.unscored)}
                      </span>
                    </div>

                    <div class="mt-4 flex items-end gap-1">
                      <StageBars stages={run.depth} max={MAX_ANTE} index={index()} count={runs().length} />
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
