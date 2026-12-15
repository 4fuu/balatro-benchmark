import type { Component } from 'solid-js';
import { createEffect, createMemo, createSignal, For, onSettled, Show } from 'solid-js';
import { DitherMeter } from '../components/DitherMeter';
import { LineChart, toneOf, type Series } from '../components/LineChart';
import { Legend, MultiRadar } from '../components/MultiRadar';
import { ProvisionalNote } from '../components/ProvisionalNote';
import {
  COMPARE_MAX,
  compareColor,
  compareHref,
  formatSigned,
  pairedSequenceDiffs,
  sequenceScores,
  setCompare,
} from '../lib/compare';
import { fetchModelCached } from '../lib/data';
import { restoreEntryScroll } from '../lib/entry';
import { formatCompact, formatDuration, formatInt, formatPercent, padRank, totalTokens } from '../lib/format';
import {
  AXIS_LABEL,
  COPY,
  GROUP_LABEL,
  RADAR_LABEL,
  RADAR_ORDER,
  formatPair,
  handName,
  sequenceCountLabel,
  t,
} from '../lib/i18n';
import { ditherDelay, revealOnScroll } from '../lib/motion';
import { navigate, withBatch } from '../lib/router';
import { rankByScore, v2Stages } from '../lib/scoring';
import {
  V2_HISTORY_BLOCK,
  V2_SEQUENCE_LENGTH,
  historyBlockGames,
  manifestGameCount,
  publishedSequenceCount,
} from '../lib/sequences';
import type { GroupKey, Leaderboard, Manifest, ModelDetail } from '../lib/types';

const GROUP_ORDER: GroupKey[] = ['outcome', 'strategy', 'execution'];

/**
 * Copy that only the V2 comparison uses. It stays with the page rather than in
 * the shared vocabulary so the V1 archive and the board keep their wording.
 */
const V2_COPY = {
  sameBatch: { zh: '同批次内对比', en: 'Same-batch comparison' },
  scope: {
    zh: '只比较同一批次的模型：{sequences} 条独立序列 × {games} 局，序列之间不共享历史。',
    en: 'Only models from this batch are compared: {sequences} independent sequences of {games} games, with no history shared between sequences.',
  },
  seedsNote: {
    zh: '{total} 局按 {sequences} 条序列分页；每页显示该序列的 {games} 个种子。',
    en: 'The {total} games are split into {sequences} sequences; each view shows that sequence’s {games} seeds.',
  },
  performanceNote: {
    zh: '对局表现与分数并列展示，不计入分数。',
    en: 'Run performance sits next to the score and never enters it.',
  },
  bestStages: { zh: '最高完成阶段', en: 'Best completed stages' },
  notCleared: { zh: '未通关', en: 'Not cleared' },
  reachTitle: { zh: '各底注到达率', en: 'Reach by ante' },
  reachNote: {
    zh: '到达该底注或更深的对局占比。',
    en: 'Share of runs that reached this ante or deeper.',
  },
  sequenceTitle: { zh: '各组均分与配对分差', en: 'Mean by sequence & paired differences' },
  sequenceChartNote: {
    zh: '序列均分取自发布的对局记录，不由四舍五入后的单局分反算。',
    en: 'Sequence means come from the published run records, not from re-averaging rounded run scores.',
  },
  pairedNote: {
    zh: '首个模型为参照，Δ = 该模型 − 参照。发布均分为一位小数，差值精度为 ±0.1。',
    en: 'The first model is the reference; Δ = model − reference. Published means have one decimal, so differences are precise to ±0.1.',
  },
  pairedEmpty: {
    zh: '至少选择两个模型，才能查看同序列配对分差。',
    en: 'Select at least two models to see paired sequence differences.',
  },
  reference: { zh: '参照', en: 'Ref' },
  sequence: { zh: '序列', en: 'Sequence' },
  above: { zh: '高于参照', en: 'above ref' },
  below: { zh: '低于参照', en: 'below ref' },
  level: { zh: '精度内持平', en: 'level within precision' },
  noSignificance: {
    zh: '配对只统计所选模型共有的 {sequences}；这些序列是配对观察，不是独立检验，不报告显著性，也不因小幅差值判定胜负。',
    en: 'Paired results use only the {sequences} shared by all selected models. They are paired observations, not independent tests; no significance test is reported, and a small margin does not establish a winner.',
  },
  pairedNoCommon: {
    zh: '所选模型没有共有序列，无法计算配对分差。',
    en: 'The selected models share no published sequences.',
  },
  noPerformance: { zh: '暂无对局表现数据', en: 'No run performance yet' },
  historyNote: {
    zh: '按每 5 局一段分成 {blocks} 段，每段取 {sequences}中相同局次（共 {games} 局）取平均；只描述变化，不证明记忆造成了变化。',
    en: 'The trend uses {blocks} five-game blocks; each block pools the same interval from {sequences} ({games} games in total). It describes change, not proof that memory caused it.',
  },
  historyNoteMixed: {
    zh: '按每 5 局一段分成 {blocks} 段，每段按各模型已发布序列汇总相同局次（最多 {sequences}，共 {games} 局）取平均；只描述变化，不证明记忆造成了变化。',
    en: 'The trend uses {blocks} five-game blocks; each block pools the same interval within each model’s published sequences (up to {sequences}, {games} games). It describes change, not proof that memory caused it.',
  },
};

