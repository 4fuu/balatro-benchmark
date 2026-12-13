import type { Component } from 'solid-js';
import { createMemo, For, Show } from 'solid-js';
import { DitherMeter } from './DitherMeter';
import { ditherBarTexture } from '../lib/dither';
import { formatPercent } from '../lib/format';
import { COPY, t } from '../lib/i18n';
import { navigate, withBatch } from '../lib/router';
import { v2Stages } from '../lib/scoring';
import type { ModelDetail, ModelRunRef } from '../lib/types';

const MAX_STAGES = 8;
const SEQUENCE_SIZE = 20;
const PANEL_HEIGHT = 22;

const C = {
  overview: { zh: '表现概览', en: 'Overview' },
  reach: { zh: '抵达分布', en: 'Reach by ante' },
  runProgress: { zh: '对局进度', en: 'Run progress' },
  runProgressNote: {
    zh: '每行 20 局，按对局先后顺序；柱高为完成阶段，金色为通关。',
    en: '20 games per row in play order; bar height is completed stages and gold marks a win.',
  },
  sequence: { zh: '序列', en: 'Sequence' },
  mean: { zh: '均分', en: 'Mean' },
  wins: { zh: '胜', en: 'Wins' },
  stages: { zh: '阶段', en: 'stages' },
  notCleared: { zh: '未通关', en: 'Not cleared' },
  sequenceNote: {
    zh: '每条序列 20 局，独立从空历史开始。',
    en: '20 consecutive games per sequence from empty history.',
  },
  historyNote: {
    zh: '每段取 5 条序列中相同的 5 局，共 25 局。均分变化不能证明是历史记忆的作用。',
    en: 'Each bar averages the same five games across five sequences (25 runs). A change does not establish a memory effect.',
  },
  reachNote: {
    zh: '柱高为到达该底注的对局占比，下方为对局数。',
    en: 'Bar height is the share reaching that Ante; counts appear below.',
  },
  noScore: {
    zh: '只作解释，不计入总分。',
    en: 'Explanatory only; not scored.',
  },
  hints: {
    reach: { zh: '到达 A8 的对局占比', en: 'Share of runs that reached A8.' },
    floor: { zh: '最低 20% 对局的平均分', en: 'Mean of the lowest 20% of run scores.' },
    late: { zh: '到达 A7 后的通关比例', en: 'Win rate among runs that reached A7.' },
    early: { zh: '止步 A1 或 A2 的对局数', en: 'Runs ending in Ante 1 or 2.' },
    finalBoss: { zh: '进入 A8 Boss 的对局数', en: 'Runs that selected the Ante 8 boss.' },
  },
} as const;

interface SequenceGroup {
  index: number;
  runs: ModelRunRef[];
  wins: number;
  score: number | null;
  start: number;
  end: number;
}

interface OverviewMetric {
  label: string;
  value: string;
  sub?: string;
  hint: string;
}

/** Runs are published in panel order; each contiguous block is one sequence. */
function sequenceGroups(model: ModelDetail): SequenceGroup[] {
  const scores = model.diagnostics?.sequence_scores ?? [];
  const count = Math.max(scores.length, Math.ceil(model.runs.length / SEQUENCE_SIZE));
  return Array.from({ length: count }, (_, index) => {
    const runs = model.runs.slice(index * SEQUENCE_SIZE, (index + 1) * SEQUENCE_SIZE);
    const score = typeof scores[index] === 'number' ? scores[index] : null;
    return {
      index,
      runs,
      wins: runs.filter(run => run.won).length,
      score,
      start: index * SEQUENCE_SIZE + 1,
      end: index * SEQUENCE_SIZE + runs.length,
    };
  });
}

function reachCount(model: ModelDetail, ante: number): number {
  const counts = model.diagnostics?.reach_counts;
  if (!Array.isArray(counts)) return 0;
  const value = counts[ante - 1];
  return typeof value === 'number' ? value : 0;
}

