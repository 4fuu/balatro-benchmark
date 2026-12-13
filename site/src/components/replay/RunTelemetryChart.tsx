/**
 * Score & bankroll trajectory. X is the played-hand sequence grouped by ante,
 * Y is a log10 score axis (Balatro scores grow exponentially, so a linear axis
 * would flatten the whole early run into the baseline). Every dot seeks the
 * replay table to that exact step.
 */

import type { Component } from 'solid-js';
import { createMemo, createSignal, For, Show } from 'solid-js';
import { handName } from '../../lib/i18n';
import { formatInt } from '../../lib/format';
import { chartPath, DitherArea } from '../DitherArea';
import { blindLabel, RC, t } from './replayI18n';
import type { ReplayModel } from './replayState';

interface Props {
  model: ReplayModel;
  index: number;
  onSeek: (frameIndex: number) => void;
}

const W = 960;
const H = 260;
const PAD_L = 54;
const PAD_R = 18;
const PAD_T = 18;
const PAD_B = 34;

export const RunTelemetryChart: Component<Props> = props => {
  const [mode, setMode] = createSignal<'score' | 'money'>('score');
  const [hover, setHover] = createSignal<number | null>(null);

  const plays = () => props.model.plays;
  const n = () => plays().length;
  const xAt = (i: number) =>
    PAD_L + (n() <= 1 ? (W - PAD_L - PAD_R) / 2 : (i / (n() - 1)) * (W - PAD_L - PAD_R));

  const logBounds = createMemo(() => {
    const scores = plays().map(p => Math.max(1, p.score));
    if (scores.length === 0) return { lo: 0, hi: 1 };
    const max = Math.max(...scores, 10);
    const min = Math.max(1, Math.min(...scores));
    const hi = Math.ceil(Math.log10(max));
    const lo = Math.max(0, Math.floor(Math.log10(min)));
    return { lo, hi: Math.max(hi, lo + 1) };
  });

  const yScore = (score: number) => {
    const { lo, hi } = logBounds();
    const v = Math.log10(Math.max(1, score));
    const k = (v - lo) / (hi - lo);
    return PAD_T + (1 - Math.max(0, Math.min(1, k))) * (H - PAD_T - PAD_B);
  };

  const moneyMax = createMemo(() => Math.max(props.model.maxDollars, 30, 1));
  const yMoney = (dollars: number) =>
    PAD_T + (1 - Math.max(0, Math.min(1, dollars / moneyMax()))) * (H - PAD_T - PAD_B);

  const ticks = createMemo(() => {
    const { lo, hi } = logBounds();
    const out: number[] = [];
    for (let p = lo; p <= hi; p++) out.push(10 ** p);
    return out;
  });

  const values = createMemo(() => plays().map(p => mode() === 'score' ? p.score : p.dollars));
  const yAt = (value: number) => mode() === 'score' ? yScore(value) : yMoney(value);

  // Ante dividers: the first hand of each ante, plus the blind type of the
  // round that hand belongs to.
  const anteStarts = createMemo(() => {
    const out: Array<{ i: number; ante: number; boss: boolean }> = [];
    let prevAnte = Number.NaN;
    plays().forEach((p, i) => {
      if (p.ante !== prevAnte) {
        out.push({ i, ante: p.ante, boss: false });
        prevAnte = p.ante;
      }
    });
    return out;
  });

  const bossSpans = createMemo(() => {
    const spans: Array<{ from: number; to: number }> = [];
    let start: number | null = null;
    plays().forEach((p, i) => {
      if (p.blindType === 'boss' && start === null) start = i;
      if (p.blindType !== 'boss' && start !== null) {
        spans.push({ from: start, to: i - 1 });
        start = null;
      }
    });
    if (start !== null) spans.push({ from: start, to: n() - 1 });
    return spans;
  });

  const activePlayIndex = createMemo(() => {
    let found = -1;
    plays().forEach((p, i) => {
      if (p.frameIndex <= props.index) found = i;
    });
    return found;
  });

  const hovered = () => (hover() === null ? null : plays()[hover() as number]);

  return (
    <section class="rounded-[16px] bg-[#0A0C12] p-4 shadow-[inset_0_0_0_1px_rgba(245,242,235,0.08)]">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 class="display text-[17px] text-ink">{t(RC.chart.title)}</h2>
          <p class="mt-1 text-[11.5px] text-ink-3">{t(RC.chart.hint)}</p>
        </div>
        <div class="seg" role="group">
          <button type="button" data-active={mode() === 'score' ? 'true' : 'false'} onClick={() => setMode('score')}>
            {t(RC.chart.score)}
          </button>
          <button type="button" data-active={mode() === 'money' ? 'true' : 'false'} onClick={() => setMode('money')}>
            {t(RC.chart.money)}
          </button>
        </div>
      </div>

      <Show
        when={n() > 0}
        fallback={<p class="mt-6 text-[13px] text-ink-3">{t(RC.chart.noPlays)}</p>}
      >
        <div class="relative mt-3">
          <svg
            viewBox={`0 0 ${W} ${H}`}
            class="h-auto w-full"
            role="img"
            aria-label={t(RC.chart.title)}
            onMouseLeave={() => setHover(null)}
          >
            <For each={bossSpans()}>
              {span => (
                <rect
                  x={xAt(span.from) - 6}
                  y={PAD_T}
                  width={Math.max(12, xAt(span.to) - xAt(span.from) + 12)}
                  height={H - PAD_T - PAD_B}
                  fill="rgba(229, 72, 77, 0.07)"
                />
              )}
            </For>

            <For each={anteStarts()}>
              {a => (
                <g>
                  <line
                    x1={xAt(a.i) - 6}
                    y1={PAD_T}
                    x2={xAt(a.i) - 6}
                    y2={H - PAD_B}
                    stroke="rgba(245, 242, 235, 0.08)"
                    stroke-width="1"
                  />
                  <text
                    x={xAt(a.i) - 2}
                    y={H - PAD_B + 16}
                    class="fill-[#5E5B55] text-[10px]"
                  >
                    {a.ante}
                  </text>
                </g>
              )}
            </For>

            <Show
              when={mode() === 'score'}
              fallback={
                <g>
                  <For each={[0, Math.round(moneyMax() / 2), moneyMax()]}>
                    {v => (
                      <g>
                        <line
                          x1={PAD_L}
                          y1={yMoney(v)}
                          x2={W - PAD_R}
                          y2={yMoney(v)}
                          stroke="rgba(245, 242, 235, 0.06)"
                        />
                        <text x={PAD_L - 8} y={yMoney(v) + 3} text-anchor="end" class="fill-[#5E5B55] text-[10px]">
                          ${v}
                        </text>
                      </g>
                    )}
                  </For>
                  <line
                    x1={PAD_L}
                    y1={yMoney(25)}
                    x2={W - PAD_R}
                    y2={yMoney(25)}
                    stroke="rgba(230, 194, 122, 0.4)"
                    stroke-dasharray="3 4"
                  />
                  <text x={W - PAD_R} y={yMoney(25) - 5} text-anchor="end" class="fill-[#E6C27A] text-[9.5px]">
                    {t(RC.chart.interest)}
                  </text>
                </g>
              }
            >
              <g>
                <For each={ticks()}>
                  {v => (
                    <g>
                      <line
                        x1={PAD_L}
                        y1={yScore(v)}
                        x2={W - PAD_R}
                        y2={yScore(v)}
                        stroke="rgba(245, 242, 235, 0.06)"
                      />
                      <text x={PAD_L - 8} y={yScore(v) + 3} text-anchor="end" class="fill-[#5E5B55] text-[10px]">
                        {formatInt(v)}
                      </text>
                    </g>
                  )}
                </For>
              </g>
            </Show>

            <DitherArea
              d={chartPath(values(), xAt, yAt, H - PAD_B)}
              color={mode() === 'score' ? '#4E8DF5' : '#E6C27A'}
            />
            <path
              d={chartPath(values(), xAt, yAt)}
              fill="none"
              stroke={mode() === 'score' ? 'rgba(78, 141, 245, 0.55)' : '#E6C27A'}
              stroke-width="1.4"
            />

            <Show when={activePlayIndex() >= 0}>
              <line
                x1={xAt(activePlayIndex())}
                y1={PAD_T - 4}
                x2={xAt(activePlayIndex())}
                y2={H - PAD_B}
                stroke="#4E8DF5"
                stroke-width="1.2"
                stroke-dasharray="2 3"
              />
            </Show>

            <For each={plays()}>
              {(p, i) => (
                <g>
                  <Show when={p.isBest}>
                    <circle
                      cx={xAt(i())}
                      cy={mode() === 'score' ? yScore(p.score) : yMoney(p.dollars)}
                      r="8"
                      fill="none"
                      stroke="#E6C27A"
                      stroke-width="1.2"
                    />
                  </Show>
                  <circle
                    cx={xAt(i())}
                    cy={mode() === 'score' ? yScore(p.score) : yMoney(p.dollars)}
                    r={hover() === i() ? 4.6 : p.isBest ? 4 : 3}
                    fill={p.isBest ? '#E6C27A' : i() === activePlayIndex() ? '#4E8DF5' : '#9C988F'}
                    class="cursor-pointer"
                    onMouseEnter={() => setHover(i())}
                    onClick={() => props.onSeek(p.frameIndex)}
                  />
                  <rect
                    x={xAt(i()) - (n() > 1 ? (W - PAD_L - PAD_R) / (n() - 1) / 2 : 20)}
                    y={PAD_T}
                    width={n() > 1 ? (W - PAD_L - PAD_R) / (n() - 1) : 40}
                    height={H - PAD_T - PAD_B}
                    fill="transparent"
                    class="cursor-pointer"
                    onMouseEnter={() => setHover(i())}
                    onClick={() => props.onSeek(p.frameIndex)}
                  />
                </g>
              )}
            </For>

            <Show when={mode() === 'score'}>
              <text x={PAD_L} y={PAD_T - 6} class="fill-[#5E5B55] text-[9.5px]">
                {t(RC.chart.logAxis)}
              </text>
            </Show>
          </svg>

          <Show when={hovered()}>
            {p => (
              <div class="pointer-events-none absolute top-2 right-2 rounded-[10px] bg-[#0B0D14] px-3 py-2 text-[11.5px] shadow-[inset_0_0_0_1px_rgba(245,242,235,0.12)]">
                <div class="text-ink-3">
                  {t(RC.hud.ante)} {p().ante} · {t(RC.hud.round)} {p().round} · {blindLabel(p().blindType)}
                </div>
                <div class="mt-1 flex items-baseline gap-2">
                  <span class={['num text-[15px]', p().isBest ? 'text-gold' : 'text-ink']}>
                    {formatInt(p().score)}
                  </span>
                  <span class="text-ink-2">{handName(p().handType)}</span>
                </div>
                <Show when={p().isBest}>
                  <div class="mt-1 text-[10.5px] text-gold">{t(RC.chart.best)}</div>
                </Show>
              </div>
            )}
          </Show>
        </div>
      </Show>
    </section>
  );
};
