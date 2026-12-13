import type { Component } from 'solid-js';
import { createEffect, createMemo, createSignal, For, onSettled, Show } from 'solid-js';
import { gsap, reducedMotion } from '../lib/motion';
import { chartPath, DitherArea } from './DitherArea';

/** Text colour that stays readable on the dark surface with any slot colour. */
const TONE: Record<string, string> = {
  '#4E8DF5': '#9CC0FA',
  '#E6C27A': '#E6C27A',
  '#E5484D': '#F08A8E',
  '#5EC9A8': '#8EDDC4',
};

export const toneOf = (color: string): string => TONE[color] ?? color;

export interface Series {
  /** Slot colour from the compare selection. */
  color: string;
  /** Drawn over the others so a line is never hidden by its neighbours. */
  emphasis?: boolean;
  values: Array<number | null>;
}

interface Props {
  labels: string[];
  series: Series[];
  /** Rendered at each point; a null value leaves a gap. */
  format?: (value: number) => string;
  height?: number;
  /** Shown when there is nothing to draw. */
  empty?: string;
}

const W = 640;
const PAD_L = 36;
const PAD_R = 18;
const PAD_T = 18;
const PAD_B = 30;

const niceMax = (values: number[]): number => {
  const max = Math.max(0, ...values);
  if (max <= 10) return Math.ceil(max / 2) * 2 || 2;
  const step = 10 ** Math.floor(Math.log10(max));
  return Math.ceil(max / step) * step;
};

/**
 * Two to four series on one axis: a hairline grid, a 1.25px line per series
 * and a dot at every point. A null value breaks the line instead of dropping
 * to zero, so a model without a run on a seed shows as a gap.
 */
