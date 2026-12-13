import type { Component } from 'solid-js';
import { createEffect, createMemo, createSignal, For, onSettled, Show } from 'solid-js';
import { DotBar } from '../components/DotBar';
import { LineChart, toneOf, type Series } from '../components/LineChart';
import { Legend, MultiRadar } from '../components/MultiRadar';
import { compareColor, setCompare } from '../lib/compare';
import { fetchModelCached } from '../lib/data';
import { formatCompact, formatDuration, formatInt, formatPercent, padRank, totalTokens } from '../lib/format';
import { AXIS_LABEL, COPY, GROUP_LABEL, RADAR_LABEL, RADAR_ORDER, handName, t } from '../lib/i18n';
import { revealOnScroll } from '../lib/motion';
import { navigate, setQuery as replaceQuery } from '../lib/router';
import type { GroupKey, Leaderboard, Manifest, ModelDetail } from '../lib/types';

const GROUP_ORDER: GroupKey[] = ['outcome', 'strategy', 'execution'];
const MAX_MODELS = 4;

interface Props {
  /** Model keys from the URL; the selection signal is kept in step with it. */
  keys: string[];
  leaderboard: Leaderboard;
  manifest: Manifest;
  base: string;
}

interface Entry {
  key: string;
  slot: number;
  model: ModelDetail;
}

const groupMax = (manifest: Manifest, group: GroupKey): number =>
  Math.round((manifest.groups[group]?.weight ?? 0) * 100);

const formatDelta = (n: number): string => `${n > 0 ? '+' : ''}${n.toFixed(1)}`;

/** Index of the highest value, or -1 when there is nothing to compare. */
function leader(values: Array<number | null>): number {
  let best = -1;
  let top = -Infinity;
  values.forEach((v, i) => {
    if (v !== null && v > top) {
      top = v;
      best = i;
    }
  });
  return best;
}

