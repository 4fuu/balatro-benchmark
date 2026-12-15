import assert from 'node:assert/strict';
import test from 'node:test';
import { pairedSequenceDiffs } from '../src/lib/compare';
import type { ModelDetail, ModelRunRef } from '../src/lib/types';

const seedGroup = (prefix: string, group: number): string[] =>
  Array.from({ length: 20 }, (_, index) => `${prefix}${group}${String(index).padStart(2, '0')}`);

interface ModelOptions {
  scores?: number[];
  score?: (seed: string, group: number, index: number) => number | null;
  scored?: (seed: string, group: number, index: number) => boolean;
  noDiagnostics?: boolean;
}

function makeModel(
  key: string,
  groups: string[][],
  options: ModelOptions = {},
): ModelDetail {
  const scores = options.scores ?? groups.map((_, index) => 10 + index);
  const runs: ModelRunRef[] = groups.flatMap((seeds, groupIndex) =>
    seeds.map((seed, index) => ({
      run_id: `${key}-${groupIndex}-${index}`,
      seed,
      score: options.score ? options.score(seed, groupIndex, index) : 5,
      depth: 1,
      won: false,
      scored: options.scored ? options.scored(seed, groupIndex, index) : true,
      replay_verified: true,
    })),
  );
  return {
    key,
    name: key,
    runs,
    diagnostics: options.noDiagnostics
      ? undefined
      : {
          reach_counts: [runs.length, 0, 0, 0, 0, 0, 0, 0],
          final_boss_count: 0,
          early_failure_rate: 0,
          late_conversion: null,
          floor_score: 0,
          sequence_scores: scores,
          history_scores: [0, 0, 0, 0],
        },
  } as ModelDetail;
}

test('pairs identical complete groups and uses published sequence means for deltas', () => {
  const g1 = seedGroup('AA', 1);
  const g2 = seedGroup('AA', 2);
  const a = makeModel('a', [g1, g2], { scores: [10.0, 20.0], score: () => 0 });
  const b = makeModel('b', [g1, g2], { scores: [12.1, 17.6], score: () => 100 });

  const rows = pairedSequenceDiffs([a, b]);

  assert.deepEqual(rows.map(row => row.sequence), [1, 2]);
  assert.deepEqual(rows[0].seeds, g1);
  assert.equal(rows[0].reference, 10.0);
  assert.deepEqual(rows[0].challengers, [{ key: 'b', score: 12.1, delta: 2.1 }]);
  assert.deepEqual(rows[1].challengers, [{ key: 'b', score: 17.6, delta: -2.4 }]);
});

test('keeps original group numbers when a same-numbered group has different seeds', () => {
  const groups = [1, 2, 3].map(group => seedGroup('BB', group));
  const changed = [...groups[1].slice(0, 7), 'BB2DIFF', ...groups[1].slice(8)];
  const a = makeModel('a', groups, { scores: [10, 20, 30] });
  const b = makeModel('b', [groups[0], changed, groups[2]], { scores: [11, 21, 31] });

  const rows = pairedSequenceDiffs([a, b]);

  assert.deepEqual(rows.map(row => row.sequence), [1, 3]);
  assert.deepEqual(rows.map(row => row.seeds), [groups[0], groups[2]]);
  assert.deepEqual(rows.map(row => row.challengers[0].delta), [1, 1]);
});

test('rejects reordered seeds within a group and swapped groups', () => {
  const g1 = seedGroup('CC', 1);
  const g2 = seedGroup('CC', 2);
  const reordered = [g2[1], g2[0], ...g2.slice(2)];
  const a = makeModel('a', [g1, g2], { scores: [10, 20] });
  const b = makeModel('b', [g1, reordered], { scores: [11, 21] });
  const swapped = makeModel('c', [g2, g1], { scores: [12, 22] });

  assert.deepEqual(pairedSequenceDiffs([a, b]).map(row => row.sequence), [1]);
  assert.deepEqual(pairedSequenceDiffs([a, swapped]), []);
  assert.deepEqual(pairedSequenceDiffs([a, b, swapped]), []);
});

