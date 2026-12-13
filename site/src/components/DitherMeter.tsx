import type { Component } from 'solid-js';

export const DitherMeter: Component<{ value: number; color?: string; label?: string }> = props => (
  <span
    class="dither-track"
    role={props.label ? 'img' : undefined}
    aria-label={props.label}
    aria-hidden={props.label ? undefined : 'true'}
    style={{ color: props.color ?? 'var(--color-cobalt)' }}
  >
    <span class="dither-fill" style={{ width: `${Math.max(0, Math.min(1, props.value)) * 100}%` }} />
  </span>
);
