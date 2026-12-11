import { defineConfig, type Plugin } from 'vite';
import solid from '@solidjs/vite-plugin';
import tailwindcss from '@tailwindcss/vite';
import { createReadStream, existsSync, statSync } from 'node:fs';
import { cp, mkdir, rm } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.dirname(fileURLToPath(import.meta.url));
const resultsDir = path.resolve(root, '../results/v1');
const publicPrefix = '/results/v1';

const MIME: Record<string, string> = {
  '.json': 'application/json; charset=utf-8',
};

/**
 * Keeps `results/v1` the single source of truth: the dev server reads it from
 * the repository, the build copies it into `dist` as a static payload.
 */
function resultsBridge(): Plugin {
  return {
    name: 'balatro-results-bridge',
    configureServer(server) {
      server.middlewares.use(publicPrefix, (req, res, next) => {
        const url = (req.url ?? '').split('?')[0];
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
