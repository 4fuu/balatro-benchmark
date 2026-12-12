import type { Component } from 'solid-js';
import { Show } from 'solid-js';

const MARKS = new Set(['deepseek', 'meta', 'stepfun', 'tencent']);

export const ProviderMark: Component<{ provider?: string | null }> = props => {
  const name = () => props.provider?.trim();
  const mark = () => name()?.normalize('NFKC').replace(/\s+/g, '').toLowerCase() ?? '';

  return (
    <Show when={name()}>
      <span class="flex min-w-0 items-center gap-1.5">
        <Show when={MARKS.has(mark())}>
          <img
            src={`${import.meta.env.BASE_URL}provider-marks/${mark()}.svg`}
            alt=""
            class="h-4 w-4 shrink-0 -translate-y-px"
          />
        </Show>
        <span class="truncate text-[12.5px] text-ink-3">{name()}</span>
      </span>
    </Show>
  );
};
