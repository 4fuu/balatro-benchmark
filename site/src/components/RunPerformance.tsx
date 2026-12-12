import type { Component } from 'solid-js';
import { createEffect, createMemo, createSignal, For, onSettled, Show } from 'solid-js';
import { compareColor, compareHref } from '../lib/compare';
import { COPY, t } from '../lib/i18n';
import { withBatch } from '../lib/router';
import { roundScore } from '../lib/scoring';
import type { LeaderboardModel } from '../lib/types';
import { toneOf } from './LineChart';

const MAX_MODELS = 5;
const LINE_HEIGHT = 164;
const PAD = { left: 34, right: 20, top: 8, bottom: 22 };
const DITHER_CELL = 2;
/** 4×4 Bayer thresholds, normalized the way dither-kit paints its carpets. */
const DITHER_BAYER = [
  [0, 8, 2, 10],
  [12, 4, 14, 6],
  [3, 11, 1, 9],
  [15, 7, 13, 5],
].map(row => row.map(value => (value + 0.5) / 16));

interface Props {
  /** Every model in the batch; the picker can add any of them. */
  models: LeaderboardModel[];
  /** The filtered leaderboard rows, in whatever order the board is sorted. */
  rows: LeaderboardModel[];
}

interface ChartSeries {
  key: string;
  name: string;
  color: string;
  values: Array<number | null>;
}

interface BarValue {
  key: string;
  name: string;
  color: string;
  value: number | null;
}

const clamp = (value: number, min: number, max: number): number =>
  Math.max(min, Math.min(max, value));

const searchable = (model: LeaderboardModel, query: string): boolean =>
  !query ||
  model.name.toLowerCase().includes(query) ||
  model.provider.toLowerCase().includes(query) ||
  model.model_id.toLowerCase().includes(query) ||
  model.key.toLowerCase().includes(query);