function lateInfo(model: ModelDetail): { rate: number | null; denominator: number } {
  const denominator = reachCount(model, 7);
  const rate =
    denominator > 0 && typeof model.diagnostics?.late_conversion === 'number'
      ? model.diagnostics.late_conversion
      : null;
  return { rate, denominator };
}

/** B <= 1 means the run ended in Ante 1 or 2; reaching Ante 3 is B >= 2. */
function earlyCount(model: ModelDetail): number | null {
  const counts = model.diagnostics?.reach_counts;
  if (!Array.isArray(counts) || typeof counts[2] !== 'number') return null;
  return Math.max(0, model.runs_scored - counts[2]);
}

const PanelHead: Component<{ title: string; meta?: string }> = props => (
  <div class="flex items-baseline justify-between gap-3">
    <h2 class="text-[12px] tracking-[0.06em] text-ink-3">{props.title}</h2>
    <Show when={props.meta}>
      <span class="num text-[11.5px] text-ink-3">{props.meta}</span>
    </Show>
  </div>
);

/** Reach counts for Ante 1..8, as bars scaled to all scored runs. */
const ReachBars: Component<{
  counts: number[];
  total: number;
  detailed?: boolean;
  height?: number;
}> = props => {
  const values = () =>
    Array.from({ length: 8 }, (_, index) => {
      const value = props.counts[index];
      return typeof value === 'number' ? value : 0;
    });
  const share = (count: number) => (props.total > 0 ? count / props.total : 0);
  const barHeight = () => props.height ?? 42;

  return (
    <div>
      <div
        class="flex items-end gap-1"
        style={{ height: `${barHeight()}px` }}
        role="img"
        aria-label={values()
          .map((count, index) => `A${index + 1} ${count}/${props.total}`)
          .join(' · ')}
      >
        <For each={values()}>
          {(count, index) => {
            const height = share(count) * barHeight();
            const texture = ditherBarTexture(height);
            return (
              <span
                class="dither-bar block flex-1 rounded-t-[1px]"
                data-zero={count <= 0 ? 'true' : 'false'}
                style={{
                  height: `${height}px`,
                  '--dither-color': 'var(--color-cobalt)',
                  ...texture,
                }}
                title={`A${index() + 1} · ${count}/${props.total}`}
              >
                <Show when={count > 0}>
                  <span class="dither-bar__texture" />
                </Show>
              </span>
            );
          }}
        </For>
      </div>
      <div class="mt-1 flex gap-1">
        <For each={values()}>
          {(_count, index) => (
            <span class="num flex-1 text-center text-[9px] text-ink-3">A{index() + 1}</span>
          )}
        </For>
      </div>
      <Show when={props.detailed}>
        <div class="mt-0.5 flex gap-1">
          <For each={values()}>
            {count => (
              <span class="num flex-1 text-center text-[9px] text-ink-2">{count}</span>
            )}
          </For>
        </div>
        <div class="mt-0.5 flex gap-1">
          <For each={values()}>
            {count => (
              <span class="num flex-1 text-center text-[9px] text-ink-3">
                {formatPercent(share(count), 0)}
              </span>
            )}
          </For>
        </div>
      </Show>
    </div>
  );
};

