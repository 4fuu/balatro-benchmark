import type { Component } from 'solid-js';
import { For } from 'solid-js';

const BAYER = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5];
const CELL = 2;
const PATTERN_SIZE = CELL * 4;

const ditherOpacity = (threshold: number) => 0.16 + ((threshold + 0.5) / 16) * 0.72;

export const RadarDitherDefs: Component<{ id: string; colors: string[]; size: number }> = props => (
  <>
    <For each={props.colors}>
      {(color, colorIndex) => (
        <pattern
          id={`${props.id}-${colorIndex()}`}
          width={PATTERN_SIZE}
          height={PATTERN_SIZE}
          patternUnits="userSpaceOnUse"
        >
          <For each={BAYER}>
            {(threshold, cellIndex) => (
              <rect
                x={(cellIndex() % 4) * CELL}
                y={Math.floor(cellIndex() / 4) * CELL}
                width={CELL}
                height={CELL}
                fill={color}
                opacity={ditherOpacity(threshold)}
                shape-rendering="crispEdges"
              />
            )}
          </For>
        </pattern>
      )}
    </For>
    <radialGradient
      id={`${props.id}-fade`}
      gradientUnits="userSpaceOnUse"
      cx={props.size / 2}
      cy={props.size / 2}
      r={props.size / 2}
    >
      <stop offset="0%" stop-color="#fff" stop-opacity="0.12" />
      <stop offset="58%" stop-color="#fff" stop-opacity="0.42" />
      <stop offset="100%" stop-color="#fff" stop-opacity="1" />
    </radialGradient>
    <mask
      id={`${props.id}-mask`}
      maskUnits="userSpaceOnUse"
      x="0"
      y="0"
      width={props.size}
      height={props.size}
    >
      <rect width={props.size} height={props.size} fill={`url(#${props.id}-fade)`} />
    </mask>
  </>
);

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
