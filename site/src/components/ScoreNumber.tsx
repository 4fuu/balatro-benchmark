import type { Component } from 'solid-js';
import { createEffect, createMemo, createSignal, onSettled } from 'solid-js';
import { gsap, reducedMotion } from '../lib/motion';

interface ScoreProps {
  value: number;
  digits?: number;
  class?: string;
}

/** A tabular figure that eases to its value instead of popping in. */
export const ScoreNumber: Component<ScoreProps> = props => {
  const digits = () => props.digits ?? 1;
  const [shown, setShown] = createSignal(props.value);
  let host: HTMLSpanElement | undefined;
  let played = false;

  const target = createMemo(() => props.value);

  const run = () => {
    const to = target();
    played = true;
    if (reducedMotion()) {
      setShown(to);
      return;
    }
    const state = { v: 0 };
    gsap.to(state, {
      v: to,
      duration: 0.35,
      ease: 'power2.out',
      onUpdate: () => setShown(state.v),
      onComplete: () => setShown(to),
    });
  };

  createEffect(
    () => target(),
    to => {
      if (played) setShown(to);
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

  return (
    <span ref={el => (host = el)} class={['num', props.class].filter(Boolean).join(' ')}>
      {shown().toFixed(digits())}
    </span>
  );
};
