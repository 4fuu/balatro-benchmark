import { formatDuration, formatInt, formatPercent } from './format';
import type { ModelDetail, RunIndexEntry } from './types';

export interface RunMetricRow {
  label: { zh: string; en: string };
  value: number | null;
  format: (n: number) => string;
}

export interface RunMetricGroup {
  title: { zh: string; en: string };
  rows: RunMetricRow[];
}

const isFiniteNumber = (value: unknown): value is number =>
  typeof value === 'number' && Number.isFinite(value);

const sum = (values: number[]): number => values.reduce((total, value) => total + value, 0);

function sumOf(
  entries: RunIndexEntry[],
  read: (entry: RunIndexEntry) => number | null,
): number | null {
  let total = 0;
  for (const entry of entries) {
    const value = read(entry);
    if (value === null) return null;
    total += value;
  }
  return total;
}

const usageField = (
  entry: RunIndexEntry,
  key: 'input' | 'output' | 'reasoning' | 'cache_read',
): number | null => {
  const value = entry.usage?.[key];
  return isFiniteNumber(value) ? value : null;
};

const cacheWriteField = (entry: RunIndexEntry): number | null => {
  const value = entry.usage?.cache_write;
  if (value === undefined) return 0;
  return isFiniteNumber(value) ? value : null;
};

const ratio = (numerator: number | null, denominator: number | null): number | null =>
  numerator === null || denominator === null || denominator === 0 ? null : numerator / denominator;

const perRun = (total: number | null, count: number): number | null =>
  total === null || count <= 0 ? null : total / count;

const shareFormat = (n: number): string =>
  n > 0 && n < 0.001 ? '<0.1%' : formatPercent(n, 1);

const fixed = (digits: number) => (n: number): string => n.toFixed(digits);

const formatThroughput = (n: number): string => `${n.toFixed(1)} tok/s`;

/**
 * Summarizes one already-selected run sample against the full run index.
 *
 * Returns null when the sample is empty, includes an unscored run, or any
 * sampled run is missing from the index or disagrees on model, seed, or scored
 * status. Individual rows return null for undefined ratios or unavailable
 * source fields; missing data is never treated as zero. Token totals are
 * `input + output + cache_read + cache_write`; `reasoning` is already inside
 * `output`.
 */
