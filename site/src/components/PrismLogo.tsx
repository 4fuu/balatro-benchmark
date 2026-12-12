import type { Component } from 'solid-js';
import { onSettled } from 'solid-js';
import { gsap, reducedMotion } from '../lib/motion';

const SRC = new URL('./assets/balatro-logo.png', document.baseURI).href;

interface Props {
  alt: string;
  class?: string;
}

/**
 * The official Balatro logo with a restrained optical dispersion: the two
 * chromatic layers are the same artwork seen through colour-matrix filters and
 * offset by a pixel or two, so the fringe stays on the artwork silhouette
 * instead of spilling onto the background.
 *
 * The fringe breathes on its own and widens slightly with the pointer; the
 * specular band sweeps across the foil on hover. Reduced motion keeps the
 * static composition.
 */
export const PrismLogo: Component<Props> = props => {
  let host: HTMLDivElement | undefined;

  onSettled(() => {
    const el = host;
    if (!el) return;

    const reduced = reducedMotion();
    const breathe = { p: 1 };
    const hover = { p: 0, sheen: 32 };
    let tween: gsap.core.Tween | undefined;
    let sheen: gsap.core.Tween | undefined;

    const apply = () => {
      const p = breathe.p + hover.p * 1.6;
      el.style.setProperty('--prism', p.toFixed(3));
      el.style.setProperty('--sheen', `${hover.sheen.toFixed(2)}%`);
    };

    if (!reduced) {
      tween = gsap.to(breathe, {
        p: 0.45,
        duration: 3.4,
        ease: 'sine.inOut',
        repeat: -1,
        yoyo: true,
        onUpdate: apply,
      });
    }
    apply();

    const enter = () => {
      if (reduced) return;
      sheen?.kill();
      sheen = gsap.to(hover, { p: 1, sheen: 108, duration: 0.9, ease: 'power2.out', onUpdate: apply });
    };
    const leave = () => {
      if (reduced) return;
      sheen?.kill();
      sheen = gsap.to(hover, { p: 0, sheen: 32, duration: 0.7, ease: 'power2.inOut', onUpdate: apply });
    };
    const move = (e: PointerEvent) => {
      if (reduced) return;
      const box = el.getBoundingClientRect();
      const x = (e.clientX - box.left) / Math.max(1, box.width);
      hover.sheen = 20 + x * 90;
      apply();
    };

    el.addEventListener('pointerenter', enter);
    el.addEventListener('pointerleave', leave);
    el.addEventListener('pointermove', move, { passive: true });

    return () => {
      tween?.kill();
      sheen?.kill();
      el.removeEventListener('pointerenter', enter);
      el.removeEventListener('pointerleave', leave);
      el.removeEventListener('pointermove', move);
    };
  });

  return (
    <div
      ref={el => (host = el)}
      class={['prism-logo', props.class].filter(Boolean).join(' ')}
      style={{ '--prism-mask': `url(${SRC})` }}
    >
      <svg width="0" height="0" aria-hidden="true" class="absolute">
        <defs>
          <filter id="prism-crimson" color-interpolation-filters="sRGB">
            <feColorMatrix
              type="matrix"
              values="1 0.2 0.05 0 0.06
                      0 0.08 0.04 0 0
                      0 0.08 0.12 0 0
                      0 0 0 1 0"
            />
          </filter>
          <filter id="prism-cobalt" color-interpolation-filters="sRGB">
            <feColorMatrix
              type="matrix"
              values="0.04 0.06 0.1 0 0
                      0.06 0.4 0.3 0 0.02
                      0.06 0.55 1 0 0.1
                      0 0 0 1 0"
            />
          </filter>
          <filter id="prism-crimson-wide" color-interpolation-filters="sRGB">
            <feColorMatrix
              type="matrix"
              values="1 0.1 0.05 0 0.1
                      0 0.03 0.03 0 0
                      0 0.05 0.1 0 0
                      0 0 0 1 0"
            />
          </filter>
          <filter id="prism-cobalt-wide" color-interpolation-filters="sRGB">
            <feColorMatrix
              type="matrix"
              values="0.03 0.04 0.08 0 0
                      0.05 0.3 0.25 0 0.03
                      0.08 0.5 1 0 0.16
                      0 0 0 1 0"
            />
          </filter>
        </defs>
      </svg>

      <img class="prism-layer prism-crimson-wide" src={SRC} alt="" aria-hidden="true" draggable={false} />
      <img class="prism-layer prism-cobalt-wide" src={SRC} alt="" aria-hidden="true" draggable={false} />
      <img class="prism-layer prism-crimson" src={SRC} alt="" aria-hidden="true" draggable={false} />
      <img class="prism-layer prism-cobalt" src={SRC} alt="" aria-hidden="true" draggable={false} />
      <span class="prism-sheen" aria-hidden="true" />
      <img class="prism-base" src={SRC} alt={props.alt} draggable={false} />
    </div>
  );
};
