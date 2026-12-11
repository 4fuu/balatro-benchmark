export type Suit = 'spade' | 'heart' | 'diamond' | 'club';

export interface FaceSpec {
  rank: string;
  suit: Suit;
  /** Polychrome foil intensity 0..1 */
  foil: number;
}

export interface BackSpec {
  /** centre emblem */
  emblem: 'diamond' | 'joker';
  foil: number;
}

const GOLD = '#E6C27A';
const GOLD_SOFT = 'rgba(230, 194, 122, 0.55)';
const INK = '#F5F2EB';
const CRIMSON = '#E5484D';

function makeCanvas(w: number, h: number): HTMLCanvasElement {
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  return canvas;
}

function roundRect(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  w: number,
  h: number,
  r: number,
): void {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

function paper(ctx: CanvasRenderingContext2D, w: number, h: number, seed: number): void {
  const base = ctx.createLinearGradient(0, 0, w, h);
  base.addColorStop(0, '#12141B');
  base.addColorStop(0.55, '#0B0D12');
  base.addColorStop(1, '#08090D');
  ctx.fillStyle = base;
  ctx.fillRect(0, 0, w, h);

  // fine matte tooth
  let s = seed * 9301 + 49297;
  const rand = () => {
    s = (s * 9301 + 49297) % 233280;
    return s / 233280;
  };
  ctx.save();
  for (let i = 0; i < 5200; i++) {
    const x = rand() * w;
    const y = rand() * h;
    const a = rand() * 0.05;
    ctx.fillStyle = rand() > 0.5 ? `rgba(245,242,235,${a})` : `rgba(0,0,0,${a * 1.6})`;
    ctx.fillRect(x, y, 1.4, 1.4);
  }
  ctx.restore();

  // soft vignette
  const vig = ctx.createRadialGradient(w / 2, h / 2, Math.min(w, h) * 0.2, w / 2, h / 2, Math.max(w, h) * 0.78);
  vig.addColorStop(0, 'rgba(0,0,0,0)');
  vig.addColorStop(1, 'rgba(0,0,0,0.5)');
  ctx.fillStyle = vig;
  ctx.fillRect(0, 0, w, h);
}

/** Guilloche-style linework: a rosette of rotated ellipses. */
function rosette(
  ctx: CanvasRenderingContext2D,
  cx: number,
  cy: number,
  rx: number,
  ry: number,
  turns: number,
  alpha: number,
): void {
  ctx.save();
  ctx.translate(cx, cy);
  ctx.strokeStyle = `rgba(230, 194, 122, ${alpha})`;
  ctx.lineWidth = 1.15;
  for (let i = 0; i < turns; i++) {
    ctx.rotate(Math.PI / turns);
    ctx.beginPath();
    ctx.ellipse(0, 0, rx, ry, 0, 0, Math.PI * 2);
    ctx.stroke();
  }
  ctx.restore();
}

export function drawSuit(
  ctx: CanvasRenderingContext2D,
  suit: Suit,
  cx: number,
  cy: number,
  size: number,
  color: string,
): void {
  const s = size;
  ctx.save();
  ctx.translate(cx, cy);
  ctx.fillStyle = color;
  ctx.beginPath();
  switch (suit) {
    case 'diamond':
      ctx.moveTo(0, -s);
      ctx.quadraticCurveTo(s * 0.18, -s * 0.18, s * 0.72, 0);
      ctx.quadraticCurveTo(s * 0.18, s * 0.18, 0, s);
      ctx.quadraticCurveTo(-s * 0.18, s * 0.18, -s * 0.72, 0);
      ctx.quadraticCurveTo(-s * 0.18, -s * 0.18, 0, -s);
      break;
    case 'heart':
      ctx.moveTo(0, s * 0.92);
      ctx.bezierCurveTo(-s * 1.05, s * 0.05, -s * 0.62, -s * 0.95, 0, -s * 0.32);
      ctx.bezierCurveTo(s * 0.62, -s * 0.95, s * 1.05, s * 0.05, 0, s * 0.92);
      break;
    case 'spade':
      ctx.moveTo(0, -s);
      ctx.bezierCurveTo(s * 1.02, -s * 0.02, s * 0.58, s * 0.72, 0, s * 0.26);
      ctx.bezierCurveTo(-s * 0.58, s * 0.72, -s * 1.02, -s * 0.02, 0, -s);
      ctx.moveTo(-s * 0.2, s * 0.95);
      ctx.lineTo(0, s * 0.2);
      ctx.lineTo(s * 0.2, s * 0.95);
      ctx.closePath();
      break;
    case 'club':
      ctx.arc(0, -s * 0.46, s * 0.42, 0, Math.PI * 2);
      ctx.moveTo(s * 0.44, s * 0.12);
      ctx.arc(s * 0.5, s * 0.16, s * 0.42, 0, Math.PI * 2);
      ctx.moveTo(-s * 0.08, s * 0.16);
      ctx.arc(-s * 0.5, s * 0.16, s * 0.42, 0, Math.PI * 2);
      ctx.moveTo(-s * 0.2, s * 0.98);
      ctx.lineTo(0, s * 0.15);
      ctx.lineTo(s * 0.2, s * 0.98);
      ctx.closePath();
      break;
  }
  ctx.fill();
  ctx.restore();
}

function frame(ctx: CanvasRenderingContext2D, w: number, h: number): void {
  const m = w * 0.062;
  ctx.save();
  ctx.strokeStyle = GOLD_SOFT;
  ctx.lineWidth = 1.5;
  roundRect(ctx, m, m, w - m * 2, h - m * 2, w * 0.045);
  ctx.stroke();
  ctx.strokeStyle = 'rgba(230, 194, 122, 0.22)';
  ctx.lineWidth = 1;
  roundRect(ctx, m + w * 0.018, m + w * 0.018, w - (m + w * 0.018) * 2, h - (m + w * 0.018) * 2, w * 0.034);
  ctx.stroke();

  // corner ticks
  ctx.fillStyle = GOLD;
  const t = w * 0.012;
  const pts: Array<[number, number]> = [
    [m + w * 0.03, m + w * 0.03],
    [w - m - w * 0.03, m + w * 0.03],
    [m + w * 0.03, h - m - w * 0.03],
    [w - m - w * 0.03, h - m - w * 0.03],
  ];
  for (const [x, y] of pts) {
    ctx.save();
    ctx.translate(x, y);
    ctx.rotate(Math.PI / 4);
    ctx.fillRect(-t / 2, -t / 2, t, t);
    ctx.restore();
  }
  ctx.restore();
}

export function createFaceCanvas(spec: FaceSpec, w = 1024, h = 1434): HTMLCanvasElement {
  const canvas = makeCanvas(w, h);
  const ctx = canvas.getContext('2d')!;
  paper(ctx, w, h, spec.rank.charCodeAt(0));

  const red = spec.suit === 'heart' || spec.suit === 'diamond';
  const suitColor = red ? CRIMSON : INK;

  // iridescent foil bloom under the linework
  if (spec.foil > 0) {
    const g = ctx.createLinearGradient(w * 0.1, h * 0.05, w * 0.9, h * 0.95);
    g.addColorStop(0, `rgba(230, 194, 122, ${0.1 * spec.foil})`);
    g.addColorStop(0.35, `rgba(78, 141, 245, ${0.09 * spec.foil})`);
    g.addColorStop(0.62, `rgba(229, 72, 77, ${0.07 * spec.foil})`);
    g.addColorStop(1, `rgba(230, 194, 122, ${0.08 * spec.foil})`);
    ctx.save();
    ctx.globalCompositeOperation = 'screen';
    ctx.fillStyle = g;
    roundRect(ctx, w * 0.07, h * 0.05, w * 0.86, h * 0.9, w * 0.04);
    ctx.fill();
    ctx.restore();
  }

  frame(ctx, w, h);

  // centre rosette + large emblem
  rosette(ctx, w / 2, h * 0.5, w * 0.36, w * 0.13, 14, 0.34);
  rosette(ctx, w / 2, h * 0.5, w * 0.27, w * 0.27, 8, 0.16);

  ctx.save();
  ctx.shadowColor = 'rgba(0,0,0,0.6)';
  ctx.shadowBlur = w * 0.03;
  ctx.shadowOffsetY = w * 0.008;
  drawSuit(ctx, spec.suit, w / 2, h * 0.5, w * 0.17, suitColor);
  ctx.restore();

  // thin gold outline on the emblem
  ctx.save();
  ctx.strokeStyle = GOLD_SOFT;
  ctx.lineWidth = 2;
  drawSuit(ctx, spec.suit, w / 2, h * 0.5, w * 0.19, 'rgba(0,0,0,0)');
  ctx.restore();

  // corner indices
  const drawIndex = (flip: boolean) => {
    ctx.save();
    ctx.translate(w * 0.155, h * 0.125);
    if (flip) {
      ctx.translate(w * 0.69, h * 0.75);
      ctx.rotate(Math.PI);
    }
    ctx.fillStyle = suitColor;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.font = `600 ${Math.round(w * 0.115)}px "Instrument Serif", "Noto Serif SC", Georgia, serif`;
    ctx.fillText(spec.rank, 0, 0);
    drawSuit(ctx, spec.suit, 0, w * 0.115, w * 0.045, suitColor);
    ctx.restore();
  };
  drawIndex(false);
  drawIndex(true);

  // foil micro-label
  ctx.save();
  ctx.fillStyle = 'rgba(230, 194, 122, 0.62)';
  ctx.font = `500 ${Math.round(w * 0.024)}px "Inter", system-ui, sans-serif`;
  ctx.textAlign = 'center';
  ctx.letterSpacing = `${Math.round(w * 0.008)}px`;
  ctx.fillText('BALATRO BENCH', w / 2, h * 0.9);
  ctx.restore();

  return canvas;
}

export function createBackCanvas(spec: BackSpec, w = 1024, h = 1434): HTMLCanvasElement {
  const canvas = makeCanvas(w, h);
  const ctx = canvas.getContext('2d')!;
  paper(ctx, w, h, spec.emblem.length * 37);

  const g = ctx.createLinearGradient(0, h * 0.1, w, h * 0.9);
  g.addColorStop(0, `rgba(230, 194, 122, ${0.12 * spec.foil})`);
  g.addColorStop(0.5, `rgba(78, 141, 245, ${0.1 * spec.foil})`);
  g.addColorStop(1, `rgba(229, 72, 77, ${0.08 * spec.foil})`);
  ctx.save();
  ctx.globalCompositeOperation = 'screen';
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, w, h);
  ctx.restore();

  frame(ctx, w, h);

  // lattice
  ctx.save();
  ctx.strokeStyle = 'rgba(230, 194, 122, 0.16)';
  ctx.lineWidth = 1;
  const step = w * 0.085;
  ctx.beginPath();
  for (let x = -h; x < w + h; x += step) {
    ctx.moveTo(x, 0);
    ctx.lineTo(x + h, h);
    ctx.moveTo(x + h, 0);
    ctx.lineTo(x, h);
  }
  ctx.stroke();
  ctx.restore();

  // clear a medallion
  const cx = w / 2;
  const cy = h * 0.5;
  const r = w * 0.3;
  ctx.save();
  ctx.fillStyle = '#0A0C10';
  ctx.beginPath();
  ctx.arc(cx, cy, r, 0, Math.PI * 2);
  ctx.fill();
  ctx.strokeStyle = GOLD;
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.arc(cx, cy, r, 0, Math.PI * 2);
  ctx.stroke();
  ctx.strokeStyle = 'rgba(230, 194, 122, 0.3)';
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.arc(cx, cy, r - w * 0.022, 0, Math.PI * 2);
  ctx.stroke();
  ctx.restore();

  rosette(ctx, cx, cy, r * 0.78, r * 0.26, 16, 0.3);

  if (spec.emblem === 'joker') {
    ctx.save();
    ctx.fillStyle = GOLD;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.font = `italic 400 ${Math.round(w * 0.2)}px "Instrument Serif", Georgia, serif`;
    ctx.fillText('J', cx, cy + w * 0.005);
    ctx.restore();
  } else {
    drawSuit(ctx, 'diamond', cx, cy, w * 0.13, GOLD);
  }

  ctx.save();
  ctx.fillStyle = 'rgba(230, 194, 122, 0.5)';
  ctx.font = `500 ${Math.round(w * 0.022)}px "Inter", system-ui, sans-serif`;
  ctx.textAlign = 'center';
  ctx.letterSpacing = `${Math.round(w * 0.01)}px`;
  ctx.fillText('STANDARD V1', cx, h * 0.915);
  ctx.restore();

  return canvas;
}

/** Soft round sprite used for dust motes. */
export function createDustCanvas(size = 64): HTMLCanvasElement {
  const canvas = makeCanvas(size, size);
  const ctx = canvas.getContext('2d')!;
  const g = ctx.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
  g.addColorStop(0, 'rgba(245, 242, 235, 0.9)');
  g.addColorStop(0.4, 'rgba(245, 242, 235, 0.25)');
  g.addColorStop(1, 'rgba(245, 242, 235, 0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, size, size);
  return canvas;
}
