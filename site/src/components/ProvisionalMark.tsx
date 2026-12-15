import { type Component, onSettled, Show } from 'solid-js';
import { COPY, formatPair } from '../lib/i18n';
import type { LeaderboardModel } from '../lib/types';

interface Props {
  model: LeaderboardModel;
  totalGames: number;
}

export const ProvisionalMark: Component<Props> = props => {
  let tip: HTMLSpanElement;
  const explanation = () => formatPair(COPY.board.provisionalNote, {
    done: props.model.runs_scored,
    total: props.totalGames,
  });

  function show(anchor: HTMLElement) {
    const rect = anchor.getBoundingClientRect();
    tip.showPopover();
    const left = rect.left + (rect.width - tip.offsetWidth) / 2;
    const above = rect.top - tip.offsetHeight - 8;
    tip.style.left = `${Math.max(12, Math.min(left, innerWidth - tip.offsetWidth - 12))}px`;
    tip.style.top = `${above < 12 ? rect.bottom + 8 : above}px`;
    window.addEventListener('scroll', hide, true);
    window.addEventListener('resize', hide);
  }

  function hide() {
    window.removeEventListener('scroll', hide, true);
    window.removeEventListener('resize', hide);
    if (tip?.matches(':popover-open')) tip.hidePopover();
  }
  onSettled(() => hide);

  return (
    <Show when={props.model.provisional}>
      <button
        type="button"
        aria-label={explanation()}
        class="relative cursor-help text-gold after:absolute after:-inset-y-1 after:-right-2 after:left-0 focus-visible:outline-gold"
        onPointerEnter={event => {
          if (event.pointerType === 'mouse') show(event.currentTarget);
        }}
        onPointerLeave={event => {
          if (event.pointerType === 'mouse') hide();
        }}
        onFocus={event => show(event.currentTarget)}
        onBlur={hide}
        onClick={event => {
          event.stopPropagation();
          show(event.currentTarget);
        }}
      >
        *
      </button>
      <span
        ref={el => (tip = el)}
        popover="auto"
        role="tooltip"
        class="pointer-events-none fixed inset-auto m-0 w-max max-w-[min(240px,90vw)] rounded-lg border border-white/15 bg-elevated px-3 py-2 text-left font-sans text-[13px] leading-relaxed font-normal tracking-normal whitespace-normal text-ink shadow-lg"
      >
        {explanation()}
      </span>
    </Show>
  );
};
