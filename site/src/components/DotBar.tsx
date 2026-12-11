import type { Component } from 'solid-js';
import { createEffect, createMemo, createSignal, For, onSettled } from 'solid-js';
import { gsap, reducedMotion } from '../lib/motion';

interface DotBarProps {
  /** 0..1 */
  value: number;
  dots?: number;
  tone?: 'cobalt' | 'gold';
  label?: string;
}

export const DotBar: Component<DotBarProps> = props => {
  const dots = () => props.dots ?? 16;
  const [lit, setLit] = createSignal(0);
  let host: HTMLSpanElement | undefined;
  let played = false;

  const target = createMemo(() =>
    Math.max(0, Math.min(dots(), Math.round(props.value * dots()))),
  );

  const run = () => {
    const to = target();
    played = true;
    if (reducedMotion()) {
      setLit(to);
      return;
    }
    const state = { v: 0 };
    gsap.to(state, {
      v: to,
      duration: 0.35,
      ease: 'power2.out',
      onUpdate: () => setLit(Math.round(state.v)),
      onComplete: () => setLit(to),
    });
  };

  createEffect(
    () => target(),
    to => {
      if (played) setLit(to);
    },
  );

  onSettled(() => {
    const el = host;
    if (!el) return;
    const io = new IntersectionObserver(
      entries => {
        if (entries.some(e => e.isIntersecting)) {
          run();
          io.disconnect();
        }
      },
      { threshold: 0.4 },
    );
    io.observe(el);
    return () => io.disconnect();
  });

  const indices = () => Array.from({ length: dots() }, (_, i) => i);

  return (
    <span
      ref={el => (host = el)}
      class="inline-flex items-center gap-[3px]"
      role="img"
      aria-label={props.label ?? `${Math.round(props.value * 100)}%`}
    >
      <For each={indices()}>
        {i => (
          <span
            class="block h-[5px] w-[5px] rounded-full transition-colors duration-150"
            style={{
              'background-color':
                i < lit()
                  ? props.tone === 'gold'
                    ? 'var(--color-gold)'
                    : 'var(--color-cobalt)'
                  : 'rgba(245, 242, 235, 0.12)',
            }}
          />
        )}
      </For>
    </span>
  );
};
