import type { Component } from 'solid-js';
import { createMemo, For, Show } from 'solid-js';
import { formatInt, formatPercent, totalTokens } from '../lib/format';
import { COPY, t } from '../lib/i18n';
import { createDitherReveal } from '../lib/motion';
import type { Usage } from '../lib/types';

const PARTS = [
  { key: 'input', field: 'input', label: COPY.run.tokenInput, color: 'var(--color-cobalt)', mask: 'var(--dither-grid)' },
  { key: 'output', field: 'output', label: COPY.run.tokenOutputIncl, color: 'var(--color-gold)', mask: 'var(--dither-dense)' },
  { key: 'cacheRead', field: 'cache_read', label: COPY.run.tokenCache, color: '#94B1DB', mask: 'var(--dither-mid)' },
  { key: 'cacheWrite', field: 'cache_write', label: COPY.run.tokenCacheWrite, color: 'var(--color-ink)', mask: 'var(--dither-light)' },
] as const;

function formatShare(share: number): string {
  return share > 0 && share < 0.001 ? '<0.1%' : formatPercent(share, 1);
}

interface Props {
  usage: Usage;
}

export const TokenUsage: Component<Props> = props => {
  const reveal = createDitherReveal();
  const total = createMemo(() => totalTokens(props.usage));
  const reasoningShare = createMemo(() => {
    const sum = total();
    return sum > 0 ? (props.usage.reasoning || 0) / sum : 0;
  });
  const parts = createMemo(() => {
    const sum = total();
    return PARTS.map(part => {
      const value = props.usage[part.field] || 0;
      const pattern = { background: part.color, 'mask-image': part.mask };
      return { ...part, pattern, label: t(part.label), value, share: sum > 0 ? value / sum : 0 };
    });
  });
  const summary = createMemo(() => {
    const details = parts()
      .map(part => `${part.label}: ${formatInt(part.value)} (${formatShare(part.share)})`)
      .join(', ');
    return `${t(COPY.model.tokens)}: ${formatInt(total())}. ${details}`;
  });

  return (
    <div class="flex flex-1 flex-col" data-token-usage data-total={total()}>
      <div
        ref={reveal}
        class="flex h-[23px] w-full overflow-hidden bg-table"
        role="img"
        aria-label={summary()}
        title={summary()}
        data-token-bar
      >
        <For each={parts()}>
          {part => (
            <Show when={part.share > 0}>
              <span
                data-token-segment={part.key}
                data-share={part.share}
                style={{ ...part.pattern, width: `${part.share * 100}%` }}
              />
            </Show>
          )}
        </For>
      </div>

      <dl class="mt-3 grid flex-1">
        <For each={parts()}>
          {part => (
            <div
              class="flex flex-col justify-center border-b border-hairline py-3 first:pt-0 last:border-b-0 last:pb-0"
              data-token-part={part.key}
            >
              <div class="flex items-center justify-between gap-3">
                <dt class="flex min-w-0 items-center gap-2 text-[12px] leading-tight text-ink-2">
                  <span class="h-[11px] w-[11px] shrink-0" style={part.pattern} aria-hidden="true" />
                  <span>{part.label}</span>
                </dt>
                <dd class="num flex shrink-0 items-baseline gap-2 text-[12px] leading-tight text-ink">
                  <span class="text-[10px] text-ink-2">{formatShare(part.share)}</span>
                  <span>{formatInt(part.value)}</span>
                </dd>
              </div>
              <Show when={part.key === 'output'}>
                <div
                  class="ml-[19px] mt-[3px] flex items-baseline justify-between gap-3"
                  data-token-part="reasoning"
                >
                  <dt class="text-[11px] leading-tight text-ink-2">↳ {t(COPY.run.tokenReasoning)}</dt>
                  <dd class="num flex shrink-0 items-baseline gap-2 text-[11px] leading-tight text-ink-2">
                    <span class="text-[10px]">{formatShare(reasoningShare())}</span>
                    <span>{formatInt(props.usage.reasoning || 0)}</span>
                  </dd>
                </div>
              </Show>
            </div>
          )}
        </For>
      </dl>
    </div>
  );
};
