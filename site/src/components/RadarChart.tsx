import type { Component } from 'solid-js';
import { createMemo, For } from 'solid-js';
import { RadarDitherPath, RadarLabel } from './RadarPrimitives';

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

  return (
    <svg
      viewBox={`0 0 ${size()} ${size()}`}
      class="h-auto w-full max-w-[300px]"
      role="img"
      aria-label="行为画像雷达图"
    >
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
              stroke="rgba(245, 242, 235, 0.08)"
              stroke-width="1"
            />
          );
        }}
      </For>
      <RadarDitherPath
        d={shape()}
        points={points()}
        size={size()}
        center={center()}
        color={color}
      />
      <path d={shape()} fill="none" stroke={color} stroke-width="1.25" />
      <For each={props.items}>
        {(item, i) => {
          const [x, y] = point(i(), valueRadius(item.value));
          return <circle cx={x} cy={y} r="2.4" fill={color} />;
        }}
      </For>
      <For each={props.items}>
        {(item, i) => {
          const [x, y] = point(i(), radius() + 14);
          return <RadarLabel label={item.label} x={x} y={y} center={center()} />;
        }}
      </For>
    </svg>
  );
};
