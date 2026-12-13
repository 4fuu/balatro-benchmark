import type { Component } from 'solid-js';
import { createMemo, For, Show } from 'solid-js';
import { toneOf, type Series } from './LineChart';
import { RadarDitherPath, RadarLabel } from './RadarPrimitives';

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
  const valueRadius = (value: number | null) =>
    radius() * Math.max(0, Math.min(1, value ?? 0));

  const ringPath = (k: number) =>
    props.labels
      .map((_, i) => {
        const [x, y] = point(i, radius() * k);
        return `${i === 0 ? 'M' : 'L'}${x.toFixed(1)} ${y.toFixed(1)}`;
      })
      .join(' ') + ' Z';

  const shapePoints = (values: Array<number | null>) =>
    values.map((v, i) => point(i, valueRadius(v)));
  const shape = (values: Array<number | null>) =>
    shapePoints(values)
      .map(([x, y], i) => `${i === 0 ? 'M' : 'L'}${x.toFixed(1)} ${y.toFixed(1)}`)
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
          <>
            <Show when={series.emphasis}>
              <RadarDitherPath
                d={shape(series.values)}
                points={shapePoints(series.values)}
                color={series.color}
                size={size()}
                center={center()}
                radius={radius()}
              />
            </Show>
            <path
              d={shape(series.values)}
              fill="none"
              stroke={series.color}
              stroke-opacity={series.emphasis ? 1 : 0.38}
              stroke-width={series.emphasis ? 1.4 : 1}
            />
          </>
        )}
      </For>

      <For each={ordered()}>
        {series => (
          <For each={series.values}>
            {(v, i) => (
              <Show when={v !== null}>
                <circle
                  cx={point(i(), valueRadius(v))[0]}
                  cy={point(i(), valueRadius(v))[1]}
                  r={series.emphasis ? 2.4 : 1.8}
                  fill={series.color}
                  fill-opacity={series.emphasis ? 1 : 0.55}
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
            return <RadarLabel label={label} x={x} y={y} center={center()} />;
          }}
        </For>
      </Show>
    </svg>
  );
};

/** One swatch per series, used next to a radar. */
export const Legend: Component<{
  series: Series[];
  names: string[];
  keys?: string[];
  active?: number | null;
  selectedKey?: string | null;
  onPreview?: (index: number | null) => void;
  onToggle?: (key: string) => void;
}> = props => {
  const moveFocus = (event: KeyboardEvent, index: number) => {
    if (!['ArrowRight', 'ArrowDown', 'ArrowLeft', 'ArrowUp', 'Home', 'End'].includes(event.key)) {
      return;
    }
    event.preventDefault();
    const target = event.currentTarget as HTMLButtonElement;
    const buttons = Array.from(
      target.closest('ul')?.querySelectorAll<HTMLButtonElement>('button') ?? [],
    );
    if (buttons.length === 0) return;
    const direction = event.key === 'ArrowRight' || event.key === 'ArrowDown' ? 1 : -1;
    const next =
      event.key === 'Home'
        ? 0
        : event.key === 'End'
          ? buttons.length - 1
          : (index + direction + buttons.length) % buttons.length;
    buttons[next]?.focus();
  };

  return (
    <ul class="flex flex-wrap gap-x-4 gap-y-1.5">
      <For each={props.series} keyed={false}>
        {(series, i) => (
          <li class="flex items-center gap-2 text-[12px]">
            <Show
              when={props.onToggle}
              fallback={
                <>
                  <span
                    class="block h-[2px] w-[14px] rounded-full"
                    style={{ 'background-color': series().color }}
                  />
                  <span style={{ color: toneOf(series().color) }}>{props.names[i]}</span>
                </>
              }
            >
              <button
                type="button"
                class="legend-button flex items-center gap-2 py-0.5 text-left
                  focus-visible:outline-1 focus-visible:outline-cobalt/60"
                style={{ '--legend-color': series().color }}
                aria-pressed={props.selectedKey === props.keys?.[i] ? 'true' : 'false'}
                data-active={props.active === i ? 'true' : 'false'}
                data-selected={props.selectedKey === props.keys?.[i] ? 'true' : 'false'}
                onPointerEnter={() => props.onPreview?.(i)}
                onPointerLeave={() => props.onPreview?.(null)}
                onFocus={() => props.onPreview?.(i)}
                onBlur={() => props.onPreview?.(null)}
                onClick={() => {
                  const key = props.keys?.[i];
                  if (key !== undefined) props.onToggle?.(key);
                }}
                onKeyDown={event => moveFocus(event, i)}
              >
                <span
                  class="block h-[2px] w-[14px] rounded-full"
                  style={{ 'background-color': series().color }}
                />
                <span style={{ color: toneOf(series().color) }}>{props.names[i]}</span>
              </button>
            </Show>
          </li>
        )}
      </For>
    </ul>
  );
};