export const V2Overview: Component<{ model: ModelDetail }> = props => {
  const metrics = (): OverviewMetric[] => {
    const diagnostics = props.model.diagnostics;
    if (!diagnostics) return [];
    const late = lateInfo(props.model);
    const early = earlyCount(props.model);
    const a8 = reachCount(props.model, 8);
    return [
      {
        label: t(COPY.board.reach),
        value: formatPercent(a8 / Math.max(1, props.model.runs_scored), 0),
        sub: `${a8} / ${props.model.runs_scored}`,
        hint: t(C.hints.reach),
      },
      {
        label: t(COPY.board.floor),
        value: diagnostics.floor_score.toFixed(1),
        hint: t(C.hints.floor),
      },
      {
        label: t(COPY.board.late),
        value: late.rate === null ? '—' : formatPercent(late.rate, 0),
        sub:
          late.denominator > 0 ? `${props.model.wins} / ${late.denominator}` : undefined,
        hint: t(C.hints.late),
      },
      {
        label: t(COPY.board.early),
        value: early === null ? '—' : `${early} ${t(COPY.batch.games)}`,
        sub: formatPercent(diagnostics.early_failure_rate, 1),
        hint: t(C.hints.early),
      },
      {
        label: t(COPY.board.finalBoss),
        value: `${diagnostics.final_boss_count} / ${props.model.runs_scored}`,
        hint: t(C.hints.finalBoss),
      },
    ];
  };

  return (
    <>
      <PanelHead
        title={t(C.overview)}
        meta={`${props.model.runs_scored} / ${props.model.runs_total}`}
      />
      <Show
        when={props.model.diagnostics}
        fallback={<p class="mt-4 text-[12px] text-ink-3">—</p>}
      >
        <div class="mt-3 flex flex-1 flex-col">
          <For each={metrics()}>
            {metric => (
              <div class="hairline-b flex flex-1 items-center justify-between gap-4 py-2.5 last:border-b-0">
                <div class="min-w-0">
                  <div class="text-[12.5px] text-ink-2">{metric.label}</div>
                  <div class="mt-0.5 text-[10px] leading-[1.4] text-ink-3">
                    {metric.hint}
                  </div>
                </div>
                <div class="shrink-0 text-right">
                  <div class="num text-[15px] leading-none text-ink">{metric.value}</div>
                  <Show when={metric.sub}>
                    <div class="num mt-1 text-[9.5px] leading-none text-ink-3">
                      {metric.sub}
                    </div>
                  </Show>
                </div>
              </div>
            )}
          </For>
          <p class="mt-2 text-[10px] leading-[1.5] text-ink-3">{t(C.noScore)}</p>
        </div>
      </Show>
    </>
  );
};

const SequenceRows: Component<{ groups: SequenceGroup[] }> = props => (
  <div class="mt-3">
    <div class="flex items-center gap-3 text-[9.5px] tracking-[0.06em] text-ink-3">
      <span class="w-[22px] shrink-0" />
      <span class="flex-1" />
      <span class="w-[38px] shrink-0 text-right">{t(C.mean)}</span>
      <span class="w-[44px] shrink-0 text-right">{t(C.wins)}</span>
    </div>
    <div class="mt-2 space-y-2.5">
      <For each={props.groups}>
        {group => (
          <div class="flex items-center gap-3">
            <span class="num w-[22px] shrink-0 text-[10px] text-ink-3">
              S{group.index + 1}
            </span>
            <div class="min-w-0 flex-1">
              <DitherMeter
                value={
                  group.score === null || group.score <= 0
                    ? 0
                    : Math.min(1, group.score / 100)
                }
              />
            </div>
            <span class="num w-[38px] shrink-0 text-right text-[12px] text-ink">
              {group.score === null ? '—' : group.score.toFixed(1)}
            </span>
            <span class="num w-[44px] shrink-0 text-right text-[10px] text-ink-3">
              {group.wins}/{group.runs.length || SEQUENCE_SIZE}
            </span>
          </div>
        )}
      </For>
    </div>
  </div>
);

const HistoryBlocks: Component<{ values: number[] }> = props => (
  <Show
    when={props.values.length > 0}
    fallback={<p class="mt-4 text-[12px] text-ink-3">—</p>}
  >
    <div class="mt-4 grid grid-cols-4 gap-2">
      <For each={props.values}>
        {(value, index) => {
          const height = Math.max(0, Math.min(100, value)) * 0.58;
          const texture = ditherBarTexture(height);
          return (
            <div class="flex min-w-0 flex-col items-center gap-1">
              <span class="num text-[11px] leading-none text-ink">{value.toFixed(1)}</span>
              <span class="flex h-[58px] w-full items-end rounded-[3px] bg-[rgba(245,242,235,0.06)]">
                <span
                  class="dither-bar block w-full rounded-t-[2px]"
                  data-zero={value <= 0 ? 'true' : 'false'}
                  style={{
                    height: `${height}px`,
                    '--dither-color': 'var(--color-gold)',
                    ...texture,
                  }}
                >
                  <Show when={value > 0}>
                    <span class="dither-bar__texture" />
                  </Show>
                </span>
              </span>
              <span class="num text-[9px] text-ink-3">
                {index() * 5 + 1}-{index() * 5 + 5}
              </span>
            </div>
          );
        }}
      </For>
    </div>
  </Show>
);

