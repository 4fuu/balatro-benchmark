import type { Component } from 'solid-js';
import { createSignal, For, onSettled, Show } from 'solid-js';
import { gsap, reducedMotion } from '../lib/motion';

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

  const path = (series: Series): string => {
    let d = '';
    let open = false;
    series.values.forEach((v, i) => {
      if (v === null) {
        open = false;
        return;
      }
      d += `${open ? 'L' : 'M'}${xAt(i).toFixed(1)} ${yAt(v).toFixed(1)}`;
      open = true;
    });
    return d;
  };

  const ticks = () => [0, 0.5, 1].map(k => Math.round(max() * k));
  const showEvery = () => (props.labels.length > 12 ? 3 : props.labels.length > 9 ? 2 : 1);
  const showLabel = (i: number): boolean => {
    const last = props.labels.length - 1;
    if (last <= 9) return true;
    if (i === 0 || i === last) return true;
    if (i % showEvery() !== 0) return false;
    const minGap = props.labels.length > 40 ? showEvery() * 2 : showEvery();
    return last - i >= minGap;
  };

  onSettled(() => {
    const el = host;
    if (!el) return;
    const observer = new ResizeObserver(entries => setHostW(entries[0].contentRect.width));
    observer.observe(el);
    if (reducedMotion()) return () => observer.disconnect();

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
    return () => observer.disconnect();
  });

  return (
    <div
      ref={el => (host = el)}
      class="relative"
      onPointerLeave={() => setHover(null)}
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
                d={path(series)}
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
              <Show when={showLabel(i())}>
                <text
                  x={xAt(i())}
                  y={height() - 8}
                  text-anchor={
                    i() === 0 ? 'start' : i() === props.labels.length - 1 ? 'end' : 'middle'
                  }
                  class="num fill-[#5E5B55]"
                  font-size={fontSize()}
                >
                  {label}
                </text>
              </Show>
            )}
          </For>

          {/* One wide hit strip per point, so a thumb can target it. */}
          <For each={props.labels}>
            {(_, i) => (
              <rect
                x={xAt(i()) - W / props.labels.length / 2}
                y={0}
                width={W / props.labels.length}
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
