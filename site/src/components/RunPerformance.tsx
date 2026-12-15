import type { Component } from 'solid-js';
import { createMemo, createSignal, For, onSettled, Show } from 'solid-js';
import { COMPARE_MAX, compareColor, compareHref } from '../lib/compare';
import { COPY, formatPair, sequenceCountLabel, t } from '../lib/i18n';
import { ditherDelay } from '../lib/motion';
import { V2_HISTORY_BLOCK, publishedSequenceCount } from '../lib/sequences';
import { withBatch } from '../lib/router';
import { roundScore } from '../lib/scoring';
import type { LeaderboardModel } from '../lib/types';
import { chartPath, DitherArea } from './DitherArea';
import { DitherMeter } from './DitherMeter';
import { toneOf } from './LineChart';

const LINE_HEIGHT = 164;
const PAD = { left: 34, right: 20, top: 8, bottom: 22 };

interface Props {
  /** Every model in the batch; the picker can add any of them. */
  models: LeaderboardModel[];
  /** The filtered leaderboard rows, in whatever order the board is sorted. */
  rows: LeaderboardModel[];
  totalGames: number;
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

  const readPoint = (event: PointerEvent & { currentTarget: HTMLDivElement }) => {
    const rect = event.currentTarget.getBoundingClientRect();
    const x = ((event.clientX - rect.left) / rect.width) * width();
    const ratio = (x - PAD.left) / plotW();
    setHover(clamp(Math.round(ratio * (props.labels.length - 1)), 0, props.labels.length - 1));
  };

  const move = (event: PointerEvent & { currentTarget: HTMLDivElement }) => {
    if (event.pointerType !== 'touch') readPoint(event);
  };

