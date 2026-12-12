import type { Component } from 'solid-js';
import { createMemo, For, Show } from 'solid-js';
import { formatPercent } from '../lib/format';
import { COPY, endingLabel, t } from '../lib/i18n';
import { navigate, withBatch } from '../lib/router';
import type { ModelDetail, ModelRunRef } from '../lib/types';

const MAX_ANTE = 9;
const SEQUENCE_SIZE = 20;

export const V2_COPY = {
  diagnostics: { zh: '诊断', en: 'Diagnostics' },
  reach: { zh: '抵达分布', en: 'Reach by ante' },
  panelOrder: { zh: '面板顺序', en: 'Panel order' },
  panelNote: {
    zh: '每行 20 局，自上而下按面板顺序。柱高为深度，金色为通关。',
    en: '20 games per row in panel order. Bar height is depth; gold marks a win.',
  },
  sequence: { zh: '序列', en: 'Sequence' },
  mean: { zh: '均分', en: 'Mean' },
  wins: { zh: '胜', en: 'Wins' },
  sequenceNote: {
    zh: '每条序列 20 局，独立从空历史开始。',
    en: 'Each sequence runs 20 consecutive games from an empty history.',
  },
  historyNote: {
    zh: '把 5 条序列中相同位置的 5 局合并平均；只描述位置变化，不证明记忆导致了变化。',
    en: 'Pools the same five-game position across the five sequences; describes change, not proof that memory caused it.',
  },
  historyScale: {
    zh: '每块 25 局：5 条序列 × 5 局。',
    en: '25 games per block: 5 sequences × 5 games.',
  },
  noScore: {
    zh: '诊断只解释总分，不计入总分。',
    en: 'Diagnostics explain the score; they do not add points.',
  },
} as const;

const C = V2_COPY;

