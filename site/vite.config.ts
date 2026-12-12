import { defineConfig, type Plugin } from 'vite';
import solid from '@solidjs/vite-plugin';
import tailwindcss from '@tailwindcss/vite';
import { createReadStream, existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import { cp, mkdir, rm, writeFile } from 'node:fs/promises';
import { gzipSync } from 'node:zlib';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import type { BatchIndex, BatchSummary } from './src/lib/types';

const root = path.dirname(fileURLToPath(import.meta.url));
/** Tests point this at a temporary bundle so no fixture enters tracked data. */
const resultsDir = process.env.BALATRO_RESULTS_DIR
  ? path.resolve(process.env.BALATRO_RESULTS_DIR)
  : path.resolve(root, '../results/v1');
const publicPrefix = '/results/v1';
const runsBundleName = 'runs-bundle.json.gz';
const batchIndexName = 'batches.json';

const MIME: Record<string, string> = {
  '.json': 'application/json; charset=utf-8',
  '.gz': 'application/gzip',
};

interface DiscoveredBatch {
  summary: BatchSummary;
  dir: string;
}

function readJSON(file: string): unknown {
  return JSON.parse(readFileSync(file, 'utf8'));
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

function numberField(source: Record<string, unknown>, key: string): number {
  const value = source[key];
  return typeof value === 'number' && Number.isFinite(value) ? value : 0;
}

/**
 * A batch is official when it is a complete v2 bundle: its manifest parses,
 * its leaderboard has at least one model, and both record directories exist.
 * Directory names are never parsed for a date; `generated_at` is the order.
 */
function discoverBatches(): DiscoveredBatch[] {
  const batchesDir = path.join(resultsDir, 'batches');
  if (!existsSync(batchesDir) || !statSync(batchesDir).isDirectory()) return [];

  const found: DiscoveredBatch[] = [];
  for (const name of readdirSync(batchesDir).sort()) {
    const dir = path.join(batchesDir, name);
    if (!statSync(dir).isDirectory()) continue;

    const manifestPath = path.join(dir, 'manifest.json');
    const leaderboardPath = path.join(dir, 'leaderboard.json');
    if (!existsSync(manifestPath) || !existsSync(leaderboardPath)) continue;
    if (!existsSync(path.join(dir, 'models')) || !existsSync(path.join(dir, 'runs'))) continue;

    let manifest: Record<string, unknown>;
    let leaderboard: Record<string, unknown>;
    try {
      const parsedManifest = readJSON(manifestPath);
      const parsedLeaderboard = readJSON(leaderboardPath);
      if (!isRecord(parsedManifest) || !isRecord(parsedLeaderboard)) continue;
      manifest = parsedManifest;
      leaderboard = parsedLeaderboard;
    } catch {
      continue;
    }

    const models = Array.isArray(leaderboard.models) ? leaderboard.models : [];
    if (manifest.standard !== 'v2' || manifest.official === false || models.length === 0) continue;

    const runsScored = models.reduce(
      (total, model) => total + (isRecord(model) ? numberField(model, 'runs_scored') : 0),
      0,
    );

    found.push({
      dir,
      summary: {
        id: name,
        standard: 'v2',
        generated_at:
          typeof manifest.generated_at === 'string'
            ? manifest.generated_at
            : statSync(manifestPath).mtime.toISOString(),
        runs_scored: runsScored,
      },
    });
  }

  return found.sort(
    (a, b) =>
      b.summary.generated_at.localeCompare(a.summary.generated_at) ||
      b.summary.id.localeCompare(a.summary.id),
  );
}

function batchIndex(batches: DiscoveredBatch[]): BatchIndex {
  return {
    schema_version: 'balatro-bench/site-batches/v1',
    batches: batches.map(batch => batch.summary),
  };
}

/**
 * Every run record in one gzipped file for one bundle. The runs page downloads
 * this instead of hundreds of small files; the site falls back to the files
 * when it is missing, so the pack is an optimisation and never a requirement.
 */
function buildRunsBundle(bundleDir: string): Buffer {
  const runsDir = path.join(bundleDir, 'runs');
  const runs: Record<string, unknown> = {};
  if (existsSync(runsDir)) {
    for (const file of readdirSync(runsDir).filter(name => name.endsWith('.json')).sort()) {
      runs[path.basename(file, '.json')] = JSON.parse(readFileSync(path.join(runsDir, file), 'utf8'));
    }
  }
  const payload = JSON.stringify({ schema_version: 'balatro-bench/runs-bundle/v1', runs });
  return gzipSync(Buffer.from(payload, 'utf8'), { level: 9 });
}

/**
 * Keeps `results/v1` the single source of truth: the dev server reads it from
 * the repository, the build copies it into `dist` as a static payload. The
 * batch index and each gzip pack are generated, never committed.
 */
function resultsBridge(): Plugin {
  const cachedBundles = new Map<string, Buffer>();

  const bundleFor = (dir: string): Buffer => {
    let bundle = cachedBundles.get(dir);
    if (!bundle) {
      bundle = buildRunsBundle(dir);
      cachedBundles.set(dir, bundle);
    }
    return bundle;
  };

  const sendBundle = (res: import('node:http').ServerResponse, bundle: Buffer) => {
    res.setHeader('Content-Type', MIME['.gz']);
    res.setHeader('Content-Length', String(bundle.byteLength));
    res.setHeader('Cache-Control', 'no-cache');
    res.end(bundle);
  };

  return {
    name: 'balatro-results-bridge',
    configureServer(server) {
      server.middlewares.use(publicPrefix, (req, res, next) => {
        const url = (req.url ?? '').split('?')[0];

        if (url === `/${batchIndexName}`) {
          const payload = JSON.stringify(batchIndex(discoverBatches()));
          res.setHeader('Content-Type', MIME['.json']);
          res.setHeader('Cache-Control', 'no-cache');
          res.end(payload);
          return;
        }

        if (url === `/${runsBundleName}`) {
          sendBundle(res, bundleFor(resultsDir));
          return;
        }

        const batchBundle = /^\/batches\/([^/]+)\/runs-bundle\.json\.gz$/.exec(url);
        if (batchBundle) {
          const id = decodeURIComponent(batchBundle[1]);
          const batch = discoverBatches().find(candidate => candidate.summary.id === id);
          if (!batch) {
            next();
            return;
          }
          sendBundle(res, bundleFor(batch.dir));
          return;
        }

        const target = path.resolve(resultsDir, '.' + decodeURIComponent(url));
        if (!target.startsWith(resultsDir + path.sep) || !existsSync(target) || !statSync(target).isFile()) {
          next();
          return;
        }
        res.setHeader('Content-Type', MIME[path.extname(target)] ?? 'application/octet-stream');
        res.setHeader('Cache-Control', 'no-cache');
        createReadStream(target).pipe(res);
      });
    },
    async closeBundle() {
      const outDir = path.resolve(root, 'dist', publicPrefix.slice(1));
      await rm(outDir, { recursive: true, force: true });
      await mkdir(path.dirname(outDir), { recursive: true });
      await cp(resultsDir, outDir, { recursive: true });

      const batches = discoverBatches();
      await writeFile(path.join(outDir, batchIndexName), JSON.stringify(batchIndex(batches), null, 2));
      await writeFile(path.join(outDir, runsBundleName), buildRunsBundle(resultsDir));
      for (const batch of batches) {
        const target = path.join(outDir, 'batches', batch.summary.id);
        if (!existsSync(target)) continue;
        await writeFile(path.join(target, runsBundleName), buildRunsBundle(batch.dir));
      }
    },
  };
}

export default defineConfig({
  base: './',
  plugins: [solid(), tailwindcss(), resultsBridge()],
  build: {
    target: 'es2022',
    chunkSizeWarningLimit: 900,
  },
});
