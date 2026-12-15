import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { summarizeRuns, type RunMetricGroup } from '../src/lib/runMetrics';
import type { ModelDetail, ModelRunRef, RunIndexEntry, RunDetail } from '../src/lib/types';

const baseEntry = (overrides: Partial<RunIndexEntry> = {}): RunIndexEntry => ({
  run_id: 'run-1',
  model_key: 'model-a',
  seed: 'SEED1',
  scored: true,
  replay_verified: true,
  won: false,
  depth: 3,
  max_ante: 4,
  rounds: 5,
  score: 20,
  best_hand: 100,
  best_hand_type: 'Pair',
  usage: {
    input: 10,
    output: 100,
    reasoning: 40,
    cache_read: 300,
    cache_write: 5,
    // Deliberately wrong vendor total: the module must derive the sum itself.
    total: 999999,
  },
  output: 100,
  reasoning: 40,
  wall_time_seconds: 20,
  tool_calls: 8,
  invalid_tool_calls: 1,
  ...overrides,
});

const refFor = (entry: RunIndexEntry): ModelRunRef => ({
  run_id: entry.run_id,
  seed: entry.seed,
  score: entry.scored ? entry.score : null,
  depth: entry.depth,
  won: entry.won,
  scored: entry.scored,
  replay_verified: entry.replay_verified,
});

const sampleFor = (entries: RunIndexEntry[]): Pick<ModelDetail, 'key' | 'name' | 'runs'> => ({
  key: entries[0]?.model_key ?? 'model-a',
  name: 'Model A',
  runs: entries.map(refFor),
});

const rowOf = (groups: RunMetricGroup[], groupTitle: string, rowLabel: string) => {
  const group = groups.find(item => item.title.en === groupTitle);
  assert.ok(group, `missing group: ${groupTitle}`);
  const row = group.rows.find(item => item.label.en === rowLabel);
  assert.ok(row, `missing row: ${rowLabel}`);
  return row;
};

const assertClose = (actual: number | null, expected: number, epsilon = 1e-9) => {
  assert.notEqual(actual, null);
  assert.ok(
    Math.abs((actual as number) - expected) <= epsilon,
    `expected ${expected}, received ${actual}`,
  );
};

