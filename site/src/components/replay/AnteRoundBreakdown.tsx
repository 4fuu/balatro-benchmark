/**
 * Ante -> round -> step match log. Every row seeks the replay table, and the
 * row of the currently replayed step is highlighted.
 */

import type { Component } from 'solid-js';
import { createMemo, For, Show } from 'solid-js';
import { handName, toolLabel } from '../../lib/i18n';
import { formatInt } from '../../lib/format';
import { blindLabel, itemName, RC, t } from './replayI18n';
import type { BlindType, ReplayFrame, ReplayModel } from './replayState';

interface Props {
  model: ReplayModel;
  index: number;
  openAnte: number | null;
  onToggleAnte: (ante: number, body: HTMLElement) => void;
  onSeek: (frameIndex: number) => void;
}

interface RoundGroup {
  round: number;
  blindType: BlindType;
  startIndex: number;
  frames: ReplayFrame[];
}

interface AnteGroup {
  ante: number;
  rounds: RoundGroup[];
  hands: number;
  topHand: number;
  topHandType: string | null;
  bankroll: number;
  changes: ReplayFrame[];
}

export const AnteRoundBreakdown: Component<Props> = props => {
  const groups = createMemo<AnteGroup[]>(() => {
    const map = new Map<number, Map<number, ReplayFrame[]>>();
    for (const f of props.model.frames) {
      const rounds = map.get(f.ante) ?? new Map<number, ReplayFrame[]>();
      const list = rounds.get(f.round) ?? [];
      list.push(f);
      rounds.set(f.round, list);
      map.set(f.ante, rounds);
    }

    return [...map.entries()]
      .sort((a, b) => a[0] - b[0])
      .map(([ante, rounds]) => {
        const roundGroups: RoundGroup[] = [...rounds.entries()]
          .sort((a, b) => a[0] - b[0])
          .map(([round, frames]) => ({
            round,
            blindType: frames[0].blindType,
            startIndex: frames[0].index,
            frames,
          }));
        const all = roundGroups.flatMap(r => r.frames);
        const plays = all.filter(f => f.isPlay && f.scoreTotal !== null);
        const top = plays.reduce<ReplayFrame | null>(
          (best, f) => (best === null || (f.scoreTotal ?? 0) > (best.scoreTotal ?? 0) ? f : best),
          null,
        );
        return {
          ante,
          rounds: roundGroups,
          hands: plays.length,
          topHand: top?.scoreTotal ?? 0,
          topHandType: top?.handType ?? null,
          bankroll: all[all.length - 1]?.dollars ?? 0,
          changes: all.filter(
            f =>
              f.justAddedJokers.length > 0 ||
              f.justRemovedJokers.length > 0 ||
              f.justAddedVouchers.length > 0 ||
              f.leveledUpHands.length > 0,
          ),
        };
      });
  });

  return (
    <div>
      <For each={groups()}>
        {group => {
          let body: HTMLDivElement | undefined;
          const open = () => props.openAnte === group.ante;
          return (
            <div class="hairline-b">
              <button
                type="button"
                class="flex w-full cursor-pointer items-center gap-4 py-4 text-left"
                aria-expanded={open() ? 'true' : 'false'}
                onClick={() => body && props.onToggleAnte(group.ante, body)}
              >
                <span class="num w-[52px] shrink-0 text-[13px] text-ink">
                  {t(RC.hud.ante)} {group.ante}
                </span>
                <span class="num w-[64px] shrink-0 text-[12px] text-ink-3">
                  {group.rounds.length} {t(RC.log.blinds)}
                </span>
                <span class="hidden w-[150px] shrink-0 text-[12px] text-ink-3 sm:block">
                  {t(RC.log.topHand)}{' '}
                  <span class="num text-ink-2">{group.topHand ? formatInt(group.topHand) : '—'}</span>
                </span>
                <span class="hidden flex-1 text-[12px] text-ink-3 md:block">
                  {group.changes.length > 0
                    ? `${t(RC.log.build)} ${group.changes.length}`
                    : t(RC.log.noChanges)}
                </span>
                <span class="num ml-auto shrink-0 text-[12px] text-ink-2">${group.bankroll}</span>
                <span
                  aria-hidden="true"
                  class="w-3 shrink-0 text-[10px] text-ink-3 transition-transform duration-200"
                  style={{ transform: open() ? 'rotate(90deg)' : 'none' }}
                >
                  ▸
                </span>
              </button>

              <div ref={el => (body = el)} style={{ height: '0px', opacity: '0', overflow: 'hidden' }}>
                <div class="pb-5">
                  <Show when={group.changes.length > 0}>
                    <div class="mb-4 flex flex-wrap gap-2">
                      <For each={group.changes}>
                        {f => (
                          <>
                            <For each={f.justAddedJokers}>
                              {j => (
                                <span class="chip">
                                  <span class="text-ink-3">{t(RC.table.added)}</span>
                                  {itemName(j)}
                                </span>
                              )}
                            </For>
                            <For each={f.justRemovedJokers}>
                              {j => (
                                <span class="chip">
                                  <span class="text-crimson">{t(RC.table.removed)}</span>
                                  {itemName(j)}
                                </span>
                              )}
                            </For>
                            <For each={f.justAddedVouchers}>
                              {v => (
                                <span class="chip">
                                  <span class="text-ink-3">{t(RC.build.vouchers)}</span>
                                  {itemName(v)}
                                </span>
                              )}
                            </For>
                            <For each={f.leveledUpHands.filter(([, lv]) => lv > 1)}>
                              {([name, level]) => (
                                <span class="chip">
                                  <span class="text-ink-3">{t(RC.hud.hand)}</span>
                                  {handName(name)} Lv {level}
                                </span>
                              )}
                            </For>
                          </>
                        )}
                      </For>
                    </div>
                  </Show>

                  <div class="lb-scroll">
                    <table class="w-full min-w-[520px] border-collapse">
                      <thead>
                        <tr class="hairline-b">
                          <th class="px-3 py-2 text-left text-[11px] font-normal tracking-[0.06em] text-ink-3">
                            {t(RC.log.seq)}
                          </th>
                          <th class="px-3 py-2 text-left text-[11px] font-normal tracking-[0.06em] text-ink-3">
                            {t(RC.log.action)}
                          </th>
                          <th class="px-3 py-2 text-left text-[11px] font-normal tracking-[0.06em] text-ink-3">
                            {t(RC.log.handType)}
                          </th>
                          <th class="px-3 py-2 text-right text-[11px] font-normal tracking-[0.06em] text-ink-3">
                            {t(RC.log.score)}
                          </th>
                          <th class="px-3 py-2 text-right text-[11px] font-normal tracking-[0.06em] text-ink-3">
                            {t(RC.log.money)}
                          </th>
                        </tr>
                      </thead>
                      <tbody>
                        <For each={group.rounds}>
                          {round => (
                            <>
                              <tr class="bg-[rgba(245,242,235,0.03)]">
                                <td colspan="5" class="px-3 py-2">
                                  <div class="flex flex-wrap items-center gap-3">
                                    <span
                                      class={[
                                        'rounded-full px-2 py-[3px] text-[10.5px] leading-none',
                                        round.blindType === 'boss'
                                          ? 'bg-crimson/16 text-crimson'
                                          : 'bg-[rgba(245,242,235,0.06)] text-ink-2',
                                      ]}
                                    >
                                      {blindLabel(round.blindType)}
                                    </span>
                                    <span class="num text-[12px] text-ink-2">
                                      {t(RC.hud.round)} {round.round}
                                    </span>
                                    <button
                                      type="button"
                                      class="pill ml-auto"
                                      onClick={() => props.onSeek(round.startIndex)}
                                    >
                                      {t(RC.log.replayFrom)} ▸
                                    </button>
                                  </div>
                                </td>
                              </tr>
                              <For each={round.frames}>
                                {f => (
                                  <tr
                                    class={[
                                      'hairline-b cursor-pointer transition-colors',
                                      f.index === props.index
                                        ? 'bg-[rgba(78,141,245,0.14)]'
                                        : 'hover:bg-[rgba(245,242,235,0.035)]',
                                    ]}
                                    onClick={() => props.onSeek(f.index)}
                                  >
                                    <td class="num px-3 py-2 text-[11.5px] text-ink-3">{f.seq}</td>
                                    <td class="px-3 py-2 text-[12.5px] text-ink-2">
                                      {toolLabel(f.name)}
                                      <Show when={!f.ok}>
                                        <span class="ml-2 text-[10.5px] text-crimson">
                                          {t(RC.table.invalid)}
                                        </span>
                                      </Show>
                                      <Show when={f.isBest}>
                                        <span class="ml-2 text-[10.5px] text-gold">★</span>
                                      </Show>
                                    </td>
                                    <td class="px-3 py-2 text-[12px] text-ink-3">{handName(f.handType)}</td>
                                    <td class="num px-3 py-2 text-right text-[11.5px] text-ink-2">
                                      {f.scoreTotal === null ? '—' : formatInt(f.scoreTotal)}
                                    </td>
                                    <td class="num px-3 py-2 text-right text-[11.5px] text-ink-3">
                                      {f.dollars}
                                    </td>
                                  </tr>
                                )}
                              </For>
                            </>
                          )}
                        </For>
                      </tbody>
                    </table>
                  </div>
                </div>
              </div>
            </div>
          );
        }}
      </For>
    </div>
  );
};
