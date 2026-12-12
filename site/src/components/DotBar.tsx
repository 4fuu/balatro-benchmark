import type { Component } from 'solid-js';
import { createEffect, createMemo, createSignal, For, onSettled } from 'solid-js';
import { gsap, reducedMotion } from '../lib/motion';
import './DotBar.css';

interface DotBarProps {
  /** 0..1 */
  value: number;
  dots?: number;
  tone?: 'cobalt' | 'gold' | 'muted';
  label?: string;
  loading?: boolean;
  indeterminate?: boolean;
}

const clamp = (value: number): number => Math.max(0, Math.min(1, value));
const densities = [16, 14, 12, 10, 8, 6, 4, 2] as const;

export const DotBar: Component<DotBarProps> = props => {
  const dots = () => props.dots ?? 16;
  const [shown, setShown] = createSignal(0);
  let host: HTMLSpanElement | undefined;
  let played = false;
  let tween: gsap.core.Tween | undefined;

  const target = createMemo(() => clamp(props.value));
  const progress = () => (props.loading || props.indeterminate ? target() : shown());

  const run = () => {
    if (played) return;
    played = true;
    const to = target();
    if (props.loading || props.indeterminate || reducedMotion()) {
      setShown(to);
      return;
    }
    const state = { v: 0 };
    tween = gsap.to(state, {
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
      if (played && !props.loading && !props.indeterminate) setShown(to);
    },
  );

  onSettled(() => {
    const el = host;
    if (!el || props.loading || props.indeterminate) return;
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
    return () => {
      io.disconnect();
      tween?.kill();
    };
  });

  return (
    <span
      ref={el => (host = el)}
      class="dither-meter"
      data-tone={props.tone ?? 'cobalt'}
      data-loading={props.loading ? 'true' : 'false'}
      data-indeterminate={props.indeterminate ? 'true' : 'false'}
      style={{
        '--dot-bar-dots': dots(),
        '--dot-bar-progress': `${progress() * 100}%`,
      }}
      role="progressbar"
      aria-label={props.label ?? `${Math.round(target() * 100)}%`}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={props.indeterminate ? undefined : Math.round(target() * 100)}
    >
      <span class="dither-meter__fill" aria-hidden="true">
        <For each={densities}>
          {(density, index) => (
            <span
              class="dither-meter__band"
              data-density={density}
              style={{ left: `${index() * 12.5}%` }}
            />
          )}
        </For>
      </span>
      <span class="dither-meter__endpoint" aria-hidden="true" />
    </span>
  );
};