const LinePanel: Component<{
  title: string;
  scale: string;
  labels: string[];
  series: ChartSeries[];
  activeKey: string | null;
  format: (value: number) => string;
  tick: (value: number) => string;
  tooltipNote?: string;
  empty: string;
}> = props => {
  let host: HTMLDivElement | undefined;
  const [hostW, setHostW] = createSignal(0);
  const [hover, setHover] = createSignal<number | null>(null);

  onSettled(() => {
    const el = host;
    if (!el) return;
    const observer = new ResizeObserver(entries => setHostW(entries[0].contentRect.width));
    observer.observe(el);
    return () => observer.disconnect();
  });

  const width = () => hostW() || 560;
  const plotW = () => Math.max(1, width() - PAD.left - PAD.right);
  const plotH = LINE_HEIGHT - PAD.top - PAD.bottom;
  const xAt = (index: number) =>
    PAD.left + (props.labels.length <= 1 ? plotW() / 2 : (index / (props.labels.length - 1)) * plotW());
  const yAt = (value: number) =>
    PAD.top + (1 - clamp(value, 0, 100) / 100) * plotH;

  const path = (values: Array<number | null>): string => {
    let d = '';
    let open = false;
    values.forEach((value, index) => {
      if (value === null) {
        open = false;
        return;
      }
      d += `${open ? 'L' : 'M'}${xAt(index).toFixed(1)} ${yAt(value).toFixed(1)}`;
      open = true;
    });
    return d;
  };

  const values = () =>
    props.series.flatMap(series => series.values.filter((value): value is number => value !== null));
  const hasData = () => values().length > 0;
  const drawSeries = createMemo(() => {
    if (!props.activeKey) return props.series;
    return [
      ...props.series.filter(series => series.key !== props.activeKey),
      ...props.series.filter(series => series.key === props.activeKey),
    ];
  });
  const isActive = (series: ChartSeries) => props.activeKey === series.key;
  const isDimmed = (series: ChartSeries) => props.activeKey !== null && !isActive(series);

  const move = (event: PointerEvent & { currentTarget: HTMLDivElement }) => {
    const rect = event.currentTarget.getBoundingClientRect();
    const x = ((event.clientX - rect.left) / rect.width) * width();
    const ratio = (x - PAD.left) / plotW();
    setHover(clamp(Math.round(ratio * (props.labels.length - 1)), 0, props.labels.length - 1));
  };

  const key = (event: KeyboardEvent) => {
    const last = props.labels.length - 1;
    const current = hover();
    if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
      event.preventDefault();
      const step = event.key === 'ArrowLeft' ? -1 : 1;
      setHover(current === null ? 0 : clamp(current + step, 0, last));
    } else if (event.key === 'Home' || event.key === 'End') {
      event.preventDefault();
      setHover(event.key === 'Home' ? 0 : last);
    } else if (event.key === 'Escape') {
      setHover(null);
    }
  };

  const tooltipStyle = (index: number) => {
    const x = xAt(index);
    const box = 156;
    if (x + box + 8 <= width()) return { left: `${x + 8}px`, top: '4px' };
    if (x - box - 8 >= 0) {
      return { left: `${x - 8}px`, top: '4px', transform: 'translateX(-100%)' };
    }
    return { left: '4px', top: '4px' };
  };

  return (
    <article data-reveal class="rounded-[14px] bg-elevated p-4 sm:p-5">
      <div class="flex items-baseline justify-between gap-3">
        <h3 class="min-w-0 text-[12.5px] leading-[1.35] text-ink">{props.title}</h3>
        <span class="num shrink-0 text-[10px] text-ink-3">{props.scale}</span>
      </div>
      <Show
        when={hasData()}
        fallback={<p class="flex h-[164px] items-center justify-center text-[12px] text-ink-3">{props.empty}</p>}
      >
        <div
          ref={el => (host = el)}
          class="relative mt-2 cursor-crosshair outline-none focus-visible:ring-1 focus-visible:ring-cobalt/60"
          tabindex="0"
          role="group"
          aria-label={`${props.title}: ${props.series.map(series => series.name).join(', ')}`}
          onPointerMove={move}
          onPointerDown={move}
          onPointerLeave={() => setHover(null)}
          onFocus={() => setHover(value => value ?? 0)}
          onBlur={() => setHover(null)}
          onKeyDown={key}
        >
          <svg
            viewBox={`0 0 ${width()} ${LINE_HEIGHT}`}
            class="block w-full"
            style={{ height: `${LINE_HEIGHT}px` }}
            aria-hidden="true"
          >
            <For each={[0, 50, 100]}>
              {tick => (
                <>
                  <line
                    x1={PAD.left}
                    x2={width() - PAD.right}
                    y1={yAt(tick)}
                    y2={yAt(tick)}
                    stroke="rgba(245,242,235,0.08)"
                    stroke-width="1"
                  />
                  <text
                    x={PAD.left - 6}
                    y={yAt(tick)}
                    text-anchor="end"
                    dominant-baseline="middle"
                    class="num fill-[#5E5B55] text-[9.5px]"
                  >
                    {props.tick(tick)}
                  </text>
                </>
              )}
            </For>

            <Show when={hover() !== null}>
              <line
                x1={xAt(hover()!)}
                x2={xAt(hover()!)}
                y1={PAD.top}
                y2={LINE_HEIGHT - PAD.bottom}
                stroke="rgba(245,242,235,0.18)"
                stroke-width="1"
              />
            </Show>

            <For each={drawSeries()}>
              {series => (
                <path
                  data-series-key={series.key}
                  d={path(series.values)}
                  fill="none"
                  stroke={series.color}
                  stroke-width={isActive(series) ? 2.2 : isDimmed(series) ? 1.15 : 1.5}
                  stroke-opacity={isDimmed(series) ? 0.22 : 1}
                  stroke-linejoin="round"
                  stroke-linecap="round"
                />
              )}
            </For>

            <For each={drawSeries()}>
              {series => (
                <For each={series.values}>
                  {(value, index) => (
                    <Show when={value !== null}>
                      <circle
                        cx={xAt(index())}
                        cy={yAt(value!)}
                        r={
                          hover() === index()
                            ? isActive(series)
                              ? 3.5
                              : 3
                            : isActive(series)
                              ? 2.1
                              : 1.7
                        }
                        fill={series.color}
                        fill-opacity={
                          isActive(series)
                            ? 1
                            : isDimmed(series)
                              ? 0.18
                              : hover() === index()
                                ? 1
                                : 0.72
                        }
                      />
                    </Show>
                  )}
                </For>
              )}
            </For>

            <For each={props.labels}>
              {(label, index) => (
                <text
                  x={xAt(index())}
                  y={LINE_HEIGHT - 6}
                  text-anchor="middle"
                  class="num fill-[#5E5B55] text-[9.5px]"
                >
                  {label}
                </text>
              )}
            </For>
          </svg>

          <Show when={hover() !== null}>
            <div
              class="pointer-events-none absolute z-10 w-[156px] rounded-[8px] border border-[rgba(245,242,235,0.12)] bg-[rgba(9,11,16,0.94)] p-2 shadow-[0_18px_40px_-22px_rgba(0,0,0,0.95)] backdrop-blur-sm"
              style={tooltipStyle(hover()!)}
              aria-live="polite"
            >
              <div class="num mb-1 text-[9.5px] tracking-[0.06em] text-ink-3">
                {props.labels[hover()!]}
              </div>
              <Show when={props.tooltipNote}>
                <div class="mb-1.5 border-b border-[rgba(245,242,235,0.08)] pb-1.5 text-[9px] leading-[1.4] text-ink-3">
                  {props.tooltipNote}
                </div>
              </Show>
              <For each={props.series}>
                {series => (
                  <div
                    class="flex items-baseline justify-between gap-2 text-[10.5px] leading-[1.55]"
                    style={{ opacity: isDimmed(series) ? 0.45 : 1 }}
                  >
                    <span class="flex min-w-0 items-center gap-1.5">
                      <span
                        class="block h-[6px] w-[6px] shrink-0 rounded-full"
                        style={{ 'background-color': series.color }}
                      />
                      <span class={['truncate', isActive(series) ? 'text-ink' : 'text-ink-2'].join(' ')}>
                        {series.name}
                      </span>
                    </span>
                    <span class="num shrink-0" style={{ color: toneOf(series.color) }}>
                      {series.values[hover()!] === null ? '—' : props.format(series.values[hover()!]!)}
                    </span>
                  </div>
                )}
              </For>
            </div>
          </Show>
        </div>
      </Show>
    </article>
  );
};

