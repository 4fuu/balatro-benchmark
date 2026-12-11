import type { Component } from 'solid-js';
import { createMemo, createSignal, For, onSettled, Show } from 'solid-js';
import { DotBar } from '../components/DotBar';
import { ScoreNumber } from '../components/ScoreNumber';
import {
  AXIS_LABEL,
  COPY,
  GROUP_LABEL,
  endingLabel,
  handName,
  jokerName,
  t,
  toolLabel,
  voucherName,
} from '../lib/i18n';
import { formatCompact, formatDuration, formatInt } from '../lib/format';
import { afterFlush, panelEnter, revealOnScroll, setExpanded } from '../lib/motion';
import type { BuildChange, GroupKey, Manifest, RunDetail, TimelineEntry } from '../lib/types';

const GROUP_MAX: Record<GroupKey, number> = { outcome: 60, strategy: 28, execution: 12 };
const GROUP_ORDER: GroupKey[] = ['outcome', 'strategy', 'execution'];

type Tab = 'timeline' | 'axes' | 'tools';

interface AnteGroup {
  ante: number;
  events: TimelineEntry[];
  blinds: number;
  topHand: number;
  topHandType: string | null;
  bankroll: number;
  changes: BuildChange[];
}

interface Props {
  manifest: Manifest;
  run: RunDetail;
  modelName: string;
}

