import type { Component } from 'solid-js';
import { createMemo, createSignal, For, Show } from 'solid-js';
import { createDitherReveal } from '../lib/motion';
import { RadarDitherPath, RadarLabel, radarAxisFromPointer, radarAxisKey } from './RadarPrimitives';

interface Item {
  label: string;
  value: number;
}

interface Props {
  items: Item[];
  size?: number;
}

const RINGS = [0.25, 0.5, 0.75, 1];

/**
 * Six-axis behavioural polygon on a hairline web. Values are 0..1 shares from
 * the model's radar summary, so the shape is comparative, not absolute.
 */
export const RadarChart: Component<Props> = props => {
  const size = () => props.size ?? 260;
  const center = () => size() / 2;
  // leave room for the longest label on the left and right vertices
  const radius = () => size() / 2 - 54;
  const color = '#4E8DF5';
  const reveal = createDitherReveal();
  const [axis, setAxis] = createSignal<number | null>(null);

  const angle = (i: number) => -Math.PI / 2 + (i / props.items.length) * Math.PI * 2;
  const point = (i: number, r: number) => {
    const c = center();
    return [c + Math.cos(angle(i)) * r, c + Math.sin(angle(i)) * r] as const;
  };
  const valueRadius = (value: number) => radius() * Math.max(0, Math.min(1, value));

  const ringPath = (k: number) =>
    props.items
      .map((_, i) => {
        const [x, y] = point(i, radius() * k);
        return `${i === 0 ? 'M' : 'L'}${x.toFixed(1)} ${y.toFixed(1)}`;
      })
      .join(' ') + ' Z';

  const shape = createMemo(
    () =>
      props.items
        .map((item, i) => {
          const [x, y] = point(i, valueRadius(item.value));
          return `${i === 0 ? 'M' : 'L'}${x.toFixed(1)} ${y.toFixed(1)}`;
        })
        .join(' ') + ' Z',
  );
  const points = createMemo(() =>
    props.items.map((item, i) => point(i, valueRadius(item.value))),
  );
  const focusAngle = () => {
    const index = axis();
    return index === null ? undefined : angle(index);
  };
  const focusSpread = () => Math.PI / Math.max(1, props.items.length);
  const lifted = () => axis() !== null;
  const ariaLabel = () => {
    const index = axis();
    const item = index === null ? undefined : props.items[index];
    return item ? `行为画像雷达图：${item.label} ${item.value}` : '行为画像雷达图';
  };

  const trackPointer = (event: PointerEvent & { currentTarget: SVGSVGElement }) => {
    setAxis(radarAxisFromPointer(event, size(), center(), radius(), props.items.length));
  };

  const handleKeyDown = (event: KeyboardEvent) => {
    const next = radarAxisKey(event, axis(), props.items.length);
    if (next === undefined) return;
    event.preventDefault();
    setAxis(next);
  };

  return (
    <svg
      ref={reveal}
      viewBox={`0 0 ${size()} ${size()}`}
      class="radar-svg h-auto w-full max-w-[300px]"
      role="img"
      aria-label={ariaLabel()}
      tabindex="0"
      onPointerMove={trackPointer}
      onPointerDown={trackPointer}
      onPointerLeave={event => {
        if (event.pointerType !== 'touch') setAxis(null);
      }}
      onPointerCancel={() => setAxis(null)}
      onFocus={() => setAxis(current => current ?? 0)}
      onBlur={() => setAxis(null)}
      onKeyDown={handleKeyDown}
    >
      <rect x="0" y="0" width={size()} height={size()} fill="transparent" aria-hidden="true" />
      <For each={RINGS}>
        {k => <path d={ringPath(k)} fill="none" stroke="rgba(245, 242, 235, 0.08)" stroke-width="1" />}
      </For>
      <For each={props.items}>
        {(_, i) => {
          const [x, y] = point(i(), radius());
          return (
            <line
              x1={center()}
              y1={center()}
              x2={x}
              y2={y}
              stroke={axis() === i() ? 'rgba(245, 242, 235, 0.24)' : 'rgba(245, 242, 235, 0.08)'}
              stroke-width="1"
            />
          );
        }}
      </For>
      <g class="radar-plot">
        <RadarDitherPath
          d={shape()}
          points={points()}
          size={size()}
          center={center()}
          color={color}
          density={lifted() ? 1.5 : 0}
          focusAngle={focusAngle()}
          focusSpread={focusSpread()}
        />
        <path
          d={shape()}
          fill="none"
          stroke={color}
          stroke-width={lifted() ? 1.5 : 1.25}
          class="pointer-events-none"
        />
        <For each={props.items}>
          {(item, i) => {
            const [x, y] = point(i(), valueRadius(item.value));
            return (
              <>
                <Show when={axis() === i()}>
                  <circle
                    cx={x}
                    cy={y}
                    r="5.8"
                    fill="none"
                    stroke={color}
                    stroke-opacity="0.4"
                    stroke-width="1"
                    class="pointer-events-none"
                  />
                </Show>
                <circle
                  cx={x}
                  cy={y}
                  r={lifted() ? (axis() === i() ? 3.6 : 2.9) : 2.4}
                  fill={color}
                  class="pointer-events-none"
                />
              </>
            );
          }}
        </For>
      </g>
      <For each={props.items}>
        {(item, i) => {
          const [x, y] = point(i(), radius() + 14);
          return (
            <RadarLabel
              label={item.label}
              x={x}
              y={y}
              center={center()}
              active={axis() === i()}
            />
          );
        }}
      </For>
    </svg>
  );
};