test('computes all four metric groups from exactly the sampled runs', () => {
  const run1 = baseEntry({
    run_id: 'run-1',
    seed: 'SEED1',
    won: true,
    score: 50,
    rounds: 4,
    wall_time_seconds: 20,
    tool_calls: 8,
    invalid_tool_calls: 1,
  });
  const run2 = baseEntry({
    run_id: 'run-2',
    seed: 'SEED2',
    score: 0,
    won: false,
    rounds: 6,
    wall_time_seconds: 30,
    tool_calls: 12,
    invalid_tool_calls: 3,
    usage: {
      input: 20,
      output: 200,
      reasoning: 100,
      cache_read: 600,
      cache_write: 0,
      total: 1,
    },
    output: 200,
    reasoning: 100,
  });
  const outsider = baseEntry({
    run_id: 'run-other',
    model_key: 'model-b',
    seed: 'OTHER',
    score: 100,
    won: true,
  });

  const groups = summarizeRuns(sampleFor([run1, run2]), [outsider, run2, run1]);
  assert.ok(groups);
  assert.deepEqual(
    groups.map(group => group.title),
    [
      { zh: '输出效率', en: 'Output efficiency' },
      { zh: '得分与稳定性', en: 'Score & stability' },
      { zh: '输入与缓存', en: 'Input & cache' },
      { zh: '工具与时间', en: 'Tool & time' },
    ],
  );
  assert.deepEqual(
    groups.map(group => group.rows.map(row => row.label.en)),
    [
      [
        'Output / game',
        'Reasoning / game',
        'Other output / game',
        'Output / round',
        'Reasoning share',
      ],
      ['Points / 1M output', 'Wins / 1M output', 'Median score', 'Score std dev', 'Lowest score'],
      ['Total tokens / game', 'Input / game (excl. cache)', 'Cache read / game', 'Cache read share (of total tokens)', 'Input / output (input excl. cache)'],
      ['Tool calls / game', 'Tool calls / round', 'Invalid calls', 'End-to-end throughput', 'Time / game'],
    ],
  );

  assertClose(rowOf(groups, 'Output efficiency', 'Output / game').value, 150);
  assertClose(rowOf(groups, 'Output efficiency', 'Reasoning / game').value, 70);
  assertClose(rowOf(groups, 'Output efficiency', 'Other output / game').value, 80);
  assertClose(rowOf(groups, 'Output efficiency', 'Output / round').value, 30);
  assertClose(rowOf(groups, 'Output efficiency', 'Reasoning share').value, 140 / 300);

  assertClose(rowOf(groups, 'Score & stability', 'Points / 1M output').value, 50_000_000 / 300);
  assertClose(rowOf(groups, 'Score & stability', 'Wins / 1M output').value, 1_000_000 / 300);
  assertClose(rowOf(groups, 'Score & stability', 'Median score').value, 25);
  assertClose(rowOf(groups, 'Score & stability', 'Score std dev').value, 25);
  assertClose(rowOf(groups, 'Score & stability', 'Lowest score').value, 0);

  assertClose(rowOf(groups, 'Input & cache', 'Total tokens / game').value, 617.5);
  assertClose(rowOf(groups, 'Input & cache', 'Input / game (excl. cache)').value, 15);
  assertClose(rowOf(groups, 'Input & cache', 'Cache read / game').value, 450);
  assertClose(rowOf(groups, 'Input & cache', 'Cache read share (of total tokens)').value, 900 / 1235);
  assertClose(rowOf(groups, 'Input & cache', 'Input / output (input excl. cache)').value, 0.1);

  assertClose(rowOf(groups, 'Tool & time', 'Tool calls / game').value, 10);
  assertClose(rowOf(groups, 'Tool & time', 'Tool calls / round').value, 2);
  assertClose(rowOf(groups, 'Tool & time', 'Invalid calls').value, 4 / 20);
  assertClose(rowOf(groups, 'Tool & time', 'End-to-end throughput').value, 6);
  assertClose(rowOf(groups, 'Tool & time', 'Time / game').value, 25);
});

test('zero scores and zero wins are valid values rather than missing data', () => {
  const entry = baseEntry({
    score: 0,
    won: false,
    usage: {
      input: 10,
      output: 100,
      reasoning: 0,
      cache_read: 0,
      cache_write: 0,
      total: 0,
    },
    output: 100,
    reasoning: 0,
  });
  const groups = summarizeRuns(sampleFor([entry]), [entry]);
  assert.ok(groups);
  assertClose(rowOf(groups, 'Score & stability', 'Points / 1M output').value, 0);
  assertClose(rowOf(groups, 'Score & stability', 'Wins / 1M output').value, 0);
  assertClose(rowOf(groups, 'Score & stability', 'Median score').value, 0);
  assertClose(rowOf(groups, 'Score & stability', 'Score std dev').value, 0);
  assertClose(rowOf(groups, 'Score & stability', 'Lowest score').value, 0);
  assert.equal(rowOf(groups, 'Score & stability', 'Wins / 1M output').format(0), '0.00');
});

