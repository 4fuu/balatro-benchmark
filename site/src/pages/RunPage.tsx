import type { Component } from 'solid-js';
import { createEffect, createMemo, createSignal, For, onSettled, Show } from 'solid-js';
import { DotBar } from '../components/DotBar';
import { ScoreNumber } from '../components/ScoreNumber';
import { AnteRoundBreakdown } from '../components/replay/AnteRoundBreakdown';
import { BalatroTableStage } from '../components/replay/BalatroTableStage';
import { PlaybackBar } from '../components/replay/PlaybackBar';
import { RunScorePanel, RUN_SCORE_COPY, runEndingLabel } from '../components/replay/RunScorePanel';
import { RunTelemetryChart } from '../components/replay/RunTelemetryChart';
import { blindLabel, itemName, RC, t } from '../components/replay/replayI18n';
import { buildReplay, nextRoundStart, prevRoundStart, totalTokens } from '../components/replay/replayState';
import {
  AXIS_LABEL,
  COPY,
  GROUP_LABEL,
  endingLabel,
  handName,
  t as tr,
  toolLabel,
} from '../lib/i18n';
import { formatCompact, formatDuration, formatInt } from '../lib/format';
import { afterFlush, panelEnter, revealOnScroll, setExpanded } from '../lib/motion';
import { withBatch } from '../lib/router';
import type { GroupKey, Manifest, RunDetail } from '../lib/types';

const GROUP_MAX: Record<GroupKey, number> = { outcome: 60, strategy: 28, execution: 12 };
const GROUP_ORDER: GroupKey[] = ['outcome', 'strategy', 'execution'];
const RUN_PAGE_COPY = {
  noTimeline: { zh: '本局没有可回放的步骤。', en: 'This run has no replay steps.' },
};

type Tab = 'log' | 'axes' | 'build' | 'tokens';

interface Props {
  manifest: Manifest;
  run: RunDetail;
  modelName: string;
}