const DitherBar: Component<{
  value: number | null;
  color: string;
  dimmed: boolean;
}> = props => {
  let canvas: HTMLCanvasElement | undefined;

  const draw = () => {
    const el = canvas;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) {
      el.width = 0;
      el.height = 0;
      return;
    }

    const cols = Math.max(1, Math.ceil(rect.width / DITHER_CELL));
    const rows = Math.max(1, Math.ceil(rect.height / DITHER_CELL));
    if (el.width !== cols) el.width = cols;
    if (el.height !== rows) el.height = rows;
    const ctx = el.getContext('2d');
    if (!ctx) return;

    ctx.clearRect(0, 0, cols, rows);
    ctx.fillStyle = props.color;
    for (let x = 0; x < cols; x += 1) {
      // Dense at the base, dissolving toward the value edge; the cap below
      // keeps the endpoint exact instead of letting the fade blur it.
      const density = cols <= 1 ? 1 : (cols - 1 - x) / (cols - 1);
      for (let y = 0; y < rows; y += 1) {
        const lit = density > DITHER_BAYER[y & 3][x & 3];
        const level = (0.3 + density * 0.7) * (lit ? 1 : 0.4);
        ctx.globalAlpha = level;
        ctx.fillRect(x, y, 1, 1);
      }
    }
    if (props.value !== null && props.value > 0) {
      ctx.globalAlpha = 0.9;
      ctx.fillRect(cols - 1, 0, 1, rows);
    }
    ctx.globalAlpha = 1;
  };

  onSettled(() => {
    const el = canvas;
    if (!el) return;
    const observer = new ResizeObserver(draw);
    observer.observe(el);
    draw();
    return () => observer.disconnect();
  });

  createEffect(
    () => `${props.value}:${props.color}`,
    () => draw(),
  );

  return (
    <span
      class="pointer-events-none block h-full overflow-hidden rounded-full"
      style={{
        width: `${props.value === null ? 0 : clamp(props.value, 0, 100)}%`,
        opacity: props.dimmed ? 0.55 : 1,
      }}
    >
      <canvas
        ref={el => (canvas = el)}
        class="block h-full w-full [image-rendering:pixelated]"
        aria-hidden="true"
      />
    </span>
  );
};

