/**
 * V2 single-run score panel. V2 has no axis breakdown, so this replaces the
 * empty nine-axis tab with the published score, the run's panel position, and
 * the score ladder that explains how the engine-confirmed stage maps to points.
 */

import type { Component } from 'solid-js';
import { createMemo, For, Show } from 'solid-js';
import { formatScore } from '../../lib/format';
import { t } from '../../lib/i18n';
import { scoringHref } from '../../lib/router';
import { roundScore, v2RunScore, v2ScoreLadder, v2Stages } from '../../lib/scoring';
import type { Manifest, RunDetail } from '../../lib/types';

export const RUN_SCORE_COPY = {
  tab: { zh: '单局评分', en: 'Run score' },
  tabShort: { zh: '评分', en: 'Score' },
  published: { zh: '已发布分数', en: 'Published score' },
  stages: { zh: '已完成阶段', en: 'Completed stages' },
  batch: { zh: '批次', en: 'Batch' },
  sequence: { zh: '序列', en: 'Sequence' },
  game: { zh: '组内局号', en: 'Game in sequence' },
  maxAnte: { zh: '最高 Ante', en: 'Highest ante' },
  cleared: { zh: '是否通关', en: 'Cleared' },
  yes: { zh: '是', en: 'Yes' },
  no: { zh: '否', en: 'No' },
  endingWon: { zh: '通关', en: 'Won' },
  endingGameOver: { zh: '对局结束', en: 'Game over' },
  endingAgentExit: { zh: '主动退出', en: 'Agent exit' },
  endingStepBudget: { zh: '步数用尽', en: 'Step budget' },
  explanation: { zh: '计分方式', en: 'How it is scored' },
  intro: {
    zh: 'v2 按引擎确认的已完成阶段计分，通关固定 100 分。',
    en: 'v2 scores the completed stages the engine confirms; a win is always 100.',
  },
  bossLoss: {
    zh: 'Ante 8 Boss 未击破记 7 个阶段（83.7 分）。',
    en: 'Losing to the Ante 8 boss counts seven stages (83.7 points).',
  },
  ladder: { zh: '单局分阶梯', en: 'Run-score ladder' },
  current: { zh: '本局', en: 'This run' },
  ladderStages: { zh: '阶段', en: 'Stages' },
  ladderScore: { zh: '分数', en: 'Score' },
  scoringRules: { zh: '评分规则', en: 'Scoring rules' },
} as const;

/** V2 endings keep their actual exit reason instead of collapsing to win/loss. */
export function runEndingLabel(ending: string, won: boolean): string {
  if (won || ending === 'won') return t(RUN_SCORE_COPY.endingWon);
  if (ending === 'game_over') return t(RUN_SCORE_COPY.endingGameOver);
  if (ending === 'agent_exit') return t(RUN_SCORE_COPY.endingAgentExit);
  if (ending === 'step_budget') return t(RUN_SCORE_COPY.endingStepBudget);
  return ending;
}

interface Props {
  manifest: Manifest;
  run: RunDetail;
}

interface Fact {
  label: string;
  value: string;
  mono?: boolean;
  wrap?: boolean;
}