interface SequenceGroup {
  index: number;
  runs: ModelRunRef[];
  wins: number;
  score: number | null;
  start: number;
  end: number;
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

const Metric: Component<{ label: string; value: string; sub?: string }> = props => (
  <div class="min-w-0">
    <div class="text-[10.5px] text-ink-3">{props.label}</div>
    <div class="num mt-1 text-[16px] leading-none text-ink">{props.value}</div>
    <Show when={props.sub}>
      <div class="num mt-1 text-[9.5px] leading-none text-ink-3">{props.sub}</div>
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
          {(count, index) => (
            <span
              class="block flex-1 rounded-t-[1px] bg-cobalt"
              style={{
                height: `${Math.max(2, share(count) * barHeight())}px`,
                opacity: String(0.32 + share(count) * 0.68),
              }}
              title={`A${index() + 1} · ${count}/${props.total}`}
            />
          )}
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
  const late = () => lateInfo(props.model);
  const early = () => earlyCount(props.model);

  return (
    <>
      <PanelHead
        title={t(C.diagnostics)}
        meta={`${props.model.runs_scored} / ${props.model.runs_total}`}
      />
      <Show
        when={props.model.diagnostics}
        fallback={<p class="mt-4 text-[12px] text-ink-3">—</p>}
      >
        {diagnostics => (
          <div class="mt-4 flex flex-1 flex-col">
            <div class="flex items-baseline justify-between gap-2">
              <span class="text-[11px] tracking-[0.06em] text-ink-3">{t(C.reach)}</span>
              <span class="num text-[11.5px] text-ink-2">
                A8{' '}
                {formatPercent(
                  reachCount(props.model, 8) / Math.max(1, props.model.runs_scored),
                  0,
                )}
              </span>
            </div>
            <ReachBars counts={diagnostics().reach_counts} total={props.model.runs_scored} />

            <div class="mt-4 grid flex-1 grid-cols-2 gap-x-4 gap-y-3">
              <Metric
                label={t(COPY.board.floor)}
                value={diagnostics().floor_score.toFixed(1)}
              />
              <Metric
                label={t(COPY.board.late)}
                value={late().rate === null ? '—' : formatPercent(late().rate!, 0)}
                sub={`${props.model.wins} / ${late().denominator}`}
              />
              <Metric
                label={t(COPY.board.early)}
                value={early() === null ? '—' : `${early()} ${t(COPY.batch.games)}`}
                sub={formatPercent(diagnostics().early_failure_rate, 1)}
              />
              <Metric
                label={t(COPY.board.finalBoss)}
                value={`${diagnostics().final_boss_count} / ${props.model.runs_scored}`}
              />
            </div>

            <p class="mt-3 text-[10px] leading-[1.5] text-ink-3">{t(C.noScore)}</p>
          </div>
        )}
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
            <div class="h-[5px] min-w-0 flex-1 overflow-hidden rounded-full bg-[rgba(245,242,235,0.06)]">
              <div
                class="h-full rounded-full bg-cobalt"
                style={{ width: `${Math.max(1.5, Math.min(100, group.score ?? 0))}%` }}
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
        {(value, index) => (
          <div class="flex min-w-0 flex-col items-center gap-1">
            <span class="num text-[11px] leading-none text-ink">{value.toFixed(1)}</span>
            <span class="flex h-[58px] w-full items-end rounded-[3px] bg-[rgba(245,242,235,0.06)]">
              <span
                class="block w-full rounded-t-[2px] bg-gold/70"
                style={{
                  height: `${Math.max(2, Math.max(0, Math.min(100, value)) * 0.58)}px`,
                }}
              />
            </span>
            <span class="num text-[9px] text-ink-3">
              {index() * 5 + 1}-{index() * 5 + 5}
            </span>
          </div>
        )}
      </For>
    </div>
  </Show>
);

export const V2Diagnostics: Component<{ model: ModelDetail }> = props => {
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
            <p class="mt-3 text-[11px] leading-[1.6] text-ink-3">
              {t(COPY.board.diagnosticsNote)}
            </p>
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
              <p class="mt-2 text-[10px] leading-[1.5] text-ink-3">{t(C.historyScale)}</p>
            </article>
          </div>

          <p class="max-w-[900px] text-[11px] leading-[1.6] text-ink-3">
            {t(COPY.board.diagnosticsProtocol)}
          </p>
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
        title={t(C.panelOrder)}
        meta={`${props.model.runs.length} ${t(COPY.batch.games)}`}
      />
      <div class="mt-3 space-y-1.5">
        <For each={groups()}>
          {group => (
            <div class="flex items-center gap-2">
              <span class="num w-[18px] shrink-0 text-[9px] text-ink-3">
                S{group.index + 1}
              </span>
              <div class="flex h-[22px] min-w-0 flex-1 items-end gap-[2px]">
                <For each={group.runs}>
                  {run => (
                    <button
                      type="button"
                      title={`${run.seed} · ${run.depth}/${MAX_ANTE}`}
                      aria-label={`${run.seed} · ${run.depth}/${MAX_ANTE}`}
                      class="flex h-full min-w-0 flex-1 cursor-pointer items-end"
                      onClick={() => navigate(withBatch(`#/run/${run.run_id}`))}
                    >
                      <span
                        class="block w-full rounded-[1px] transition-opacity hover:opacity-80"
                        style={{
                          height: `${Math.max(6, (Math.min(MAX_ANTE, run.depth) / MAX_ANTE) * 100)}%`,
                          'background-color': run.won
                            ? 'var(--color-gold)'
                            : run.scored
                              ? 'var(--color-cobalt)'
                              : 'rgba(245, 242, 235, 0.22)',
                        }}
                      />
                    </button>
                  )}
                </For>
              </div>
            </div>
          )}
        </For>
      </div>
      <p class="mt-2 text-[10px] leading-[1.5] text-ink-3">{t(C.panelNote)}</p>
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
                              run.won
                                ? 'bg-gold/12 text-gold'
                                : run.scored
                                  ? 'text-ink-3'
                                  : 'text-ink-3',
                            ].join(' ')}
                          >
                            {run.scored ? endingLabel('', run.won) : t(COPY.badge.unscored)}
                          </span>
                        </div>

                        <div class="mt-4 flex items-end gap-1">
                          <For each={Array.from({ length: MAX_ANTE }, (_, i) => i)}>
                            {i => (
                              <span
                                class="block w-[8px] rounded-t-[2px]"
                                style={{
                                  height: `${10 + i * 3}px`,
                                  'background-color':
                                    i < run.depth
                                      ? 'var(--color-cobalt)'
                                      : 'rgba(245, 242, 235, 0.08)',
                                }}
                              />
                            )}
                          </For>
                          <span class="num ml-auto text-[22px] leading-none text-ink transition-colors group-hover:text-cobalt">
                            {run.score === null ? '—' : run.score.toFixed(1)}
                          </span>
                        </div>
                        <div class="mt-3 text-[11.5px] text-ink-3">
                          <span class="num text-ink-2">{run.depth}</span>/{MAX_ANTE}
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