export const RunPage: Component<Props> = props => {
  let root: HTMLElement | undefined;
  let panel: HTMLDivElement | undefined;
  let stageHost: HTMLDivElement | undefined;

  const model = createMemo(() => buildReplay(props.run));
  const isV2 = createMemo(() => props.run.standard === 'v2');
  const outcomeLabel = createMemo(() =>
    isV2()
      ? runEndingLabel(props.run.outcome.ending, props.run.outcome.won)
      : endingLabel(props.run.outcome.ending, props.run.outcome.won),
  );

  const [index, setIndex] = createSignal(0);
  const [playing, setPlaying] = createSignal(false);
  const [speed, setSpeed] = createSignal(1);
  const [tab, setTab] = createSignal<Tab>('log');
  const [openAnte, setOpenAnte] = createSignal<number | null>(null);

  const lastIndex = () => Math.max(0, model().frames.length - 1);
  // The page is reused when the route switches to another run, so the step
  // index is clamped to this run and reset whenever the run changes.
  const current = createMemo(() => Math.max(0, Math.min(lastIndex(), index())));
  const frame = createMemo(() => model().frames[current()]);

  const seek = (next: number, scroll = false) => {
    const clamped = Math.max(0, Math.min(lastIndex(), next));
    setIndex(clamped);
    if (scroll && stageHost) stageHost.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  createEffect(
    () => props.run.run_id,
    () => {
      setIndex(0);
      setPlaying(false);
      setOpenAnte(null);
    },
  );

  const step = (delta: number) => {
    setPlaying(false);
    seek(current() + delta);
  };

  const roundStep = (delta: number) => {
    setPlaying(false);
    const m = model();
    const at = current();
    if (delta > 0) {
      const next = nextRoundStart(m, at);
      seek(next ?? lastIndex());
    } else {
      const start = m.roundStarts.filter(s => s <= at).pop() ?? 0;
      seek(at > start ? start : (prevRoundStart(m, at) ?? 0));
    }
  };

  const jumpBest = (scroll = false) => {
    const i = model().bestHandFrameIndex;
    if (i < 0) return;
    setPlaying(false);
    seek(i, scroll);
  };

  onSettled(() => {
    const cleanups: Array<() => void> = [];
    if (root) cleanups.push(revealOnScroll(root));

    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (target && /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName)) return;
      if (e.key === 'ArrowLeft') {
        e.preventDefault();
        step(-1);
      } else if (e.key === 'ArrowRight') {
        e.preventDefault();
        step(1);
      } else if (e.key === ' ') {
        e.preventDefault();
        setPlaying(p => !p);
      }
    };
    window.addEventListener('keydown', onKey);
    cleanups.push(() => window.removeEventListener('keydown', onKey));

    return () => cleanups.forEach(fn => fn());
  });

  createEffect(
    () => ({ on: playing(), rate: speed(), size: model().frames.length }),
    ({ on, rate, size }) => {
      if (!on || size <= 1) return;
      const id = window.setInterval(() => {
        const next = current() + 1;
        if (next > lastIndex()) {
          setPlaying(false);
          return;
        }
        setIndex(next);
      }, 900 / rate);
      return () => window.clearInterval(id);
    },
  );

  const axesByGroup = createMemo(() => {
    const map = new Map<GroupKey, Array<{ key: string; weight: number; value: number; description: string }>>();
    if (!props.run.axes) return map;
    for (const [key, meta] of Object.entries(props.manifest.axes)) {
      const list = map.get(meta.group) ?? [];
      list.push({ key, weight: meta.weight, value: props.run.axes?.[key] ?? 0, description: meta.description });
      map.set(meta.group, list);
    }
    return map;
  });

  const levels = createMemo(() =>
    Object.entries(props.run.final_board.hand_levels)
      .filter(([, v]) => v > 1)
      .sort((a, b) => b[1] - a[1]),
  );

  const tools = createMemo(() => Object.entries(props.run.tool_counts).sort((a, b) => b[1] - a[1]));
  const maxTool = createMemo(() => Math.max(1, ...tools().map(([, n]) => n)));

  const tokens = createMemo(() => {
    const u = props.run.usage;
    return [
      { label: tr(COPY.run.tokenInput), value: u.input },
      { label: t(RC.tokens.output), value: u.output },
      { label: t(RC.tokens.reasoning), value: u.reasoning },
      { label: tr(COPY.run.tokenCache), value: u.cache_read },
    ];
  });
  const maxToken = createMemo(() => Math.max(1, ...tokens().map(x => x.value)));

  const bestContext = createMemo(() => {
    const m = model();
    if (m.bestHandFrameIndex < 0) return null;
    return {
      score: m.bestHandScore,
      handType: m.bestHandType,
      ante: m.bestHandAnte,
      round: m.bestHandRound,
      blind: blindLabel(m.bestHandBlind),
      jokers: m.bestHandJokers,
    };
  });

  const switchTab = (next: Tab) => {
    if (tab() === next) return;
    setTab(next);
    afterFlush(() => {
      if (panel) panelEnter(panel);
    });
  };

  const toggleAnte = (ante: number, body: HTMLElement) => {
    const open = openAnte() !== ante;
    setOpenAnte(open ? ante : null);
    setExpanded(body, open);
  };

  const title = createMemo(() => `${props.modelName} · ${tr(COPY.run.seed)} ${props.run.seed}`);

  const stats = createMemo(() => {
    const o = props.run.outcome;
    return [
      { label: tr(COPY.run.maxAnte), value: String(o.max_ante) },
      { label: tr(COPY.run.rounds), value: String(o.rounds_played) },
      { label: tr(COPY.run.dollars), value: `$${o.dollars}` },
      { label: tr(COPY.run.duration), value: formatDuration(o.wall_time_seconds) },
      { label: t(RC.metrics.tokens), value: formatCompact(totalTokens(props.run.usage)) },
    ];
  });

  return (
    <main ref={el => (root = el)} class="shell relative z-10 pt-[96px] pb-8">
      <a href={withBatch(`#/runs?m=${encodeURIComponent(props.run.model_key)}`)} class="link-quiet text-[12.5px]">
        ← {tr(COPY.run.back)}
      </a>

      <header data-reveal class="mt-5 flex flex-col items-start gap-6 md:flex-row md:items-end md:justify-between">
        <div>
          <div class="flex items-center gap-3">
            <span
              class={[
                'rounded-full px-2 py-[3px] text-[10.5px] leading-none tracking-[0.04em]',
                props.run.outcome.won ? 'bg-gold/12 text-gold' : 'bg-[rgba(245,242,235,0.06)] text-ink-3',
              ]}
            >
              {outcomeLabel()}
            </span>
            <Show when={!props.run.scored}>
              <span class="text-[11.5px] text-ink-3">{tr(COPY.badge.unscored)}</span>
            </Show>
          </div>
          <h1 class="display mt-3 text-[26px] leading-[1.2] text-ink sm:text-[34px]">{title()}</h1>
          <p class="num mt-2 text-[11.5px] text-ink-3">{props.run.run_id}</p>
        </div>

        <Show
          when={props.run.score !== null}
          fallback={<span class="text-[13px] text-ink-3">{tr(COPY.badge.unscored)}</span>}
        >
          <div class="flex items-end gap-3">
            <DotBar value={(props.run.score ?? 0) / 100} dots={20} label={`${props.run.score} / 100`} />
            <ScoreNumber value={props.run.score ?? 0} class="text-[34px] leading-none text-ink" />
          </div>
        </Show>
      </header>

      {/* -------- metrics strip: best hand carries its exact round context -------- */}
      <div
        data-reveal
        class="hairline-t hairline-b mt-8 grid grid-cols-2 gap-y-4 sm:grid-cols-3 lg:grid-cols-[1fr_1fr_2.2fr_1fr_1fr_1fr]"
      >
        <For each={stats().slice(0, 2)}>
          {stat => (
            <div class="px-1 py-4 sm:px-4">
              <div class="text-[11.5px] text-ink-3">{stat.label}</div>
              <div class="num mt-1.5 text-[16px] text-ink">{stat.value}</div>
            </div>
          )}
        </For>

        <div class="col-span-2 px-1 py-4 sm:col-span-1 sm:px-4">
          <div class="text-[11.5px] text-ink-3">{tr(COPY.run.bestHand)}</div>
          <div class="mt-1.5 flex flex-wrap items-baseline gap-2">
            <span class="num text-[18px] leading-none text-gold">
              {formatInt(props.run.outcome.best_hand)}
            </span>
            <span class="text-[12.5px] text-ink-2">{handName(props.run.outcome.best_hand_type)}</span>
          </div>
          <Show when={bestContext()}>
            {ctx => (
              <div class="mt-1.5 flex flex-wrap items-center gap-2 text-[11.5px] text-ink-3">
                <span>
                  {tr(COPY.run.ante)} {ctx().ante} · {tr(COPY.run.round)} {ctx().round}（{ctx().blind}）
                </span>
                <button
                  type="button"
                  class="cursor-pointer text-gold transition-opacity hover:opacity-80"
                  onClick={() => jumpBest(true)}
                >
                  {t(RC.metrics.jump)} ▸
                </button>
              </div>
            )}
          </Show>
        </div>

        <For each={stats().slice(2)}>
          {stat => (
            <div class="px-1 py-4 sm:px-4">
              <div class="text-[11.5px] text-ink-3">{stat.label}</div>
              <div class="num mt-1.5 text-[16px] text-ink">{stat.value}</div>
            </div>
          )}
        </For>
      </div>

      {/* -------- replay table -------- */}
      <section data-reveal class="mt-10">
        <div class="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h2 class="display text-[20px] text-ink">{t(RC.header.stage)}</h2>
            <Show when={bestContext()}>
              {ctx => (
                <p class="mt-1 text-[12px] text-ink-3">
                  {t(RC.metrics.bestAt)}：{tr(COPY.run.ante)} {ctx().ante} · {tr(COPY.run.round)}{' '}
                  {ctx().round} · {ctx().blind} · {handName(ctx().handType)} ·{' '}
                  <span class="num text-ink-2">{formatInt(ctx().score)}</span>
                </p>
              )}
            </Show>
          </div>
          <Show when={model().bestHandFrameIndex >= 0}>
            <button type="button" class="pill text-gold" onClick={() => jumpBest(true)}>
              {t(RC.header.jumpBest)} ▸
            </button>
          </Show>
        </div>

        <div ref={el => (stageHost = el)} class="mt-5 scroll-mt-[96px]">
          <Show
            when={model().frames.length > 0}
            fallback={
              <div class="rounded-[16px] bg-elevated p-6">
                <p class="text-[13px] leading-[1.7] text-ink-2">{tr(RUN_PAGE_COPY.noTimeline)}</p>
              </div>
            }
          >
            <Show when={frame()}>
              {f => (
                <BalatroTableStage
                  frame={f()}
                  prev={model().frames[current() - 1]}
                  next={model().frames[current() + 1]}
                />
              )}
            </Show>
            <PlaybackBar
              model={model()}
              index={current()}
              playing={playing()}
              speed={speed()}
              onSeek={i => {
                setPlaying(false);
                seek(i);
              }}
              onTogglePlay={() => setPlaying(p => !p)}
              onSpeed={s => setSpeed(s)}
              onStep={step}
              onRoundStep={roundStep}
            />
          </Show>
        </div>
      </section>

      <div data-reveal class="mt-6">
        <RunTelemetryChart
          model={model()}
          index={current()}
          onSeek={i => {
            setPlaying(false);
            seek(i, true);
          }}
        />
      </div>

      <nav class="tabbar mt-12" role="tablist">
        <button
          type="button"
          role="tab"
          data-active={tab() === 'log' ? 'true' : 'false'}
          onClick={() => switchTab('log')}
        >
          {t(RC.tabs.log)}
        </button>
        <button
          type="button"
          role="tab"
          aria-label={isV2() ? t(RUN_SCORE_COPY.tab) : undefined}
          data-active={tab() === 'axes' ? 'true' : 'false'}
          onClick={() => switchTab('axes')}
        >
          {isV2() ? (
            <>
              <span class="min-[380px]:hidden">{t(RUN_SCORE_COPY.tabShort)}</span>
              <span class="hidden min-[380px]:inline">{t(RUN_SCORE_COPY.tab)}</span>
            </>
          ) : (
            t(RC.tabs.axes)
          )}
        </button>
        <button
          type="button"
          role="tab"
          data-active={tab() === 'build' ? 'true' : 'false'}
          onClick={() => switchTab('build')}
        >
          {t(RC.tabs.build)}
        </button>
        <button
          type="button"
          role="tab"
          data-active={tab() === 'tokens' ? 'true' : 'false'}
          onClick={() => switchTab('tokens')}
        >
          {t(RC.tabs.tokens)}
        </button>
      </nav>

      <div ref={el => (panel = el)} class="mt-7">
        <Show when={tab() === 'log'}>
          <AnteRoundBreakdown
            model={model()}
            index={current()}
            openAnte={openAnte()}
            onToggleAnte={toggleAnte}
            onSeek={i => {
              setPlaying(false);
              seek(i, true);
            }}
          />
        </Show>

        <Show when={tab() === 'axes'}>
          <Show
            when={!isV2()}
            fallback={<RunScorePanel manifest={props.manifest} run={props.run} />}
          >
            <Show
              when={props.run.axes}
              fallback={
                <div class="rounded-[14px] bg-elevated p-6">
                  <p class="text-[13px] leading-[1.7] text-ink-2">{tr(COPY.run.unscoredNote)}</p>
                </div>
              }
            >
              <div class="grid gap-4 lg:grid-cols-3">
                <For each={GROUP_ORDER}>
                  {group => (
                    <div class="rounded-[14px] bg-elevated p-5">
                      <div class="flex items-baseline justify-between">
                        <span class="text-[14px] text-ink">{tr(GROUP_LABEL[group])}</span>
                        <span class="num text-[12px] text-ink-3">/{GROUP_MAX[group]}</span>
                      </div>
                      <div class="mt-3">
                        <For each={axesByGroup().get(group) ?? []}>
                          {axis => (
                            <div class="hairline-b py-3.5 last:border-b-0" title={axis.description}>
                              <div class="flex items-baseline justify-between gap-3">
                                <span class="truncate text-[13px] text-ink">
                                  {tr(AXIS_LABEL[axis.key] ?? { zh: axis.key, en: axis.key })}
                                </span>
                                <span class="num shrink-0 text-[11px] text-ink-3">
                                  {Math.round(axis.weight * 100)}%
                                </span>
                              </div>
                              <div class="mt-2.5 flex items-center justify-between gap-3">
                                <DotBar value={axis.value} dots={12} label={`${Math.round(axis.value * 100)}%`} />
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
        </Show>

        <Show when={tab() === 'build'}>
          <div class="grid items-start gap-4 lg:grid-cols-2">
            <div class="rounded-[14px] bg-elevated p-5">
              <div class="text-[12px] tracking-[0.06em] text-ink-3">{t(RC.build.jokers)}</div>
              <div class="rack mt-3">
                <For
                  each={props.run.final_board.jokers}
                  fallback={<span class="text-[12.5px] text-ink-3">{t(RC.build.none)}</span>}
                >
                  {j => (
                    <div class="rack-card">
                      <span class="block h-[6px] w-[6px] rotate-45 bg-gold/70" />
                      <span class="text-[13.5px] text-ink">{itemName(j)}</span>
                    </div>
                  )}
                </For>
              </div>
              <div class="mt-5 text-[12px] tracking-[0.06em] text-ink-3">{t(RC.build.vouchers)}</div>
              <div class="mt-3 flex flex-wrap gap-2">
                <For
                  each={props.run.final_board.vouchers}
                  fallback={<span class="text-[12.5px] text-ink-3">{t(RC.build.none)}</span>}
                >
                  {v => <span class="chip">{itemName(v)}</span>}
                </For>
              </div>
            </div>

            <div class="rounded-[14px] bg-elevated p-5">
              <div class="text-[12px] tracking-[0.06em] text-ink-3">{t(RC.build.levels)}</div>
              <div class="mt-3">
                <For each={levels()} fallback={<span class="text-[12.5px] text-ink-3">{t(RC.build.allBase)}</span>}>
                  {([name, level]) => (
                    <div class="hairline-b flex items-center justify-between py-2.5 first:border-t-0">
                      <span class="text-[13px] text-ink-2">{handName(name)}</span>
                      <span class="num text-[13px] text-ink">Lv {level}</span>
                    </div>
                  )}
                </For>
              </div>
              <div class="mt-5 grid grid-cols-3 gap-4">
                <div>
                  <div class="text-[11px] tracking-[0.06em] text-ink-3">{t(RC.build.dollars)}</div>
                  <div class="num mt-1.5 text-[18px] leading-none text-gold">${props.run.final_board.dollars}</div>
                </div>
                <div>
                  <div class="text-[11px] tracking-[0.06em] text-ink-3">{tr(COPY.run.maxAnte)}</div>
                  <div class="num mt-1.5 text-[18px] leading-none text-ink">{props.run.outcome.max_ante}</div>
                </div>
                <div>
                  <div class="text-[11px] tracking-[0.06em] text-ink-3">{t(RC.tokens.invalidRate)}</div>
                  <div class="num mt-1.5 text-[18px] leading-none text-ink">
                    {props.run.outcome.tool_calls > 0
                      ? `${((props.run.outcome.invalid_tool_calls / props.run.outcome.tool_calls) * 100).toFixed(1)}%`
                      : '—'}
                  </div>
                </div>
              </div>
            </div>
          </div>
        </Show>

        <Show when={tab() === 'tokens'}>
          <div class="grid items-stretch gap-4 lg:grid-cols-2">
            <div class="flex h-full flex-col rounded-[14px] bg-elevated p-5">
              <h3 class="text-[12px] tracking-[0.06em] text-ink-3">{t(RC.tokens.tools)}</h3>
              <div class="mt-3 flex-1">
                <For each={tools()}>
                  {([name, n]) => (
                    <div class="hairline-b py-2.5">
                      <div class="flex items-baseline justify-between gap-3">
                        <span class="text-[13px] text-ink-2">{toolLabel(name)}</span>
                        <span class="num text-[13px] text-ink">{n}</span>
                      </div>
                      <div class="mt-2 h-[2px] w-full bg-[rgba(245,242,235,0.06)]">
                        <div class="h-[2px] bg-cobalt" style={{ width: `${Math.max(2, (n / maxTool()) * 100)}%` }} />
                      </div>
                    </div>
                  )}
                </For>
              </div>
              <div class="mt-4 grid grid-cols-2 gap-4">
                <div>
                  <div class="text-[11px] tracking-[0.06em] text-ink-3">{t(RC.tokens.calls)}</div>
                  <div class="num mt-1.5 text-[14px] text-ink">{formatInt(props.run.outcome.tool_calls)}</div>
                </div>
                <div>
                  <div class="text-[11px] tracking-[0.06em] text-ink-3">{t(RC.tokens.invalidRate)}</div>
                  <div class="num mt-1.5 text-[14px] text-ink">
                    {props.run.outcome.tool_calls > 0
                      ? `${((props.run.outcome.invalid_tool_calls / props.run.outcome.tool_calls) * 100).toFixed(1)}%`
                      : '—'}
                  </div>
                </div>
              </div>
            </div>

            <div class="flex h-full flex-col rounded-[14px] bg-elevated p-5">
              <div class="flex items-baseline justify-between gap-3">
                <h3 class="text-[12px] tracking-[0.06em] text-ink-3">{t(RC.tokens.total)}</h3>
                <span class="num text-[18px] leading-none text-ink">{formatInt(totalTokens(props.run.usage))}</span>
              </div>
              <p class="mt-2 text-[11px] text-ink-3">{t(RC.tokens.formula)}</p>
              <div class="mt-3 flex-1">
                <For each={tokens()}>
                  {item => (
                    <div class="hairline-b py-2.5">
                      <div class="flex items-baseline justify-between gap-3">
                        <span class="text-[13px] text-ink-2">{item.label}</span>
                        <span class="num text-[13px] text-ink">{formatInt(item.value)}</span>
                      </div>
                      <div class="mt-2 h-[2px] w-full bg-[rgba(245,242,235,0.06)]">
                        <div
                          class="h-[2px] bg-cobalt"
                          style={{ width: `${Math.max(2, (item.value / maxToken()) * 100)}%` }}
                        />
                      </div>
                    </div>
                  )}
                </For>
              </div>
              <div class="mt-4 grid grid-cols-2 gap-4">
                <div>
                  <div class="text-[11px] tracking-[0.06em] text-ink-3">{t(RC.tokens.wallTime)}</div>
                  <div class="num mt-1.5 text-[14px] text-ink">
                    {formatDuration(props.run.outcome.wall_time_seconds)}
                  </div>
                </div>
                <div>
                  <div class="text-[11px] tracking-[0.06em] text-ink-3">{t(RC.tokens.invalidRate)}</div>
                  <div class="num mt-1.5 text-[14px] text-ink">
                    {props.run.outcome.tool_calls > 0
                      ? `${((props.run.outcome.invalid_tool_calls / props.run.outcome.tool_calls) * 100).toFixed(1)}%`
                      : '—'}
                  </div>
                </div>
              </div>
            </div>
          </div>
        </Show>
      </div>
    </main>
  );
};