test('display formats follow the repository conventions', () => {
  const run1 = baseEntry({
    run_id: 'run-1',
    score: 50,
    won: true,
    rounds: 4,
    wall_time_seconds: 20,
    tool_calls: 8,
    invalid_tool_calls: 1,
  });
  const run2 = baseEntry({
    run_id: 'run-2',
    seed: 'SEED2',
    score: 0,
    rounds: 6,
    wall_time_seconds: 30,
    tool_calls: 12,
    invalid_tool_calls: 3,
    usage: {
      input: 20,
      output: 200,
      reasoning: 100,
      cache_read: 600,
      cache_write: 0,
      total: 0,
    },
    output: 200,
    reasoning: 100,
  });
  const groups = summarizeRuns(sampleFor([run1, run2]), [run1, run2]);
  assert.ok(groups);
  const formatted = (group: string, row: string) => {
    const metric = rowOf(groups, group, row);
    assert.notEqual(metric.value, null);
    return metric.format(metric.value as number);
  };

  assert.equal(formatted('Output efficiency', 'Output / game'), '150');
  assert.equal(formatted('Output efficiency', 'Reasoning share'), '46.7%');
  assert.equal(formatted('Score & stability', 'Points / 1M output'), '166666.7');
  assert.equal(formatted('Score & stability', 'Wins / 1M output'), '3333.33');
  assert.equal(formatted('Score & stability', 'Score std dev'), '25.0');
  assert.equal(formatted('Input & cache', 'Cache read share (of total tokens)'), '72.9%');
  assert.equal(formatted('Input & cache', 'Input / output (input excl. cache)'), '0.10');
  assert.equal(formatted('Tool & time', 'Invalid calls'), '20.00%');
  assert.equal(formatted('Tool & time', 'End-to-end throughput'), '6.0 tok/s');
  assert.equal(formatted('Tool & time', 'Time / game'), '25s');
});

test('returns null when the sample is empty or any run disagrees with the index', () => {
  const entry = baseEntry({ run_id: 'run-1', seed: 'SEED1', scored: true });
  const sample = sampleFor([entry]);

  assert.equal(summarizeRuns({ ...sample, runs: [] }, [entry]), null);
  assert.equal(summarizeRuns(sample, []), null);
  assert.equal(
    summarizeRuns(sample, [{ ...entry, model_key: 'model-b' }]),
    null,
  );
  assert.equal(summarizeRuns(sample, [{ ...entry, seed: 'SEED2' }]), null);
  assert.equal(
    summarizeRuns(sample, [{ ...entry, scored: false, score: null, replay_verified: false }]),
    null,
  );
  assert.equal(
    summarizeRuns(
      { ...sample, runs: [{ ...refFor(entry), scored: false }] },
      [entry],
    ),
    null,
  );
});

test('missing sources and zero denominators stay null instead of zero', () => {
  const zeroes = baseEntry({
    score: 0,
    won: false,
    rounds: 0,
    wall_time_seconds: 0,
    tool_calls: 0,
    invalid_tool_calls: 0,
    usage: {
      input: 0,
      output: 0,
      reasoning: 0,
      cache_read: 0,
      cache_write: 0,
      total: 0,
    },
    output: 0,
    reasoning: 0,
  });
  const groups = summarizeRuns(sampleFor([zeroes]), [zeroes]);
  assert.ok(groups);
  assert.equal(rowOf(groups, 'Output efficiency', 'Output / round').value, null);
  assert.equal(rowOf(groups, 'Output efficiency', 'Reasoning share').value, null);
  assert.equal(rowOf(groups, 'Score & stability', 'Points / 1M output').value, null);
  assert.equal(rowOf(groups, 'Score & stability', 'Wins / 1M output').value, null);
  assert.equal(rowOf(groups, 'Input & cache', 'Cache read share (of total tokens)').value, null);
  assert.equal(rowOf(groups, 'Input & cache', 'Input / output (input excl. cache)').value, null);
  assert.equal(rowOf(groups, 'Tool & time', 'Tool calls / round').value, null);
  assert.equal(rowOf(groups, 'Tool & time', 'Invalid calls').value, null);
  assert.equal(rowOf(groups, 'Tool & time', 'End-to-end throughput').value, null);
  assertClose(rowOf(groups, 'Score & stability', 'Median score').value, 0);
  assertClose(rowOf(groups, 'Score & stability', 'Score std dev').value, 0);
  assertClose(rowOf(groups, 'Output efficiency', 'Output / game').value, 0);
  assertClose(rowOf(groups, 'Tool & time', 'Tool calls / game').value, 0);

  const missingSource = {
    ...baseEntry({ score: 10, won: true }),
    usage: undefined,
    wall_time_seconds: undefined,
    tool_calls: undefined,
    invalid_tool_calls: undefined,
  } as unknown as RunIndexEntry;
  const partial = summarizeRuns(sampleFor([missingSource]), [missingSource]);
  assert.ok(partial);
  assert.equal(rowOf(partial, 'Output efficiency', 'Output / game').value, null);
  assert.equal(rowOf(partial, 'Input & cache', 'Total tokens / game').value, null);
  assert.equal(rowOf(partial, 'Tool & time', 'Tool calls / game').value, null);
  assert.equal(rowOf(partial, 'Tool & time', 'Time / game').value, null);
  assertClose(rowOf(partial, 'Score & stability', 'Median score').value, 10);
});

