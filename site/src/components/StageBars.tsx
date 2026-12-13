import type { Component } from 'solid-js';
import { For } from 'solid-js';
import { barDelay, ditherBarTexture } from '../lib/dither';

export const StageBars: Component<{
  stages: number;
  max: number;
  index: number;
  count: number;
}> = props => (
  <span class="flex min-w-0 items-end gap-1" aria-hidden="true">
    <For each={Array.from({ length: props.max }, (_, i) => i)}>
      {i => {
        const height = 10 + i * 3;
        return (
          <span
            class={`block w-[8px] rounded-t-[2px] ${i < props.stages ? 'dither-bar' : 'bg-ink/8'}`}
            style={{
              height: `${height}px`,
              '--dither-color': 'var(--color-cobalt)',
              '--dither-mask': ditherBarTexture(height),
              '--bar-delay': barDelay(props.index * props.max + i, props.count * props.max),
            }}
          />
        );
      }}
    </For>
  </span>
);
