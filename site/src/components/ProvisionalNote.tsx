import type { Component } from 'solid-js';
import { For, Show } from 'solid-js';
import { COPY, formatPair, t } from '../lib/i18n';
import type { LeaderboardModel } from '../lib/types';

interface Props {
  models: Array<Pick<LeaderboardModel, 'name' | 'runs_scored' | 'runs_total' | 'provisional'>>;
  totalGames: number;
  class?: string;
}

export const ProvisionalNote: Component<Props> = props => {
  const provisional = () => props.models.filter(model => model.provisional);
  const total = () =>
    props.totalGames > 0
      ? props.totalGames
      : Math.max(0, ...provisional().map(model => model.runs_total));

  return (
    <Show when={provisional().length > 0}>
      <div
        role="note"
        data-reveal
        class={[
          'flex min-w-0 items-start gap-2.5 rounded-[10px] border border-gold/15 bg-gold/[0.06] px-3 py-2.5 sm:items-center sm:px-3.5',
          props.class,
        ]
          .filter(Boolean)
          .join(' ')}
      >
        <span class="mt-[5px] h-3.5 w-[2px] shrink-0 rounded-full bg-gold/70 sm:mt-0" aria-hidden="true" />
        <p class="flex min-w-0 flex-wrap items-baseline gap-x-2 gap-y-1 text-[12.5px] leading-[1.55] text-ink-2">
          <span class="text-gold/85">{t(COPY.board.provisionalNote)}</span>
          <For each={provisional()}>
            {(model, index) => (
              <span class="inline-flex min-w-0 max-w-full flex-wrap items-baseline gap-x-1.5">
                <Show when={index() > 0}>
                  <span class="text-ink-3" aria-hidden="true">·</span>
                </Show>
                <span class="text-ink">{model.name}</span>
                <span class="text-ink-2">
                  {formatPair(COPY.board.provisionalProgress, {
                    done: model.runs_scored,
                    total: total(),
                  })}
                </span>
              </span>
            )}
          </For>
        </p>
      </div>
    </Show>
  );
};
