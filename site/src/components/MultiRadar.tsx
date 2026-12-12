import type { Component } from 'solid-js';
import { createMemo, For, Show } from 'solid-js';
import { toneOf, type Series } from './LineChart';

interface Props {
  labels: string[];
  series: Series[];
  /** Draws the outer polygon ring and the axis labels. */
  rings?: boolean;
  size?: number;
}

/**
 * Several behaviour profiles on one web: the models that are not under the
 * pointer are drawn faint, the one under it is filled, so a crowded overlay
 * stays readable.
 */
export const MultiRadar: Component<Props> = props => {
  const size = () => props.size ?? 260;
  const center = () => size() / 2;
  const radius = () => size() / 2 - 54;

  const angle = (i: number) => -Math.PI / 2 + (i / props.labels.length) * Math.PI * 2;
  const point = (i: number, r: number) => {
    const c = center();
    return [c + Math.cos(angle(i)) * r, c + Math.sin(angle(i)) * r] as const;
  };

  const ringPath = (k: number) =>
    props.labels
      .map((_, i) => {
        const [x, y] = point(i, radius() * k);
        return `${i === 0 ? 'M' : 'L'}${x.toFixed(1)} ${y.toFixed(1)}`;
      })
      .join(' ') + ' Z';

  const shape = (values: Array<number | null>) =>
    values
      .map((v, i) => {
        const [x, y] = point(i, radius() * Math.max(0.02, Math.min(1, v ?? 0)));
        return `${i === 0 ? 'M' : 'L'}${x.toFixed(1)} ${y.toFixed(1)}`;
      })
      .join(' ') + ' Z';

  const ordered = createMemo(() => [...props.series].sort((a, b) => Number(a.emphasis ?? false) - Number(b.emphasis ?? false)));

  return (
    <svg
      viewBox={`0 0 ${size()} ${size()}`}
      class="h-auto w-full max-w-[300px]"
      role="img"
      aria-label={props.labels.join(', ')}
    >
      <Show when={props.rings !== false}>
        <For each={[0.25, 0.5, 0.75, 1]}>
          {k => <path d={ringPath(k)} fill="none" stroke="rgba(245,242,235,0.08)" stroke-width="1" />}
        </For>
        <For each={props.labels}>
          {(_, i) => {
            const [x, y] = point(i(), radius());
            return (
              <line
                x1={center()}
                y1={center()}
                x2={x}
                y2={y}
                stroke="rgba(245,242,235,0.08)"
                stroke-width="1"
              />
            );
          }}
        </For>
      </Show>

      <For each={ordered()}>
        {series => (
          <path
            d={shape(series.values)}
            fill={series.color}
            fill-opacity={series.emphasis ? 0.16 : 0.03}
            stroke={series.color}
            stroke-opacity={series.emphasis ? 1 : 0.5}
            stroke-width={series.emphasis ? 1.4 : 1}
          />
        )}
      </For>

      <For each={ordered()}>
        {series => (
          <For each={series.values}>
            {(v, i) => (
              <Show when={v !== null}>
                <circle
                  cx={point(i(), radius() * Math.max(0.02, Math.min(1, v!)))[0]}
                  cy={point(i(), radius() * Math.max(0.02, Math.min(1, v!)))[1]}
                  r={series.emphasis ? 2.4 : 1.8}
                  fill={series.color}
                  fill-opacity={series.emphasis ? 1 : 0.7}
                />
              </Show>
            )}
          </For>
        )}
      </For>

      <Show when={props.rings !== false}>
        <For each={props.labels}>
          {(label, i) => {
            const [x, y] = point(i(), radius() + 14);
            return (
              <text
                x={x}
                y={y}
                text-anchor={Math.abs(x - center()) < 6 ? 'middle' : x > center() ? 'start' : 'end'}
                dominant-baseline="middle"
                class="fill-[#9C988F] text-[9.5px]"
              >
                {label}
              </text>
            );
          }}
        </For>
      </Show>
    </svg>
  );
};

/** One swatch per series, used next to a radar. */
export const Legend: Component<{ series: Series[]; names: string[] }> = props => (
  <ul class="flex flex-wrap gap-x-4 gap-y-1.5">
    <For each={props.series}>
      {(series, i) => (
        <li class="flex items-center gap-2 text-[12px]">
          <span
            class="block h-[2px] w-[14px] rounded-full"
            style={{ 'background-color': series.color }}
          />
          <span style={{ color: toneOf(series.color) }}>{props.names[i()]}</span>
        </li>
      )}
    </For>
  </ul>
);
