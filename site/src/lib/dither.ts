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

const stripCache = new Map<string, string>();

function stripMask(row: number, level: number): string {
  const key = `${row}:${level}`;
  const cached = stripCache.get(key);
  if (cached) return cached;

  const cells = BAYER_4X4[row]
    .map((threshold, column) =>
      threshold < level
        ? `<rect x="${column * DITHER_CELL}" width="${DITHER_CELL}" height="${DITHER_CELL}" fill="white"/>`
        : '',
    )
    .join('');
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${DITHER_PATTERN_SIZE}" height="${DITHER_CELL}" viewBox="0 0 ${DITHER_PATTERN_SIZE} ${DITHER_CELL}" shape-rendering="crispEdges">${cells}</svg>`;
  const url = `url("data:image/svg+xml,${encodeURIComponent(svg)}")`;
  stripCache.set(key, url);
  return url;
}

export function ditherBarMask(height: number): JSX.CSSProperties {
  const rows = Math.max(1, Math.ceil(height / DITHER_CELL));
  const images: string[] = [];
  const sizes: string[] = [];
  const positions: string[] = [];

  for (let row = 0; row < rows; row += 1) {
    const density = (row + 0.5) / rows;
    const level = Math.round(density * DITHER_LEVELS.length);
    images.push(stripMask(row % BAYER_4X4.length, level));
    sizes.push(`${DITHER_PATTERN_SIZE}px ${DITHER_CELL}px`);
    positions.push(`0 ${row * DITHER_CELL}px`);
  }

  return {
    '--dither-mask': images.join(','),
    '--dither-mask-size': sizes.join(','),
    '--dither-mask-position': positions.join(','),
  };
}
