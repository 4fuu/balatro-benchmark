/**
 * Procedural card art. Faces stay matte obsidian; every gold line, emblem and
 * letter is painted into a second canvas that is used as the metalness map, so
 * only the foil work reflects the studio light.
 */

export type Suit = 'spade' | 'heart' | 'diamond' | 'club';

export interface FaceSpec {
  rank: string;
  suit: Suit;
}

export interface JokerSpec {
  /** 0..1 prism intensity */
  foil: number;
}

const GOLD = '#E6C27A';
const GOLD_SOFT = 'rgba(230, 194, 122, 0.62)';
const INK = '#F5F2EB';
const CRIMSON = '#E5484D';
const PAPER = '#0B0D14';

type Ctx = CanvasRenderingContext2D;

function makeCanvas(w: number, h: number): HTMLCanvasElement {
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  return canvas;
}

function roundRect(ctx: Ctx, x: number, y: number, w: number, h: number, r: number): void {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

function mulberry(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Matte obsidian stock: flat, cool, never brown. */
function paper(ctx: Ctx, w: number, h: number, seed: number): void {
  ctx.fillStyle = PAPER;
  ctx.fillRect(0, 0, w, h);

  const rand = mulberry(seed);
  for (let i = 0; i < 9000; i++) {
    const x = rand() * w;
    const y = rand() * h;
    const a = rand() * 0.045;
    ctx.fillStyle = rand() > 0.5 ? `rgba(245, 242, 235, ${a})` : `rgba(0, 0, 0, ${a * 1.8})`;
    ctx.fillRect(x, y, 1.5, 1.5);
  }

  const vig = ctx.createRadialGradient(
    w / 2,
    h / 2,
    Math.min(w, h) * 0.25,
    w / 2,
    h / 2,
    Math.max(w, h) * 0.8,
  );
  vig.addColorStop(0, 'rgba(0, 0, 0, 0)');
  vig.addColorStop(1, 'rgba(0, 0, 0, 0.42)');
  ctx.fillStyle = vig;
  ctx.fillRect(0, 0, w, h);
}

/** A rosette of rotated ellipses: guilloche-style security linework. */
function rosette(
  ctx: Ctx,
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
  ctx.lineWidth = 1.2;
  for (let i = 0; i < turns; i++) {
    ctx.rotate(Math.PI / turns);
    ctx.beginPath();
    ctx.ellipse(0, 0, rx, ry, 0, 0, Math.PI * 2);
    ctx.stroke();
  }
  ctx.restore();
}

export function drawSuit(
  ctx: Ctx,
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
      ctx.moveTo(s * 0.94, s * 0.16);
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

/** A four-point prism star. */
function prismStar(ctx: Ctx, cx: number, cy: number, r: number, color: string): void {
  ctx.save();
  ctx.translate(cx, cy);
  ctx.fillStyle = color;
  ctx.beginPath();
  const k = 0.16;
  for (let i = 0; i < 8; i++) {
    const angle = (i / 8) * Math.PI * 2 - Math.PI / 2;
    const radius = i % 2 === 0 ? r : r * k;
    const x = Math.cos(angle) * radius;
    const y = Math.sin(angle) * radius;
    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  }
  ctx.closePath();
  ctx.fill();
  ctx.restore();
}

function frame(ctx: Ctx, w: number, h: number, alpha = 1): void {
  const m = w * 0.058;
  ctx.save();
  ctx.strokeStyle = `rgba(230, 194, 122, ${0.7 * alpha})`;
  ctx.lineWidth = 2;
  roundRect(ctx, m, m, w - m * 2, h - m * 2, w * 0.046);
  ctx.stroke();

  ctx.strokeStyle = `rgba(230, 194, 122, ${0.3 * alpha})`;
  ctx.lineWidth = 1;
  roundRect(ctx, m + w * 0.02, m + w * 0.02, w - (m + w * 0.02) * 2, h - (m + w * 0.02) * 2, w * 0.034);
  ctx.stroke();

  ctx.fillStyle = `rgba(230, 194, 122, ${0.95 * alpha})`;
  const t = w * 0.013;
  const pts: Array<[number, number]> = [
    [m + w * 0.036, m + w * 0.036],
    [w - m - w * 0.036, m + w * 0.036],
    [m + w * 0.036, h - m - w * 0.036],
    [w - m - w * 0.036, h - m - w * 0.036],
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

const SERIF = '"Instrument Serif", "Noto Serif SC", Georgia, serif';
const SANS = '"Inter", system-ui, sans-serif';

export interface CardArt {
  map: HTMLCanvasElement;
  /** White where the foil should shine, black where it should stay matte. */
  foil: HTMLCanvasElement;
}

/**
 * Paint the same vector work into the colour map and the foil mask. `paint`
 * receives a context already styled for the current pass.
 */
function buildArt(
  w: number,
  h: number,
  seed: number,
  paint: (ctx: Ctx, foil: boolean) => void,
): CardArt {
  const map = makeCanvas(w, h);
  const ctx = map.getContext('2d')!;
  paper(ctx, w, h, seed);
  paint(ctx, false);

  const foil = makeCanvas(w, h);
  const fctx = foil.getContext('2d')!;
  fctx.fillStyle = '#000';
  fctx.fillRect(0, 0, w, h);
  paint(fctx, true);

  return { map, foil };
}

export function createFaceArt(spec: FaceSpec, w = 1024, h = 1434): CardArt {
  const red = spec.suit === 'heart' || spec.suit === 'diamond';
  const suitColor = red ? CRIMSON : INK;

  return buildArt(w, h, spec.rank.charCodeAt(0) * 31 + spec.suit.length, (ctx, foil) => {
    frame(ctx, w, h, foil ? 1 : 1);
    rosette(ctx, w / 2, h * 0.5, w * 0.36, w * 0.13, 14, foil ? 0.55 : 0.3);
    rosette(ctx, w / 2, h * 0.5, w * 0.27, w * 0.27, 8, foil ? 0.3 : 0.14);

    ctx.save();
    ctx.shadowColor = 'rgba(0, 0, 0, 0.6)';
    ctx.shadowBlur = w * 0.03;
    ctx.shadowOffsetY = w * 0.008;
    drawSuit(ctx, spec.suit, w / 2, h * 0.5, w * 0.17, foil ? '#FFFFFF' : suitColor);
    ctx.restore();

    const drawIndex = (flip: boolean) => {
      ctx.save();
      ctx.translate(w * 0.155, h * 0.125);
      if (flip) {
        ctx.translate(w * 0.69, h * 0.75);
        ctx.rotate(Math.PI);
      }
      ctx.fillStyle = foil ? '#FFFFFF' : suitColor;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.font = `600 ${Math.round(w * 0.115)}px ${SERIF}`;
      ctx.fillText(spec.rank, 0, 0);
      drawSuit(ctx, spec.suit, 0, w * 0.115, w * 0.045, foil ? '#FFFFFF' : suitColor);
      ctx.restore();
    };
    drawIndex(false);
    drawIndex(true);

    ctx.save();
    ctx.fillStyle = foil ? 'rgba(255, 255, 255, 0.9)' : 'rgba(230, 194, 122, 0.72)';
    ctx.font = `500 ${Math.round(w * 0.024)}px ${SANS}`;
    ctx.textAlign = 'center';
    ctx.letterSpacing = `${Math.round(w * 0.008)}px`;
    ctx.fillText('BALATRO BENCH', w / 2, h * 0.9);
    ctx.restore();
  });
}

export function createBackArt(w = 1024, h = 1434): CardArt {
  return buildArt(w, h, 7717, (ctx, foil) => {
    frame(ctx, w, h);

    ctx.save();
    ctx.strokeStyle = foil ? 'rgba(255, 255, 255, 0.34)' : 'rgba(230, 194, 122, 0.16)';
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

    const cx = w / 2;
    const cy = h * 0.5;
    const r = w * 0.3;
    ctx.save();
    ctx.fillStyle = foil ? '#000' : PAPER;
    ctx.beginPath();
    ctx.arc(cx, cy, r, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = foil ? '#FFFFFF' : GOLD;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.arc(cx, cy, r, 0, Math.PI * 2);
    ctx.stroke();
    ctx.strokeStyle = foil ? 'rgba(255,255,255,0.45)' : 'rgba(230, 194, 122, 0.3)';
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.arc(cx, cy, r - w * 0.022, 0, Math.PI * 2);
    ctx.stroke();
    ctx.restore();

    rosette(ctx, cx, cy, r * 0.78, r * 0.26, 16, foil ? 0.5 : 0.28);
    prismStar(ctx, cx, cy, r * 0.44, foil ? '#FFFFFF' : GOLD);

    ctx.save();
    ctx.fillStyle = foil ? 'rgba(255,255,255,0.8)' : 'rgba(230, 194, 122, 0.55)';
    ctx.font = `500 ${Math.round(w * 0.022)}px ${SANS}`;
    ctx.textAlign = 'center';
    ctx.letterSpacing = `${Math.round(w * 0.01)}px`;
    ctx.fillText('STANDARD V1', cx, h * 0.915);
    ctx.restore();
  });
}

/**
 * The hero card: a geometric jester crown over a prism star, with a vertical
 * foil JOKER wordmark. Restrained linework, no cartoon face.
 */
export function createJokerArt(spec: JokerSpec, w = 1024, h = 1434): CardArt {
  return buildArt(w, h, 4242, (ctx, foil) => {
    frame(ctx, w, h);

    const cx = w / 2;
    const crownY = h * 0.36;
    const crownW = w * 0.44;
    const crownH = w * 0.24;

    // crown: three prism points on a band
    ctx.save();
    ctx.translate(cx, crownY);
    ctx.lineJoin = 'round';
    ctx.lineWidth = 3;
    ctx.strokeStyle = foil ? '#FFFFFF' : GOLD;
    ctx.fillStyle = foil ? 'rgba(255, 255, 255, 0.16)' : 'rgba(230, 194, 122, 0.1)';

    ctx.beginPath();
    ctx.moveTo(-crownW / 2, crownH * 0.5);
    ctx.lineTo(-crownW / 2, -crownH * 0.28);
    ctx.lineTo(-crownW * 0.24, crownH * 0.1);
    ctx.lineTo(0, -crownH * 0.62);
    ctx.lineTo(crownW * 0.24, crownH * 0.1);
    ctx.lineTo(crownW / 2, -crownH * 0.28);
    ctx.lineTo(crownW / 2, crownH * 0.5);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    ctx.beginPath();
    ctx.moveTo(-crownW / 2, crownH * 0.5);
    ctx.lineTo(crownW / 2, crownH * 0.5);
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(-crownW / 2, crownH * 0.68);
    ctx.lineTo(crownW / 2, crownH * 0.68);
    ctx.stroke();
    ctx.restore();

    // crown jewels
    const jewel = foil ? '#FFFFFF' : GOLD;
    prismStar(ctx, cx, crownY - crownH * 0.62 - w * 0.045, w * 0.042, jewel);
    prismStar(ctx, cx - crownW / 2, crownY - crownH * 0.28 - w * 0.034, w * 0.03, jewel);
    prismStar(ctx, cx + crownW / 2, crownY - crownH * 0.28 - w * 0.034, w * 0.03, jewel);

    // prism star rosette under the crown
    const starY = h * 0.55;
    rosette(ctx, cx, starY, w * 0.3, w * 0.1, 18, foil ? 0.45 : 0.24);
    prismStar(ctx, cx, starY, w * 0.17, foil ? '#FFFFFF' : GOLD);
    ctx.save();
    ctx.strokeStyle = foil ? 'rgba(255,255,255,0.7)' : GOLD_SOFT;
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.arc(cx, starY, w * 0.215, 0, Math.PI * 2);
    ctx.stroke();
    ctx.restore();

    // vertical foil wordmark
    const letters = 'JOKER';
    ctx.save();
    ctx.fillStyle = foil ? '#FFFFFF' : GOLD;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.font = `600 ${Math.round(w * 0.082)}px ${SERIF}`;
    const startY = h * 0.735;
    const gap = h * 0.047;
    for (let i = 0; i < letters.length; i++) {
      ctx.fillText(letters[i], w * 0.185, startY + i * gap);
    }
    ctx.restore();

    ctx.save();
    ctx.fillStyle = foil ? 'rgba(255,255,255,0.85)' : 'rgba(230, 194, 122, 0.72)';
    ctx.font = `500 ${Math.round(w * 0.023)}px ${SANS}`;
    ctx.textAlign = 'center';
    ctx.letterSpacing = `${Math.round(w * 0.01)}px`;
    ctx.fillText('BALATRO BENCH', cx, h * 0.915);
    ctx.restore();

    if (!foil && spec.foil > 0) {
      // a faint prism bloom so the polychrome reads even without the light sweep
      const g = ctx.createLinearGradient(w * 0.15, h * 0.2, w * 0.85, h * 0.85);
      g.addColorStop(0, `rgba(230, 194, 122, ${0.1 * spec.foil})`);
      g.addColorStop(0.45, `rgba(78, 141, 245, ${0.07 * spec.foil})`);
      g.addColorStop(0.7, `rgba(229, 72, 77, ${0.06 * spec.foil})`);
      g.addColorStop(1, `rgba(230, 194, 122, ${0.08 * spec.foil})`);
      ctx.save();
      ctx.globalCompositeOperation = 'screen';
      ctx.fillStyle = g;
      roundRect(ctx, w * 0.07, h * 0.05, w * 0.86, h * 0.9, w * 0.04);
      ctx.fill();
      ctx.restore();
    }
  });
}

/**
 * Cookie for the key spotlight: a vertical blade of light with a soft edge, so
 * the lit band that crosses the foil is a straight luminous half-plane rather
 * than a round hotspot. Outside the texture the light is black.
 */
export function createBladeCookie(w = 256, h = 256): HTMLCanvasElement {
  const canvas = makeCanvas(w, h);
  const ctx = canvas.getContext('2d')!;
  ctx.fillStyle = '#000';
  ctx.fillRect(0, 0, w, h);

  // The card fills roughly x 0.25..0.75 of the light's frame, so the lit half
  // runs from the left edge of the card to a hard edge at its centre line.
  const g = ctx.createLinearGradient(0, 0, w, 0);
  g.addColorStop(0, 'rgba(0, 0, 0, 0)');
  g.addColorStop(0.12, 'rgba(0, 0, 0, 0)');
  g.addColorStop(0.26, 'rgba(255, 240, 214, 0.72)');
  g.addColorStop(0.4, 'rgba(255, 250, 240, 1)');
  g.addColorStop(0.492, 'rgba(255, 250, 240, 1)');
  g.addColorStop(0.522, 'rgba(0, 0, 0, 0)');
  g.addColorStop(1, 'rgba(0, 0, 0, 0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, w, h);

  // fade the band out towards the top and bottom of the frame
  const v = ctx.createLinearGradient(0, 0, 0, h);
  v.addColorStop(0, 'rgba(0, 0, 0, 1)');
  v.addColorStop(0.16, 'rgba(0, 0, 0, 0)');
  v.addColorStop(0.84, 'rgba(0, 0, 0, 0)');
  v.addColorStop(1, 'rgba(0, 0, 0, 1)');
  ctx.fillStyle = v;
  ctx.fillRect(0, 0, w, h);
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

/**
 * Radial studio spot used behind the cards. The falloff stops at a quarter of
 * the canvas so the plane can be much larger than the visible spot, which keeps
 * its edges off screen.
 */
export function createGlowCanvas(size = 1024): HTMLCanvasElement {
  const canvas = makeCanvas(size, size);
  const ctx = canvas.getContext('2d')!;
  const radius = size * 0.25;
  const g = ctx.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, radius);
  g.addColorStop(0, 'rgba(230, 194, 122, 0.5)');
  g.addColorStop(0.28, 'rgba(230, 194, 122, 0.16)');
  g.addColorStop(0.62, 'rgba(78, 141, 245, 0.05)');
  g.addColorStop(1, 'rgba(0, 0, 0, 0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, size, size);
  return canvas;
}
