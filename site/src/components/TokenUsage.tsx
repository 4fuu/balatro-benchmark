import type { Component } from 'solid-js';
import type { JSX } from '@solidjs/web';
import { createEffect, createMemo, createSignal, For, Show } from 'solid-js';
import { formatInt, formatPercent, totalTokens } from '../lib/format';
import { COPY, t } from '../lib/i18n';
import { createDitherReveal } from '../lib/motion';
import type { Usage } from '../lib/types';

type Mode = 'all' | 'direct';
type PartKey = 'input' | 'output' | 'cacheRead' | 'cacheWrite';

interface PartSpec {
  key: PartKey;
  field: 'input' | 'output' | 'cache_read' | 'cache_write';
  label: { zh: string; en: string };
  color: string;
  texture: 'solid' | 'stripe' | 'dense' | 'sparse';
}

const PARTS: PartSpec[] = [
  { key: 'input', field: 'input', label: COPY.run.tokenInput, color: 'var(--color-cobalt)', texture: 'solid' },
  { key: 'output', field: 'output', label: COPY.run.tokenOutputIncl, color: 'var(--color-gold)', texture: 'stripe' },
  { key: 'cacheRead', field: 'cache_read', label: COPY.run.tokenCache, color: '#94B1DB', texture: 'dense' },
  { key: 'cacheWrite', field: 'cache_write', label: COPY.run.tokenCacheWrite, color: 'var(--color-ink)', texture: 'sparse' },
];

type TokenPart = PartSpec & {
  value: number;
  included: boolean;
  share: number | null;
};

function formatShare(share: number | null): string {
  if (share === null) return '—';
  return share > 0 && share < 0.001 ? '<0.1%' : formatPercent(share, 1);
}

/** The bar segment and the legend swatch share this exact fill. */
function textureStyle(part: Pick<TokenPart, 'color' | 'texture'>): JSX.CSSProperties {
  if (part.texture === 'stripe') {
    return {
      'background-color': 'transparent',
      'background-image': `repeating-linear-gradient(135deg, ${part.color} 0 2px, transparent 2px 5px)`,
    };
  }
  if (part.texture === 'solid') return { 'background-color': part.color };
  return {
    'background-color': part.color,
    'mask-image': part.texture === 'dense' ? 'var(--dither-dense)' : 'var(--dither-light)',
  };
}

const readBarKey = (
  host: HTMLElement,
  clientX: number,
  parts: Array<{ key: PartKey; share: number }>,
): PartKey | null => {
  const rect = host.getBoundingClientRect();
  if (rect.width <= 0 || parts.length === 0) return null;
  const ratio = Math.max(0, Math.min(1, (clientX - rect.left) / rect.width));
  let acc = 0;
  for (const part of parts) {
    const next = acc + part.share;
    if (ratio >= acc && ratio < next) return part.key;
    acc = next;
  }
  return parts[parts.length - 1].key;
};

interface Props {
  usage: Usage;
}

