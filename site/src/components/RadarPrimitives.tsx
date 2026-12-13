import type { Component } from 'solid-js';
import { createUniqueId, For } from 'solid-js';
import { ditherPath, TILE } from '../lib/dither';

type Point = readonly [number, number];

export const RadarDitherPath: Component<{
  d: string;
  points: Point[];
  size: number;
  center: number;
  color: string;
}> = props => {
  const id = createUniqueId();
  const radius = () =>
    Math.max(
      1,
      ...props.points.map(([x, y]) => Math.hypot(x - props.center, y - props.center)),
    );

  return (
    <>
      <pattern
        id={`${id}-dots`}
        width={TILE}
        height={TILE}
        patternUnits="userSpaceOnUse"
      >
        <path d={ditherPath(16)} fill={props.color} shape-rendering="crispEdges" />
      </pattern>
      <radialGradient
        id={`${id}-fade`}
        gradientUnits="userSpaceOnUse"
        cx={props.center}
        cy={props.center}
        r={radius()}
      >
        <stop offset="0%" stop-color="#fff" stop-opacity="0.3" />
        <stop offset="100%" stop-color="#fff" stop-opacity="1" />
      </radialGradient>
      <mask
        id={`${id}-mask`}
        maskUnits="userSpaceOnUse"
        x="0"
        y="0"
        width={props.size}
        height={props.size}
      >
        <rect width={props.size} height={props.size} fill={`url(#${id}-fade)`} />
      </mask>
      <path
        d={props.d}
        fill={`url(#${id}-dots)`}
        mask={`url(#${id}-mask)`}
        shape-rendering="crispEdges"
      />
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
