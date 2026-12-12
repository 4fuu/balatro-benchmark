import type { Component } from 'solid-js';
import { createMemo, createUniqueId, For, Show } from 'solid-js';
import { formatInt, totalTokens } from '../lib/format';
import { t, type Pair } from '../lib/i18n';
import type { Usage } from '../lib/types';

const LABELS = {
  total: { zh: '总 Token', en: 'Total tokens' },
  input: { zh: '输入', en: 'Input' },
  output: { zh: '输出（含推理）', en: 'Output (incl. reasoning)' },
  reasoning: { zh: '其中推理', en: 'of which reasoning' },
  cacheRead: { zh: '缓存读取', en: 'Cache read' },
  cacheWrite: { zh: '缓存写入', en: 'Cache write' },
} satisfies Record<string, Pair>;

const PARTS = [
  { key: 'input', field: 'input', label: LABELS.input, color: 'var(--color-cobalt)', density: 1 },
  { key: 'output', field: 'output', label: LABELS.output, color: 'var(--color-gold)', density: 0.66 },
  { key: 'cacheRead', field: 'cache_read', label: LABELS.cacheRead, color: 'var(--color-ink)', density: 0.42 },
  { key: 'cacheWrite', field: 'cache_write', label: LABELS.cacheWrite, color: 'var(--color-cobalt)', density: 0.24 },
] as const;

const BAYER = [
  0, 32, 8, 40, 2, 34, 10, 42,
  48, 16, 56, 24, 50, 18, 58, 26,
  12, 44, 4, 36, 14, 46, 6, 38,
  60, 28, 52, 20, 62, 30, 54, 22,
  3, 35, 11, 43, 1, 33, 9, 41,
  51, 19, 59, 27, 49, 17, 57, 25,
  15, 47, 7, 39, 13, 45, 5, 37,
  63, 31, 55, 23, 61, 29, 53, 21,
] as const;

const CELLS = BAYER.map((threshold, index) => ({
  x: (index % 8) * 2,
  y: Math.floor(index / 8) * 2,
  threshold: (threshold + 0.5) / 64,
}));

function formatShare(share: number): string {
  if (!Number.isFinite(share) || share <= 0) return '0.0%';
  const percent = share * 100;
  if (percent < 0.001) return `${percent.toFixed(3)}%`;
  if (percent < 0.01) return `${percent.toFixed(2)}%`;
  return `${percent.toFixed(1)}%`;
}

interface Props {
  usage: Usage;
}

export const TokenUsage: Component<Props> = props => {
  const id = createUniqueId().replace(/[^a-zA-Z0-9_-]/g, '');
  const patternId = (key: string) => `token-${id}-${key}`;
  const total = createMemo(() => totalTokens(props.usage));
  const reasoningShare = createMemo(() => {
    const sum = total();
    return sum > 0 ? (props.usage.reasoning || 0) / sum : 0;
  });
  const parts = createMemo(() => {
    const sum = total();
    let accumulated = 0;
    return PARTS.map(part => {
      const value = props.usage[part.field] || 0;
      const start = sum > 0 ? accumulated / sum : 0;
      accumulated += value;
      const end = sum > 0 ? accumulated / sum : 0;
      return { ...part, label: t(part.label), value, start, share: end - start };
    });
  });
  const summary = createMemo(() => {
    const details = parts()
      .map(part => `${part.label}: ${formatInt(part.value)} (${formatShare(part.share)})`)
      .join(', ');
    return `${t(LABELS.total)}: ${formatInt(total())}. ${details}`;
  });

  return (
    <div data-token-usage data-total={total()}>
      <svg aria-hidden="true" class="pointer-events-none absolute h-0 w-0">
        <defs>
          <For each={parts()}>
            {part => (
              <pattern id={patternId(part.key)} width="16" height="16" patternUnits="userSpaceOnUse">
                <For each={CELLS}>
                  {cell => (
                    <Show when={cell.threshold < part.density}>
                      <rect x={cell.x} y={cell.y} width="2" height="2" fill={part.color} />
                    </Show>
                  )}
                </For>
              </pattern>
            )}
          </For>
        </defs>
      </svg>

      <svg
        class="block h-[18px] w-full overflow-hidden rounded-[4px]"
        role="img"
        aria-label={summary()}
        data-token-bar
      >
        <title>{summary()}</title>
        <rect width="100%" height="18" fill="var(--color-table)" />
        <For each={parts()}>
          {part => (
            <Show when={part.value > 0 && part.share > 0}>
              <rect
                data-token-segment={part.key}
                data-share={part.share}
                x={`${part.start * 100}%`}
                width={`${part.share * 100}%`}
                height="18"
                fill={`url(#${patternId(part.key)})`}
              />
            </Show>
          )}
        </For>
      </svg>

      <dl class="mt-3">
        <For each={parts()}>
          {part => (
            <div
              class="hairline-b py-3 first:pt-0 last:border-b-0 last:pb-0"
              data-token-part={part.key}
            >
              <div class="flex items-baseline justify-between gap-3">
                <dt class="flex min-w-0 items-center gap-2 text-[12px] leading-tight text-ink-2">
                  <svg class="h-4 w-4 shrink-0" viewBox="0 0 16 16" aria-hidden="true">
                    <rect width="16" height="16" rx="2" fill="var(--color-table)" />
                    <rect width="16" height="16" rx="2" fill={`url(#${patternId(part.key)})`} />
                  </svg>
                  <span>{part.label}</span>
                </dt>
                <dd class="num flex shrink-0 items-baseline gap-2 text-[12px] leading-tight text-ink">
                  <span class="text-[10px] text-ink-3">{formatShare(part.share)}</span>
                  <span>{formatInt(part.value)}</span>
                </dd>
              </div>
              <Show when={part.key === 'output'}>
                <div
                  class="ml-6 mt-[3px] flex items-baseline justify-between gap-3"
                  data-token-part="reasoning"
                >
                  <dt class="text-[11px] leading-tight text-ink-3">↳ {t(LABELS.reasoning)}</dt>
                  <dd class="num flex shrink-0 items-baseline gap-2 text-[11px] leading-tight text-ink-3">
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