export const TokenUsage: Component<Props> = props => {
  const reveal = createDitherReveal();
  let legend: HTMLDivElement | undefined;
  const [mode, setMode] = createSignal<Mode>('all');
  const [locked, setLocked] = createSignal<PartKey | null>(null);
  const [hovered, setHovered] = createSignal<PartKey | null>(null);
  const [focused, setFocused] = createSignal<PartKey | null>(null);

  const total = createMemo(() => totalTokens(props.usage));
  // `output` already contains `reasoning`, so the uncached denominator adds only input and output.
  const direct = createMemo(() => (props.usage.input || 0) + (props.usage.output || 0));
  const denominator = createMemo(() => (mode() === 'all' ? total() : direct()));
  const parts = createMemo<TokenPart[]>(() =>
    PARTS.map(part => {
      const value = props.usage[part.field] || 0;
      const included = mode() === 'all' || part.key === 'input' || part.key === 'output';
      return {
        ...part,
        value,
        included,
        share: included && denominator() > 0 ? value / denominator() : null,
      };
    }),
  );
  const barParts = createMemo(() =>
    parts().filter(
      (part): part is TokenPart & { share: number } =>
        part.included && part.share !== null && part.share > 0,
    ),
  );
  const shownKey = createMemo(() => hovered() ?? focused() ?? locked());
  const shownPart = createMemo(() => {
    const key = shownKey();
    return key ? parts().find(part => part.key === key && part.included) : undefined;
  });
  const reasoningShare = createMemo(() => {
    const sum = denominator();
    return sum > 0 ? (props.usage.reasoning || 0) / sum : null;
  });
  const summary = createMemo(() => {
    const head =
      mode() === 'all'
        ? `${t(COPY.run.tokenGrandTotal)}: ${formatInt(total())}`
        : `${t(COPY.run.tokenDirect)}: ${formatInt(direct())}`;
    const details = parts()
      .map(part => {
        const base = `${t(part.label)}: ${formatInt(part.value)}`;
        return part.included
          ? `${base} (${formatShare(part.share)})`
          : `${base} (${t(COPY.run.tokenExcluded)})`;
      })
      .join(', ');
    return `${t(COPY.run.tokenParts)}. ${head}. ${details}`;
  });
  const readout = createMemo(() => {
    const part = shownPart();
    if (!part) {
      return {
        label: t(COPY.run.tokenGrandTotal),
        value: formatInt(total()),
        share: null as string | null,
        suffix: null as string | null,
        note: mode() === 'direct' ? `${t(COPY.run.tokenDenom)} ${formatInt(direct())}` : null,
      };
    }
    return {
      label: t(part.key === 'output' ? COPY.run.tokenOutput : part.label),
      value: formatInt(part.value),
      share: formatShare(part.share),
      suffix:
        part.share === null
          ? null
          : mode() === 'all'
            ? t(COPY.run.tokenOfTotal)
            : t(COPY.run.tokenOfDirect),
      note: null,
    };
  });

  const clearSelection = () => {
    setLocked(null);
    setHovered(null);
    setFocused(null);
  };

  const chooseMode = (next: Mode) => {
    if (mode() === next) return;
    setMode(next);
    clearSelection();
  };

  const toggleLock = (key: PartKey) => {
    const part = parts().find(candidate => candidate.key === key);
    if (!part?.included) return;
    setLocked(current => (current === key ? null : key));
  };

  const rowShare = (part: TokenPart) => {
    if (part.share === null) return t(COPY.run.tokenExcluded);
    const suffix = mode() === 'all' ? t(COPY.run.tokenOfTotal) : t(COPY.run.tokenOfDirect);
    return `${formatShare(part.share)} ${suffix}`;
  };

  const rowLabel = (part: TokenPart) => {
    const base = `${t(part.label)}: ${formatInt(part.value)}; ${rowShare(part)}`;
    if (part.key !== 'output') return base;
    return `${base}; ${t(COPY.run.tokenReasoning)}: ${formatInt(props.usage.reasoning || 0)} (${formatShare(
      reasoningShare(),
    )})`;
  };

  const moveFocus = (event: KeyboardEvent, key: PartKey) => {
    if (event.key === 'Escape') {
      clearSelection();
      (event.currentTarget as HTMLElement).blur();
      return;
    }
    if (!['ArrowRight', 'ArrowDown', 'ArrowLeft', 'ArrowUp', 'Home', 'End'].includes(event.key)) return;
    event.preventDefault();
    const buttons = Array.from(
      legend?.querySelectorAll<HTMLButtonElement>('button[data-token-part]:not(:disabled)') ?? [],
    );
    const index = buttons.findIndex(button => button.dataset.tokenPart === key);
    if (index < 0) return;
    const next =
      event.key === 'Home'
        ? 0
        : event.key === 'End'
          ? buttons.length - 1
          : (index +
              (event.key === 'ArrowRight' || event.key === 'ArrowDown' ? 1 : -1) +
              buttons.length) %
            buttons.length;
    const target = buttons[next];
    const nextKey = target?.dataset.tokenPart as PartKey | undefined;
    if (nextKey) setFocused(nextKey);
    target?.focus();
  };

  createEffect(
    () => props.usage,
    () => clearSelection(),
  );

  return (
    <div
      class="flex flex-1 flex-col"
      data-token-usage
      data-total={total()}
      data-mode={mode()}
      data-denominator={denominator()}
      data-inspecting={shownKey() !== null ? 'true' : 'false'}
      onKeyDown={event => {
        if (event.key === 'Escape') clearSelection();
      }}
    >
      <div class="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div class="seg shrink-0 self-start sm:self-center" role="group" aria-label={t(COPY.run.tokenScope)}>
          <button
            type="button"
            data-active={mode() === 'all' ? 'true' : 'false'}
            aria-pressed={mode() === 'all' ? 'true' : 'false'}
            onClick={() => chooseMode('all')}
          >
            {t(COPY.run.tokenAll)}
          </button>
          <button
            type="button"
            data-active={mode() === 'direct' ? 'true' : 'false'}
            aria-pressed={mode() === 'direct' ? 'true' : 'false'}
            title={t(COPY.run.tokenNoCacheHint)}
            onClick={() => chooseMode('direct')}
          >
            {t(COPY.run.tokenNoCache)}
          </button>
        </div>

        <div class="flex h-[18px] min-w-0 items-baseline justify-between gap-3 sm:flex-1 sm:justify-end">
          <span
            class="min-w-0 truncate text-[11.5px] leading-none text-ink"
            title={readout().label}
            data-token-readout-label
          >
            {readout().label}
          </span>
          <span class="num flex shrink-0 items-baseline gap-1.5 text-[11.5px] leading-none text-ink">
            <span>{readout().value}</span>
            <Show
              when={readout().share}
              fallback={
                <Show when={readout().note}>
                  <span class="text-[10px] text-ink-3">· {readout().note}</span>
                </Show>
              }
            >
              <span class="text-[10px] text-ink-2">· {readout().share}</span>
              <Show when={readout().suffix}>
                <span class="text-[10px] text-ink-3">{readout().suffix}</span>
              </Show>
            </Show>
          </span>
        </div>
      </div>

      <div
        ref={reveal}
        class="relative mt-2 flex h-[23px] w-full cursor-pointer touch-pan-y overflow-hidden bg-table"
        role="img"
        aria-label={summary()}
        data-token-bar
        onPointerMove={event => {
          if (event.pointerType === 'touch') return;
          setHovered(readBarKey(event.currentTarget, event.clientX, barParts()));
        }}
        onPointerLeave={event => {
          if (event.pointerType !== 'touch') setHovered(null);
        }}
        onPointerCancel={event => {
          if (event.pointerType === 'touch') setHovered(null);
        }}
        onClick={event => {
          const key = readBarKey(event.currentTarget, event.clientX, barParts());
          if (key) toggleLock(key);
        }}
      >
        <For each={barParts()}>
          {part => (
            <span
              class="token-segment h-full shrink-0"
              data-token-segment={part.key}
              data-active={shownKey() === part.key ? 'true' : 'false'}
              data-dim={shownKey() !== null && shownKey() !== part.key ? 'true' : 'false'}
              style={{ ...textureStyle(part), width: `${part.share * 100}%` }}
              aria-hidden="true"
            />
          )}
        </For>
        <Show when={barParts().length === 0}>
          <span class="absolute inset-0 flex items-center justify-center text-[10px] text-ink-3">
            {mode() === 'direct' ? t(COPY.run.tokenEmptyDirect) : t(COPY.run.tokenEmpty)}
          </span>
        </Show>
      </div>

      <div ref={el => (legend = el)} class="mt-3 flex flex-1 flex-col" role="group" aria-label={t(COPY.run.tokenParts)}>
        <For each={parts()}>
          {part => (
            <button
              type="button"
              class="token-row flex w-full flex-1 flex-col justify-center border-b border-hairline py-3 text-left outline-none first:pt-0 last:border-b-0 last:pb-0 disabled:cursor-default"
              data-token-part={part.key}
              data-included={part.included ? 'true' : 'false'}
              data-active={shownKey() === part.key && part.included ? 'true' : 'false'}
              data-locked={locked() === part.key ? 'true' : 'false'}
              data-dim={shownKey() !== null && shownKey() !== part.key ? 'true' : 'false'}
              aria-pressed={locked() === part.key ? 'true' : 'false'}
              aria-label={rowLabel(part)}
              disabled={!part.included}
              title={part.included ? rowLabel(part) : t(COPY.run.tokenExcluded)}
              style={locked() === part.key ? { 'box-shadow': `inset 2px 0 0 ${part.color}` } : undefined}
              onPointerEnter={event => {
                if (event.pointerType !== 'touch' && part.included) setHovered(part.key);
              }}
              onPointerLeave={event => {
                if (event.pointerType !== 'touch' && hovered() === part.key) setHovered(null);
              }}
              onClick={() => toggleLock(part.key)}
              onFocus={event => {
                if (!event.currentTarget.matches(':focus-visible')) return;
                setHovered(null);
                setFocused(part.key);
              }}
              onBlur={() => {
                if (focused() === part.key) setFocused(null);
              }}
              onKeyDown={event => moveFocus(event, part.key)}
            >
              <span class="flex w-full items-center justify-between gap-3">
                <span class="flex min-w-0 items-center gap-2 text-[12px] leading-tight text-ink-2">
                  <span class="h-[11px] w-[11px] shrink-0" style={textureStyle(part)} aria-hidden="true" />
                  <span class="truncate" title={t(part.label)}>
                    {t(part.label)}
                  </span>
                </span>
                <span class="num flex shrink-0 items-baseline gap-2 text-[12px] leading-tight text-ink">
                  <span class="w-[42px] text-right text-[10px] text-ink-2">{formatShare(part.share)}</span>
                  <span>{formatInt(part.value)}</span>
                </span>
              </span>
              <Show when={part.key === 'output'}>
                <span
                  class="ml-[19px] mt-[3px] flex items-baseline justify-between gap-3"
                  data-token-part="reasoning"
                >
                  <span class="min-w-0 truncate text-[11px] leading-tight text-ink-2">
                    ↳ {t(COPY.run.tokenReasoning)}
                  </span>
                  <span class="num flex shrink-0 items-baseline gap-2 text-[11px] leading-tight text-ink-2">
                    <span class="w-[42px] text-right text-[10px]">{formatShare(reasoningShare())}</span>
                    <span>{formatInt(props.usage.reasoning || 0)}</span>
                  </span>
                </span>
              </Show>
            </button>
          )}
        </For>
      </div>
    </div>
  );
};
