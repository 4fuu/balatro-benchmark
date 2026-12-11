import type { Component } from 'solid-js';
import { For } from 'solid-js';

interface DotBarProps {
  /** 0..1 */
  value: number;
  dots?: number;
  tone?: 'cobalt' | 'gold';
  label?: string;
}

export const DotBar: Component<DotBarProps> = props => {
  const dots = () => props.dots ?? 16;
  const lit = () => Math.max(0, Math.min(dots(), Math.round(props.value * dots())));
  const indices = () => Array.from({ length: dots() }, (_, i) => i);

  return (
    <span
      class="inline-flex items-center gap-[3px]"
      role="img"
      aria-label={props.label ?? `${Math.round(props.value * 100)}%`}
    >
      <For each={indices()}>
        {i => (
          <span
            class="block h-[5px] w-[5px] rounded-full transition-colors duration-300"
            style={{
              'background-color':
                i < lit()
                  ? props.tone === 'gold'
                    ? 'var(--color-gold)'
                    : 'var(--color-cobalt)'
                  : 'rgba(245, 242, 235, 0.12)',
            }}
          />
        )}
      </For>
    </span>
  );
};
