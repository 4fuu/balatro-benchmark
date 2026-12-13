import type { Component } from 'solid-js';
import { createMemo, For, Show } from 'solid-js';
import { createDitherReveal } from '../lib/motion';
import { toneOf, type Series } from './LineChart';
import {
  createRadarInteraction,
  RadarDitherPath,
  RadarLabel,
} from './RadarPrimitives';

interface Props {
  label: string;
  labels: string[];
  series: Series[];
  names: string[];
  /** Draws the outer polygon ring and the axis labels. */
  rings?: boolean;
  size?: number;
}

/**
 * Several behaviour profiles on one web: only the selected series is filled,
 * so the other outlines stay readable on a crowded overlay.
 */
export const MultiRadar: Component<Props> = props => {
  const size = () => props.size ?? 260;
  const center = () => size() / 2;
  const radius = () => size() / 2 - 54;
  const reveal = createDitherReveal();
  const radar = createRadarInteraction({
    count: () => props.labels.length,
    size,
    center,
    radius,
  });
  const axis = radar.axis;
  const focusAxis = radar.focusAxis;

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

  const ordered = createMemo(() =>
    [...props.series].sort((a, b) => Number(a.emphasis ?? false) - Number(b.emphasis ?? false)),
  );
  const focusAngle = () => {
    const index = axis();
    return index === null ? undefined : angle(index);
  };
  const focusSpread = () => Math.PI / Math.max(1, props.labels.length);
  const lifted = () => axis() !== null;
  const vertexRadius = (series: Series, i: number) =>
    series.emphasis
      ? axis() === i
        ? 3.6
        : lifted()
          ? 3
          : 2.4
      : axis() === i
        ? 2.8
        : lifted()
          ? 1.8
          : 1.6;
  const vertexOpacity = (series: Series, i: number) =>
    series.emphasis ? 1 : axis() === i ? 0.85 : lifted() ? 0.6 : 0.45;
  const ariaLabel = () => {
    const index = axis();
    if (index === null) return `${props.label}: ${props.labels.join(', ')}`;
    const values = props.series
      .map((series, i) => {
        const name = props.names[i];
        const value = series.values[index];
        const shown = value === null || value === undefined ? '—' : value;
        return name ? `${name}: ${shown}` : `${shown}`;
      })
      .join('; ');
    return `${props.label}: ${props.labels[index]}; ${values}`;
  };

  return (
    <svg
      ref={reveal}
      viewBox={`0 0 ${size()} ${size()}`}
      class="radar-svg h-auto w-full max-w-[300px]"
      role="img"
      aria-label={ariaLabel()}
      tabindex="0"
      onPointerMove={radar.pointerMove}
      onPointerDown={radar.pointerMove}
      onPointerLeave={radar.pointerLeave}
      onPointerCancel={radar.pointerCancel}
      onFocus={radar.focus}
      onBlur={radar.blur}
      onKeyDown={radar.keyDown}
    >
      <rect x="0" y="0" width={size()} height={size()} fill="transparent" aria-hidden="true" />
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
                stroke={axis() === i() ? 'rgba(245,242,235,0.24)' : 'rgba(245,242,235,0.08)'}
                stroke-width="1"
              />
            );
          }}
        </For>
      </Show>

      <g class="radar-plot">
        <For each={ordered()}>
          {series => (
            <>
              <Show when={series.emphasis}>
                <RadarDitherPath
                  d={shape(series.values)}
                  points={shapePoints(series.values)}
                  size={size()}
                  center={center()}
                  color={series.color}
                  density={lifted() ? 1.8 : 1}
                  focusAngle={focusAngle()}
                  focusSpread={focusSpread()}
                />
              </Show>
              <path
                d={shape(series.values)}
                fill="none"
                stroke={series.color}
                stroke-opacity={series.emphasis ? 1 : 0.34}
                stroke-width={series.emphasis ? (lifted() ? 1.55 : 1.4) : 1}
                class="pointer-events-none"
              />
            </>
          )}
        </For>

        <For each={ordered()}>
          {series => (
            <For each={series.values}>
              {(v, i) => (
                <Show when={v !== null}>
                  <Show when={series.emphasis && axis() === i()}>
                    <circle
                      cx={point(i(), valueRadius(v))[0]}
                      cy={point(i(), valueRadius(v))[1]}
                      r="5.8"
                      fill="none"
                      stroke={series.color}
                      stroke-opacity="0.4"
                      stroke-width="1"
                      class="pointer-events-none"
                    />
                  </Show>
                  <circle
                    cx={point(i(), valueRadius(v))[0]}
                    cy={point(i(), valueRadius(v))[1]}
                    r={vertexRadius(series, i())}
                    fill={series.color}
                    fill-opacity={vertexOpacity(series, i())}
                    class="pointer-events-none"
                  />
                </Show>
              )}
            </For>
          )}
        </For>
      </g>

      <Show when={props.rings !== false}>
        <For each={props.labels}>
          {(label, i) => {
            const [x, y] = point(i(), radius() + 14);
            return (
              <RadarLabel
                label={label}
                x={x}
                y={y}
                center={center()}
                active={axis() === i()}
                index={i()}
                onAxis={focusAxis}
              />
            );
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
                <span
                  class="model-key flex items-center gap-2 rounded-sm focus-visible:outline-1 focus-visible:outline-cobalt/60"
                  tabindex="0"
                  onPointerEnter={() => props.onPreview?.(i)}
                  onPointerLeave={() => props.onPreview?.(null)}
                  onFocus={() => props.onPreview?.(i)}
                  onBlur={() => props.onPreview?.(null)}
                >
                  <span class="legend-mark" style={{ color: series().color }} />
                  <span style={{ color: toneOf(series().color) }}>{props.names[i]}</span>
                </span>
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
                <span class="legend-mark" style={{ color: series().color }} />
                <span style={{ color: toneOf(series().color) }}>{props.names[i]}</span>
              </button>
            </Show>
          </li>
        )}
      </For>
    </ul>
  );
};
