import type { Component } from 'solid-js';
import { createEffect, onSettled, Show } from 'solid-js';
import { Portal, type JSX } from '@solidjs/web';
import { gsap, reducedMotion } from '../lib/motion';

interface Props {
  open: boolean;
  onClose: () => void;
  title: string;
  /** Count of active filters, shown as a badge on the trigger. */
  count?: number;
  children: JSX.Element;
}

/**
 * Filters live in a bottom sheet on phones and an anchored panel on desktop.
 * One component, because the difference is only where the panel is anchored.
 */
export const FilterSheet: Component<Props> = props => {
  let panel: HTMLDivElement | undefined;

  createEffect(
    () => props.open,
    open => {
      if (!open) return;
      const el = panel;
      if (!el || reducedMotion()) return;
      gsap.fromTo(
        el,
        { opacity: 0, y: 14 },
        { opacity: 1, y: 0, duration: 0.24, ease: 'power2.out', overwrite: true },
      );
    },
  );

  onSettled(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && props.open) props.onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  return (
    <Show when={props.open}>
      <Portal>
        <div class="fixed inset-0 z-50 flex items-end justify-center md:items-start md:justify-end">
          <div
            class="absolute inset-0 bg-[rgba(6,7,10,0.6)]"
            onClick={() => props.onClose()}
            aria-hidden="true"
          />
          <div
            ref={el => (panel = el)}
            role="dialog"
            aria-modal="true"
            aria-label={props.title}
            class="dock relative z-10 max-h-[82vh] w-full overflow-y-auto rounded-b-none p-4 md:mt-[72px] md:mr-6 md:max-h-[calc(100vh-96px)] md:w-[360px] md:rounded-[16px]"
          >
            <div class="mb-3 flex items-center justify-between gap-3">
              <h2 class="text-[13px] tracking-[0.06em] text-ink-2">{props.title}</h2>
              <button
                type="button"
                class="rounded-full px-2.5 py-1 text-[12px] leading-none text-ink-3 transition-colors hover:text-ink"
                onClick={() => props.onClose()}
              >
                ✕
              </button>
            </div>
            {props.children}
          </div>
        </div>
      </Portal>
    </Show>
  );
};

/** A labelled group of controls inside a sheet or a dock. */
export const FilterGroup: Component<{ label: string; children: JSX.Element }> = props => (
  <div class="mt-4 first:mt-0">
    <div class="dock-label mb-2">{props.label}</div>
    {props.children}
  </div>
);