test('handles 20 vs 100 runs and keeps the first model as reference', () => {
  const groups = [1, 2, 3, 4, 5].map(group => seedGroup('DD', group));
  const full = makeModel('full', groups, { scores: [10, 20, 30, 40, 50] });
  const short = makeModel('short', groups.slice(0, 1), { scores: [52.5] });
  const three = makeModel('three', groups.slice(0, 3), { scores: [11, 21, 31] });

  const fullShort = pairedSequenceDiffs([full, short]);
  assert.deepEqual(fullShort.map(row => row.sequence), [1]);
  assert.deepEqual(fullShort[0].challengers, [{ key: 'short', score: 52.5, delta: 42.5 }]);

  const shortFull = pairedSequenceDiffs([short, full]);
  assert.deepEqual(shortFull.map(row => row.sequence), [1]);
  assert.equal(shortFull[0].reference, 52.5);
  assert.deepEqual(shortFull[0].challengers, [{ key: 'full', score: 10, delta: -42.5 }]);

  assert.deepEqual(
    pairedSequenceDiffs([full, three]).map(row => row.sequence),
    [1, 2, 3],
  );
  assert.deepEqual(
    pairedSequenceDiffs([three, full]).map(row => row.sequence),
    [1, 2, 3],
  );
});

test('skips incomplete, partially scored, or malformed groups without renumbering', () => {
  const groups = [1, 2, 3].map(group => seedGroup('EE', group));
  const a = makeModel('a', groups, { scores: [10, 20, 30] });
  const unscored = makeModel('b', groups, {
    scores: [11, 21, 31],
    scored: (_seed, group, index) => !(group === 1 && index === 11),
  });
  const nullScore = makeModel('c', groups, {
    scores: [12, 22, 32],
    score: (_seed, group, index) => (group === 1 && index === 4 ? null : 5),
  });
  const partial = makeModel('d', [groups[0], groups[1].slice(0, 19)], { scores: [13, 23] });
  const duplicate = makeModel(
    'e',
    [groups[0], [groups[1][0], groups[1][0], ...groups[1].slice(2)], groups[2]],
    { scores: [14, 24, 34] },
  );

  assert.deepEqual(pairedSequenceDiffs([a, unscored]).map(row => row.sequence), [1, 3]);
  assert.deepEqual(pairedSequenceDiffs([a, nullScore]).map(row => row.sequence), [1, 3]);
  assert.deepEqual(pairedSequenceDiffs([a, duplicate]).map(row => row.sequence), [1, 3]);
  assert.deepEqual(pairedSequenceDiffs([a, partial]).map(row => row.sequence), [1]);
});

test('accepts zero scores and rejects missing diagnostics or missing published means', () => {
  const g1 = seedGroup('FF', 1);
  const zero = makeModel('zero', [g1], { scores: [0], score: () => 0 });
  const other = makeModel('other', [g1], { scores: [0], score: () => 0 });

  const rows = pairedSequenceDiffs([zero, other]);
  assert.equal(rows.length, 1);
  assert.equal(rows[0].reference, 0);
  assert.deepEqual(rows[0].challengers, [{ key: 'other', score: 0, delta: 0 }]);

  const noDiagnostics = makeModel('none', [g1], { noDiagnostics: true });
  assert.deepEqual(pairedSequenceDiffs([noDiagnostics, other]), []);
  assert.deepEqual(pairedSequenceDiffs([zero, noDiagnostics]), []);

  const withExtraScore = makeModel('extra', [g1], { scores: [10, 20] });
  assert.deepEqual(pairedSequenceDiffs([withExtraScore, other]).map(row => row.sequence), [1]);
});

test('recomputes over selection changes and preserves reference and challenger order', () => {
  const groups = [1, 2, 3].map(group => seedGroup('GG', group));
  const changed = [...groups[1].slice(0, 3), 'GG2DIFF', ...groups[1].slice(4)];
  const a = makeModel('a', groups, { scores: [10, 20, 30] });
  const b = makeModel('b', [groups[0], changed, groups[2]], { scores: [11, 21, 31] });
  const c = makeModel('c', groups.slice(0, 2), { scores: [12, 22] });

  assert.deepEqual(pairedSequenceDiffs([a, b]).map(row => row.sequence), [1, 3]);
  assert.deepEqual(pairedSequenceDiffs([a, b, c]).map(row => row.sequence), [1]);
  assert.deepEqual(pairedSequenceDiffs([a, c]).map(row => row.sequence), [1, 2]);

  const reversed = pairedSequenceDiffs([b, a]);
  assert.deepEqual(reversed.map(row => row.sequence), [1, 3]);
  assert.deepEqual(reversed[0].challengers, [{ key: 'a', score: 10, delta: -1 }]);

  const short = pairedSequenceDiffs([c, a]);
  assert.deepEqual(short.map(row => row.sequence), [1, 2]);
  assert.equal(short[0].reference, 12);
  assert.deepEqual(short[0].challengers, [{ key: 'a', score: 10, delta: -2 }]);

  const single = pairedSequenceDiffs([c]);
  assert.deepEqual(single.map(row => row.sequence), [1, 2]);
  assert.deepEqual(single[0].challengers, []);
  assert.deepEqual(pairedSequenceDiffs([]), []);
});
