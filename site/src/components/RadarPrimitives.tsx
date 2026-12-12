import type { Component } from 'solid-js';
import { For, Show } from 'solid-js';
import {
  BAYER_4X4,
  DITHER_CELL,
  DITHER_LEVELS,
  DITHER_PATTERN_SIZE,
} from '../lib/dither';

export const RadarDitherDefs: Component<{
  id: string;
  size: number;
  center: number;
  radius: number;
}> = props => (
  <>
    <For each={DITHER_LEVELS}>
      {level => (
        <pattern
          id={`${props.id}-pattern-${level}`}
          width={DITHER_PATTERN_SIZE}
          height={DITHER_PATTERN_SIZE}
          patternUnits="userSpaceOnUse"
        >
          <For each={BAYER_4X4.flat()}>
            {(threshold, cellIndex) => (
              <Show when={threshold < level}>
                <rect
                  x={(cellIndex() % 4) * DITHER_CELL}
                  y={Math.floor(cellIndex() / 4) * DITHER_CELL}
                  width={DITHER_CELL}
                  height={DITHER_CELL}
                  fill="#fff"
                  shape-rendering="crispEdges"
                />
              </Show>
            )}
          </For>
        </pattern>
      )}
    </For>
    <For each={DITHER_LEVELS}>
      {level => (
        <radialGradient
          id={`${props.id}-band-${level}`}
          gradientUnits="userSpaceOnUse"
          cx={props.center}
          cy={props.center}
          r={props.radius}
        >
          <stop
            offset={`${((level - 1) / DITHER_LEVELS.length) * 100}%`}
            stop-color="#fff"
            stop-opacity="0"
          />
          <stop
            offset={`${((level - 1) / DITHER_LEVELS.length) * 100}%`}
            stop-color="#fff"
            stop-opacity="1"
          />
          <stop
            offset={`${(level / DITHER_LEVELS.length) * 100}%`}
            stop-color="#fff"
            stop-opacity="1"
          />
          <stop
            offset={`${(level / DITHER_LEVELS.length) * 100}%`}
            stop-color="#fff"
            stop-opacity="0"
          />
        </radialGradient>
      )}
    </For>
    <For each={DITHER_LEVELS}>
      {level => (
        <mask
          id={`${props.id}-band-mask-${level}`}
          maskUnits="userSpaceOnUse"
          maskContentUnits="userSpaceOnUse"
          x="0"
          y="0"
          width={props.size}
          height={props.size}
        >
          <rect width={props.size} height={props.size} fill={`url(#${props.id}-band-${level})`} />
        </mask>
      )}
    </For>
    <For each={DITHER_LEVELS}>
      {level => (
        <mask
          id={`${props.id}-mask-${level}`}
          maskUnits="userSpaceOnUse"
          maskContentUnits="userSpaceOnUse"
          x="0"
          y="0"
          width={props.size}
          height={props.size}
        >
          <rect
            width={props.size}
            height={props.size}
            fill={`url(#${props.id}-pattern-${level})`}
            mask={`url(#${props.id}-band-mask-${level})`}
          />
        </mask>
      )}
    </For>
  </>
);

export const RadarDitherPath: Component<{ id: string; d: string; color: string }> = props => (
  <For each={DITHER_LEVELS}>
    {level => <path d={props.d} fill={props.color} mask={`url(#${props.id}-mask-${level})`} />}
  </For>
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