const BarPanel: Component<{
  title: string;
  scale: string;
  items: BarValue[];
  activeKey: string | null;
  format: (value: number) => string;
  empty: string;
}> = props => {
  const [hover, setHover] = createSignal<string | null>(null);
  const rowHeight = () => (props.items.length <= 1 ? 46 : props.items.length === 2 ? 40 : 30);
  const gap = () => (props.items.length <= 2 ? 10 : 6);
  const highlighted = () => props.activeKey ?? hover();

  return (
    <article data-reveal class="rounded-[14px] bg-elevated p-4 sm:p-5">
      <div class="flex items-baseline justify-between gap-3">
        <h3 class="min-w-0 text-[12.5px] leading-[1.35] text-ink">{props.title}</h3>
        <span class="num shrink-0 text-[10px] text-ink-3">{props.scale}</span>
      </div>
      <Show
        when={props.items.length > 0}
        fallback={<p class="flex h-[164px] items-center justify-center text-[12px] text-ink-3">{props.empty}</p>}
      >
        <div class="mt-2" style={{ display: 'flex', 'flex-direction': 'column', gap: `${gap()}px` }}>
          <For each={props.items}>
            {item => (
              <div
                class="flex items-center gap-2 rounded-[4px] px-1 transition-colors"
                style={{ height: `${rowHeight()}px` }}
                onPointerEnter={() => setHover(item.key)}
                onPointerLeave={() => setHover(null)}
              >
                <span
                  class="w-[96px] shrink-0 truncate text-[11.5px] text-ink-2 sm:w-[132px]"
                  title={item.name}
                >
                  {item.name}
                </span>
                <span class="relative h-[8px] flex-1 overflow-hidden rounded-full bg-[rgba(245,242,235,0.07)]">
                  <DitherBar
                    value={item.value}
                    color={item.color}
                    dimmed={highlighted() !== null && highlighted() !== item.key}
                  />
                </span>
                <span class="num w-[46px] shrink-0 text-right text-[11.5px] text-ink">
                  {item.value === null ? '—' : props.format(item.value)}
                </span>
              </div>
            )}
          </For>
        </div>
      </Show>
    </article>
  );
};

/**
 * Run-level diagnostics for the selected models. The default selection is the
 * top five by score among every filtered board row, independent of how the
 * board itself is currently sorted.
 */
