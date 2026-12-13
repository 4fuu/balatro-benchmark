import type { Component } from 'solid-js';
import { createMemo, createUniqueId, For, Show } from 'solid-js';
import { orderedDitherPath, type DitherPoint } from '../lib/dither';

export const RadarDitherPath: Component<{
  d: string;
  points: readonly DitherPoint[];
  color: string;
  size: number;
  center: number;
  radius: number;
}> = props => {
  const clipId = createUniqueId();
  const cells = createMemo(() =>
    orderedDitherPath(props.points, props.size, props.center, props.radius),
  );

  return (
    <>
      <clipPath id={clipId} clipPathUnits="userSpaceOnUse">
        <path d={props.d} />
      </clipPath>
      <Show when={cells()}>
        <path
          d={cells()!}
          fill={props.color}
          clip-path={`url(#${clipId})`}
          shape-rendering="crispEdges"
        />
      </Show>
    </>
  );
};

function labelLines(label: string): string[] {
  const words = label.trim().split(/\s+/);
  const lines: string[] = [];
  let line = '';
  for (const word of words) {
    if (!line) line = word;
    else if (`${line} ${word}`.length <= 11) line += ` ${word}`;
    else {
      lines.push(line);
      line = word;
    }
  }
  if (line) lines.push(line);
  return lines.length > 0 ? lines : [label];
}

export const RadarLabel: Component<{ label: string; x: number; y: number; center: number }> = props => {
  const lines = () => labelLines(props.label);
  const anchor = () =>
    Math.abs(props.x - props.center) < 6 ? 'middle' : props.x > props.center ? 'start' : 'end';

  return (
    <text
      x={props.x}
      y={props.y}
      text-anchor={anchor()}
      dominant-baseline="middle"
      class="fill-[#9C988F] text-[9.5px]"
      aria-label={props.label}
    >
      <For each={lines()}>
        {(line, index) => (
          <tspan x={props.x} dy={index() === 0 ? -(lines().length - 1) * 5 : 10}>
            {line}
          </tspan>
        )}
      </For>
    </text>
  );
};