export const ComparePage: Component<Props> = props => {
  let root: HTMLElement | undefined;

  onSettled(() => {
    const el = root;
    if (!el) return;
    return revealOnScroll(el);
  });

  const [hover, setHover] = createSignal<number | null>(null);
  const [radarSelection, setRadarSelection] = createSignal<string | null>(null);
  const [query, setQuery] = createSignal('');
  const [picker, setPicker] = createSignal(false);
  const [copied, setCopied] = createSignal(false);
  const [seedOrder, setSeedOrder] = createSignal<'panel' | 'played'>('panel');

  // The URL is the source of truth for a shared link; the selection signal
  // follows it so the tray on other pages shows the same models.
  createEffect(
    () => props.keys.join(','),
    joined => setCompare(joined ? joined.split(',') : []),
  );
  createEffect(
    () => ({ selected: radarSelection(), keys: props.keys }),
    ({ selected, keys }) => {
      if (selected !== null && !keys.includes(selected)) setRadarSelection(null);
    },
  );

  const modelNames = createMemo(() => new Map(props.leaderboard.models.map(m => [m.key, m.name] as const)));
  const ranks = createMemo(() => new Map(props.leaderboard.models.map((m, i) => [m.key, i + 1] as const)));

  const details = createMemo(() => {
    const known = modelNames();
    const loaded = props.keys.filter(key => known.has(key)).map(key => fetchModelCached(key, props.base));
    return Promise.all(loaded);
  });

  const entries = createMemo<Entry[]>(() => {
    const models = details();
    const order = new Map(props.keys.map((key, i) => [key, i] as const));
    return [...models]
      .sort((a, b) => (order.get(a.key) ?? 0) - (order.get(b.key) ?? 0))
      .map((model, slot) => ({ key: model.key, slot, model }));
  });

  const unknown = createMemo(() => props.keys.filter(key => !modelNames().has(key)));
  const batches = createMemo(() => new Set(entries().flatMap(e => e.model.batch_ids)));
  const full = () => entries().length >= MAX_MODELS;

  const colorOf = (slot: number) => compareColor(slot);
  const series = (values: (e: Entry) => Array<number | null>): Series[] =>
    entries().map(e => ({
      color: colorOf(e.slot),
      emphasis: hover() === null || hover() === e.slot,
      values: values(e),
    }));
  const names = () => entries().map(e => e.model.name);

  const update = (keys: string[]) =>
    replaceQuery(params => {
      params.set('m', keys.join(','));
    });

  const remove = (key: string) => update(props.keys.filter(item => item !== key));
  const add = (key: string) => {
    if (props.keys.includes(key) || full()) return;
    update([...props.keys, key]);
    setQuery('');
  };

  const candidates = createMemo(() => {
    const q = query().trim().toLowerCase();
    const chosen = new Set(props.keys);
    return props.leaderboard.models.filter(
      m =>
        !chosen.has(m.key) &&
        (!q ||
          m.name.toLowerCase().includes(q) ||
          m.provider.toLowerCase().includes(q) ||
          m.model_id.toLowerCase().includes(q)),
    );
  });

  // Every seed either model played, in panel order or in the order the
  // models met them, which is what the learning curve is about.
  const seeds = createMemo(() => {
    const panel = props.manifest.seeds;
    if (seedOrder() === 'panel') return panel;
    const seen = new Set<string>();
    for (const e of entries()) for (const r of e.model.learning.run_scores) seen.add(r.seed);
    return panel.filter(seed => seen.has(seed));
  });

  const seedScore = (e: Entry, seed: string): number | null =>
    e.model.runs.find(r => r.seed === seed)?.score ?? null;

  const learningLabels = createMemo(() => {
    const longest = Math.max(0, ...entries().map(e => e.model.learning.run_scores.length));
    return Array.from({ length: longest }, (_, i) => String(i + 1));
  });
  const learningSeries = createMemo(() =>
    series(e => {
      const runs = e.model.learning.run_scores;
      const longest = learningLabels().length;
      return Array.from({ length: longest }, (_, i) => (runs[i] ? runs[i].score : null));
    }),
  );

  const radarLabels = createMemo(() => RADAR_ORDER.map(key => t(RADAR_LABEL[key])));
  const radarActive = createMemo(() => {
    const selected = entries().findIndex(entry => entry.key === radarSelection());
    return selected >= 0 ? selected : (hover() ?? 0);
  });
  const radarSeries = createMemo(() =>
    entries().map((e, slot) => ({
      color: colorOf(e.slot),
      emphasis: radarActive() === slot,
      values: RADAR_ORDER.map(key => e.model.radar[key] ?? null),
    })),
  );

  const axisKeys = createMemo(() => Object.keys(props.manifest.axes));
  const axisRows = createMemo(() =>
    axisKeys().map(key => {
      const values = entries().map(e => (e.model.axes_mean[key] ?? 0) * 100);
      return {
        key,
        label: t(AXIS_LABEL[key] ?? { zh: key, en: key }),
        weight: Math.round((props.manifest.axes[key]?.weight ?? 0) * 100),
        values,
        lead: leader(values),
      };
    }),
  );

  const facts = createMemo(() => {
    const list = entries();
    const scored = (e: Entry) => Math.max(1, e.model.runs_scored);
    const rows = [
      {
        label: t(COPY.model.wins),
        values: list.map(e => e.model.wins),
        text: (e: Entry) => `${e.model.wins} / ${e.model.runs_scored}`,
        sub: (e: Entry) => formatPercent(e.model.win_rate, 0),
      },
      {
        label: t(COPY.model.meanAnte),
        values: list.map(e => e.model.mean_ante),
        text: (e: Entry) => e.model.mean_ante.toFixed(2),
      },
      {
        label: t(COPY.model.maxAnte),
        values: list.map(e => e.model.max_ante),
        text: (e: Entry) => String(e.model.max_ante),
      },
      {
        label: t(COPY.record.worstDepth),
        values: list.map(e => -e.model.worst_depth),
        text: (e: Entry) => String(e.model.worst_depth),
      },
      {
        label: t(COPY.model.bestHand),
        values: list.map(e => e.model.best_hand),
        text: (e: Entry) => formatInt(e.model.best_hand),
        sub: (e: Entry) => handName(e.model.best_hand_type),
      },
      {
        label: t(COPY.record.invalidRate),
        values: list.map(e => -e.model.invalid_rate),
        text: (e: Entry) => formatPercent(e.model.invalid_rate, 2),
      },
      {
        label: t(COPY.compare.tokensPerRun),
        values: list.map(e => -totalTokens(e.model.usage) / scored(e)),
        text: (e: Entry) => formatCompact(totalTokens(e.model.usage) / scored(e)),
      },
      {
        label: t(COPY.compare.secondsPerRun),
        values: list.map(e => -e.model.wall_time_seconds / scored(e)),
        text: (e: Entry) => formatDuration(e.model.wall_time_seconds / scored(e)),
      },
    ];
    return rows.map(row => ({ ...row, lead: leader(row.values) }));
  });

  const copyLink = async () => {
    const url = `${location.origin}${location.pathname}#/compare?m=${props.keys.join(',')}`;
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      // Clipboard is blocked outside a user gesture or a secure context.
    }
  };

  const headerCell = (e: Entry) => (
    <th
      scope="col"
      class="min-w-[150px] px-3 py-3 text-left align-bottom font-normal"
      onPointerEnter={() => setHover(e.slot)}
      onPointerLeave={() => setHover(null)}
    >
      <div class="flex items-start justify-between gap-2">
        <span
          class="mt-1 block h-[8px] w-[8px] shrink-0 rounded-full"
          style={{ 'background-color': colorOf(e.slot) }}
        />
        <button
          type="button"
          class="shrink-0 rounded-full px-2 py-1 text-[11px] leading-none text-ink-3 transition-colors hover:text-ink"
          aria-label={`${t(COPY.compare.remove)} ${e.model.name}`}
          onClick={() => remove(e.key)}
        >
          ✕
        </button>
      </div>
      <a href={`#/model/${e.key}`} class="mt-1 block text-[13.5px] leading-[1.3] text-ink hover:text-cobalt">
        {e.model.name}
      </a>
      <div class="mt-1 flex items-center gap-2 text-[11.5px] text-ink-3">
        <span class="num">{padRank(ranks().get(e.key) ?? 0)}</span>
        <span>{e.model.provider}</span>
      </div>
    </th>
  );

  const metricRow = (
    label: string,
    values: number[],
    text: (e: Entry) => string,
    lead: number,
    sub?: (e: Entry) => string,
  ) => (
    <tr class="hairline-b">
      <th scope="row" class="sticky-col px-3 py-3 text-left text-[12.5px] font-normal whitespace-nowrap text-ink-2">
        {label}
      </th>
      <For each={entries()}>
        {(e, i) => (
          <td
            class="px-3 py-3 align-baseline"
            onPointerEnter={() => setHover(e.slot)}
            onPointerLeave={() => setHover(null)}
          >
            <span class={['num text-[13.5px]', lead === i() ? 'text-ink' : 'text-ink-2'].join(' ')}>
              {text(e)}
            </span>
            <Show when={sub}>
              <span class="ml-2 text-[11.5px] text-ink-3">{sub!(e)}</span>
            </Show>
            <Show when={lead === i() && values.length > 1}>
              <span
                class="ml-2 inline-block h-[5px] w-[5px] rounded-full align-middle"
                style={{ 'background-color': colorOf(e.slot) }}
                title={t(COPY.compare.lead)}
              />
            </Show>
          </td>
        )}
      </For>
    </tr>
  );

  return (
    <main ref={el => (root = el)} class="shell relative z-10 pt-[96px] pb-8">
      <a href="#/" class="link-quiet text-[12.5px]">
        ← {t(COPY.model.back)}
      </a>

      <header data-reveal class="mt-5 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 class="display text-[28px] text-ink sm:text-[34px]">{t(COPY.compare.title)}</h1>
          <p class="mt-2 text-[12.5px] text-ink-3">{t(COPY.compare.subtitle)}</p>
        </div>
        <div class="flex items-center gap-2">
          <button
            type="button"
            class="pill"
            data-active={picker() ? 'true' : 'false'}
            aria-expanded={picker() ? 'true' : 'false'}
            onClick={() => setPicker(v => !v)}
          >
            {t(COPY.compare.add)}
            <span class="num text-[10.5px] text-ink-3">
              {entries().length}/{MAX_MODELS}
            </span>
          </button>
          <button type="button" class="pill" onClick={() => void copyLink()}>
            {copied() ? t(COPY.compare.copied) : t(COPY.compare.share)}
          </button>
        </div>
      </header>

      <Show when={picker()}>
        <div class="dock mt-4 p-3">
          <input
            type="search"
            value={query()}
            placeholder={t(COPY.compare.addPlaceholder)}
            aria-label={t(COPY.compare.addPlaceholder)}
            onInput={e => setQuery(e.currentTarget.value)}
            class="dock-control w-full px-3 placeholder:text-ink-3 focus:outline-1 focus:outline-cobalt/60 sm:w-[260px]"
          />
          <Show when={full()}>
            <p class="mt-2 text-[12px] text-ink-3">{t(COPY.compare.full)}</p>
          </Show>
          <div class="mt-2.5 flex max-h-[200px] flex-wrap gap-2 overflow-y-auto">
            <For each={candidates()} fallback={<span class="px-1 text-[12.5px] text-ink-3">{t(COPY.runs.noModel)}</span>}>
              {m => (
                <button
                  type="button"
                  class="pill"
                  disabled={full()}
                  onClick={() => add(m.key)}
                >
                  {m.name}
                  <span class="num text-[10.5px] text-ink-3">{m.provider}</span>
                </button>
              )}
            </For>
          </div>
        </div>
      </Show>

      <Show when={unknown().length > 0}>
        <p class="mt-4 text-[12.5px] text-ink-3">{t(COPY.compare.notFound)}</p>
      </Show>

      <Show when={batches().size > 1}>
        <p class="mt-4 rounded-[10px] bg-gold/8 px-3 py-2 text-[12.5px] text-gold">{t(COPY.compare.batchWarn)}</p>
      </Show>

      <Show
        when={entries().length > 0}
        fallback={
          <div class="mt-12 rounded-[14px] bg-elevated p-8 text-center">
            <p class="text-[14px] text-ink">{t(COPY.compare.empty)}</p>
            <p class="mt-2 text-[12.5px] text-ink-3">{t(COPY.compare.emptyHint)}</p>
            <button type="button" class="pill mt-5" onClick={() => setPicker(true)}>
              {t(COPY.compare.add)}
            </button>
          </div>
        }
      >
        {/* Score and record, side by side */}
        <section data-reveal class="lb-scroll lb-scroll-plain mt-8">
          <table class="w-full min-w-[560px] border-collapse">
            <thead>
              <tr class="hairline-b">
                <th class="sticky-col w-[132px] px-3 py-3 text-left align-bottom text-[11.5px] font-normal tracking-[0.06em] text-ink-3" />
                <For each={entries()}>{headerCell}</For>
              </tr>
            </thead>
            <tbody>
              <tr class="hairline-b">
                <th scope="row" class="sticky-col px-3 py-4 text-left text-[12.5px] font-normal text-ink-2">
                  {t(COPY.compare.score)}
                </th>
                <For each={entries()}>
                  {e => (
                    <td
                      class="px-3 py-4"
                      onPointerEnter={() => setHover(e.slot)}
                      onPointerLeave={() => setHover(null)}
                    >
                      <div class="flex items-center gap-3">
                        <span
                          class="num text-[26px] leading-none"
                          style={{ color: toneOf(colorOf(e.slot)) }}
                        >
                          {e.model.score.toFixed(1)}
                        </span>
                        <span class="num text-[11px] text-ink-3">/ 100</span>
                      </div>
                      <div class="mt-2.5">
                        <DotBar value={e.model.score / 100} dots={20} label={`${e.model.score} / 100`} />
                      </div>
                    </td>
                  )}
                </For>
              </tr>
              <For each={GROUP_ORDER}>
                {group =>
                  metricRow(
                    `${t(GROUP_LABEL[group])}`,
                    entries().map(e => e.model.group_scores[group]),
                    e => e.model.group_scores[group].toFixed(1),
                    leader(entries().map(e => e.model.group_scores[group])),
                    () => `/${groupMax(props.manifest, group)}`,
                  )
                }
              </For>
              <For each={facts()}>
                {row => metricRow(row.label, row.values, row.text, row.lead, row.sub)}
              </For>
            </tbody>
          </table>
          <p class="mt-2 text-[11.5px] text-ink-3 md:hidden">{t(COPY.runs.scrollHint)}</p>
        </section>

        {/* Seed by seed */}
        <section data-reveal class="mt-12">
          <div class="flex flex-wrap items-end justify-between gap-3">
            <div>
              <h2 class="display text-[20px] text-ink sm:text-[22px]">{t(COPY.compare.seeds)}</h2>
              <p class="mt-1 text-[12px] text-ink-3">
                {seeds().length} {t(COPY.meta.seeds)}
              </p>
            </div>
            <div class="seg" role="group" aria-label={t(COPY.compare.seeds)}>
              <button
                type="button"
                data-active={seedOrder() === 'panel' ? 'true' : 'false'}
                onClick={() => setSeedOrder('panel')}
              >
                {t(COPY.runs.sortSeed)}
              </button>
              <button
                type="button"
                data-active={seedOrder() === 'played' ? 'true' : 'false'}
                onClick={() => setSeedOrder('played')}
              >
                {t(COPY.compare.byPlayOrder)}
              </button>
            </div>
          </div>
          <div class="mt-4">
            <LineChart
              labels={seeds()}
              series={series(e => seeds().map(seed => seedScore(e, seed)))}
              format={v => v.toFixed(1)}
              empty={t(COPY.compare.noRun)}
            />
          </div>
          <div class="mt-2">
            <Legend series={series(() => [])} names={names()} />
          </div>
          <div class="lb-scroll lb-scroll-plain mt-5">
            <table class="w-full min-w-[560px] border-collapse">
              <thead>
                <tr class="hairline-b">
                  <th class="sticky-col px-3 py-2.5 text-left text-[11.5px] font-normal tracking-[0.06em] text-ink-3">
                    {t(COPY.runs.seed)}
                  </th>
                  <For each={entries()}>
                    {e => (
                      <th
                        scope="col"
                        class="px-3 py-2.5 text-right text-[11.5px] font-normal text-ink-3"
                        style={{ color: toneOf(colorOf(e.slot)) }}
                      >
                        {e.model.name}
                      </th>
                    )}
                  </For>
                </tr>
              </thead>
              <tbody>
                <For each={seeds()}>
                  {seed => {
                    const values = () => entries().map(e => seedScore(e, seed));
                    const top = () => leader(values());
                    return (
                      <tr class="hairline-b">
                        <th scope="row" class="num sticky-col px-3 py-2.5 text-left text-[12.5px] font-normal text-ink-2">
                          {seed}
                        </th>
                        <For each={values()}>
                          {(v, i) => (
                            <td class="px-3 py-2.5 text-right">
                              <Show
                                when={v !== null}
                                fallback={<span class="text-[12px] text-ink-3">{t(COPY.compare.noRun)}</span>}
                              >
                                <span class={['num text-[13px]', top() === i() ? 'text-ink' : 'text-ink-2'].join(' ')}>
                                  {v!.toFixed(1)}
                                </span>
                                <Show when={top() === i() && values().length > 1}>
                                  <span
                                    class="ml-2 inline-block h-[5px] w-[5px] rounded-full align-middle"
                                    style={{ 'background-color': colorOf(entries()[i()].slot) }}
                                  />
                                </Show>
                              </Show>
                            </td>
                          )}
                        </For>
                      </tr>
                    );
                  }}
                </For>
              </tbody>
            </table>
            <p class="mt-2 text-[11.5px] text-ink-3 md:hidden">{t(COPY.runs.scrollHint)}</p>
          </div>
        </section>

        {/* Nine axes */}
        <section data-reveal class="mt-12">
          <h2 class="display text-[20px] text-ink sm:text-[22px]">{t(COPY.compare.axes)}</h2>
          <div class="mt-5 grid gap-4 lg:grid-cols-3">
            <For each={GROUP_ORDER}>
              {group => (
                <div class="rounded-[14px] bg-elevated p-5">
                  <div class="flex items-baseline justify-between">
                    <span class="text-[14px] text-ink">{t(GROUP_LABEL[group])}</span>
                    <span class="num text-[12px] text-ink-3">/{groupMax(props.manifest, group)}</span>
                  </div>
                  <div class="mt-3">
                    <For each={axisRows().filter(row => props.manifest.axes[row.key]?.group === group)}>
                      {row => (
                        <div class="hairline-b py-3.5 last:border-b-0">
                          <div class="flex items-baseline justify-between gap-3">
                            <span class="truncate text-[13px] text-ink">{row.label}</span>
                            <span class="num shrink-0 text-[11px] text-ink-3">{row.weight}%</span>
                          </div>
                          <div class="mt-2.5 space-y-1.5">
                            <For each={row.values}>
                              {(v, i) => (
                                <div
                                  class="flex items-center gap-2"
                                  onPointerEnter={() => setHover(entries()[i()].slot)}
                                  onPointerLeave={() => setHover(null)}
                                >
                                  <span class="h-[3px] flex-1 bg-[rgba(245,242,235,0.06)]">
                                    <span
                                      class="block h-[3px]"
                                      style={{
                                        width: `${Math.max(1.5, v)}%`,
                                        'background-color': colorOf(entries()[i()].slot),
                                        opacity: row.lead === i() ? 1 : 0.45,
                                      }}
                                    />
                                  </span>
                                  <span
                                    class={[
                                      'num w-[26px] text-right text-[12px]',
                                      row.lead === i() ? 'text-ink' : 'text-ink-3',
                                    ].join(' ')}
                                  >
                                    {Math.round(v)}
                                  </span>
                                </div>
                              )}
                            </For>
                          </div>
                        </div>
                      )}
                    </For>
                  </div>
                </div>
              )}
            </For>
          </div>
        </section>

        {/* Behaviour and learning */}
        <section data-reveal class="mt-12 grid gap-4 lg:grid-cols-2">
          <article class="bento-card">
            <div class="flex items-baseline justify-between gap-3">
              <h2 class="text-[12px] tracking-[0.06em] text-ink-3">{t(COPY.compare.behavior)}</h2>
              <span class="num text-[11.5px] text-ink-3">0 – 1</span>
            </div>
            <div class="mt-3 flex flex-1 flex-col items-center justify-center">
              <MultiRadar labels={radarLabels()} series={radarSeries()} />
            </div>
            <div class="mt-2">
              <Legend
                series={radarSeries()}
                names={names()}
                keys={entries().map(entry => entry.key)}
                active={radarActive()}
                selectedKey={radarSelection()}
                onPreview={index => setHover(index)}
                onToggle={key => setRadarSelection(current => (current === key ? null : key))}
              />
            </div>
          </article>

          <article class="bento-card">
            <div class="flex items-baseline justify-between gap-3">
              <h2 class="text-[12px] tracking-[0.06em] text-ink-3">{t(COPY.compare.learning)}</h2>
              <span class="num text-[11.5px] text-ink-3">{t(COPY.runs.listSortTime)}</span>
            </div>
            <div class="mt-3">
              <LineChart
                labels={learningLabels()}
                series={learningSeries()}
                format={v => v.toFixed(1)}
                height={200}
              />
            </div>
            <div class="lb-scroll lb-scroll-plain mt-4">
              <table class="w-full border-collapse">
                <thead>
                  <tr class="hairline-b">
                    <th class="sticky-col px-2 py-2 text-left text-[11px] font-normal whitespace-nowrap text-ink-3" />
                    <For each={entries()}>
                      {e => (
                        <th
                          scope="col"
                          class="px-2 py-2 text-right text-[11px] font-normal"
                          style={{ color: toneOf(colorOf(e.slot)) }}
                        >
                          {e.model.name}
                        </th>
                      )}
                    </For>
                  </tr>
                </thead>
                <tbody>
                  <For each={[COPY.compare.early, COPY.compare.late, COPY.compare.delta] as const}>
                    {(label, row) => (
                      <tr class="hairline-b last:border-b-0">
                        <th scope="row" class="sticky-col px-2 py-2 text-left text-[12px] font-normal whitespace-nowrap text-ink-2">
                          {t(label)}
                        </th>
                        <For each={entries()}>
                          {e => {
                            const l = e.model.learning;
                            const value = row() === 0 ? l.early_mean : row() === 1 ? l.late_mean : l.delta;
                            return (
                              <td class="num px-2 py-2 text-right text-[12.5px] text-ink-2">
                                {row() === 2 ? formatDelta(value) : value.toFixed(1)}
                              </td>
                            );
                          }}
                        </For>
                      </tr>
                    )}
                  </For>
                </tbody>
              </table>
            </div>
            <p class="mt-3 text-[11.5px] leading-[1.6] text-ink-3">{t(COPY.compare.learningNote)}</p>
          </article>
        </section>

        <div class="mt-10 flex flex-wrap items-center gap-3">
            <button type="button" class="pill" onClick={() => navigate('#/')}>
              ← {t(COPY.model.back)}
            </button>
          <button type="button" class="pill" onClick={() => navigate(`#/runs?m=${props.keys.join(',')}`)}>
            {t(COPY.nav.runs)}
          </button>
        </div>
      </Show>
    </main>
  );
};
