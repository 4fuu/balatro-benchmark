import type { Component } from 'solid-js';
import { createMemo, For, Show } from 'solid-js';
import { formatScore } from '../../lib/format';
import { DitherMeter } from '../DitherMeter';
import { t } from '../../lib/i18n';
import { ditherDelay } from '../../lib/motion';
import { scoringHref } from '../../lib/router';
import { roundScore, v2ScoreLadder, v2Stages } from '../../lib/scoring';
import type { Manifest, RunDetail } from '../../lib/types';

const copy = {
  published: { zh: '本局得分', en: 'Run score' },
  stages: { zh: '已完成阶段', en: 'Stages cleared' },
  batch: { zh: '批次', en: 'Batch' },
  sequence: { zh: '序列', en: 'Sequence' },
  game: { zh: '组内局号', en: 'Game' },
  maxAnte: { zh: '最高 Ante', en: 'Highest ante' },
  endingWon: { zh: '通关', en: 'Won' },
  endingGameOver: { zh: '对局结束', en: 'Game over' },
  endingAgentExit: { zh: '主动退出', en: 'Agent exit' },
  endingStepBudget: { zh: '步数用尽', en: 'Step limit reached' },
  intro: {
    zh: '每完成一个阶段，加分比上一阶段更多。通关得 100 分。',
    en: 'Each stage adds more points than the last. A win earns 100.',
  },
  bossLoss: {
    zh: '到达 Ante 8 算完成 7 个阶段。击败最终 Boss 才算通关。',
    en: 'Reaching Ante 8 completes seven stages. Only beating the final boss earns 100.',
  },
  ladder: { zh: '阶段得分', en: 'Score by stage' },
  current: { zh: '本局', en: 'This run' },
  stage: { zh: '阶段', en: 'Stage' },
  total: { zh: '累计得分', en: 'Score' },
  gain: { zh: '较上阶段', en: 'Change' },
  scoringRules: { zh: '评分规则', en: 'Scoring rules' },
} as const;

export function runEndingLabel(ending: string, won: boolean): string {
  if (won || ending === 'won') return t(copy.endingWon);
  if (ending === 'game_over') return t(copy.endingGameOver);
  if (ending === 'agent_exit') return t(copy.endingAgentExit);
  if (ending === 'step_budget') return t(copy.endingStepBudget);
  return ending;
}

interface Props {
  manifest: Manifest;
  run: RunDetail;
}

const ladder = v2ScoreLadder().map(row => roundScore(row.score));

