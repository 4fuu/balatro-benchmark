import type { Diagnostics, Manifest } from './types';

export const V2_SEQUENCE_LENGTH = 20;
export const V2_HISTORY_BLOCK = 5;

interface SequencedModel {
  runs_scored: number;
  diagnostics?: Diagnostics;
}

/** Games in the published panel, from the manifest's sequences or seeds. */
export function manifestGameCount(manifest: Manifest): number {
  const sequences = (manifest.sequences ?? [])
    .flat()
    .filter((seed): seed is string => typeof seed === 'string').length;
  if (sequences > 0) return sequences;
  return Array.isArray(manifest.seeds) ? manifest.seeds.length : 0;
}

/** Sequences a model actually published, not the batch's full panel. */
export function publishedSequenceCount(model: SequencedModel): number {
  const scores = model.diagnostics?.sequence_scores;
  if (Array.isArray(scores) && scores.length > 0) return scores.length;
  return model.runs_scored > 0 ? Math.ceil(model.runs_scored / V2_SEQUENCE_LENGTH) : 0;
}

/** Games pooled into one history block across the model's published sequences. */
export function historyBlockGames(model: SequencedModel): number {
  return publishedSequenceCount(model) * V2_HISTORY_BLOCK;
}
