const RANKS = [
  [0, 8, 5, 13],
  [14, 6, 11, 3],
  [4, 12, 1, 9],
  [10, 2, 15, 7],
];

const EDGE_LEVELS = [14, 11, 8, 5] as const;
const EDGE_LIFT_LEVELS = [15, 14, 12, 10] as const;

export const TILE = 12;

function ditherPath(level: number, offset: number, gap: boolean): string {
  const shift = gap ? 2 : 0;
  const dot = gap ? 'h1v1h-1Z' : 'h2v2h-2Z';
  return RANKS.map((row, y) => row.map((rank, x) =>
    rank < level ? `M${offset + x * 3 + shift} ${y * 3 + shift}${dot}` : '',
  ).join('')).join('');
}

function mask(levels: readonly number[], gap = false): string {
  const path = levels.map((level, i) => ditherPath(level, i * TILE, gap)).join('');
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${levels.length * TILE}" height="${TILE}"><path d="${path}"/></svg>`;
  return `url("data:image/svg+xml,${encodeURIComponent(svg)}")`;
}

export function installDither(): void {
  const style = document.documentElement.style;
  style.setProperty('--dither-grid', mask([16]));
  style.setProperty('--dither-dense', mask([12]));
  style.setProperty('--dither-mid', mask([8]));
  style.setProperty('--dither-light', mask([4]));
  style.setProperty('--dither-edge', mask(EDGE_LEVELS));
  style.setProperty('--dither-edge-lift', mask(EDGE_LIFT_LEVELS));
  style.setProperty('--dither-gap', mask([16], true));
  style.setProperty('--dither-edge-gap', mask(EDGE_LEVELS, true));
}

export type DitherPoint = readonly [number, number];

/**
 * Ordered dots that thin toward the centre and stay dense at the shape edge.
 * `density` shifts the whole threshold, and `focusAngle` adds a soft boost
 * across a wedge so a hovered axis fills in without moving the geometry.
 */
export function radialDitherPath(
  points: readonly DitherPoint[],
  size: number,
  center: number,
  density = 0,
  focusAngle?: number,
  focusSpread = Math.PI / 6,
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
      const dx = x + 1 - center;
      const dy = y + 1 - center;
      const distance = Math.hypot(dx, dy);
      let boost = 0;
      if (focusAngle !== undefined && focusSpread > 0) {
        let delta = Math.abs(Math.atan2(dy, dx) - focusAngle);
        if (delta > Math.PI) delta = Math.PI * 2 - delta;
        if (delta < focusSpread) boost = 6 * (1 - delta / focusSpread);
      }
      const level = Math.max(
        0,
        Math.min(16, 4 + Math.round((distance / radius) * 12 + density + boost)),
      );
      if (row[(x / 3) % 4] < level) path.push(`M${x} ${y}h2v2h-2Z`);
    }
  }

  return path.join('');
}

/** Start delay for one bar in a 900 ms wave; the first 55% spreads the starts. */
export function barDelay(index: number, total: number): string {
  const spread = Math.max(1, total - 1);
  return `${Math.round((index / spread) * 495)}ms`;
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