export const RunPerformance: Component<Props> = props => {
  // A custom selection belongs to the batch it was made in. Keeping the source
  // array with it means a batch switch falls back to that batch's default
  // without writing to a signal from a reactive scope.
  const [custom, setCustom] = createSignal<{ models: LeaderboardModel[]; keys: string[] } | null>(
    null,
  );
  const [editorOpen, setEditorOpen] = createSignal(false);
  const [search, setSearch] = createSignal('');
  const [hoveredKey, setHoveredKey] = createSignal<string | null>(null);
  const [focusedKey, setFocusedKey] = createSignal<string | null>(null);
  const [pinnedKey, setPinnedKey] = createSignal<string | null>(null);

  const customKeys = () => (custom()?.models === props.models ? custom()!.keys : null);
  const activeKey = () => {
    const key = hoveredKey() ?? focusedKey() ?? pinnedKey();
    return key && keys().includes(key) ? key : null;
  };

  const modelMap = createMemo(
    () => new Map(props.models.map(model => [model.key, model] as const)),
  );
  const boardOrder = createMemo(
    () => new Map(props.models.map((model, index) => [model.key, index] as const)),
  );

  const defaultKeys = createMemo(() => {
    const order = boardOrder();
    return [...props.rows]
      .sort(
        (a, b) =>
          roundScore(b.score) - roundScore(a.score) ||
          (order.get(a.key) ?? 0) - (order.get(b.key) ?? 0),
      )
      .slice(0, MAX_MODELS)
      .map(model => model.key);
  });

  const keys = createMemo(() =>
    (customKeys() ?? defaultKeys()).filter(key => modelMap().has(key)).slice(0, MAX_MODELS),
  );
  const selected = createMemo(() =>
    keys()
      .map(key => modelMap().get(key))
      .filter((model): model is LeaderboardModel => model !== undefined),
  );

  const isCustom = () => customKeys() !== null;
  const full = () => keys().length >= MAX_MODELS;

  const clearHighlight = (key: string) => {
    if (hoveredKey() === key) setHoveredKey(null);
    if (focusedKey() === key) setFocusedKey(null);
    if (pinnedKey() === key) setPinnedKey(null);
  };

  const togglePinned = (key: string) => {
    setPinnedKey(current => (current === key ? null : key));
  };

  const removeModel = (key: string) => {
    clearHighlight(key);
    setCustom({ models: props.models, keys: keys().filter(item => item !== key) });
  };

  const addModel = (key: string) => {
    if (keys().includes(key)) return;
    const current = keys();
    if (current.length >= MAX_MODELS) clearHighlight(current[MAX_MODELS - 1]);
    setCustom({
      models: props.models,
      keys:
        current.length >= MAX_MODELS
          ? [...current.slice(0, MAX_MODELS - 1), key]
          : [...current, key],
    });
    setSearch('');
  };

  const restoreDefault = () => {
    setHoveredKey(null);
    setFocusedKey(null);
    setPinnedKey(null);
    setCustom(null);
    setSearch('');
  };

  const toggleEditor = () => {
    if (!editorOpen()) setSearch('');
    setEditorOpen(open => !open);
  };

  const candidates = createMemo(() => {
    const query = search().trim().toLowerCase();
    const chosen = new Set(keys());
    const order = boardOrder();
    return props.models
      .filter(model => !chosen.has(model.key) && searchable(model, query))
      .sort(
        (a, b) =>
          roundScore(b.score) - roundScore(a.score) ||
          (order.get(a.key) ?? 0) - (order.get(b.key) ?? 0),
      );
  });

  const series = (values: (model: LeaderboardModel) => Array<number | null>): ChartSeries[] =>
    selected().map((model, index) => ({
      key: model.key,
      name: model.name,
      color: compareColor(index),
      values: values(model),
    }));

  const reachSeries = createMemo(() =>
    series(model =>
      Array.from({ length: 8 }, (_, index) => {
        if (!model.diagnostics || model.runs_scored <= 0) return null;
        const count = model.diagnostics.reach_counts[index];
        return typeof count === 'number' ? (count / model.runs_scored) * 100 : null;
      }),
    ),
  );

  const historySeries = createMemo(() =>
    series(model => {
      const scores = model.diagnostics?.history_scores ?? [];
      return Array.from({ length: 4 }, (_, index) =>
        typeof scores[index] === 'number' ? scores[index] : null,
      );
    }),
  );

  const floorItems = createMemo<BarValue[]>(() =>
    selected().map((model, index) => ({
      key: model.key,
      name: model.name,
      color: compareColor(index),
      value: model.diagnostics ? model.diagnostics.floor_score : null,
    })),
  );

  const winItems = createMemo<BarValue[]>(() =>
    selected().map((model, index) => ({
      key: model.key,
      name: model.name,
      color: compareColor(index),
      value: model.runs_scored > 0 ? (model.wins / model.runs_scored) * 100 : 0,
    })),
  );

  const detailHref = createMemo(() => {
    const model = selected()[0];
    return model ? withBatch(`#/model/${encodeURIComponent(model.key)}`) : null;
  });
  const compareLink = createMemo(() => withBatch(compareHref(keys())));

  const formatPercent = (value: number): string => `${value.toFixed(1)}%`;
  const formatScore = (value: number): string => value.toFixed(1);

  return (
    <section class="mx-auto mt-16 max-w-[1140px]">
      <div class="flex flex-wrap items-end justify-between gap-4">
        <div data-reveal>
          <h2 class="display text-[20px] text-ink sm:text-[22px]">{t(COPY.board.diagnostics)}</h2>
          <p class="mt-1 text-[11.5px] text-ink-3">{t(COPY.performance.scope)}</p>
        </div>

        <div data-reveal class="flex flex-wrap items-center gap-2">
          <Show
            when={selected().length === 1}
            fallback={
              <Show when={selected().length > 1}>
                <a
                  href={compareLink()}
                  class="inline-flex h-[28px] items-center gap-1.5 text-[12.5px] text-gold underline decoration-gold/40 underline-offset-4 transition-colors hover:decoration-gold"
                >
                  {t(COPY.performance.compare)}
                  <span aria-hidden="true">→</span>
                </a>
              </Show>
            }
          >
            <a
              href={detailHref() ?? '#'}
              class="inline-flex h-[28px] items-center gap-1.5 text-[12.5px] text-gold underline decoration-gold/40 underline-offset-4 transition-colors hover:decoration-gold"
            >
              {t(COPY.performance.detail)}
              <span aria-hidden="true">→</span>
            </a>
          </Show>

          <button
            type="button"
            class="pill"
            data-active={editorOpen() ? 'true' : 'false'}
            aria-expanded={editorOpen() ? 'true' : 'false'}
            aria-controls="run-performance-picker"
            onClick={toggleEditor}
          >
            {t(COPY.performance.edit)}
            <span class="num text-[10.5px] text-ink-3">{keys().length}/{MAX_MODELS}</span>
          </button>

          <Show when={isCustom()}>
            <button type="button" class="pill" onClick={restoreDefault}>
              {t(COPY.performance.reset)}
            </button>
          </Show>
        </div>
      </div>

      <Show when={selected().length > 0}>
        <div data-reveal class="mt-4 flex flex-wrap items-center gap-2">
          <For each={selected()}>
            {(model, index) => (
              <span class="inline-flex h-[30px] min-w-0 max-w-full items-center gap-2 rounded-full bg-[rgba(245,242,235,0.045)] pr-1.5 pl-2.5">
                <span
                  class="block h-[7px] w-[7px] shrink-0 rounded-full"
                  style={{ 'background-color': compareColor(index()) }}
                />
                <button
                  type="button"
                  data-model-key={model.key}
                  class={[
                    'min-w-0 max-w-[180px] truncate rounded-[2px] border-0 bg-transparent p-0 text-left text-[12px] outline-none transition-colors focus-visible:outline-1 focus-visible:outline-offset-2 focus-visible:outline-cobalt/60',
                    activeKey() === model.key
                      ? 'text-ink underline decoration-[rgba(245,242,235,0.38)] underline-offset-4'
                      : 'text-ink-2 hover:text-ink',
                    pinnedKey() === model.key ? 'font-medium' : '',
                  ].join(' ')}
                  title={model.name}
                  aria-label={`${t(COPY.performance.highlight)} ${model.name}`}
                  aria-pressed={pinnedKey() === model.key ? 'true' : 'false'}
                  onPointerEnter={() => setHoveredKey(model.key)}
                  onPointerLeave={() => setHoveredKey(null)}
                  onFocus={() => setFocusedKey(model.key)}
                  onBlur={() => setFocusedKey(null)}
                  onClick={event => {
                    const pointerType = (event as MouseEvent & { pointerType?: string }).pointerType;
                    if (pointerType === 'touch') {
                      setHoveredKey(model.key);
                      setFocusedKey(model.key);
                      togglePinned(model.key);
                    } else if (event.detail === 0) {
                      togglePinned(model.key);
                    }
                  }}
                  onKeyDown={event => {
                    if (event.key !== 'Escape') return;
                    setPinnedKey(null);
                    setHoveredKey(null);
                    setFocusedKey(null);
                    event.currentTarget.blur();
                  }}
                >
                  {model.name}
                </button>
                <button
                  type="button"
                  class="flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-[12px] leading-none text-ink-3 transition-colors hover:bg-[rgba(245,242,235,0.08)] hover:text-ink"
                  aria-label={`${t(COPY.compare.remove)} ${model.name}`}
                  onClick={() => removeModel(model.key)}
                >
                  ×
                </button>
              </span>
            )}
          </For>
        </div>
      </Show>

      <Show when={editorOpen()}>
        <div id="run-performance-picker" class="dock mt-3 p-3">
          <div class="flex flex-wrap items-center gap-2">
            <label class="relative flex w-full items-center sm:w-[280px]">
              <svg
                class="pointer-events-none absolute left-3 h-3.5 w-3.5 text-ink-3"
                viewBox="0 0 16 16"
                fill="none"
                aria-hidden="true"
              >
                <circle cx="7" cy="7" r="4.6" stroke="currentColor" stroke-width="1.2" />
                <path
                  d="M10.6 10.6 14 14"
                  stroke="currentColor"
                  stroke-width="1.2"
                  stroke-linecap="round"
                />
              </svg>
              <input
                type="search"
                value={search()}
                placeholder={t(COPY.performance.search)}
                aria-label={t(COPY.performance.search)}
                onInput={event => setSearch(event.currentTarget.value)}
                class="dock-control w-full pr-3 pl-8 placeholder:text-ink-3 focus:outline-1 focus:outline-cobalt/60"
              />
            </label>
            <span class="num text-[11px] text-ink-3">{keys().length}/{MAX_MODELS}</span>
            <Show when={full()}>
              <span class="text-[11.5px] text-ink-3">{t(COPY.performance.fullHint)}</span>
            </Show>
          </div>
          <div class="mt-2.5 flex max-h-[220px] flex-wrap gap-2 overflow-y-auto pr-1">
            <For
              each={candidates()}
              fallback={<span class="px-1 text-[12px] text-ink-3">{t(COPY.board.empty)}</span>}
            >
              {model => (
                <button type="button" class="pill max-w-full" onClick={() => addModel(model.key)}>
                  <span class="max-w-[220px] truncate" title={model.name}>
                    {model.name}
                  </span>
                  <span class="num text-[10.5px] text-ink-3">{model.score.toFixed(1)}</span>
                </button>
              )}
            </For>
          </div>
        </div>
      </Show>

      <Show
        when={selected().length > 0}
        fallback={
          <p class="mt-5 rounded-[14px] bg-elevated px-4 py-4 text-[12.5px] text-ink-3">
            {t(COPY.performance.empty)}
          </p>
        }
      >
        <div data-reveal-group class="mt-4 grid gap-3 md:grid-cols-2">
          <LinePanel
            title={t(COPY.performance.reach)}
            scale="0–100%"
            labels={['A1', 'A2', 'A3', 'A4', 'A5', 'A6', 'A7', 'A8']}
            series={reachSeries()}
            activeKey={activeKey()}
            format={formatPercent}
            tick={value => `${value}%`}
            empty="—"
          />
          <LinePanel
            title={t(COPY.performance.history)}
            scale="0–100"
            labels={['1–5', '6–10', '11–15', '16–20']}
            series={historySeries()}
            activeKey={activeKey()}
            format={formatScore}
            tooltipNote={t(COPY.performance.historyPooled)}
            tick={value => String(value)}
            empty="—"
          />
          <BarPanel
            title={t(COPY.performance.floor)}
            scale="0–100"
            items={floorItems()}
            activeKey={activeKey()}
            format={formatScore}
            empty="—"
          />
          <BarPanel
            title={t(COPY.performance.win)}
            scale="0–100%"
            items={winItems()}
            activeKey={activeKey()}
            format={formatPercent}
            empty="—"
          />
        </div>
      </Show>
    </section>
  );
};