export const LineChart: Component<Props> = props => {
  let host: HTMLDivElement | undefined;
  const [hover, setHover] = createSignal<number | null>(null);
  const [hostW, setHostW] = createSignal(0);
  const [fontReady, setFontReady] = createSignal(false);
  const [visibleLabels, setVisibleLabels] = createSignal<number[]>([]);
  const visibleLabelSet = createMemo(() => new Set(visibleLabels()));

  // The viewBox is 640 units wide at every size, so strokes, dots and text are
  // sized in viewBox units per CSS pixel; otherwise they shrink to nothing on
  // a phone, where the chart is drawn at about half scale.
  const unit = () => (hostW() > 0 ? W / hostW() : 1);
  const px = (n: number) => Math.max(n * unit(), n);
  const fontSize = () => `${px(9.5).toFixed(2)}px`;

  const count = () => Math.max(1, props.labels.length - 1);
  const values = () => props.series.flatMap(s => s.values.filter((v): v is number => v !== null));
  const max = () => niceMax(values());
  const height = () => props.height ?? 220;
  const plotH = () => height() - PAD_T - PAD_B;

  const xAt = (i: number) => PAD_L + (i / count()) * (W - PAD_L - PAD_R);
  const yAt = (v: number) => PAD_T + (1 - Math.min(1, Math.max(0, v / max()))) * plotH();
  const hitStart = (i: number) =>
    i <= 0 ? PAD_L : (xAt(i - 1) + xAt(i)) / 2;
  const hitEnd = (i: number) =>
    i >= props.labels.length - 1 ? W - PAD_R : (xAt(i) + xAt(i + 1)) / 2;

  const comparing = () => props.series.length > 1 && props.series.every(s => s.emphasis);

  const ticks = () => [0, 0.5, 1].map(k => Math.round(max() * k));
  const labelsFit = (indices: number[], widths: number[]): boolean => {
    const last = props.labels.length - 1;
    const leftEdge = (i: number) =>
      i === 0 ? xAt(i) : i === last ? xAt(i) - widths[i] : xAt(i) - widths[i] / 2;
    const rightEdge = (i: number) =>
      i === 0 ? xAt(i) + widths[i] : i === last ? xAt(i) : xAt(i) + widths[i] / 2;
    return indices.every((index, position) => {
      const next = indices[position + 1];
      return next === undefined || leftEdge(next) - rightEdge(index) >= px(6);
    });
  };

  createEffect(
    () => [props.labels, hostW(), fontReady()] as const,
    ([labels, width]) => {
      const el = host;
      if (!el || width <= 0 || labels.length === 0) {
        setVisibleLabels([]);
        return;
      }
      const nodes = el.querySelectorAll<SVGTextElement>('text[data-chart-label]');
      if (nodes.length !== labels.length) return;
      const widths = Array.from(nodes, (node, index) => {
        const measured = node.getComputedTextLength();
        return measured > 0 ? measured : labels[index].length * Number.parseFloat(fontSize()) * 0.6;
      });
      const last = labels.length - 1;
      if (last === 0) {
        setVisibleLabels([0]);
        return;
      }
      for (let step = 1; step <= labels.length; step++) {
        const indices = [0];
        for (let i = step; i < last; i += step) indices.push(i);
        indices.push(last);
        if (labelsFit(indices, widths)) {
          setVisibleLabels(indices);
          return;
        }
      }
      setVisibleLabels([0, last]);
    },
  );

  onSettled(() => {
    const el = host;
    if (!el) return;
    const observer = new ResizeObserver(entries => setHostW(entries[0].contentRect.width));
    observer.observe(el);
    let disposed = false;
    document.fonts?.ready.then(() => {
      if (!disposed) setFontReady(true);
    });

    if (!reducedMotion()) {
      const paths = el.querySelectorAll<SVGPathElement>('path[data-series]');
      for (const p of paths) {
        const length = p.getTotalLength();
        if (length <= 0) continue;
        gsap.fromTo(
          p,
          { strokeDasharray: length, strokeDashoffset: length },
          { strokeDashoffset: 0, duration: 0.7, ease: 'power2.out' },
        );
      }
    }
    return () => {
      disposed = true;
      observer.disconnect();
    };
  });

  return (
    <div
      ref={el => (host = el)}
      class="relative"
      tabindex="-1"
      onBlur={() => setHover(null)}
      onPointerCancel={() => setHover(null)}
      onPointerLeave={event => {
        if (event.pointerType !== 'touch') setHover(null);
      }}
    >
      <Show when={values().length > 0} fallback={<p class="py-8 text-center text-[12.5px] text-ink-3">{props.empty}</p>}>
        <svg
          viewBox={`0 0 ${W} ${height()}`}
          class="block w-full overflow-visible"
          role="img"
          aria-label={props.labels.join(', ')}
        >
          <For each={ticks()}>
            {tick => (
              <>
                <line
                  x1={PAD_L}
                  x2={W - PAD_R}
                  y1={yAt(tick)}
                  y2={yAt(tick)}
                  stroke="rgba(245,242,235,0.08)"
                  stroke-width="1"
                />
                <text
                  x={PAD_L - 7}
                  y={yAt(tick)}
                  text-anchor="end"
                  class="num fill-[#5E5B55]"
                  font-size={fontSize()}
                  dominant-baseline="middle"
                >
                  {tick}
                </text>
              </>
            )}
          </For>

          <For each={props.series} keyed={false}>
            {series => (
              <DitherArea
                d={chartPath(series().values, xAt, yAt, height() - PAD_B)}
                color={series().color}
                opacity={comparing() ? 0.4 / props.series.length : series().emphasis ? 0.6 : 0}
              />
            )}
          </For>

          <Show when={hover() !== null}>
            <line
              x1={xAt(hover()!)}
              x2={xAt(hover()!)}
              y1={PAD_T}
              y2={height() - PAD_B}
              stroke="rgba(245,242,235,0.18)"
              stroke-width="1"
            />
          </Show>

          <For each={props.series}>
            {series => (
              <path
                data-series
                d={chartPath(series.values, xAt, yAt)}
                fill="none"
                stroke={series.color}
                stroke-width={px(series.emphasis ? 1.6 : 1.1)}
                stroke-opacity={series.emphasis ? 1 : 0.55}
                stroke-linejoin="round"
                stroke-linecap="round"
                class="pointer-events-none"
              />
            )}
          </For>

          <For each={props.series}>
            {series => (
              <For each={series.values}>
                {(v, i) => (
                  <Show when={v !== null}>
                    <circle
                      cx={xAt(i())}
                      cy={yAt(v!)}
                      r={px(hover() === i() ? 3.2 : 1.9)}
                      fill={series.color}
                      fill-opacity={series.emphasis || hover() === i() ? 1 : 0.7}
                    />
                  </Show>
                )}
              </For>
            )}
          </For>

          <For each={props.labels}>
            {(label, i) => (
              <text
                data-chart-label={i()}
                visibility={visibleLabelSet().has(i()) ? 'visible' : 'hidden'}
                aria-hidden={visibleLabelSet().has(i()) ? undefined : 'true'}
                x={xAt(i())}
                y={height() - 8}
                text-anchor={
                  i() === 0 ? 'start' : i() === props.labels.length - 1 ? 'end' : 'middle'
                }
                class="num pointer-events-none fill-[#5E5B55]"
                font-size={fontSize()}
              >
                {label}
              </text>
            )}
          </For>

          <For each={props.labels}>
            {(_, i) => (
              <rect
                data-hit-index={i()}
                x={hitStart(i())}
                y={0}
                width={hitEnd(i()) - hitStart(i())}
                height={height()}
                fill="transparent"
                onPointerEnter={() => setHover(i())}
                onPointerDown={() => setHover(i())}
              />
            )}
          </For>
        </svg>

        <Show when={hover() !== null}>
          <div class="pointer-events-none absolute top-0 right-0 left-0 flex flex-wrap justify-center gap-x-4 gap-y-1 text-[11px]">
            <span class="num text-ink-2">{props.labels[hover()!]}</span>
            <For each={props.series}>
              {series => (
                <Show when={series.values[hover()!] !== null}>
                  <span class="num" style={{ color: toneOf(series.color) }}>
                    {props.format ? props.format(series.values[hover()!]!) : series.values[hover()!]}
                  </span>
                </Show>
              )}
            </For>
          </div>
        </Show>
      </Show>
    </div>
  );
};
