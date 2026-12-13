import type { Component } from 'solid-js';
import {
  createEffect,
  createMemo,
  createSignal,
  createUniqueId,
  For,
  onCleanup,
  onSettled,
  Show,
} from 'solid-js';
import { radialDitherPath, type DitherPoint } from '../lib/dither';

type Point = DitherPoint;
const TAU = Math.PI * 2;
const LABEL_HIT_PAD = 4;

export const RadarDitherPath: Component<{
  d: string;
  points: Point[];
  size: number;
  center: number;
  color: string;
  density?: number;
  focusAngle?: number;
  focusSpread?: number;
}> = props => {
  const id = createUniqueId();
  const cells = createMemo(() =>
    radialDitherPath(
      props.points,
      props.size,
      props.center,
      props.density ?? 0,
      props.focusAngle,
      props.focusSpread,
    ),
  );

  return (
    <>
      <clipPath id={`${id}-clip`} clipPathUnits="userSpaceOnUse">
        <path d={props.d} />
      </clipPath>
      <path
        d={cells()}
        fill={props.color}
        clip-path={`url(#${id}-clip)`}
        shape-rendering="crispEdges"
        class="pointer-events-none"
      />
    </>
  );
};

/** Nearest spoke to a point in viewBox coordinates; null at the centre. */
export function radarAxisAt(x: number, y: number, count: number, center: number): number | null {
  if (count <= 0) return null;
  const dx = x - center;
  const dy = y - center;
  if (Math.hypot(dx, dy) < 6) return null;
  const raw = Math.atan2(dy, dx) + Math.PI / 2;
  const normalized = ((raw % TAU) + TAU) % TAU;
  return Math.round(normalized / (TAU / count)) % count;
}

/** Map a pointer event to the spoke under it, or null outside the chart. */
export function radarAxisFromPointer(
  event: PointerEvent & { currentTarget: SVGSVGElement },
  size: number,
  center: number,
  radius: number,
  count: number,
): number | null {
  const rect = event.currentTarget.getBoundingClientRect();
  if (rect.width <= 0 || rect.height <= 0) return null;
  const x = ((event.clientX - rect.left) / rect.width) * size;
  const y = ((event.clientY - rect.top) / rect.height) * size;
  if (Math.hypot(x - center, y - center) > radius + 24) return null;
  return radarAxisAt(x, y, count, center);
}

/**
 * Arrow keys step through the axes, Home/End jump to the ends, Escape clears.
 * Undefined means the key is not ours.
 */
export function radarAxisKey(
  event: KeyboardEvent,
  current: number | null,
  count: number,
): number | null | undefined {
  if (count <= 0) return undefined;
  if (event.key === 'Escape') return null;
  if (event.key === 'Home') return 0;
  if (event.key === 'End') return count - 1;
  const keys = ['ArrowRight', 'ArrowDown', 'ArrowLeft', 'ArrowUp'];
  if (!keys.includes(event.key)) return undefined;
  const direction = event.key === 'ArrowRight' || event.key === 'ArrowDown' ? 1 : -1;
  if (current === null) return direction > 0 ? 0 : count - 1;
  return (current + direction + count) % count;
}

/**
 * Shared pointer and keyboard state for a radar. Labels call `focusAxis`
 * directly so their whole box wins over the geometric fallback.
 */
export function createRadarInteraction(config: {
  count: () => number;
  size: () => number;
  center: () => number;
  radius: () => number;
}) {
  const [axis, setAxis] = createSignal<number | null>(null);

  const pointerMove = (event: PointerEvent & { currentTarget: SVGSVGElement }) => {
    setAxis(
      radarAxisFromPointer(event, config.size(), config.center(), config.radius(), config.count()),
    );
  };
  const pointerLeave = (event: PointerEvent) => {
    if (event.pointerType !== 'touch') setAxis(null);
  };
  const keyDown = (event: KeyboardEvent) => {
    const next = radarAxisKey(event, axis(), config.count());
    if (next === undefined) return;
    event.preventDefault();
    setAxis(next);
  };

  return {
    axis,
    focusAxis: (index: number) => setAxis(index),
    pointerMove,
    pointerLeave,
    pointerCancel: () => setAxis(null),
    focus: () => setAxis(current => current ?? 0),
    blur: () => setAxis(null),
    keyDown,
  };
}

function labelLines(label: string): string[] {
  const words = label.trim().split(/\s+/);
  const lines: string[] = [];
  let line = '';
  for (const word of words) {
    if (!line) line = word;
    else if (`${line} ${word}`.length <= 11) line += ` ${word}`;
    else {
      lines.push(line);
      line = word;
    }
  }
  if (line) lines.push(line);
  return lines.length > 0 ? lines : [label];
}

export const RadarLabel: Component<{
  label: string;
  x: number;
  y: number;
  center: number;
  active?: boolean;
  index?: number;
  onAxis?: (index: number) => void;
}> = props => {
  const lines = () => labelLines(props.label);
  const anchor = () =>
    Math.abs(props.x - props.center) < 6 ? 'middle' : props.x > props.center ? 'start' : 'end';
  const [hitBox, setHitBox] = createSignal<{
    x: number;
    y: number;
    width: number;
    height: number;
  } | null>(null);
  let text: SVGTextElement | undefined;
  let disposed = false;

  const measure = () => {
    if (!text || disposed) return;
    const bounds = text.getBBox();
    if (bounds.width > 0 && bounds.height > 0) {
      setHitBox({ x: bounds.x, y: bounds.y, width: bounds.width, height: bounds.height });
    }
  };

  onSettled(() => {
    measure();
    document.fonts?.ready.then(measure);
  });
  onCleanup(() => {
    disposed = true;
  });
  createEffect(
    () => [props.label, props.x, props.y] as const,
    () => measure(),
  );

  const focusAxis = (event: PointerEvent) => {
    if (props.index === undefined) return;
    event.stopPropagation();
    props.onAxis?.(props.index);
  };

  return (
    <>
      <text
        ref={el => (text = el)}
        x={props.x}
        y={props.y}
        text-anchor={anchor()}
        dominant-baseline="middle"
        class={props.active ? 'fill-[#F5F2EB] text-[9.5px]' : 'fill-[#9C988F] text-[9.5px]'}
        aria-label={props.label}
      >
        <For each={lines()}>
          {(line, index) => (
            <tspan x={props.x} dy={index() === 0 ? -(lines().length - 1) * 5 : 10}>
              {line}
            </tspan>
          )}
        </For>
      </text>
      <Show when={hitBox()}>
        {box => (
          <rect
            x={box().x - LABEL_HIT_PAD}
            y={box().y - LABEL_HIT_PAD}
            width={box().width + LABEL_HIT_PAD * 2}
            height={box().height + LABEL_HIT_PAD * 2}
            fill="transparent"
            pointer-events="all"
            class="radar-label-hit"
            data-radar-axis={props.index}
            aria-hidden="true"
            onPointerEnter={focusAxis}
            onPointerMove={focusAxis}
            onPointerDown={focusAxis}
          />
        )}
      </Show>
    </>
  );
};
