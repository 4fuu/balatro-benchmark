import type { Component } from 'solid-js';
import { createMemo, createSignal, onSettled, Show } from 'solid-js';
import { Portal } from '@solidjs/web';
import { COPY, locale, t } from '../lib/i18n';
import { formatPercent } from '../lib/format';
import { gsap, reducedMotion } from '../lib/motion';
import type { LeaderboardModel } from '../lib/types';

interface Props {
  model: LeaderboardModel;
}

const GAP = 10;

/**
 * The merged record column: a one-line summary in the cell, and the full run
 * metrics in a floating glass card. The card is portalled to the body and
 * positioned from the cell's rect, so no scrolling ancestor can clip it and
 * opening it never shifts the table.
 */
export const RecordCell: Component<Props> = props => {
  let anchor: HTMLSpanElement | undefined;
  let card: HTMLDivElement | undefined;
  const [open, setOpen] = createSignal(false);
  let closeTimer = 0;

  const facts = createMemo(() => [
    {
      label: t(COPY.record.wins),
      value: `${props.model.wins} · ${formatPercent(props.model.win_rate, 0)}`,
      gold: props.model.wins > 0,
    },
    { label: t(COPY.record.meanAnte), value: props.model.mean_ante.toFixed(2) },
    { label: t(COPY.record.maxAnte), value: String(props.model.max_ante) },
    { label: t(COPY.record.worstDepth), value: String(props.model.worst_depth) },
    {
      label: t(COPY.record.scoredRuns),
      value: `${props.model.runs_scored} / ${props.model.runs_total}`,
    },
    { label: t(COPY.record.invalidRate), value: formatPercent(props.model.invalid_rate, 2) },
  ]);

  const place = () => {
    const el = anchor;
    const pop = card;
    if (!el || !pop) return;
    const rect = el.getBoundingClientRect();
    const w = pop.offsetWidth;
    const h = pop.offsetHeight;
    const margin = 12;
    let left = rect.left + rect.width / 2 - w / 2;
    left = Math.max(margin, Math.min(left, window.innerWidth - w - margin));
    let top = rect.top - h - GAP;
    if (top < margin) top = rect.bottom + GAP;
    // Positioned with left/top: GSAP owns the transform for the entrance.
    pop.style.left = `${left.toFixed(1)}px`;
    pop.style.top = `${top.toFixed(1)}px`;
  };

  const enter = () => {
    place();
    const pop = card;
    if (!pop) return;
    if (reducedMotion()) {
      gsap.set(pop, { opacity: 1 });
      return;
    }
    gsap.fromTo(
      pop,
      { opacity: 0, y: 6 },
      { opacity: 1, y: 0, duration: 0.2, ease: 'power2.out', overwrite: true },
    );
  };

  const show = () => {
    window.clearTimeout(closeTimer);
    if (open()) {
      place();
      return;
    }
    setOpen(true);
  };

  const hide = () => {
    window.clearTimeout(closeTimer);
    closeTimer = window.setTimeout(() => setOpen(false), 110);
  };

  onSettled(() => {
    const follow = () => {
      if (open()) place();
    };
    window.addEventListener('scroll', follow, { passive: true });
    window.addEventListener('resize', follow);
    return () => {
      window.clearTimeout(closeTimer);
      window.removeEventListener('scroll', follow);
      window.removeEventListener('resize', follow);
    };
  });

  return (
    <>
      <span
        ref={el => (anchor = el)}
        tabindex={0}
        class="inline-flex items-center justify-end gap-2 rounded-full px-1.5 py-1 outline-none focus-visible:ring-1 focus-visible:ring-cobalt/60"
        onPointerEnter={show}
        onPointerLeave={hide}
        onFocus={show}
        onBlur={hide}
      >
        <span class="inline-flex items-baseline gap-1.5 text-ink-2">
          <Show
            when={locale() === 'zh'}
            fallback={
              <>
                <span class="num">A{props.model.mean_ante.toFixed(1)}</span>
                <span class="text-ink-3">·</span>
                <span class="font-sans text-[12px] font-medium text-ink-3">Max</span>
                <span class="num">{props.model.max_ante}</span>
              </>
            }
          >
            <span class="num">{props.model.mean_ante.toFixed(1)}</span>
            <span class="text-ink-3">·</span>
            <span class="font-sans text-[12px] font-medium text-ink-3">最深</span>
            <span class="num">{props.model.max_ante}</span>
          </Show>
        </span>
        <Show when={props.model.wins > 0}>
          <span class="shrink-0 rounded-full bg-gold/12 px-1.5 py-[2.5px] font-sans text-[10.5px] leading-none font-medium tracking-[0.03em] text-gold">
            <span class="num">{props.model.wins}</span>
            {t(COPY.badge.winCount)}
          </span>
        </Show>
      </span>

      <Show when={open()}>
        <Portal mount={document.body}>
          <div
            ref={el => {
              card = el;
              // The ref runs before the element is attached, so the first
              // measurement has to wait for layout.
              requestAnimationFrame(enter);
            }}
            role="tooltip"
            class="record-popover"
            onPointerEnter={show}
            onPointerLeave={hide}
          >
            <div class="truncate text-[12.5px] text-ink">{props.model.name}</div>
            <dl class="mt-3 space-y-2">
              {facts().map(fact => (
                <div class="flex items-baseline justify-between gap-4">
                  <dt class="text-[11.5px] text-ink-3">{fact.label}</dt>
                  <dd class={['num text-[12.5px]', fact.gold ? 'text-gold' : 'text-ink'].join(' ')}>
                    {fact.value}
                  </dd>
                </div>
              ))}
            </dl>
          </div>
        </Portal>
      </Show>
    </>
  );
};
