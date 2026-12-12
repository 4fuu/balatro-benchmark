import type { Component } from 'solid-js';
import { Show } from 'solid-js';

const MARKS: Record<string, string> = {
  deepseek: 'deepseek',
  meta: 'meta',
  stepfun: 'stepfun',
  tencent: 'tencent',
};

/** Provider names are public display metadata, not invocation IDs. */
const normalize = (provider: string): string =>
  provider
    .normalize('NFKC')
    .trim()
    .replace(/\s+/g, '')
    .toLowerCase();

const displayName = (provider: string | null | undefined): string =>
  (provider ?? '').normalize('NFKC').trim().replace(/\s+/g, ' ');

/**
 * The provider's mark and name. Unknown providers keep the name without a
 * mark; an empty provider renders nothing.
 */
export const ProviderMark: Component<{ provider?: string | null }> = props => {
  const name = () => displayName(props.provider);
  const mark = () => MARKS[normalize(name())];

  return (
    <Show when={name()}>
      <span class="flex min-w-0 items-center gap-1.5">
        <Show when={mark()}>
          {file => (
            <img
              src={`${import.meta.env.BASE_URL}provider-marks/${file()}.svg`}
              alt=""
              class="h-4 w-4 shrink-0"
            />
          )}
        </Show>
        <span class="truncate text-[12.5px] text-ink-3">{name()}</span>
      </span>
    </Show>
  );
};