export const V2Performance: Component<{ model: ModelDetail }> = props => {
  const groups = createMemo(() => sequenceGroups(props.model));

  return (
    <Show
      when={props.model.diagnostics}
      fallback={<p class="text-[13px] text-ink-3">—</p>}
    >
      {diagnostics => (
        <div class="grid gap-4">
          <article class="rounded-[14px] bg-elevated p-5">
            <div class="flex items-baseline justify-between gap-3">
              <h2 class="text-[14px] text-ink">{t(C.reach)}</h2>
              <span class="num text-[11.5px] text-ink-3">
                A8{' '}
                {formatPercent(
                  reachCount(props.model, 8) / Math.max(1, props.model.runs_scored),
                  0,
                )}
              </span>
            </div>
            <ReachBars
              counts={diagnostics().reach_counts}
              total={props.model.runs_scored}
              detailed
              height={88}
            />
            <p class="mt-3 text-[10.5px] leading-[1.5] text-ink-3">{t(C.reachNote)}</p>
          </article>

          <div class="grid gap-4 lg:grid-cols-2">
            <article class="rounded-[14px] bg-elevated p-5">
              <div class="flex items-baseline justify-between gap-3">
                <h2 class="text-[14px] text-ink">{t(COPY.board.sequences)}</h2>
                <span class="num text-[11.5px] text-ink-3">{groups().length} × 20</span>
              </div>
              <p class="mt-1 text-[11px] leading-[1.6] text-ink-3">{t(C.sequenceNote)}</p>
              <SequenceRows groups={groups()} />
            </article>

            <article class="rounded-[14px] bg-elevated p-5">
              <div class="flex items-baseline justify-between gap-3">
                <h2 class="text-[14px] text-ink">{t(COPY.board.history)}</h2>
                <span class="num text-[11.5px] text-ink-3">
                  {diagnostics().history_scores.length} × 25
                </span>
              </div>
              <p class="mt-1 text-[11px] leading-[1.6] text-ink-3">{t(C.historyNote)}</p>
              <HistoryBlocks values={diagnostics().history_scores} />
            </article>
          </div>
        </div>
      )}
    </Show>
  );
};

export const V2PanelStrip: Component<{ model: ModelDetail }> = props => {
  const groups = createMemo(() =>
    sequenceGroups(props.model).filter(group => group.runs.length > 0),
  );

  return (
    <>
      <PanelHead
        title={t(C.runProgress)}
        meta={`${props.model.runs.length} ${t(COPY.batch.games)}`}
      />
      <div class="mt-3 space-y-1.5">
        <For each={groups()}>
          {group => (
            <div class="flex items-center gap-2">
              <span class="num w-[18px] shrink-0 text-[9px] text-ink-3">
                S{group.index + 1}
              </span>
              <div
                class="flex min-w-0 flex-1 items-end gap-[2px]"
                style={{ height: `${PANEL_HEIGHT}px` }}
              >
                <For each={group.runs}>
                  {run => {
                    const stages = () => v2Stages(run.depth, run.won);
                    const color = run.won
                      ? 'var(--color-gold)'
                      : run.scored
                        ? 'var(--color-cobalt)'
                        : 'rgba(245, 242, 235, 0.22)';
                    const texture = ditherBarTexture((stages() / MAX_STAGES) * PANEL_HEIGHT);
                    return (
                      <button
                        type="button"
                        title={`${run.seed} · ${stages()}/8 ${t(C.stages)}`}
                        aria-label={`${run.seed} · ${stages()}/8 ${t(C.stages)}`}
                        class="flex h-full min-w-0 flex-1 cursor-pointer items-end"
                        onClick={() => navigate(withBatch(`#/run/${run.run_id}`))}
                      >
                        <span
                          class="dither-bar block w-full rounded-[1px] transition-opacity hover:opacity-80"
                          data-zero={stages() <= 0 ? 'true' : 'false'}
                          style={{
                            height: `${(stages() / MAX_STAGES) * 100}%`,
                            '--dither-color': color,
                            ...texture,
                          }}
                        >
                          <Show when={stages() > 0}>
                            <span class="dither-bar__texture" />
                          </Show>
                        </span>
                      </button>
                    );
                  }}
                </For>
              </div>
            </div>
          )}
        </For>
      </div>
      <p class="mt-2 text-[10px] leading-[1.5] text-ink-3">{t(C.runProgressNote)}</p>
    </>
  );
};