test('rejects an unscored sample', () => {
  const unscored = baseEntry({
    scored: false,
    replay_verified: false,
    score: null,
    won: false,
    usage: {
      input: 10,
      output: 100,
      reasoning: 40,
      cache_read: 300,
      cache_write: 0,
      total: 0,
    },
    output: 100,
    reasoning: 40,
  });
  assert.equal(summarizeRuns(sampleFor([unscored]), [unscored]), null);
});

test('median score uses the middle value and averages two middle values for even counts', () => {
  const entriesFor = (scores: number[]) =>
    scores.map((score, index) =>
      baseEntry({ run_id: `run-${index}`, seed: `SEED${index}`, score }),
    );

  const oddEntries = entriesFor([0, 10, 100]);
  const odd = summarizeRuns(sampleFor(oddEntries), oddEntries);
  assert.ok(odd);
  assertClose(rowOf(odd, 'Score & stability', 'Median score').value, 10);

  const evenEntries = entriesFor([0, 10, 80, 100]);
  const even = summarizeRuns(sampleFor(evenEntries), evenEntries);
  assert.ok(even);
  const median = rowOf(even, 'Score & stability', 'Median score');
  assertClose(median.value, 45);
  assert.equal(median.format(median.value as number), '45.0');
});

test('a missing usage field only clears metrics that depend on it', () => {
  const entry = baseEntry({
    usage: {
      input: 10,
      output: 100,
      reasoning: 40,
      cache_write: 0,
      total: 0,
    } as unknown as RunIndexEntry['usage'],
    rounds: 4,
    wall_time_seconds: 20,
    tool_calls: 8,
    invalid_tool_calls: 1,
  });
  const groups = summarizeRuns(sampleFor([entry]), [entry]);
  assert.ok(groups);
  assertClose(rowOf(groups, 'Output efficiency', 'Output / game').value, 100);
  assertClose(rowOf(groups, 'Output efficiency', 'Reasoning / game').value, 40);
  assertClose(rowOf(groups, 'Input & cache', 'Input / game (excl. cache)').value, 10);
  assert.equal(rowOf(groups, 'Input & cache', 'Total tokens / game').value, null);
  assert.equal(rowOf(groups, 'Input & cache', 'Cache read / game').value, null);
  assert.equal(
    rowOf(groups, 'Input & cache', 'Cache read share (of total tokens)').value,
    null,
  );
  assertClose(rowOf(groups, 'Input & cache', 'Input / output (input excl. cache)').value, 0.1);
  assertClose(rowOf(groups, 'Tool & time', 'Tool calls / game').value, 8);
  assertClose(rowOf(groups, 'Tool & time', 'End-to-end throughput').value, 5);
  assertClose(rowOf(groups, 'Tool & time', 'Time / game').value, 20);
});

const batchDir = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  '../../results/v1/batches/v2-20261212',
);

const toIndex = (run: RunDetail): RunIndexEntry => ({
  run_id: run.run_id,
  model_key: run.model_key,
  seed: run.seed,
  scored: run.scored,
  replay_verified: run.replay_verified,
  won: run.outcome.won,
  depth: run.outcome.depth,
  max_ante: run.outcome.max_ante,
  rounds: run.outcome.rounds_played,
  score: run.score,
  best_hand: run.outcome.best_hand,
  best_hand_type: run.outcome.best_hand_type,
  usage: run.usage,
  output: run.usage.output,
  reasoning: run.usage.reasoning,
  wall_time_seconds: run.outcome.wall_time_seconds,
  tool_calls: run.outcome.tool_calls,
  invalid_tool_calls: run.outcome.invalid_tool_calls,
});

