const RANKS = [
  [0, 8, 5, 13],
  [14, 6, 11, 3],
  [4, 12, 1, 9],
  [10, 2, 15, 7],
];

const EDGE_LEVELS = [14, 11, 8, 5] as const;

export const TILE = 12;

export function ditherPath(level: number, offset = 0): string {
  return RANKS.map((row, y) => row.map((rank, x) =>
    rank < level ? `M${offset + x * 3} ${y * 3}h2v2h-2Z` : '',
  ).join('')).join('');
}

/** 1px dots in the gaps of {@link ditherPath}, so both layers can add points. */
function ditherGapPath(level: number, offset = 0): string {
  return RANKS.map((row, y) => row.map((rank, x) =>
    rank < level ? `M${offset + x * 3 + 2} ${y * 3 + 2}h1v1h-1Z` : '',
  ).join('')).join('');
}

function maskFrom(pathFor: (level: number, offset: number) => string, levels: number[]): string {
  const path = levels.map((level, i) => pathFor(level, i * TILE)).join('');
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${levels.length * TILE}" height="${TILE}"><path d="${path}"/></svg>`;
  return `url("data:image/svg+xml,${encodeURIComponent(svg)}")`;
}

function mask(...levels: number[]): string {
  return maskFrom(ditherPath, levels);
}

function gapMask(...levels: number[]): string {
  return maskFrom(ditherGapPath, levels);
}

export function installDither(): void {
  const style = document.documentElement.style;
  style.setProperty('--dither-grid', mask(16));
  style.setProperty('--dither-dense', mask(12));
  style.setProperty('--dither-mid', mask(8));
  style.setProperty('--dither-light', mask(4));
  style.setProperty('--dither-edge', mask(...EDGE_LEVELS));
  style.setProperty('--dither-gap', gapMask(16));
  style.setProperty('--dither-edge-gap', gapMask(...EDGE_LEVELS));
}

export type DitherPoint = readonly [number, number];

/** Ordered dots that thin toward the centre and stay dense at the shape edge. */
export function radialDitherPath(
  points: readonly DitherPoint[],
  size: number,
  center: number,
): string {
  if (points.length < 3) return '';

  const radius = Math.max(
    1,
    ...points.map(([x, y]) => Math.hypot(x - center, y - center)),
  );
  const start = Math.max(0, Math.floor((center - radius - 2) / 3) * 3);
  const end = Math.min(size, center + radius + 2);
  const path: string[] = [];

  for (let y = start; y < end; y += 3) {
    const row = RANKS[(y / 3) % 4];
    for (let x = start; x < end; x += 3) {
      const distance = Math.hypot(x + 1 - center, y + 1 - center);
      const level = Math.min(16, 4 + Math.round((distance / radius) * 12));
      if (row[(x / 3) % 4] < level) path.push(`M${x} ${y}h2v2h-2Z`);
    }
  }

  return path.join('');
}

const barTextureCache = new Map<number, string>();

/** A per-height mask: the top uses the edge levels, the bottom stays dense. */
export function ditherBarTexture(height: number): string {
  if (height <= 0) return 'none';
  const rows = Math.max(1, Math.ceil(height / 3));
  const cached = barTextureCache.get(rows);
  if (cached) return cached;

  const path: string[] = [];
  const topLevel = EDGE_LEVELS[EDGE_LEVELS.length - 1];
  for (let row = 0; row < rows; row += 1) {
    const level =
      rows === 1
        ? 16
        : Math.round(topLevel + (16 - topLevel) * (row / (rows - 1)));
    for (let column = 0; column < 4; column += 1) {
      if (RANKS[row % 4][column] < level) path.push(`M${column * 3} ${row * 3}h2v2h-2Z`);
    }
  }

  const svg =
    `<svg xmlns="http://www.w3.org/2000/svg" width="${TILE}" height="${rows * 3}">` +
    `<path d="${path.join('')}" fill="white" shape-rendering="crispEdges"/></svg>`;
  const texture = `url("data:image/svg+xml,${encodeURIComponent(svg)}")`;
  barTextureCache.set(rows, texture);
  return texture;
}