export const RunScorePanel: Component<Props> = props => {
  const stages = createMemo(() => v2Stages(props.run.outcome.max_ante, props.run.outcome.won));

  const placement = createMemo(() => {
    const sequences = props.manifest.sequences ?? [];
    for (let index = 0; index < sequences.length; index++) {
      const game = sequences[index]?.indexOf(props.run.seed) ?? -1;
      if (game >= 0) return { sequence: index + 1, game: game + 1, length: sequences[index].length };
    }
    return null;
  });

  const batch = createMemo(() => props.manifest.batches?.[0]?.id ?? '—');

  const facts = createMemo<Fact[]>(() => {
    const position = placement();
    return [
      { label: t(RUN_SCORE_COPY.batch), value: batch(), mono: true, wrap: true },
      {
        label: t(RUN_SCORE_COPY.sequence),
        value: position ? `S${position.sequence}` : '—',
        mono: true,
      },
      {
        label: t(RUN_SCORE_COPY.game),
        value: position ? `${position.game} / ${position.length}` : '—',
        mono: true,
      },
      { label: t(RUN_SCORE_COPY.maxAnte), value: String(props.run.outcome.max_ante), mono: true },
      {
        label: t(RUN_SCORE_COPY.cleared),
        value: props.run.outcome.won ? t(RUN_SCORE_COPY.yes) : t(RUN_SCORE_COPY.no),
      },
    ];
  });

  const ladder = createMemo(() => v2ScoreLadder());

  const isCurrent = (row: { stages: number }) => row.stages === stages();

  const computedScore = createMemo(() =>
    formatScore(roundScore(v2RunScore(props.run.outcome.max_ante, props.run.outcome.won))),
  );

  return (
    <section class="grid items-start gap-4 lg:grid-cols-[minmax(0,0.95fr)_minmax(0,1.05fr)]">
      <div class="rounded-[14px] bg-elevated p-5">
        <div class="flex items-start justify-between gap-4">
          <div>
            <h3 class="text-[11.5px] tracking-[0.08em] text-ink-3 uppercase">
              {t(RUN_SCORE_COPY.published)}
            </h3>
            <div class="mt-2 flex items-baseline gap-2">
              <span class="num text-[42px] leading-none text-ink">{formatScore(props.run.score)}</span>
              <span class="num text-[13px] text-ink-3">/ 100</span>
            </div>
          </div>
          <span
            class={[
              'rounded-full px-2 py-[3px] text-[10.5px] leading-none tracking-[0.04em]',
              props.run.outcome.won
                ? 'bg-gold/12 text-gold'
                : 'bg-[rgba(245,242,235,0.06)] text-ink-3',
            ].join(' ')}
          >
            {runEndingLabel(props.run.outcome.ending, props.run.outcome.won)}
          </span>
        </div>

        <div class="mt-5">
          <div class="flex items-baseline justify-between gap-3">
            <span class="text-[11.5px] text-ink-3">{t(RUN_SCORE_COPY.stages)}</span>
            <span class="num text-[12.5px] text-ink">{stages()} / 8</span>
          </div>
          <div class="mt-2 flex gap-1" role="img" aria-label={`${stages()} / 8`}>
            <For each={Array.from({ length: 8 }, (_, index) => index)}>
              {index => (
                <span
                  class={[
                    'h-[7px] flex-1 rounded-[2px] transition-colors',
                    index < stages() ? 'bg-gold' : 'bg-[rgba(245,242,235,0.08)]',
                  ].join(' ')}
                />
              )}
            </For>
          </div>
        </div>

        <dl class="mt-5">
          <For each={facts()}>
            {fact => (
              <div class="hairline-b flex items-start justify-between gap-4 py-2.5 first:pt-0 last:border-b-0 last:pb-0">
                <dt class="shrink-0 text-[11.5px] text-ink-3">{fact.label}</dt>
                <dd
                  class={[
                    'min-w-0 text-right text-[12.5px] text-ink',
                    fact.mono ? 'num' : '',
                    fact.wrap ? 'break-all' : '',
                  ]
                    .filter(Boolean)
                    .join(' ')}
                >
                  {fact.value}
                </dd>
              </div>
            )}
          </For>
        </dl>

        <div class="mt-6 hairline-t pt-5">
          <h3 class="text-[11.5px] tracking-[0.08em] text-ink-3 uppercase">
            {t(RUN_SCORE_COPY.explanation)}
          </h3>
          <p class="mt-3 text-[12.5px] leading-[1.7] text-ink-2">{t(RUN_SCORE_COPY.intro)}</p>
          <div class="mt-3 rounded-[10px] bg-[rgba(245,242,235,0.04)] px-3 py-2.5">
            <div class="num text-[12.5px] text-ink">
              100 × ({stages()} / 8)
              <sup class="ml-[1px] align-super text-[9px]">4/3</sup>
              {' = '}
              {computedScore()}
            </div>
          </div>
          <Show
            when={
              props.run.outcome.ending === 'game_over' &&
              !props.run.outcome.won &&
              props.run.outcome.max_ante >= 8
            }
          >
            <p class="mt-3 text-[11.5px] leading-[1.65] text-ink-3">
              {t(RUN_SCORE_COPY.bossLoss)}
            </p>
          </Show>
        </div>
      </div>

      <div class="rounded-[14px] bg-elevated p-5">
        <div class="flex items-baseline justify-between gap-3">
          <h3 class="text-[11.5px] tracking-[0.08em] text-ink-3 uppercase">
            {t(RUN_SCORE_COPY.ladder)}
          </h3>
          <a
            href={scoringHref('v2')}
            target="_blank"
            rel="noreferrer"
            class="text-[10.5px] text-ink-3 transition-colors hover:text-ink-2"
          >
            {t(RUN_SCORE_COPY.scoringRules)}
          </a>
        </div>

        <div class="mt-2 overflow-x-auto">
          <table class="w-full border-collapse text-[12.5px]">
            <caption class="sr-only">{t(RUN_SCORE_COPY.ladder)}</caption>
            <thead>
              <tr class="text-left text-[10px] tracking-[0.08em] text-ink-3 uppercase">
                <th scope="col" class="py-1.5 pr-3 font-normal">
                  {t(RUN_SCORE_COPY.ladderStages)}
                </th>
                <th scope="col" class="py-1.5 text-right font-normal">
                  {t(RUN_SCORE_COPY.ladderScore)}
                </th>
              </tr>
            </thead>
            <tbody>
              <For each={ladder()}>
                {row => (
                  <tr class={isCurrent(row) ? 'bg-gold/8' : ''}>
                    <td
                      class={[
                        'num py-2.5 pr-3 text-[13px]',
                        isCurrent(row) ? 'text-gold' : 'text-ink-2',
                      ].join(' ')}
                    >
                      {row.stages}
                      <Show when={isCurrent(row)}>
                        <span class="ml-2 rounded-full bg-gold/14 px-1.5 py-[1px] text-[9.5px] leading-none text-gold">
                          {t(RUN_SCORE_COPY.current)}
                        </span>
                      </Show>
                    </td>
                    <td
                      class={[
                        'num py-2.5 text-right text-[13px]',
                        isCurrent(row) ? 'text-gold' : 'text-ink',
                      ].join(' ')}
                    >
                      {formatScore(roundScore(row.score))}
                    </td>
                  </tr>
                )}
              </For>
            </tbody>
          </table>
        </div>
      </div>
    </section>
  );
};
