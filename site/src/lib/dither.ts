const RANKS = [
  [0, 8, 5, 13],
  [14, 6, 11, 3],
  [4, 12, 1, 9],
  [10, 2, 15, 7],
];

export const TILE = 12;

export function ditherPath(level: number, offset = 0): string {
  return RANKS.map((row, y) => row.map((rank, x) =>
    rank < level ? `M${offset + x * 3} ${y * 3}h2v2h-2Z` : '',
  ).join('')).join('');
}

function mask(...levels: number[]): string {
  const path = levels.map((level, i) => ditherPath(level, i * TILE)).join('');
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${levels.length * TILE}" height="${TILE}"><path d="${path}"/></svg>`;
  return `url("data:image/svg+xml,${encodeURIComponent(svg)}")`;
}

export function installDither(): void {
  const style = document.documentElement.style;
  style.setProperty('--dither-grid', mask(16));
  style.setProperty('--dither-dense', mask(12));
  style.setProperty('--dither-mid', mask(8));
  style.setProperty('--dither-light', mask(4));
  style.setProperty('--dither-edge', mask(14, 11, 8, 5));
}