export const RunScorePanel: Component<Props> = props => {
  const stages = createMemo(() => v2Stages(props.run.outcome.max_ante, props.run.outcome.won));
  const placement = createMemo(() => {
    const sequences = props.manifest.sequences ?? [];
    for (let index = 0; index < sequences.length; index++) {
      const game = sequences[index].indexOf(props.run.seed);
      if (game >= 0) return { sequence: index + 1, game: game + 1, length: sequences[index].length };
    }
    return null;
  });

  return (
    <section class="grid rounded-[16px] bg-elevated md:grid-cols-[minmax(304px,32%)_1fr]">
      <div class="grid min-w-0 content-between gap-5 p-4 min-[540px]:max-md:grid-cols-2 sm:p-6 lg:p-7">
        <div>
          <div class="flex flex-wrap items-center gap-3">
            <h3 class="text-[14px] font-medium">{t(copy.published)}</h3>
            <span class="outcome px-2 py-0.5 text-[11px]" data-won={props.run.outcome.won}>
              {runEndingLabel(props.run.outcome.ending, props.run.outcome.won)}
            </span>
          </div>
          <div class="num mt-3 flex items-baseline gap-2">
            <span class="text-[40px] leading-none">{formatScore(props.run.score)}</span>
            <span class="text-[14px] text-ink-2">/ 100</span>
          </div>
        </div>

        <dl class="grid grid-cols-2 self-center text-[12px] text-ink-2">
          <div>
            <dt>{t(copy.stages)}</dt>
            <dd class="num mt-1 text-[17px] text-gold">{stages()} / 8</dd>
          </div>
          <div class="border-l pl-5">
            <dt>{t(copy.maxAnte)}</dt>
            <dd class="num mt-1 text-[17px] text-ink">{props.run.outcome.max_ante}</dd>
          </div>
        </dl>

        <div class="hairline-t col-span-full pt-4 text-[12.5px]">
          <div class="num">
            100 × ({stages()} / 8)<sup>4/3</sup> = {formatScore(ladder[stages()])}
          </div>
          <p class="mt-2 leading-relaxed text-pretty text-ink-2">
            {t(props.run.outcome.ending === 'game_over' && stages() === 7 ? copy.bossLoss : copy.intro)}
          </p>
        </div>

        <div class="hairline-t col-span-full flex flex-wrap gap-x-4 gap-y-1 pt-3 text-[11.5px] text-ink-2">
          <span class="wrap-anywhere">
            {t(copy.batch)} <span class="num">{props.manifest.batches[0]?.id ?? '—'}</span>
          </span>
          <Show when={placement()}>
            {p => (
              <span class="flex gap-4">
                <span>{t(copy.sequence)} <span class="num">S{p().sequence}</span></span>
                <span>{t(copy.game)} <span class="num">{p().game}/{p().length}</span></span>
              </span>
            )}
          </Show>
        </div>
      </div>

      <div class="min-w-0 border-t p-4 sm:p-6 md:border-t-0 md:border-l lg:p-7">
        <div class="mb-3 flex items-baseline justify-between gap-3">
          <h3 class="text-[14px] font-medium">{t(copy.ladder)}</h3>
          <a href={scoringHref('v2')} target="_blank" rel="noreferrer" class="link-quiet text-[12px]">
            {t(copy.scoringRules)} ↗
          </a>
        </div>
        <table class="w-full table-fixed border-collapse text-right text-[12px] sm:text-[13px]">
          <caption class="sr-only">{t(copy.ladder)}</caption>
          <thead class="text-[11px] text-ink-2 sm:text-[12px]">
            <tr>
              <th scope="col" class="w-16 pb-2 text-left font-normal sm:w-24">{t(copy.stage)}</th>
              <th scope="col" class="pb-2 font-normal">{t(copy.total)}</th>
              <th scope="col" class="w-16 pb-2 font-normal sm:w-24">{t(copy.gain)}</th>
            </tr>
          </thead>
          <tbody class="num" data-dither-group>
            <For each={ladder}>
              {(score, stage) => {
                const current = () => stage() === stages();
                return (
                  <tr data-dither-row class={current() ? 'text-gold' : 'text-ink-2'}>
                    <th scope="row" class="h-7 text-left font-normal">
                      {stage()}
                      <Show when={current()}>
                        <span class="ml-1.5 rounded bg-gold/12 px-1 py-0.5 font-sans text-[10px] sm:ml-2 sm:px-1.5 sm:text-[11px]">
                          {t(copy.current)}
                        </span>
                      </Show>
                    </th>
                    <td class="min-w-0">
                      <div class="flex min-w-0 items-center gap-2 sm:gap-4">
                        <span class="block min-w-0 flex-1">
                          <DitherMeter
                            delay={ditherDelay(stage())}
                            value={score / 100}
                            color={current() ? 'var(--color-gold)' : '#57647b'}
                            label={`${formatScore(score)} / 100`}
                          />
                        </span>
                        <span class={`num w-[5ch] shrink-0 ${current() ? 'text-gold' : 'text-ink'}`}>
                          {formatScore(score)}
                        </span>
                      </div>
                    </td>
                    <td>{stage() ? `+${formatScore(score - ladder[stage() - 1])}` : '—'}</td>
                  </tr>
                );
              }}
            </For>
          </tbody>
        </table>
      </div>
    </section>
  );
};
