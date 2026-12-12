/**
 * V2 single-run score panel. V2 has no axis breakdown, so this replaces the
 * empty nine-axis tab with the published score, the run's panel position, and
 * the score ladder that explains how the engine-confirmed stage maps to points.
 */

import type { Component } from 'solid-js';
import { createMemo, For, Show } from 'solid-js';
import { formatScore } from '../../lib/format';
import { endingLabel, t } from '../../lib/i18n';
import { roundScore, v2RunScore, v2ScoreLadder, v2Stages } from '../../lib/scoring';
import { scoringHref, scoringLabel } from '../../lib/router';
import type { Manifest, RunDetail } from '../../lib/types';

export const RUN_SCORE_COPY = {
  tab: { zh: '单局评分', en: 'Run score' },
  published: { zh: '已发布分数', en: 'Published score' },
  stages: { zh: '已完成阶段', en: 'Completed stages' },
  batch: { zh: '批次', en: 'Batch' },
  sequence: { zh: '序列', en: 'Sequence' },
  game: { zh: '组内局号', en: 'Game in sequence' },
  maxAnte: { zh: '最高 Ante', en: 'Highest ante' },
  cleared: { zh: '是否通关', en: 'Cleared' },
  yes: { zh: '是', en: 'Yes' },
  no: { zh: '否', en: 'No' },
  explanation: { zh: '计分方式', en: 'How it is scored' },
  intro: {
    zh: 'v2 不使用九轴加权，只按引擎确认的最高阶段计分。同一批次内的对局共用种子顺序，可以直接比较。',
    en: 'v2 uses no nine-axis weighting: it scores only the highest stage the engine confirms. Runs in one batch share the same seed order and are directly comparable.',
  },
  bossLoss: {
    zh: 'Ante 8 Boss 未击破按 7 个阶段计，得 83.7 分；只有引擎确认的通关才记 8 个阶段、固定 100 分。',
    en: 'Losing to the Ante 8 boss counts seven stages, or 83.7 points. Only an engine-confirmed win counts eight stages and scores exactly 100.',
  },
  ladder: { zh: '单局分阶梯', en: 'Run-score ladder' },
  ladderResult: { zh: '结局', en: 'Result' },
  ladderLoss: { zh: 'Ante {ante} 败局', en: 'Lost in Ante {ante}' },
  ladderWon: { zh: '通关', en: 'Won' },
  current: { zh: '本局', en: 'This run' },
  ladderStages: { zh: '阶段', en: 'Stages' },
  ladderScore: { zh: '分数', en: 'Score' },
  rounding: {
    zh: '已发布分数按四舍五入保留一位小数；显示分数相同即为并列。',
    en: 'Published scores round half-up to one decimal; equal displayed scores are ties.',
  },
} as const;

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

  const isCurrent = (row: { won: boolean; stages: number }) =>
    row.won === props.run.outcome.won && row.stages === stages();

  const formula = createMemo(
    () =>
      `100 × (${stages()} / 8)^(4/3) = ${formatScore(
        roundScore(v2RunScore(props.run.outcome.max_ante, props.run.outcome.won)),
      )}`,
  );

  return (
    <section class="grid items-stretch gap-4 lg:grid-cols-[minmax(0,0.85fr)_minmax(0,1.15fr)]">
      <div class="flex flex-col rounded-[14px] bg-elevated p-5">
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
            {endingLabel(props.run.outcome.ending, props.run.outcome.won)}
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

        <p class="mt-auto pt-5 text-[10.5px] leading-[1.6] text-ink-3">
          {t(RUN_SCORE_COPY.rounding)}
        </p>
      </div>

      <div class="rounded-[14px] bg-elevated p-5">
        <h3 class="text-[11.5px] tracking-[0.08em] text-ink-3 uppercase">
          {t(RUN_SCORE_COPY.explanation)}
        </h3>
        <p class="mt-3 text-[12.5px] leading-[1.7] text-ink-2">{t(RUN_SCORE_COPY.intro)}</p>
        <div class="mt-3 rounded-[10px] bg-[rgba(245,242,235,0.04)] px-3 py-2.5">
          <div class="num text-[12.5px] text-ink">{formula()}</div>
        </div>
        <p class="mt-3 text-[11.5px] leading-[1.65] text-ink-3">{t(RUN_SCORE_COPY.bossLoss)}</p>

        <div class="mt-5 flex items-baseline justify-between gap-3">
          <h4 class="text-[11.5px] tracking-[0.08em] text-ink-3 uppercase">
            {t(RUN_SCORE_COPY.ladder)}
          </h4>
          <span class="text-[10.5px] text-ink-3">
            <a
              href={scoringHref('v2')}
              target="_blank"
              rel="noreferrer"
              class="transition-colors hover:text-ink-2"
            >
              {scoringLabel('v2')}
            </a>
          </span>
        </div>

        <div class="mt-1.5 overflow-x-auto">
          <table class="w-full border-collapse text-[12.5px]">
            <caption class="sr-only">{t(RUN_SCORE_COPY.ladder)}</caption>
            <thead>
              <tr class="text-left text-[10px] tracking-[0.08em] text-ink-3 uppercase">
                <th scope="col" class="py-1.5 pr-3 font-normal">
                  {t(RUN_SCORE_COPY.ladderResult)}
                </th>
                <th scope="col" class="px-2 py-1.5 text-right font-normal">
                  {t(RUN_SCORE_COPY.ladderStages)}
                </th>
                <th scope="col" class="py-1.5 pl-2 text-right font-normal">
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
                        'py-2 pr-3',
                        isCurrent(row) ? 'text-gold' : 'text-ink-2',
                      ].join(' ')}
                    >
                      {row.won
                        ? t(RUN_SCORE_COPY.ladderWon)
                        : t(RUN_SCORE_COPY.ladderLoss).replace('{ante}', String(row.ante))}
                      <Show when={isCurrent(row)}>
                        <span class="ml-2 rounded-full bg-gold/14 px-1.5 py-[1px] text-[9.5px] leading-none text-gold">
                          {t(RUN_SCORE_COPY.current)}
                        </span>
                      </Show>
                    </td>
                    <td
                      class={[
                        'num px-2 py-2 text-right',
                        isCurrent(row) ? 'text-gold' : 'text-ink-2',
                      ].join(' ')}
                    >
                      {row.stages}
                    </td>
                    <td
                      class={[
                        'num py-2 pl-2 text-right',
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
