import type { Component } from 'solid-js';
import { createUniqueId } from 'solid-js';
import { createDitherReveal } from '../lib/motion';

export function chartPath(
  values: (number | null)[],
  xAt: (index: number) => number,
  yAt: (value: number) => number,
  baseline?: number,
): string {
  let d = '';
  let start = '';
  values.forEach((value, i) => {
    if (value === null) return;
    const x = xAt(i).toFixed(1);
    d += `${start ? 'L' : 'M'}${x} ${yAt(value).toFixed(1)}`;
    if (!start) start = x;
    if (values[i + 1] == null) {
      if (baseline !== undefined) d += `V${baseline}H${start}Z`;
      start = '';
    }
  });
  return d;
}

export const DitherArea: Component<{ d: string; color: string; opacity?: number }> = props => {
  const id = createUniqueId();
  const reveal = createDitherReveal();
  return (
    <g ref={reveal} class="dither-area pointer-events-none" aria-hidden="true">
      <defs>
        <pattern id={`${id}-dots`} width="4" height="4" patternUnits="userSpaceOnUse">
          <rect width="2" height="2" fill={props.color} />
        </pattern>
        <linearGradient id={`${id}-fade`} x1="0" y1="0" x2="0" y2="1">
          <stop stop-color="white" />
          <stop offset="1" stop-color="white" stop-opacity="0" />
        </linearGradient>
        <mask id={`${id}-mask`} maskContentUnits="objectBoundingBox">
          <rect width="1" height="1" fill={`url(#${id}-fade)`} />
        </mask>
      </defs>
      <path
        d={props.d}
        fill={`url(#${id}-dots)`}
        mask={`url(#${id}-mask)`}
        opacity={props.opacity ?? 0.55}
        class="transition-opacity"
      />
    </g>
  );
};