export const RunPage: Component<Props> = props => {
  let root: HTMLElement | undefined;
  let panel: HTMLDivElement | undefined;

  onSettled(() => {
    const cleanups: Array<() => void> = [];
    if (root) cleanups.push(revealOnScroll(root));
    return () => cleanups.forEach(fn => fn());
  });

  const [tab, setTab] = createSignal<Tab>('timeline');
  const [openAnte, setOpenAnte] = createSignal<number | null>(null);

  const axesByGroup = createMemo(() => {
    const map = new Map<GroupKey, Array<{ key: string; weight: number; value: number; description: string }>>();
    if (!props.run.axes) return map;
    for (const [key, meta] of Object.entries(props.manifest.axes)) {
      const list = map.get(meta.group) ?? [];
      list.push({ key, weight: meta.weight, value: props.run.axes?.[key] ?? 0, description: meta.description });
      map.set(meta.group, list);
    }
    return map;
  });

  const levels = createMemo(() =>
    Object.entries(props.run.final_board.hand_levels)
      .filter(([, v]) => v > 1)
      .sort((a, b) => b[1] - a[1]),
  );

  const tools = createMemo(() => Object.entries(props.run.tool_counts).sort((a, b) => b[1] - a[1]));
  const maxTool = createMemo(() => Math.max(1, ...tools().map(([, n]) => n)));

  const antes = createMemo<AnteGroup[]>(() => {
    const map = new Map<number, TimelineEntry[]>();
    for (const e of props.run.timeline) {
      const list = map.get(e.ante) ?? [];
      list.push(e);
      map.set(e.ante, list);
    }
    const changesByAnte = new Map<number, BuildChange[]>();
    for (const bc of props.run.build_changes) {
      const list = changesByAnte.get(bc.ante) ?? [];
      list.push(bc);
      changesByAnte.set(bc.ante, list);
    }
    return [...map.entries()]
      .sort((a, b) => a[0] - b[0])
      .map(([ante, events]) => {
        const plays = events.filter(e => e.name === 'balatro_play_hand' && e.score_total !== null);
        const top = plays.reduce<TimelineEntry | null>(
          (best, e) => (best === null || (e.score_total ?? 0) > (best.score_total ?? 0) ? e : best),
          null,
        );
        const changes = (changesByAnte.get(ante) ?? []).filter(
          bc =>
            bc.added_jokers.length > 0 ||
            bc.removed_jokers.length > 0 ||
            bc.added_vouchers.length > 0 ||
            Object.values(bc.hand_levels).some(v => v > 1),
        );
        return {
          ante,
          events,
          blinds: events.filter(e => e.name === 'balatro_select_blind').length,
          topHand: top?.score_total ?? 0,
          topHandType: top?.hand_type ?? null,
          bankroll: events[events.length - 1]?.dollars ?? 0,
          changes,
        };
      });
  });

  const stats = createMemo(() => {
    const o = props.run.outcome;
    return [
      { label: t(COPY.run.maxAnte), value: String(o.max_ante) },
      { label: t(COPY.run.rounds), value: String(o.rounds_played) },
      { label: t(COPY.run.bestHand), value: formatInt(o.best_hand), sub: handName(o.best_hand_type) },
      { label: t(COPY.run.dollars), value: `$${o.dollars}` },
      { label: t(COPY.run.duration), value: formatDuration(o.wall_time_seconds) },
      { label: t(COPY.run.tokens), value: formatCompact(props.run.usage.total) },
    ];
  });

  const tokens = createMemo(() => [
    { label: t(COPY.run.tokenInput), value: props.run.usage.input },
    { label: t(COPY.run.tokenOutput), value: props.run.usage.output },
    { label: t(COPY.run.tokenReasoning), value: props.run.usage.reasoning },
    { label: t(COPY.run.tokenCache), value: props.run.usage.cache_read },
    { label: t(COPY.run.tokenTotal), value: props.run.usage.total },
  ]);
  const maxToken = createMemo(() => Math.max(1, ...tokens().map(x => x.value)));

  const switchTab = (next: Tab) => {
    if (tab() === next) return;
    setTab(next);
    afterFlush(() => {
      if (panel) panelEnter(panel);
    });
  };

  const toggleAnte = (ante: number, body: HTMLElement) => {
    const open = openAnte() !== ante;
    setOpenAnte(open ? ante : null);
    setExpanded(body, open);
  };

  const title = createMemo(() => `${props.modelName} · ${t(COPY.run.seed)} ${props.run.seed}`);

  return (
    <main ref={el => (root = el)} class="shell relative z-10 pt-[96px] pb-8">
      <a href={`#/runs?model=${props.run.model_key}`} class="link-quiet text-[12.5px]">
        ← {t(COPY.run.back)}
      </a>

      <header data-reveal class="mt-5 flex flex-col items-start gap-6 md:flex-row md:items-end md:justify-between">
        <div>
          <div class="flex items-center gap-3">
            <span
              class={[
                'rounded-full px-2 py-[3px] text-[10.5px] leading-none tracking-[0.04em]',
                props.run.outcome.won ? 'bg-gold/12 text-gold' : 'bg-[rgba(245,242,235,0.06)] text-ink-3',
              ].join(' ')}
            >
              {endingLabel(props.run.outcome.ending, props.run.outcome.won)}
            </span>
            <Show when={!props.run.scored}>
              <span class="text-[11.5px] text-ink-3">{t(COPY.badge.unscored)}</span>
            </Show>
          </div>
          <h1 class="display mt-3 text-[26px] leading-[1.2] text-ink sm:text-[34px]">{title()}</h1>
          <p class="num mt-2 text-[11.5px] text-ink-3">{props.run.run_id}</p>
        </div>

        <Show
          when={props.run.score !== null}
          fallback={<span class="text-[13px] text-ink-3">{t(COPY.badge.unscored)}</span>}
        >
          <div class="flex items-end gap-3">
            <DotBar value={(props.run.score ?? 0) / 100} dots={20} label={`${props.run.score} / 100`} />
            <ScoreNumber value={props.run.score ?? 0} class="text-[34px] leading-none text-ink" />
          </div>
        </Show>
      </header>

      <div data-reveal class="hairline-t hairline-b mt-8 grid grid-cols-2 gap-y-4 sm:grid-cols-3 lg:grid-cols-6">
        <For each={stats()}>
          {stat => (
            <div class="px-1 py-4 sm:px-4">
              <div class="text-[11.5px] text-ink-3">{stat.label}</div>
              <div class="mt-1.5 flex items-baseline gap-2">
                <span class="num text-[16px] text-ink">{stat.value}</span>
                <Show when={stat.sub}>
                  <span class="truncate text-[11.5px] text-ink-3">{stat.sub}</span>
                </Show>
              </div>
            </div>
          )}
        </For>
      </div>

      <section data-reveal class="mt-12">
        <h2 class="display text-[20px] text-ink">{t(COPY.run.board)}</h2>

        <div class="mt-5">
          <div class="text-[11.5px] tracking-[0.06em] text-ink-3">{t(COPY.run.jokers)}</div>
          <div class="rack mt-3">
            <For each={props.run.final_board.jokers} fallback={<span class="text-[12.5px] text-ink-3">{t(COPY.run.empty)}</span>}>
              {j => (
                <div class="rack-card">
                  <span class="block h-[6px] w-[6px] rotate-45 bg-gold/70" />
                  <span class="text-[13.5px] text-ink">{jokerName(j)}</span>
                </div>
              )}
            </For>
          </div>
        </div>

        <div class="mt-6 grid gap-6 md:grid-cols-2">
          <div>
            <div class="text-[11.5px] tracking-[0.06em] text-ink-3">{t(COPY.run.vouchers)}</div>
            <div class="mt-3 flex flex-wrap gap-2">
              <For
                each={props.run.final_board.vouchers}
                fallback={<span class="text-[12.5px] text-ink-3">{t(COPY.run.empty)}</span>}
              >
                {v => <span class="chip">{voucherName(v)}</span>}
              </For>
            </div>
          </div>

          <div>
            <div class="text-[11.5px] tracking-[0.06em] text-ink-3">{t(COPY.run.handLevels)}</div>
            <div class="mt-3">
              <For
                each={levels()}
                fallback={<span class="text-[12.5px] text-ink-3">{t(COPY.run.noUpgrades)}</span>}
              >
                {([name, level]) => (
                  <div class="hairline-b flex items-center justify-between py-2.5 first:border-t-0">
                    <span class="text-[13px] text-ink-2">{handName(name)}</span>
                    <span class="num text-[13px] text-ink">Lv {level}</span>
                  </div>
                )}
              </For>
            </div>
          </div>
        </div>
      </section>

      <nav class="tabbar mt-12" role="tablist">
        <button
          type="button"
          role="tab"
          data-active={tab() === 'timeline' ? 'true' : 'false'}
          onClick={() => switchTab('timeline')}
        >
          {t(COPY.run.tabTimeline)}
        </button>
        <button
          type="button"
          role="tab"
          data-active={tab() === 'axes' ? 'true' : 'false'}
          onClick={() => switchTab('axes')}
        >
          {t(COPY.run.tabAxes)}
        </button>
        <button
          type="button"
          role="tab"
          data-active={tab() === 'tools' ? 'true' : 'false'}
          onClick={() => switchTab('tools')}
        >
          {t(COPY.run.tabTools)}
        </button>
      </nav>

      <div ref={el => (panel = el)} class="mt-7">
        <Show when={tab() === 'timeline'}>
          <div>
            <For each={antes()}>
              {group => {
                let body: HTMLDivElement | undefined;
                return (
                  <div class="hairline-b">
                    <button
                      type="button"
                      class="flex w-full cursor-pointer items-center gap-4 py-4 text-left"
                      aria-expanded={openAnte() === group.ante ? 'true' : 'false'}
                      onClick={() => body && toggleAnte(group.ante, body)}
                    >
                      <span class="num w-[52px] shrink-0 text-[13px] text-ink">
                        {t(COPY.run.ante)} {group.ante}
                      </span>
                      <span class="num w-[64px] shrink-0 text-[12px] text-ink-3">
                        {group.blinds} {t(COPY.run.blinds)}
                      </span>
                      <span class="hidden w-[150px] shrink-0 text-[12px] text-ink-3 sm:block">
                        {t(COPY.run.bestInAnte)}{' '}
                        <span class="num text-ink-2">{group.topHand ? formatInt(group.topHand) : '—'}</span>
                      </span>
                      <span class="hidden flex-1 text-[12px] text-ink-3 md:block">
                        {group.changes.length > 0
                          ? `${t(COPY.run.build)} ${group.changes.length}`
                          : t(COPY.run.noChanges)}
                      </span>
                      <span class="num ml-auto shrink-0 text-[12px] text-ink-2">${group.bankroll}</span>
                      <span
                        aria-hidden="true"
                        class="w-3 shrink-0 text-[10px] text-ink-3 transition-transform duration-200"
                        style={{ transform: openAnte() === group.ante ? 'rotate(90deg)' : 'none' }}
                      >
                        ▸
                      </span>
                    </button>

                    <div ref={el => (body = el)} style={{ height: '0px', opacity: '0', overflow: 'hidden' }}>
                      <div class="pb-5">
                        <Show when={group.changes.length > 0}>
                          <div class="mb-4 flex flex-wrap gap-2">
                            <For each={group.changes}>
                              {bc => (
                                <>
                                  <For each={bc.added_jokers}>
                                    {j => (
                                      <span class="chip">
                                        <span class="text-ink-3">{t(COPY.run.added)}</span>
                                        {jokerName(j)}
                                      </span>
                                    )}
                                  </For>
                                  <For each={bc.removed_jokers}>
                                    {j => (
                                      <span class="chip">
                                        <span class="text-ink-3">{t(COPY.run.removed)}</span>
                                        {jokerName(j)}
                                      </span>
                                    )}
                                  </For>
                                  <For each={bc.added_vouchers}>
                                    {v => (
                                      <span class="chip">
                                        <span class="text-ink-3">{t(COPY.run.redeemed)}</span>
                                        {voucherName(v)}
                                      </span>
                                    )}
                                  </For>
                                  <For each={Object.entries(bc.hand_levels).filter(([, v]) => v > 1)}>
                                    {([name, level]) => (
                                      <span class="chip">
                                        <span class="text-ink-3">{t(COPY.run.leveled)}</span>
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
                          <table class="w-full min-w-[560px] border-collapse">
                            <thead>
                              <tr class="hairline-b">
                                <th class="px-3 py-2 text-left text-[11px] font-normal tracking-[0.06em] text-ink-3">
                                  {t(COPY.run.seq)}
                                </th>
                                <th class="px-3 py-2 text-left text-[11px] font-normal tracking-[0.06em] text-ink-3">
                                  {t(COPY.run.action)}
                                </th>
                                <th class="px-3 py-2 text-right text-[11px] font-normal tracking-[0.06em] text-ink-3">
                                  {t(COPY.run.round)}
                                </th>
                                <th class="px-3 py-2 text-left text-[11px] font-normal tracking-[0.06em] text-ink-3">
                                  {t(COPY.run.handType)}
                                </th>
                                <th class="px-3 py-2 text-right text-[11px] font-normal tracking-[0.06em] text-ink-3">
                                  {t(COPY.run.runningScore)}
                                </th>
                                <th class="px-3 py-2 text-right text-[11px] font-normal tracking-[0.06em] text-ink-3">
                                  {t(COPY.run.money)}
                                </th>
                              </tr>
                            </thead>
                            <tbody>
                              <For each={group.events}>
                                {e => (
                                  <tr class="hairline-b">
                                    <td class="num px-3 py-2 text-[11.5px] text-ink-3">{e.seq}</td>
                                    <td class="px-3 py-2 text-[12.5px] text-ink-2">
                                      {toolLabel(e.name)}
                                      <Show when={!e.ok}>
                                        <span class="ml-2 text-[10.5px] text-crimson">{t(COPY.run.invalid)}</span>
                                      </Show>
                                    </td>
                                    <td class="num px-3 py-2 text-right text-[11.5px] text-ink-3">{e.round}</td>
                                    <td class="px-3 py-2 text-[12px] text-ink-3">{handName(e.hand_type)}</td>
                                    <td class="num px-3 py-2 text-right text-[11.5px] text-ink-2">
                                      {e.score_total === null ? '—' : formatInt(e.score_total)}
                                    </td>
                                    <td class="num px-3 py-2 text-right text-[11.5px] text-ink-3">{e.dollars}</td>
                                  </tr>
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
        </Show>

        <Show when={tab() === 'axes'}>
          <Show
            when={props.run.axes}
            fallback={<p class="text-[13px] leading-[1.7] text-ink-2">{t(COPY.run.unscoredNote)}</p>}
          >
            <div class="grid gap-4 lg:grid-cols-3">
              <For each={GROUP_ORDER}>
                {group => (
                  <div class="rounded-[14px] bg-elevated p-5">
                    <div class="flex items-baseline justify-between">
                      <span class="text-[14px] text-ink">{t(GROUP_LABEL[group])}</span>
                      <span class="num text-[12px] text-ink-3">/{GROUP_MAX[group]}</span>
                    </div>
                    <div class="mt-3">
                      <For each={axesByGroup().get(group) ?? []}>
                        {axis => (
                          <div class="hairline-b py-3.5 last:border-b-0" title={axis.description}>
                            <div class="flex items-baseline justify-between gap-3">
                              <span class="truncate text-[13px] text-ink">
                                {t(AXIS_LABEL[axis.key] ?? { zh: axis.key, en: axis.key })}
                              </span>
                              <span class="num shrink-0 text-[11px] text-ink-3">
                                {Math.round(axis.weight * 100)}%
                              </span>
                            </div>
                            <div class="mt-2.5 flex items-center justify-between gap-3">
                              <DotBar value={axis.value} dots={12} label={`${Math.round(axis.value * 100)}%`} />
                              <span class="num w-[24px] text-right text-[12.5px] text-ink">
                                {Math.round(axis.value * 100)}
                              </span>
                            </div>
                          </div>
                        )}
                      </For>
                    </div>
                  </div>
                )}
              </For>
            </div>
          </Show>
        </Show>

        <Show when={tab() === 'tools'}>
          <div class="grid gap-10 lg:grid-cols-2">
            <div>
              <h3 class="text-[12px] tracking-[0.06em] text-ink-3">{t(COPY.run.toolCounts)}</h3>
              <div class="mt-3">
                <For each={tools()}>
                  {([name, n]) => (
                    <div class="hairline-b py-2.5">
                      <div class="flex items-baseline justify-between gap-3">
                        <span class="text-[13px] text-ink-2">{toolLabel(name)}</span>
                        <span class="num text-[13px] text-ink">{n}</span>
                      </div>
                      <div class="mt-2 h-[2px] w-full bg-[rgba(245,242,235,0.06)]">
                        <div
                          class="h-[2px] bg-cobalt"
                          style={{ width: `${Math.max(2, (n / maxTool()) * 100)}%` }}
                        />
                      </div>
                    </div>
                  )}
                </For>
              </div>
            </div>

            <div>
              <h3 class="text-[12px] tracking-[0.06em] text-ink-3">Token</h3>
              <div class="mt-3">
                <For each={tokens()}>
                  {item => (
                    <div class="hairline-b py-2.5">
                      <div class="flex items-baseline justify-between gap-3">
                        <span class="text-[13px] text-ink-2">{item.label}</span>
                        <span class="num text-[13px] text-ink">{formatInt(item.value)}</span>
                      </div>
                      <div class="mt-2 h-[2px] w-full bg-[rgba(245,242,235,0.06)]">
                        <div
                          class="h-[2px] bg-cobalt"
                          style={{ width: `${Math.max(2, (item.value / maxToken()) * 100)}%` }}
                        />
                      </div>
                    </div>
                  )}
                </For>
              </div>
            </div>
          </div>
        </Show>
      </div>
    </main>
  );
};

