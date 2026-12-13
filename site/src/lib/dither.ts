import type { JSX } from '@solidjs/web';

export const BAYER_4X4 = [
  [0, 8, 2, 10],
  [12, 4, 14, 6],
  [3, 11, 1, 9],
  [15, 7, 13, 5],
] as const;

export const DITHER_CELL = 2;
export const DITHER_LEVELS = Array.from({ length: 16 }, (_, index) => index + 1);
export const DITHER_PATTERN_SIZE = DITHER_CELL * 4;

export type DitherPoint = readonly [number, number];

const barStripCache = new Map<number, string>();

const runPath = (x: number, y: number, width: number) =>
  `M${x} ${y}h${width}v${DITHER_CELL}h-${width}Z`;

function barStrip(rows: number): string {
  const cached = barStripCache.get(rows);
  if (cached) return cached;

  const path: string[] = [];
  for (let row = 0; row < rows; row += 1) {
    const density = (row + 0.5) / rows;
    const level = Math.round(density * DITHER_LEVELS.length);
    let start = -1;
    for (let column = 0; column < 4; column += 1) {
      const lit = BAYER_4X4[row % BAYER_4X4.length][column] < level;
      if (lit && start < 0) start = column;
      if (!lit && start >= 0) {
        path.push(
          runPath(start * DITHER_CELL, row * DITHER_CELL, (column - start) * DITHER_CELL),
        );
        start = -1;
      }
    }
    if (start >= 0) {
      path.push(runPath(start * DITHER_CELL, row * DITHER_CELL, (4 - start) * DITHER_CELL));
    }
  }

  const height = rows * DITHER_CELL;
  const svg =
    `<svg xmlns="http://www.w3.org/2000/svg" width="${DITHER_PATTERN_SIZE}" height="${height}" ` +
    `viewBox="0 0 ${DITHER_PATTERN_SIZE} ${height}" shape-rendering="crispEdges">` +
    `<path d="${path.join(' ')}" fill="white"/></svg>`;
  const url = `url("data:image/svg+xml,${encodeURIComponent(svg)}")`;
  barStripCache.set(rows, url);
  return url;
}

export function ditherBarMask(height: number): JSX.CSSProperties {
  const rows = Math.max(1, Math.ceil(height / DITHER_CELL));
  return {
    '--dither-mask': barStrip(rows),
    '--dither-mask-size': `${DITHER_PATTERN_SIZE}px ${rows * DITHER_CELL}px`,
  };
}

function pointInPolygon(x: number, y: number, points: readonly DitherPoint[]): boolean {
  let inside = false;
  for (let i = 0, j = points.length - 1; i < points.length; j = i, i += 1) {
    const [xi, yi] = points[i];
    const [xj, yj] = points[j];
    const crosses = yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi;
    if (crosses) inside = !inside;
  }
  return inside;
}

export function orderedDitherPath(
  points: readonly DitherPoint[],
  size: number,
  center: number,
  radius: number,
): string {
  if (points.length < 3) return '';

  const xs = points.map(([x]) => x);
  const ys = points.map(([, y]) => y);
  const minX = Math.max(
    0,
    Math.floor((Math.min(...xs) - DITHER_CELL) / DITHER_CELL) * DITHER_CELL,
  );
  const maxX = Math.min(
    size,
    Math.ceil((Math.max(...xs) + DITHER_CELL) / DITHER_CELL) * DITHER_CELL,
  );
  const minY = Math.max(
    0,
    Math.floor((Math.min(...ys) - DITHER_CELL) / DITHER_CELL) * DITHER_CELL,
  );
  const maxY = Math.min(
    size,
    Math.ceil((Math.max(...ys) + DITHER_CELL) / DITHER_CELL) * DITHER_CELL,
  );
  const path: string[] = [];

  for (let y = minY; y < maxY; y += DITHER_CELL) {
    const row = Math.floor(y / DITHER_CELL);
    const bayerRow = BAYER_4X4[row % BAYER_4X4.length];
    let start = -1;
    for (let x = minX; x < maxX; x += DITHER_CELL) {
      const column = Math.floor(x / DITHER_CELL);
      const density = Math.min(
        1,
        Math.hypot(x + 1 - center, y + 1 - center) / Math.max(1, radius),
      );
      const level = Math.round(density * DITHER_LEVELS.length);
      const lit =
        pointInPolygon(x + 1, y + 1, points) &&
        bayerRow[column % BAYER_4X4.length] < level;
      if (lit && start < 0) start = x;
      if (!lit && start >= 0) {
        path.push(runPath(start, y, x - start));
        start = -1;
      }
    }
    if (start >= 0) path.push(runPath(start, y, maxX - start));
  }

  return path.join(' ');
}