interface Props {
  /** Known model keys from the URL; the selection signal follows them. */
  keys: string[];
  /** URL keys that name no model in this bundle; they never use a slot. */
  unknownKeys: string[];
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

/** Index of the sole highest value, or -1 when tied or empty. */
function leader(values: Array<number | null>): number {
  let best = -1;
  let top = -Infinity;
  let tied = false;
  values.forEach((v, i) => {
    if (v === null) return;
    if (v > top) {
      top = v;
      best = i;
      tied = false;
    } else if (v === top) {
      tied = true;
    }
  });
  return tied ? -1 : best;
}

/** Best completed stages across a model's runs; a win means all eight. */
const bestStages = (model: ModelDetail): number =>
  model.wins > 0 ? 8 : v2Stages(model.max_ante, false);

const reachCount = (model: ModelDetail, ante: number): number => {
  const value = model.diagnostics?.reach_counts?.[ante - 1];
  return typeof value === 'number' ? value : 0;
};

const reachShare = (model: ModelDetail): number =>
  model.runs_scored > 0 ? reachCount(model, 8) / model.runs_scored : 0;

/** Runs with B <= 1, meaning a loss in Ante 1 or 2. */
const earlyCount = (model: ModelDetail): number | null => {
  const reachedAnte3 = model.diagnostics?.reach_counts?.[2];
  return typeof reachedAnte3 === 'number'
    ? Math.max(0, model.runs_scored - reachedAnte3)
    : null;
};

/** Runs with B >= 6, meaning those that reached Ante 7. */
const lateDenominator = (model: ModelDetail): number => {
  const value = model.diagnostics?.reach_counts?.[6];
  return typeof value === 'number' ? value : 0;
};

const lateConversion = (model: ModelDetail): number | null =>
  lateDenominator(model) > 0 ? (model.diagnostics?.late_conversion ?? null) : null;

const compactDisplay = (value: number): number => {
  if (value >= 1e9) return Math.round(Number((value / 1e9).toFixed(2)) * 1e9);
  if (value >= 1e6) return Math.round(Number((value / 1e6).toFixed(1)) * 1e6);
  if (value >= 1e3) return Math.round(Number((value / 1e3).toFixed(1)) * 1e3);
  return Math.round(value);
};

const durationDisplay = (seconds: number): number => {
  const total = Math.round(seconds);
  return total >= 3600 ? Math.floor(total / 60) * 60 : total;
};

const directionOf = (delta: number): { label: string; tone: string } =>
  Math.abs(delta) <= 0.1
    ? { label: t(V2_COPY.level), tone: 'text-ink-3' }
    : delta > 0
      ? { label: t(V2_COPY.above), tone: 'text-gold' }
      : { label: t(V2_COPY.below), tone: 'text-crimson' };

export const ComparePage: Component<Props> = props => {
  let root: HTMLElement | undefined;

  onSettled(() => {
    const el = root;
    if (!el) return;
    restoreEntryScroll();
    return revealOnScroll(el);
  });

  const [hover, setHover] = createSignal<number | null>(null);
  const [radarSelection, setRadarSelection] = createSignal<string | null>(null);
  const [query, setQuery] = createSignal('');
  const [picker, setPicker] = createSignal(false);
  const [copied, setCopied] = createSignal(false);
  const [seedOrder, setSeedOrder] = createSignal<'panel' | 'played'>('panel');
  const [sequenceIndex, setSequenceIndex] = createSignal(0);

  const isV2 = () => props.manifest.standard === 'v2';
  const batchId = () => props.manifest.batches?.[0]?.id;

  // The URL is the source of truth for a shared link; the selection signal
  // follows it so the tray on other pages shows the same models. The write is
  // deferred out of the effect's owned scope.
  createEffect(
    () => props.keys.join(','),
    joined => {
      const keys = joined ? joined.split(',') : [];
      onSettled(() => setCompare(keys));
    },
  );
  createEffect(
    () => ({ selected: radarSelection(), keys: props.keys }),
    ({ selected, keys }) => {
      if (selected !== null && !keys.includes(selected)) setRadarSelection(null);
    },
  );

  const modelNames = createMemo(() => new Map(props.leaderboard.models.map(m => [m.key, m.name] as const)));
  const ranks = createMemo(() => rankByScore(props.leaderboard.models));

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

  const unknown = createMemo(() => props.unknownKeys);
  const batches = createMemo(() => new Set(entries().flatMap(e => e.model.batch_ids)));
  const full = () => props.keys.length >= COMPARE_MAX;

  const colorOf = (slot: number) => compareColor(slot);
  const series = (values: (e: Entry) => Array<number | null>): Series[] =>
    entries().map(e => ({
      color: colorOf(e.slot),
      emphasis: hover() === null || hover() === e.slot,
      values: values(e),
    }));
  const names = () => entries().map(e => e.model.name);

  const update = (keys: string[]) => navigate(withBatch(compareHref(keys)), { replace: true });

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

  /**
   * A v2 panel is five ordered sequences. The fallback chunking keeps an
   * older bundle readable when only the flattened seed list is present.
   */
  const sequences = createMemo(() => {
    if (!isV2()) return [];
    const listed = Array.isArray(props.manifest.sequences) ? props.manifest.sequences : [];
    const valid = listed.filter(sequence => Array.isArray(sequence) && sequence.length > 0);
    if (valid.length > 0) return valid;
    const panel = props.manifest.seeds;
    return Array.from(
      { length: Math.ceil(panel.length / V2_SEQUENCE_LENGTH) },
      (_, index) => panel.slice(index * V2_SEQUENCE_LENGTH, (index + 1) * V2_SEQUENCE_LENGTH),
    ).filter(sequence => sequence.length > 0);
  });

  const activeIndex = createMemo(() =>
    Math.min(sequenceIndex(), Math.max(0, sequences().length - 1)),
  );
  const activeSequence = createMemo(() => sequences()[activeIndex()] ?? []);
  const sequenceLength = createMemo(
    () => Math.max(0, ...sequences().map(sequence => sequence.length)) || V2_SEQUENCE_LENGTH,
  );
  const scopeCopy = createMemo(() =>
    formatPair(V2_COPY.scope, {
      sequences: sequences().length,
      games: sequenceLength(),
    }),
  );
  const seedsNote = createMemo(() =>
    formatPair(V2_COPY.seedsNote, {
      total: manifestGameCount(props.manifest) || props.manifest.seeds.length,
      sequences: sequences().length,
      games: sequenceLength(),
    }),
  );
  const selectedSequenceCount = createMemo(
    () => Math.max(0, ...entries().map(e => publishedSequenceCount(e.model))) || sequences().length,
  );

  // Every seed either model played, in panel order or in the order the
  // models met them, which is what the learning curve is about. V2 shows one
  // sequence at a time so the full panel stays readable.
  const seeds = createMemo(() => {
    if (isV2()) return activeSequence();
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

  const sequenceLabels = createMemo(() => {
    const longest = Math.max(0, ...entries().map(e => sequenceScores(e.model.diagnostics).length));
    return Array.from({ length: longest }, (_, index) => `S${index + 1}`);
  });
  const sequenceSeries = createMemo(() => series(e => sequenceScores(e.model.diagnostics)));

  const historyLabels = createMemo(() => {
    const longest = Math.max(
      0,
      ...entries().map(e => e.model.diagnostics?.history_scores?.length ?? 0),
    );
    return Array.from(
      { length: longest },
      (_, index) =>
        `${index * V2_HISTORY_BLOCK + 1}-${index * V2_HISTORY_BLOCK + V2_HISTORY_BLOCK}`,
    );
  });
  const historySeries = createMemo(() =>
    series(e => e.model.diagnostics?.history_scores ?? []),
  );
  const historyGamesLabel = createMemo(() => {
    const counts = entries().map(e => historyBlockGames(e.model)).filter(count => count > 0);
    if (counts.length === 0) return String(V2_HISTORY_BLOCK);
    const min = Math.min(...counts);
    const max = Math.max(...counts);
    return min === max ? String(min) : `${min}–${max}`;
  });
  const historyNote = createMemo(() => {
    const blocks = historyLabels().length || Math.ceil(sequenceLength() / V2_HISTORY_BLOCK);
    const counts = [
      ...new Set(entries().map(e => publishedSequenceCount(e.model)).filter(count => count > 0)),
    ];
    if (counts.length <= 1) {
      const count = counts[0] ?? 0;
      return formatPair(V2_COPY.historyNote, {
        blocks,
        sequences: sequenceCountLabel(count),
        games: count * V2_HISTORY_BLOCK,
      });
    }
    const maxCount = Math.max(...counts);
    return formatPair(V2_COPY.historyNoteMixed, {
      blocks,
      sequences: sequenceCountLabel(maxCount),
      games: maxCount * V2_HISTORY_BLOCK,
    });
  });

  const reachLabels = Array.from({ length: 8 }, (_, index) => `A${index + 1}`);
  const reachSeries = createMemo(() =>
    series(e => {
      const total = Math.max(1, e.model.runs_scored);
      return Array.from(
        { length: 8 },
        (_, index) => (reachCount(e.model, index + 1) / total) * 100,
      );
    }),
  );

  // The first selected model is the reference. The helper subtracts published
  // one-decimal sequence means, never the rounded per-run scores.
  const pairedRows = createMemo(() =>
    pairedSequenceDiffs(
      entries().map(e => ({ key: e.key, diagnostics: e.model.diagnostics })),
    ),
  );
  const pairedNote = createMemo(() =>
    formatPair(V2_COPY.noSignificance, {
      sequences: sequenceCountLabel(pairedRows().length),
    }),
  );

  const v2PerformanceRows = createMemo(() => {
    const list = entries();
    return [
      {
        label: t(COPY.board.reach),
        values: list.map(e => reachShare(e.model)),
        text: (e: Entry) => formatPercent(reachShare(e.model), 0),
        sub: (e: Entry) => `${reachCount(e.model, 8)} / ${e.model.runs_scored}`,
      },
      {
        label: t(COPY.board.floor),
        values: list.map(e => e.model.diagnostics?.floor_score ?? 0),
        text: (e: Entry) =>
          e.model.diagnostics ? e.model.diagnostics.floor_score.toFixed(1) : '—',
      },
      {
        label: t(COPY.board.early),
        values: list.map(e => -(e.model.diagnostics?.early_failure_rate ?? 0)),
        text: (e: Entry) => {
          const count = earlyCount(e.model);
          return count === null ? '—' : `${count} ${t(COPY.batch.games)}`;
        },
        sub: (e: Entry) =>
          e.model.diagnostics ? formatPercent(e.model.diagnostics.early_failure_rate, 1) : '—',
      },
      {
        label: t(COPY.board.late),
        values: list.map(e => lateConversion(e.model) ?? -1),
        text: (e: Entry) => {
          const denominator = lateDenominator(e.model);
          if (denominator === 0) return '—';
          const rate = lateConversion(e.model);
          return `${e.model.wins}/${denominator}${rate === null ? '' : ` · ${formatPercent(rate, 0)}`}`;
        },
      },
      {
        label: t(COPY.board.finalBoss),
        values: list.map(e => e.model.diagnostics?.final_boss_count ?? 0),
        text: (e: Entry) =>
          `${e.model.diagnostics?.final_boss_count ?? 0} / ${e.model.runs_scored}`,
      },
    ];
  });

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
      const values = entries().map(e => Math.round((e.model.axes_mean[key] ?? 0) * 100));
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
        sub: (e: Entry) =>
          isV2()
            ? `${formatPercent(e.model.win_rate, 0)} · ${e.model.runs_scored - e.model.wins} ${t(V2_COPY.notCleared)}`
            : formatPercent(e.model.win_rate, 0),
      },
      {
        label: t(COPY.model.meanAnte),
        values: list.map(e => Number(e.model.mean_ante.toFixed(2))),
        text: (e: Entry) => e.model.mean_ante.toFixed(2),
      },
      {
        label: isV2() ? t(V2_COPY.bestStages) : t(COPY.model.maxAnte),
        values: list.map(e => (isV2() ? bestStages(e.model) : e.model.max_ante)),
        text: (e: Entry) =>
          isV2() ? `${bestStages(e.model)} / 8` : String(e.model.max_ante),
      },
      {
        label: t(COPY.record.worstDepth),
        values: list.map(e => e.model.worst_depth),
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
        values: list.map(e => -Number((e.model.invalid_rate * 100).toFixed(2))),
        text: (e: Entry) => formatPercent(e.model.invalid_rate, 2),
      },
      {
        label: t(COPY.compare.tokensPerRun),
        values: list.map(e => -compactDisplay(totalTokens(e.model.usage) / scored(e))),
        text: (e: Entry) => formatCompact(totalTokens(e.model.usage) / scored(e)),
      },
      {
        label: t(COPY.compare.secondsPerRun),
        values: list.map(e => -durationDisplay(e.model.wall_time_seconds / scored(e))),
        text: (e: Entry) => formatDuration(e.model.wall_time_seconds / scored(e)),
      },
    ];
    return rows.map(row => ({ ...row, lead: leader(row.values) }));
  });

  const copyLink = async () => {
    const url = `${location.origin}${location.pathname}${withBatch(compareHref(props.keys))}`;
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
        <span class="legend-mark mt-1" style={{ color: colorOf(e.slot) }} />
        <button
          type="button"
          class="shrink-0 rounded-full px-2 py-1 text-[11px] leading-none text-ink-3 transition-colors hover:text-ink"
          aria-label={`${t(COPY.compare.remove)} ${e.model.name}`}
          onClick={() => remove(e.key)}
        >
          ✕
        </button>
      </div>
      <a
        href={withBatch(`#/model/${encodeURIComponent(e.key)}`)}
        class="mt-1 block text-[13.5px] leading-[1.3] text-ink hover:text-cobalt"
      >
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
            class="px-3 py-3 align-baseline whitespace-nowrap"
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
      <a href={withBatch('#/')} class="link-quiet text-[12.5px]">
        ← {t(COPY.model.back)}
      </a>

      <header data-reveal class="mt-5 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 class="display text-[28px] text-ink sm:text-[34px]">{t(COPY.compare.title)}</h1>
          <p class="mt-2 text-[12.5px] text-ink-3">{t(COPY.compare.subtitle)}</p>
          <Show when={isV2()}>
            <p class="mt-1.5 text-[12px] text-ink-3">
              <span class="num text-gold">{t(V2_COPY.sameBatch)}</span>
              <Show when={batchId()}>
                <span class="mx-1.5 text-ink-3">·</span>
                <span class="num">{batchId()}</span>
              </Show>
              <span class="mx-1.5 text-ink-3">·</span>
              <span>{scopeCopy()}</span>
            </p>
          </Show>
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
              {props.keys.length}/{COMPARE_MAX}
            </span>
          </button>
          <button type="button" class="pill" onClick={() => void copyLink()}>
            {copied() ? t(COPY.compare.copied) : t(COPY.compare.share)}
          </button>
        </div>
      </header>

      <ProvisionalNote
        class="mt-4"
        models={entries().map(entry => entry.model)}
        totalGames={manifestGameCount(props.manifest)}
      />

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
                  class="pill disabled:cursor-not-allowed disabled:opacity-40"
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
        <p class="mt-4 flex flex-wrap items-baseline gap-x-2 gap-y-1 text-[12.5px] text-ink-3">
          <span>{t(COPY.compare.notFound)}</span>
          <span class="num text-ink-2">{unknown().join(' · ')}</span>
          <span>{t(COPY.compare.unknownIgnored)}</span>
        </p>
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
                      data-highlight={hover() === e.slot}
                      onPointerEnter={() => setHover(e.slot)}
                      onPointerLeave={() => setHover(null)}
                    >
                      <div class="flex items-center gap-3">
                        <span
                          class="num text-[26px] leading-none"
                          style={{ color: toneOf(colorOf(e.slot)) }}
                        >
                          {e.model.score.toFixed(1)}
                          <Show when={e.model.provisional}>
                            <span class="text-gold">*</span>
                          </Show>
                        </span>
                        <span class="num text-[11px] text-ink-3">/ 100</span>
                      </div>
                      <div class="mt-2.5">
                        <DitherMeter
                          value={e.model.score / 100}
                          label={`${e.model.score} / 100`}
                          color={colorOf(e.slot)}
                          delay={ditherDelay(e.slot)}
                        />
                      </div>
                    </td>
                  )}
                </For>
              </tr>
              <Show when={!isV2()}>
                <For each={GROUP_ORDER}>
                  {group => {
                    const values = entries().map(e =>
                      Number(e.model.group_scores[group].toFixed(1)),
                    );
                    return metricRow(
                      `${t(GROUP_LABEL[group])}`,
                      values,
                      e => e.model.group_scores[group].toFixed(1),
                      leader(values),
                      () => `/${groupMax(props.manifest, group)}`,
                    );
                  }}
                </For>
              </Show>
              <For each={facts()}>
                {row => metricRow(row.label, row.values, row.text, row.lead, row.sub)}
              </For>
            </tbody>
          </table>
          <p class="mt-2 text-[11.5px] text-ink-3 md:hidden">{t(COPY.runs.scrollHint)}</p>
        </section>

        {/* V2 run performance replaces the group and axis sections of v1. */}
        <Show when={isV2()}>
          <section data-reveal class="mt-12">
            <div class="flex flex-wrap items-end justify-between gap-3">
              <div>
                <h2 class="display text-[20px] text-ink sm:text-[22px]">
                  {t(COPY.board.diagnostics)}
                </h2>
                <p class="mt-1 text-[12px] text-ink-3">{t(V2_COPY.performanceNote)}</p>
              </div>
              <span class="num text-[11.5px] text-ink-3">
                A1-A8 · {selectedSequenceCount()} × {sequenceLength()}
              </span>
            </div>

            <div class="mt-5 grid gap-4 lg:grid-cols-2">
              <article class="bento-card">
                <div class="flex items-baseline justify-between gap-3">
                  <h3 class="text-[12px] tracking-[0.06em] text-ink-3">{t(V2_COPY.reachTitle)}</h3>
                  <span class="max-w-[220px] text-right text-[10.5px] leading-[1.5] text-ink-3">
                    {t(V2_COPY.reachNote)}
                  </span>
                </div>
                <div class="mt-3">
                  <LineChart
                    labels={reachLabels}
                    series={reachSeries()}
                    format={value => `${Math.round(value)}%`}
                    height={200}
                    empty={t(V2_COPY.noPerformance)}
                  />
                </div>
                <div class="mt-2">
                  <Legend series={reachSeries()} names={names()} onPreview={setHover} />
                </div>
              </article>

              <article class="bento-card">
                <div class="flex items-baseline justify-between gap-3">
                  <h3 class="text-[12px] tracking-[0.06em] text-ink-3">{t(COPY.board.history)}</h3>
                  <span class="num text-[11.5px] text-ink-3">
                    {historyLabels().length} × {historyGamesLabel()}
                  </span>
                </div>
                <div class="mt-3">
                  <LineChart
                    labels={historyLabels()}
                    series={historySeries()}
                    format={value => value.toFixed(1)}
                    height={200}
                    empty={t(V2_COPY.noPerformance)}
                  />
                </div>
                <div class="mt-2">
                  <Legend series={historySeries()} names={names()} onPreview={setHover} />
                </div>
                <p class="mt-3 text-[11.5px] leading-[1.6] text-ink-3">
                  {historyNote()}
                </p>
              </article>
            </div>

            <div class="lb-scroll lb-scroll-plain mt-4">
              <table class="w-full min-w-[560px] border-collapse">
                <thead>
                  <tr class="hairline-b">
                    <th class="sticky-col w-[110px] px-3 py-2.5 text-left text-[11.5px] font-normal tracking-[0.06em] text-ink-3" />
                    <For each={entries()}>
                      {e => (
                        <th
                          scope="col"
                          class="px-3 py-2.5 text-left text-[11.5px] font-normal text-ink-3"
                          style={{ color: toneOf(colorOf(e.slot)) }}
                        >
                          {e.model.name}
                        </th>
                      )}
                    </For>
                  </tr>
                </thead>
                <tbody>
                  <For each={v2PerformanceRows()}>
                    {row => metricRow(row.label, row.values, row.text, -1, row.sub)}
                  </For>
                </tbody>
              </table>
              <p class="mt-2 text-[11.5px] text-ink-3 md:hidden">{t(COPY.runs.scrollHint)}</p>
            </div>
          </section>
        </Show>

        {/* Seed by seed */}
        <section data-reveal class="mt-12">
          <div class="flex flex-wrap items-end justify-between gap-3">
            <div>
              <h2 class="display text-[20px] text-ink sm:text-[22px]">{t(COPY.compare.seeds)}</h2>
              <Show
                when={isV2()}
                fallback={
                  <p class="mt-1 text-[12px] text-ink-3">
                    {seeds().length} {t(COPY.meta.seeds)}
                  </p>
                }
              >
                <p class="mt-1 text-[12px] text-ink-3">
                  <span class="num">S{activeIndex() + 1}</span>
                  <span class="mx-1.5">·</span>
                  <span class="num">
                    {seeds().length} /{' '}
                    {manifestGameCount(props.manifest) || props.manifest.seeds.length}
                  </span>{' '}
                  {t(COPY.batch.games)}
                </p>
                <p class="mt-1 text-[11.5px] text-ink-3">{seedsNote()}</p>
              </Show>
            </div>
            <Show
              when={isV2()}
              fallback={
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
              }
            >
              <div class="seg" role="group" aria-label={t(COPY.board.sequences)}>
                <For each={sequences()}>
                  {(_sequence, index) => (
                    <button
                      type="button"
                      data-active={activeIndex() === index() ? 'true' : 'false'}
                      aria-pressed={activeIndex() === index() ? 'true' : 'false'}
                      onClick={() => {
                        setSequenceIndex(index());
                      }}
                    >
                      S{index() + 1}
                    </button>
                  )}
                </For>
              </div>
            </Show>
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
            <Legend series={series(() => [])} names={names()} onPreview={setHover} />
          </div>
          <div class="lb-scroll lb-scroll-plain mt-5">
            <table class="w-full min-w-[560px] border-collapse">
              <thead>
                <tr class="hairline-b">
                  <th class="sticky-col w-[110px] px-3 py-2.5 text-left text-[11.5px] font-normal tracking-[0.06em] text-ink-3">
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
                        <th scope="row" class="num sticky-col w-[110px] px-3 py-2.5 text-left text-[12.5px] font-normal text-ink-2">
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

        {/* Nine axes (v1 only) */}
        <Show when={!isV2()}>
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
                                  data-highlight={hover() === entries()[i()].slot}
                                  onPointerEnter={() => setHover(entries()[i()].slot)}
                                  onPointerLeave={() => setHover(null)}
                                >
                                  <span
                                    class="min-w-0 flex-1"
                                    style={{ opacity: (hover() ?? row.lead) === i() ? 1 : 0.65 }}
                                  >
                                    <DitherMeter
                                      value={v / 100}
                                      delay={ditherDelay(i())}
                                      color={colorOf(entries()[i()].slot)}
                                    />
                                  </span>
                                  <span
                                    class={[
                                      'num w-[26px] text-right text-[12px]',
                                      row.lead === i() ? 'text-ink' : 'text-ink-2',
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
        </Show>

        {/* Behaviour, with v1 learning or v2 sequence scores beside it. */}
        <section data-reveal class="mt-12 grid grid-cols-1 gap-4 lg:grid-cols-2">
          <article class="bento-card">
            <div class="flex items-baseline justify-between gap-3">
              <h2 class="text-[12px] tracking-[0.06em] text-ink-3">{t(COPY.compare.behavior)}</h2>
              <span class="num text-[11.5px] text-ink-3">0 – 1</span>
            </div>
            <div class="mt-3 flex flex-1 flex-col items-center justify-center">
              <MultiRadar
                label={t(COPY.compare.behavior)}
                labels={radarLabels()}
                series={radarSeries()}
                names={names()}
              />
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

          <Show
            when={isV2()}
            fallback={
              <article class="bento-card">
                <div class="flex items-baseline justify-between gap-3">
                  <h2 class="text-[12px] tracking-[0.06em] text-ink-3">
                    {t(COPY.compare.learning)}
                  </h2>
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
                            <th
                              scope="row"
                              class="sticky-col px-2 py-2 text-left text-[12px] font-normal whitespace-nowrap text-ink-2"
                            >
                              {t(label)}
                            </th>
                            <For each={entries()}>
                              {e => {
                                const l = e.model.learning;
                                const value =
                                  row() === 0 ? l.early_mean : row() === 1 ? l.late_mean : l.delta;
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
                <p class="mt-3 text-[11.5px] leading-[1.6] text-ink-3">
                  {t(COPY.compare.learningNote)}
                </p>
              </article>
            }
          >
            <article class="bento-card">
              <div class="flex items-baseline justify-between gap-3">
                <h2 class="text-[12px] tracking-[0.06em] text-ink-3">{t(COPY.board.sequences)}</h2>
                <span class="num text-[11.5px] text-ink-3">
                  {sequenceLabels().length} × {sequenceLength()}
                </span>
              </div>
              <p class="mt-2 text-[11.5px] leading-[1.6] text-ink-3">
                {t(V2_COPY.sequenceChartNote)}
              </p>
              <div class="mt-3">
                <LineChart
                  labels={sequenceLabels()}
                  series={sequenceSeries()}
                  format={v => v.toFixed(1)}
                  height={200}
                  empty={t(V2_COPY.noPerformance)}
                />
              </div>
              <div class="mt-2">
                <Legend series={sequenceSeries()} names={names()} onPreview={setHover} />
              </div>
            </article>
          </Show>
        </section>

        <Show when={isV2()}>
          <section data-reveal class="mt-8">
            <div class="flex flex-wrap items-end justify-between gap-3">
              <div>
                <h2 class="display text-[20px] text-ink sm:text-[22px]">
                  {t(V2_COPY.sequenceTitle)}
                </h2>
                <p class="mt-1 text-[12px] text-ink-3">{t(V2_COPY.pairedNote)}</p>
              </div>
              <span class="num text-[11.5px] text-ink-3">Δ ±0.1</span>
            </div>

            <Show
              when={entries().length > 1}
              fallback={
                <p class="mt-4 rounded-[12px] bg-elevated px-4 py-3 text-[12.5px] text-ink-3">
                  {t(V2_COPY.pairedEmpty)}
                </p>
              }
            >
              <Show
                when={pairedRows().length > 0}
                fallback={
                  <p class="mt-4 rounded-[12px] bg-elevated px-4 py-3 text-[12.5px] text-ink-3">
                    {t(V2_COPY.pairedNoCommon)}
                  </p>
                }
              >
              <div class="lb-scroll lb-scroll-plain mt-4">
                <table class="w-full min-w-[720px] border-collapse">
                  <thead>
                    <tr class="hairline-b">
                      <th class="sticky-col w-[72px] px-3 py-2.5 text-left text-[11.5px] font-normal tracking-[0.06em] text-ink-3">
                        {t(V2_COPY.sequence)}
                      </th>
                      <th
                        scope="col"
                        class="px-3 py-2.5 text-right text-[11.5px] font-normal"
                        style={{ color: toneOf(colorOf(entries()[0].slot)) }}
                      >
                        <span class="inline-flex flex-wrap items-center justify-end gap-1.5">
                          <span>{entries()[0].model.name}</span>
                          <span class="rounded-full bg-gold/12 px-1.5 py-0.5 text-[9.5px] tracking-[0.06em] text-gold">
                            {t(V2_COPY.reference)}
                          </span>
                        </span>
                      </th>
                      <For each={entries().slice(1)}>
                        {e => (
                          <th
                            scope="col"
                            class="px-3 py-2.5 text-right text-[11.5px] font-normal"
                            style={{ color: toneOf(colorOf(e.slot)) }}
                          >
                            {e.model.name}
                          </th>
                        )}
                      </For>
                    </tr>
                  </thead>
                  <tbody>
                    <For each={pairedRows()}>
                      {row => (
                        <tr class="hairline-b">
                          <th
                            scope="row"
                            class="num sticky-col w-[72px] px-3 py-3 text-left text-[12.5px] font-normal text-ink-2"
                          >
                            S{row.sequence}
                          </th>
                          <td class="num px-3 py-3 text-right align-baseline text-[14px] text-ink">
                            {row.reference !== null ? row.reference.toFixed(1) : '—'}
                          </td>
                          <For each={row.challengers}>
                            {(cell, index) => {
                              const model = () => entries()[index() + 1];
                              const direction = () =>
                                cell.delta === null ? null : directionOf(cell.delta);
                              return (
                                <td class="px-3 py-3 text-right align-baseline">
                                  <div
                                    class="num text-[14px]"
                                    style={{ color: toneOf(colorOf(model().slot)) }}
                                  >
                                    {cell.score !== null ? cell.score.toFixed(1) : '—'}
                                  </div>
                                  <Show
                                    when={cell.delta !== null}
                                    fallback={
                                      <div class="mt-1 text-[11px] text-ink-3">—</div>
                                    }
                                  >
                                    <div
                                      class={[
                                        'mt-1 flex flex-wrap items-baseline justify-end gap-x-1.5 text-[11px]',
                                        direction()!.tone,
                                      ].join(' ')}
                                    >
                                      <span class="num">Δ {formatSigned(cell.delta!)}</span>
                                      <span>{direction()!.label}</span>
                                    </div>
                                  </Show>
                                </td>
                              );
                            }}
                          </For>
                        </tr>
                      )}
                    </For>
                  </tbody>
                </table>
                <p class="mt-2 text-[11.5px] text-ink-3 md:hidden">{t(COPY.runs.scrollHint)}</p>
              </div>
              <p class="mt-3 text-[11.5px] leading-[1.6] text-ink-3">
                {pairedNote()}
              </p>
              </Show>
            </Show>
          </section>
        </Show>

        <div class="mt-10 flex flex-wrap items-center gap-3">
          <button type="button" class="pill" onClick={() => navigate(withBatch('#/'))}>
            ← {t(COPY.model.back)}
          </button>
          <button
            type="button"
            class="pill"
            onClick={() =>
              navigate(
                withBatch(`#/runs?m=${props.keys.map(encodeURIComponent).join(',')}`),
              )
            }
          >
            {t(COPY.nav.runs)}
          </button>
        </div>
      </Show>
    </main>
  );
};