test('real DeepSeek shared S1 sample produces the expected metrics', () => {
  const manifest = JSON.parse(readFileSync(path.join(batchDir, 'manifest.json'), 'utf8'));
  const activeSeeds: string[] = manifest.sequences[0];
  const model = (key: string): ModelDetail =>
    JSON.parse(readFileSync(path.join(batchDir, 'models', `${key}.json`), 'utf8'));
  const models = {
    'deepseek-flash': model('deepseek-flash'),
    'deepseek-flash-1214': model('deepseek-flash-1214'),
  } as const;
  const samples = Object.fromEntries(
    Object.entries(models).map(([key, detail]) => [
      key,
      {
        key,
        name: detail.name,
        runs: detail.runs.filter(run => activeSeeds.includes(run.seed)),
      },
    ]),
  ) as Record<keyof typeof models, Pick<ModelDetail, 'key' | 'name' | 'runs'>>;
  const index = Object.values(samples)
    .flatMap(sample => sample.runs)
    .map(ref => toIndex(JSON.parse(readFileSync(path.join(batchDir, 'runs', `${ref.run_id}.json`), 'utf8'))));

  const expected = {
    'deepseek-flash': {
      'Output / game': 107489.75,
      'Reasoning / game': 90354.45,
      'Other output / game': 17135.3,
      'Output / round': 5732.786666666667,
      'Reasoning share': 0.8405866605885678,
      'Points / 1M output': 592.0564518942505,
      'Wins / 1M output': 1.8606425263804223,
      'Median score': 53.4,
      'Score std dev': 25.243521941282278,
      'Lowest score': 6.3,
      'Total tokens / game': 26935270.75,
      'Input / game (excl. cache)': 203755.4,
      'Cache read / game': 26624025.6,
      'Cache read share (of total tokens)': 0.9884446994096022,
      'Input / output (input excl. cache)': 1.8955798110982676,
      'Tool calls / game': 193.3,
      'Tool calls / round': 10.309333333333333,
      'Invalid calls': 0.007501293326435592,
      'End-to-end throughput': 59.83122256946505,
      'Time / game': 1796.5494499999998,
    },
    'deepseek-flash-1214': {
      'Output / game': 92039.3,
      'Reasoning / game': 77249.1,
      'Other output / game': 14790.2,
      'Output / round': 4556.4009900990095,
      'Reasoning share': 0.8393056009769739,
      'Points / 1M output': 887.3383435119563,
      'Wins / 1M output': 5.975708202908975,
      'Median score': 100,
      'Score std dev': 24.849327958719527,
      'Lowest score': 27,
      'Total tokens / game': 29447591.55,
      'Input / game (excl. cache)': 146547.45,
      'Cache read / game': 29209004.8,
      'Cache read share (of total tokens)': 0.9918979197468528,
      'Input / output (input excl. cache)': 1.5922269074188962,
      'Tool calls / game': 217.3,
      'Tool calls / round': 10.757425742574258,
      'Invalid calls': 0.007132995858260469,
      'End-to-end throughput': 80.50677669459786,
      'Time / game': 1143.2491000000002,
    },
  } as const;

  for (const key of Object.keys(models) as Array<keyof typeof models>) {
    const sample = samples[key];
    assert.equal(sample.runs.length, 20);
    assert.deepEqual(
      sample.runs.map(run => run.seed).sort(),
      [...activeSeeds].sort(),
    );
    const groups = summarizeRuns(sample, index);
    assert.ok(groups, `${key} sample should be complete`);
    assert.equal(groups.length, 4);
    const rows = groups.flatMap(group => group.rows);
    assert.equal(rows.length, 20);
    for (const [label, expectedValue] of Object.entries(expected[key])) {
      const row = rows.find(item => item.label.en === label);
      assert.ok(row, `missing ${key} row ${label}`);
      assertClose(row.value, expectedValue, 1e-6);
    }
    const throughput = rows.find(item => item.label.en === 'End-to-end throughput');
    assert.ok(throughput);
    assert.notEqual(throughput.value, null);
    assert.equal(
      throughput.format(throughput.value as number),
      key === 'deepseek-flash' ? '59.8 tok/s' : '80.5 tok/s',
    );
  }
});