  const leave = (event: PointerEvent & { currentTarget: HTMLDivElement }) => {
    if (event.pointerType !== 'touch') setHover(null);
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
          class="relative mt-2 cursor-crosshair touch-pan-y outline-none focus-visible:ring-1 focus-visible:ring-cobalt/60"
          tabindex="0"
          role="group"
          aria-label={`${props.title}: ${props.series.map(series => series.name).join(', ')}`}
          onPointerMove={move}
          onPointerDown={readPoint}
          onPointerLeave={leave}
          onPointerCancel={event => {
            if (event.pointerType === 'touch') setHover(null);
          }}
          onFocus={event => {
            if (event.currentTarget.matches(':focus-visible')) setHover(value => value ?? 0);
          }}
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

            <For each={props.series}>
              {series => (
                <DitherArea
                  d={chartPath(series.values, xAt, yAt, yAt(0))}
                  color={series.color}
                  opacity={isActive(series) ? 0.6 : isDimmed(series) ? 0 : 0.4 / props.series.length}
                />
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
                  d={chartPath(series.values, xAt, yAt)}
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
                      <span class="legend-mark" style={{ color: series.color }} />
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
            {(item, index) => (
              <div
                data-highlight={highlighted() === item.key}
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
                <span
                  class="min-w-0 flex-1"
                  style={{ opacity: highlighted() !== null && highlighted() !== item.key ? 0.55 : 1 }}
                >
                  <DitherMeter value={(item.value ?? 0) / 100} color={item.color} delay={ditherDelay(index())} />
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
  let touchPress = false;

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

  const byScore = (a: LeaderboardModel, b: LeaderboardModel) =>
    roundScore(b.score) - roundScore(a.score) ||
    (boardOrder().get(a.key) ?? 0) - (boardOrder().get(b.key) ?? 0);

  const defaultKeys = createMemo(() => {
    return [...props.rows]
      .sort(byScore)
      .slice(0, COMPARE_MAX)
      .map(model => model.key);
  });

  const keys = createMemo(() =>
    (customKeys() ?? defaultKeys()).filter(key => modelMap().has(key)).slice(0, COMPARE_MAX),
  );
  const selected = createMemo(() =>
    keys()
      .map(key => modelMap().get(key))
      .filter((model): model is LeaderboardModel => model !== undefined),
  );

  const isCustom = () => customKeys() !== null;
  const full = () => keys().length >= COMPARE_MAX;

  const clearHighlight = (key: string) => {
    if (hoveredKey() === key) setHoveredKey(null);
    if (focusedKey() === key) setFocusedKey(null);
    if (pinnedKey() === key) setPinnedKey(null);
  };

  const togglePinned = (key: string) => {
    if (pinnedKey() === key) {
      setPinnedKey(null);
      setHoveredKey(null);
      setFocusedKey(null);
    } else {
      setPinnedKey(key);
    }
  };

  const removeModel = (key: string) => {
    clearHighlight(key);
    setCustom({ models: props.models, keys: keys().filter(item => item !== key) });
  };

  const addModel = (key: string) => {
    if (keys().includes(key)) return;
    const current = keys();
    if (current.length >= COMPARE_MAX) clearHighlight(current[COMPARE_MAX - 1]);
    setCustom({
      models: props.models,
      keys:
        current.length >= COMPARE_MAX
          ? [...current.slice(0, COMPARE_MAX - 1), key]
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
    return props.models
      .filter(model => !chosen.has(model.key) && searchable(model, query))
      .sort(byScore);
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

  const historyLabels = createMemo(() => {
    const blocks = Math.max(
      1,
      ...selected().map(model => model.diagnostics?.history_scores?.length ?? 0),
    );
    return Array.from(
      { length: blocks },
      (_, index) =>
        `${index * V2_HISTORY_BLOCK + 1}–${(index + 1) * V2_HISTORY_BLOCK}`,
    );
  });

  const historySeries = createMemo(() =>
    series(model => {
      const scores = model.diagnostics?.history_scores ?? [];
      return historyLabels().map((_, index) =>
        typeof scores[index] === 'number' ? scores[index] : null,
      );
    }),
  );

  const historyPooledNote = createMemo(() => {
    const models = selected();
    const counts = [
      ...new Set(models.map(model => publishedSequenceCount(model)).filter(count => count > 0)),
    ];
    if (counts.length === 0) return '';
    const maxSequences = Math.max(...counts);
    const values = {
      sequences: sequenceCountLabel(maxSequences),
      games: maxSequences * V2_HISTORY_BLOCK,
    };
    if (counts.length === 1) return formatPair(COPY.performance.historyPooled, values);
    return formatPair(COPY.performance.historyPooledMixed, values);
  });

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
            <span class="num text-[10.5px] text-ink-3">{keys().length}/{COMPARE_MAX}</span>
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
              <span
                class="model-key inline-flex h-[30px] min-w-0 max-w-full items-center gap-2 rounded-full bg-[rgba(245,242,235,0.045)] pr-1.5 pl-2.5"
                data-active={activeKey() === model.key ? 'true' : 'false'}
              >
                <span class="legend-mark" style={{ color: compareColor(index()) }} />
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
                  onPointerEnter={event => {
                    if (event.pointerType !== 'touch') setHoveredKey(model.key);
                  }}
                  onPointerLeave={() => setHoveredKey(null)}
                  onPointerDown={event => {
                    touchPress = event.pointerType === 'touch';
                    setFocusedKey(null);
                  }}
                  onFocus={event => {
                    if (event.currentTarget.matches(':focus-visible')) setFocusedKey(model.key);
                  }}
                  onBlur={() => setFocusedKey(null)}
                  onClick={event => {
                    if (touchPress || event.detail === 0) togglePinned(model.key);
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
            <span class="num text-[11px] text-ink-3">{keys().length}/{COMPARE_MAX}</span>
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
                  <span class="num text-[10.5px] text-ink-3">
                    {model.score.toFixed(1)}
                    <Show when={model.provisional}>
                      <span
                        class="text-gold"
                        title={formatPair(COPY.board.provisionalNote, { done: model.runs_scored, total: props.totalGames })}
                      >*</span>
                    </Show>
                  </span>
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
            labels={historyLabels()}
            series={historySeries()}
            activeKey={activeKey()}
            format={formatScore}
            tooltipNote={historyPooledNote()}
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