export function summarizeRuns(
  sample: Pick<ModelDetail, 'key' | 'name' | 'runs'>,
  index: RunIndexEntry[],
): RunMetricGroup[] | null {
  if (sample.runs.length === 0) return null;
  const byRunId = new Map(index.map(entry => [entry.run_id, entry]));
  const matched: RunIndexEntry[] = [];
  for (const ref of sample.runs) {
    const entry = byRunId.get(ref.run_id);
    if (
      !entry ||
      !ref.scored ||
      !entry.scored ||
      entry.model_key !== sample.key ||
      entry.seed !== ref.seed ||
      entry.scored !== ref.scored
    ) {
      return null;
    }
    matched.push(entry);
  }

  const count = matched.length;
  const scores = matched.map(entry => entry.score);
  const validScores = scores.every(isFiniteNumber);
  const sortedScores = validScores ? [...(scores as number[])].sort((a, b) => a - b) : [];
  const scoreSum = validScores ? sum(scores as number[]) : null;
  const medianScore = validScores
    ? count % 2 === 1
      ? sortedScores[Math.floor(count / 2)]
      : (sortedScores[count / 2 - 1] + sortedScores[count / 2]) / 2
    : null;
  const lowestScore = validScores ? sortedScores[0] : null;
  const scoreStdDev =
    validScores && scoreSum !== null
      ? Math.sqrt(
          sum((scores as number[]).map(score => (score - scoreSum / count) ** 2)) / count,
        )
      : null;

  const wins = matched.filter(entry => entry.won).length;
  const output = sumOf(matched, entry => usageField(entry, 'output'));
  const reasoning = sumOf(matched, entry => usageField(entry, 'reasoning'));
  const nonReasoning =
    output === null || reasoning === null ? null : output - reasoning;
  const rounds = sumOf(matched, entry => (isFiniteNumber(entry.rounds) ? entry.rounds : null));
  const wallTime = sumOf(matched, entry =>
    isFiniteNumber(entry.wall_time_seconds) ? entry.wall_time_seconds : null,
  );

  const input = sumOf(matched, entry => usageField(entry, 'input'));
  const cacheRead = sumOf(matched, entry => usageField(entry, 'cache_read'));
  const cacheWrite = sumOf(matched, cacheWriteField);
  const totalTokensSum =
    input === null || output === null || cacheRead === null || cacheWrite === null
      ? null
      : input + output + cacheRead + cacheWrite;
  const pointsPerMillionOutput = ratio(
    scoreSum === null ? null : scoreSum * 1_000_000,
    output,
  );
  const winsPerMillionOutput = ratio(wins * 1_000_000, output);
  const toolCalls = sumOf(matched, entry =>
    isFiniteNumber(entry.tool_calls) ? entry.tool_calls : null,
  );
  const invalidToolCalls = sumOf(matched, entry =>
    isFiniteNumber(entry.invalid_tool_calls) ? entry.invalid_tool_calls : null,
  );

  return [
    {
      title: { zh: '输出效率', en: 'Output efficiency' },
      rows: [
        {
          label: { zh: '局均输出', en: 'Output / game' },
          value: perRun(output, count),
          format: formatInt,
        },
        {
          label: { zh: '局均推理', en: 'Reasoning / game' },
          value: perRun(reasoning, count),
          format: formatInt,
        },
        {
          label: { zh: '局均非推理输出', en: 'Other output / game' },
          value: perRun(nonReasoning, count),
          format: formatInt,
        },
        {
          label: { zh: '每回合输出', en: 'Output / round' },
          value: ratio(output, rounds),
          format: formatInt,
        },
        {
          label: { zh: '推理占输出比', en: 'Reasoning share' },
          value: ratio(reasoning, output),
          format: shareFormat,
        },
      ],
    },
    {
      title: { zh: '得分与稳定性', en: 'Score & stability' },
      rows: [
        {
          label: { zh: '每百万输出得分', en: 'Points / 1M output' },
          value: pointsPerMillionOutput,
          format: fixed(1),
        },
        {
          label: { zh: '每百万输出胜场', en: 'Wins / 1M output' },
          value: winsPerMillionOutput,
          format: fixed(2),
        },
        {
          label: { zh: '得分中位数', en: 'Median score' },
          value: medianScore,
          format: fixed(1),
        },
        {
          label: { zh: '分数标准差', en: 'Score std dev' },
          value: scoreStdDev,
          format: fixed(1),
        },
        {
          label: { zh: '最低分', en: 'Lowest score' },
          value: lowestScore,
          format: fixed(1),
        },
      ],
    },
    {
      title: { zh: '输入与缓存', en: 'Input & cache' },
      rows: [
        {
          label: { zh: '局均总 Token', en: 'Total tokens / game' },
          value: perRun(totalTokensSum, count),
          format: formatInt,
        },
        {
          label: { zh: '局均输入（不含缓存）', en: 'Input / game (excl. cache)' },
          value: perRun(input, count),
          format: formatInt,
        },
        {
          label: { zh: '局均缓存读取', en: 'Cache read / game' },
          value: perRun(cacheRead, count),
          format: formatInt,
        },
        {
          label: { zh: '缓存读取占比（占总 Token）', en: 'Cache read share (of total tokens)' },
          value: ratio(cacheRead, totalTokensSum),
          format: shareFormat,
        },
        {
          label: { zh: '输入输出比（输入不含缓存）', en: 'Input / output (input excl. cache)' },
          value: ratio(input, output),
          format: fixed(2),
        },
      ],
    },
    {
      title: { zh: '工具与时间', en: 'Tool & time' },
      rows: [
        {
          label: { zh: '局均工具调用', en: 'Tool calls / game' },
          value: perRun(toolCalls, count),
          format: formatInt,
        },
        {
          label: { zh: '每回合工具调用', en: 'Tool calls / round' },
          value: ratio(toolCalls, rounds),
          format: fixed(1),
        },
        {
          label: { zh: '无效调用率', en: 'Invalid calls' },
          value: ratio(invalidToolCalls, toolCalls),
          format: (n: number) => formatPercent(n, 2),
        },
        {
          label: { zh: '整局吞吐', en: 'End-to-end throughput' },
          value: ratio(output, wallTime),
          format: formatThroughput,
        },
        {
          label: { zh: '局均耗时', en: 'Time / game' },
          value: perRun(wallTime, count),
          format: formatDuration,
        },
      ],
    },
  ];
}