export const V2Runs: Component<{ model: ModelDetail }> = props => {
  const groups = createMemo(() =>
    sequenceGroups(props.model).filter(group => group.runs.length > 0),
  );

  return (
    <Show
      when={groups().length > 0}
      fallback={<p class="text-[13px] text-ink-3">{t(COPY.model.noRuns)}</p>}
    >
      <div class="space-y-8">
        <For each={groups()}>
          {group => (
            <section>
              <div class="flex flex-wrap items-baseline justify-between gap-2">
                <h3 class="text-[13.5px] text-ink">
                  {t(C.sequence)} {group.index + 1}
                </h3>
                <p class="num text-[11px] text-ink-3">
                  {group.start}-{group.end} {t(COPY.batch.games)} · {t(C.mean)}{' '}
                  {group.score === null ? '—' : group.score.toFixed(1)} · {group.wins}/
                  {group.runs.length} {t(C.wins)}
                </p>
              </div>

              <div class="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
                <For each={group.runs}>
                  {(run, index) => {
                    const position = () => group.start + index();
                    const stages = () => v2Stages(run.depth, run.won);
                    return (
                      <button
                        type="button"
                        class="group cursor-pointer rounded-[12px] bg-elevated p-4 text-left transition-colors hover:bg-hover"
                        onClick={() => navigate(withBatch(`#/run/${run.run_id}`))}
                      >
                        <div class="flex items-center justify-between gap-2">
                          <span class="num min-w-0 truncate text-[11px] text-ink-3">
                            <span>#{String(position()).padStart(3, '0')}</span>
                            <span class="ml-1.5 text-ink-2">{run.seed}</span>
                          </span>
                          <span
                            class={[
                              'shrink-0 rounded-full px-1.5 py-[2px] text-[10px] leading-none tracking-[0.04em]',
                              run.won ? 'bg-gold/12 text-gold' : 'text-ink-3',
                            ].join(' ')}
                          >
                            {run.scored
                              ? run.won
                                ? t(COPY.badge.win)
                                : t(C.notCleared)
                              : t(COPY.badge.unscored)}
                          </span>
                        </div>

                        <div class="mt-4 flex items-end gap-1">
                          <For each={Array.from({ length: MAX_STAGES }, (_, i) => i)}>
                            {i => {
                              const height = 10 + i * 3;
                              return i < stages() ? (
                                <span
                                  class="dither-bar block w-[8px] rounded-t-[2px]"
                                  style={{
                                    height: `${height}px`,
                                    '--dither-color': 'var(--color-cobalt)',
                                    ...ditherBarTexture(height),
                                  }}
                                >
                                  <span class="dither-bar__texture" />
                                </span>
                              ) : (
                                <span
                                  class="block w-[8px] rounded-t-[2px] bg-[rgba(245,242,235,0.08)]"
                                  style={{ height: `${height}px` }}
                                />
                              );
                            }}
                          </For>
                          <span class="num ml-auto text-[22px] leading-none text-ink transition-colors group-hover:text-cobalt">
                            {run.score === null ? '—' : run.score.toFixed(1)}
                          </span>
                        </div>
                        <div class="mt-3 text-[11.5px] text-ink-3">
                          <span class="num text-ink-2">{stages()}</span>/{MAX_STAGES}{' '}
                          {t(C.stages)}
                        </div>
                      </button>
                    );
                  }}
                </For>
              </div>
            </section>
          )}
        </For>
      </div>
    </Show>
  );
};
