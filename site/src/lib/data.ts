import { createSignal } from 'solid-js';
import type {
  Leaderboard,
  Manifest,
  ModelDetail,
  RunDetail,
  RunIndexEntry,
} from './types';

const BASE = './results/v1';

/** Gzipped copy of every run record, written next to the bundle by the build. */
const RUNS_BUNDLE = 'runs-bundle.json.gz';
/** How many run files are in flight when the bundle is unavailable. */
const FILE_CONCURRENCY = 8;

async function getJSON<T>(path: string): Promise<T> {
  const res = await fetch(`${BASE}/${path}`);
  if (!res.ok) throw new Error(`${path} · HTTP ${res.status}`);
  return (await res.json()) as T;
}

export const fetchManifest = () => getJSON<Manifest>('manifest.json');
export const fetchLeaderboard = () => getJSON<Leaderboard>('leaderboard.json');
export const fetchModel = (key: string) => getJSON<ModelDetail>(`models/${encodeURIComponent(key)}.json`);
export const fetchRun = (id: string) => getJSON<RunDetail>(`runs/${encodeURIComponent(id)}.json`);

const modelCache = new Map<string, Promise<ModelDetail>>();

/** A model record is fetched once per session; the compare page reads it repeatedly. */
export function fetchModelCached(key: string): Promise<ModelDetail> {
  let pending = modelCache.get(key);
  if (!pending) {
    pending = fetchModel(key);
    modelCache.set(key, pending);
    pending.catch(() => modelCache.delete(key));
  }
  return pending;
}

/**
 * A run's index row is derived from its own record, so the runs table can be
 * built by loading every published run file in parallel.
 */
export function toRunIndex(run: RunDetail): RunIndexEntry {
  return {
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
  };
}

export interface RunsLoad {
  /** `bundle` counts bytes of the compressed pack, `files` counts run records. */
  source: 'bundle' | 'files';
  loaded: number;
  /** Content length when the server reports one, otherwise 0. */
  total: number;
}

/** Where the runs page got its records, kept after loading for the page to show. */
export interface RunsOrigin {
  source: 'bundle' | 'files' | 'mixed';
  /** Bytes of the compressed pack, when it was used. */
  bytes: number;
}

const [runsLoad, setRunsLoad] = createSignal<RunsLoad | null>(null);
const [runsOrigin, setRunsOrigin] = createSignal<RunsOrigin | null>(null);
export { runsLoad, runsOrigin };

const isGzip = (bytes: Uint8Array): boolean => bytes[0] === 0x1f && bytes[1] === 0x8b;

async function inflate(bytes: Uint8Array<ArrayBuffer>): Promise<string> {
  if (!isGzip(bytes)) return new TextDecoder().decode(bytes);
  // A server that sets Content-Encoding already decoded the body; the magic
  // bytes tell the two cases apart.
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));
  return new Response(stream).text();
}

interface BundleResult {
  runs: Record<string, RunDetail>;
  bytes: number;
}

/** The compressed pack, or null when it is missing or unreadable. */
async function fetchBundle(): Promise<BundleResult | null> {
  if (typeof DecompressionStream === 'undefined') return null;

  let res: Response;
  try {
    res = await fetch(`${BASE}/${RUNS_BUNDLE}`);
  } catch {
    return null;
  }
  if (!res.ok || !res.body) return null;

  const total = Number(res.headers.get('content-length') ?? 0);
  setRunsLoad({ source: 'bundle', loaded: 0, total });

  const reader = res.body.getReader();
  const chunks: Uint8Array[] = [];
  let loaded = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    chunks.push(value);
    loaded += value.byteLength;
    setRunsLoad({ source: 'bundle', loaded, total });
  }

  try {
    const parsed: unknown = JSON.parse(await inflate(concat(chunks, loaded)));
    if (!parsed || typeof parsed !== 'object') return null;
    const runs = (parsed as { runs?: unknown }).runs;
    if (!runs || typeof runs !== 'object') return null;
    return { runs: runs as Record<string, RunDetail>, bytes: loaded };
  } catch {
    return null;
  }
}

function concat(chunks: Uint8Array[], length: number): Uint8Array<ArrayBuffer> {
  const out = new Uint8Array(new ArrayBuffer(length));
  let offset = 0;
  for (const chunk of chunks) {
    out.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return out;
}

async function fetchFiles(ids: string[], into: Map<string, RunDetail>): Promise<void> {
  setRunsLoad({ source: 'files', loaded: 0, total: ids.length });
  let next = 0;
  let loaded = 0;
  const worker = async () => {
    while (next < ids.length) {
      const id = ids[next++];
      into.set(id, await fetchRun(id));
      loaded += 1;
      setRunsLoad({ source: 'files', loaded, total: ids.length });
    }
  };
  await Promise.all(Array.from({ length: Math.min(FILE_CONCURRENCY, ids.length) }, worker));
}

let resolved: RunIndexEntry[] | null = null;
let pending: Promise<RunIndexEntry[]> | null = null;

async function load(manifest: Manifest): Promise<RunIndexEntry[]> {
  const ids = manifest.batches.flatMap(b => b.runs);
  const records = new Map<string, RunDetail>();

  const bundled = await fetchBundle();
  let fromBundle = 0;
  if (bundled) {
    for (const id of ids) {
      if (bundled.runs[id]) {
        records.set(id, bundled.runs[id]);
        fromBundle += 1;
      }
    }
  }

  const missing = ids.filter(id => !records.has(id));
  if (missing.length > 0) await fetchFiles(missing, records);
  setRunsLoad(null);
  setRunsOrigin({
    source: fromBundle === 0 ? 'files' : missing.length === 0 ? 'bundle' : 'mixed',
    bytes: bundled?.bytes ?? 0,
  });

  return ids
    .map(id => records.get(id))
    .filter((run): run is RunDetail => run !== undefined)
    .map(toRunIndex)
    .sort((a, b) => (a.run_id < b.run_id ? 1 : a.run_id > b.run_id ? -1 : 0));
}

/**
 * Every published run as an index row. The compressed pack is tried first and
 * the per-run files are the fallback, so a deployment without the pack still
 * works. The result is kept for the session: leaving the page and coming back
 * does not download anything again.
 */
export function fetchRunIndex(manifest: Manifest): RunIndexEntry[] | Promise<RunIndexEntry[]> {
  if (resolved) return resolved;
  pending ??= load(manifest).then(rows => {
    resolved = rows;
    return rows;
  });
  return pending;
}
