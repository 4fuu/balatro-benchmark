import type { Component } from 'solid-js';
import { createDitherReveal } from '../lib/motion';

interface Props {
  /** 0..1 */
  value: number;
  color?: string;
  label?: string;
  loading?: boolean;
  indeterminate?: boolean;
  /** Stagger for the first horizontal sweep, in milliseconds. */
  delay?: number;
}

const clamp = (value: number): number => Math.max(0, Math.min(1, value));

export const DitherMeter: Component<Props> = props => {
  const value = () => clamp(props.value);
  const reveal = createDitherReveal();
  return (
    <span
      ref={props.loading ? undefined : reveal}
      class="dither-track"
      role={props.loading ? 'progressbar' : props.label ? 'img' : undefined}
      aria-label={props.label}
      aria-hidden={props.loading || props.label ? undefined : 'true'}
      aria-valuemin={props.loading ? 0 : undefined}
      aria-valuemax={props.loading ? 100 : undefined}
      aria-valuenow={props.loading && !props.indeterminate ? value() * 100 : undefined}
      data-loading={props.loading ? 'true' : 'false'}
      data-indeterminate={props.indeterminate ? 'true' : 'false'}
      style={{
        color: props.color ?? 'var(--color-cobalt)',
        '--dither-delay': props.delay === undefined ? undefined : `${props.delay}ms`,
      }}
    >
      <span
        class="dither-fill"
        style={{ width: props.indeterminate ? '100%' : `${value() * 100}%` }}
      >
        <span class="dither-boost" aria-hidden="true" />
      </span>
    </span>
  );
};
