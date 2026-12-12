import { defineConfig, type Plugin } from 'vite';
import solid from '@solidjs/vite-plugin';
import tailwindcss from '@tailwindcss/vite';
import { createReadStream, existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import { cp, mkdir, rm, writeFile } from 'node:fs/promises';
import { gzipSync } from 'node:zlib';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.dirname(fileURLToPath(import.meta.url));
const resultsDir = path.resolve(root, '../results/v1');
const publicPrefix = '/results/v1';
const runsBundleName = 'runs-bundle.json.gz';

const MIME: Record<string, string> = {
  '.json': 'application/json; charset=utf-8',
  '.gz': 'application/gzip',
};

/**
 * Every run record in one gzipped file. The runs page downloads this instead
 * of hundreds of small files; the site falls back to the files when it is
 * missing, so the pack is an optimisation and never a requirement.
 */
function buildRunsBundle(): Buffer {
  const runsDir = path.join(resultsDir, 'runs');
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
 * the repository, the build copies it into `dist` as a static payload.
 */
function resultsBridge(): Plugin {
  let cachedBundle: Buffer | null = null;
  return {
    name: 'balatro-results-bridge',
    configureServer(server) {
      server.middlewares.use(publicPrefix, (req, res, next) => {
        const url = (req.url ?? '').split('?')[0];
        if (url === `/${runsBundleName}`) {
          // Built on first request so a fresh clone needs no extra step.
          cachedBundle ??= buildRunsBundle();
          res.setHeader('Content-Type', MIME['.gz']);
          res.setHeader('Content-Length', String(cachedBundle.byteLength));
          res.setHeader('Cache-Control', 'no-cache');
          res.end(cachedBundle);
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
      await writeFile(path.join(outDir, runsBundleName), buildRunsBundle());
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
