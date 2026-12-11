import type { Component } from 'solid-js';
import { onSettled } from 'solid-js';
import * as THREE from 'three';
import { gsap, reducedMotion, ScrollTrigger } from '../lib/motion';
import { createDustCanvas, createFaceArt, createGlowCanvas, createJokerArt, type CardArt, type Suit } from './cardArt';

const CARD_W = 2.5;
const CARD_H = 3.5;
const CARD_D = 0.055;

interface CardSeed {
  art: () => CardArt;
  position: [number, number, number];
  rotation: [number, number, number];
  scale: number;
  float: { amp: number; speed: number; phase: number; tilt: number };
  foil: number;
  /** Hero card gets the polychrome treatment. */
  hero?: boolean;
}

const CARDS: CardSeed[] = [
  {
    art: () => createJokerArt({ foil: 1 }),
    position: [1.55, 0.2, 0.9],
    rotation: [-0.1, -0.34, 0.05],
    scale: 1.08,
    float: { amp: 0.09, speed: 0.38, phase: 0, tilt: 0.03 },
    foil: 1,
    hero: true,
  },
  {
    art: () => createFaceArt({ rank: 'A', suit: 'spade' }),
    position: [-0.55, -0.75, -0.5],
    rotation: [0.12, 0.3, -0.16],
    scale: 0.9,
    float: { amp: 0.11, speed: 0.44, phase: 1.9, tilt: 0.04 },
    foil: 0.7,
  },
  {
    art: () => createFaceArt({ rank: 'K', suit: 'heart' }),
    position: [3.35, -0.6, -1.4],
    rotation: [0.08, -0.62, 0.12],
    scale: 0.84,
    float: { amp: 0.13, speed: 0.33, phase: 3.4, tilt: 0.05 },
    foil: 0.75,
  },
  {
    art: () => createFaceArt({ rank: 'J', suit: 'diamond' }),
    position: [2.6, 1.55, -2.6],
    rotation: [-0.06, -0.2, -0.12],
    scale: 0.76,
    float: { amp: 0.15, speed: 0.28, phase: 5.1, tilt: 0.055 },
    foil: 0.8,
  },
];

/** Bounds of the card group in stage-local space, for viewport fitting. */
const CLUSTER = (() => {
  let minX = Infinity;
  let maxX = -Infinity;
  let minY = Infinity;
  let maxY = -Infinity;
  for (const c of CARDS) {
    // generous half extents so a rotated card stays inside the fitted box
    const hx = c.scale * CARD_W * 0.62;
    const hy = c.scale * CARD_H * 0.62;
    minX = Math.min(minX, c.position[0] - hx);
    maxX = Math.max(maxX, c.position[0] + hx);
    minY = Math.min(minY, c.position[1] - hy);
    maxY = Math.max(maxY, c.position[1] + hy);
  }
  return {
    w: maxX - minX,
    h: maxY - minY,
    cx: (minX + maxX) / 2,
    cy: (minY + maxY) / 2,
  };
})();

/**
 * Where the card group sits on screen, as fractions of the half viewport.
 * Landscape keeps it in the right half beside the copy; portrait lifts it into
 * the empty band above the copy.
 */
const FRAMING = {
  landscape: { x0: -0.02, x1: 0.55, y0: -0.62, y1: 0.72, maxScale: 1 },
  portrait: { x0: -0.9, x1: 0.9, y0: -0.2, y1: 0.78, maxScale: 0.8 },
};

function roundedShape(w: number, h: number, r: number): THREE.Shape {
  const x = -w / 2;
  const y = -h / 2;
  const s = new THREE.Shape();
  s.moveTo(x + r, y);
  s.lineTo(x + w - r, y);
  s.absarc(x + w - r, y + r, r, -Math.PI / 2, 0, false);
  s.lineTo(x + w, y + h - r);
  s.absarc(x + w - r, y + h - r, r, 0, Math.PI / 2, false);
  s.lineTo(x + r, y + h);
  s.absarc(x + r, y + h - r, r, Math.PI / 2, Math.PI, false);
  s.lineTo(x, y + r);
  s.absarc(x + r, y + r, r, Math.PI, Math.PI * 1.5, false);
  return s;
}

/**
 * A dark studio built from emissive panels: one neutral champagne strip
 * overhead, a crimson rim panel back-left and a cobalt rim panel back-right.
 * Nothing warm and muddy touches the card faces.
 */
function buildStudioEnvironment(renderer: THREE.WebGLRenderer): THREE.WebGLRenderTarget {
  const env = new THREE.Scene();
  env.background = new THREE.Color(0x020305);

  const panel = (
    w: number,
    h: number,
    color: number,
    intensity: number,
    pos: [number, number, number],
    look: [number, number, number],
  ) => {
    const mat = new THREE.MeshBasicMaterial({
      color: new THREE.Color(color).multiplyScalar(intensity),
      side: THREE.DoubleSide,
    });
    const mesh = new THREE.Mesh(new THREE.PlaneGeometry(w, h), mat);
    mesh.position.set(...pos);
    mesh.lookAt(...look);
    env.add(mesh);
    return { mesh, mat };
  };

  const panels = [
    // overhead softbox: clean champagne white, the only warm source
    panel(9, 1.6, 0xfff3dd, 5.2, [0, 7.5, 2.5], [0, 0, 0]),
    // front-left fill so faces keep their form
    panel(4, 5, 0xdfe6f5, 1.1, [-7, 1.5, 6], [0, 0, 0]),
    // crimson rim, back left
    panel(3.2, 7, 0xff3b4e, 5.5, [-7.5, 0.5, -5.5], [0, 0, 0]),
    // cobalt rim, back right
    panel(3.2, 7, 0x3b82f6, 6.2, [8, 0.5, -5], [0, 0, 0]),
    // thin floor bounce, cool and dim
    panel(10, 2, 0x1c2740, 1.2, [0, -7, 1], [0, 0, 0]),
  ];

  const pmrem = new THREE.PMREMGenerator(renderer);
  const target = pmrem.fromScene(env, 0.035);
  pmrem.dispose();
  for (const p of panels) {
    p.mesh.geometry.dispose();
    p.mat.dispose();
  }
  return target;
}

interface BuiltCard {
  group: THREE.Group;
  base: { pos: THREE.Vector3; rot: THREE.Euler };
  float: CardSeed['float'];
  spread: THREE.Vector3;
}

export const BalatroStage3D: Component = () => {
  let canvas: HTMLCanvasElement | undefined;

  onSettled(() => {
    const el = canvas;
    if (!el) return;

    const reduced = reducedMotion();

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({
        canvas: el,
        antialias: true,
        // Opaque: a transparent buffer composites over the page background and
        // leaves a faint rectangle where the additive glow writes alpha.
        alpha: false,
        powerPreference: 'high-performance',
      });
    } catch {
      return;
    }

    const disposables: Array<{ dispose: () => void }> = [];
    const track = <T extends { dispose: () => void }>(x: T): T => {
      disposables.push(x);
      return x;
    };

    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    const baseExposure = 1.0;
    renderer.toneMappingExposure = baseExposure;
    renderer.setClearColor(0x06070a, 1);

    const scene = new THREE.Scene();
    scene.fog = new THREE.FogExp2(0x06070a, 0.022);

    const envRT = track(buildStudioEnvironment(renderer));
    scene.environment = envRT.texture;
    scene.environmentIntensity = 1;

    const camera = new THREE.PerspectiveCamera(34, 1, 0.1, 60);
    const cameraBase = new THREE.Vector3(0, 0, 11.2);
    camera.position.copy(cameraBase);
    camera.lookAt(0, 0, 0);

    const ambient = new THREE.HemisphereLight(0x202838, 0x05060a, 0.5);
    scene.add(ambient);

    const key = new THREE.DirectionalLight(0xfff0d8, 1.5);
    key.position.set(-4.5, 7.5, 6);
    scene.add(key);

    const crimson = new THREE.DirectionalLight(0xff3b4e, 2.8);
    crimson.position.set(-8, 0.5, -5.5);
    scene.add(crimson);

    const cobalt = new THREE.DirectionalLight(0x3b82f6, 3.2);
    cobalt.position.set(8, 0.5, -5);
    scene.add(cobalt);

    // studio spot glow behind the cards
    const glowTexture = track(new THREE.CanvasTexture(createGlowCanvas()));
    const glowMaterial = track(
      new THREE.MeshBasicMaterial({
        map: glowTexture,
        transparent: true,
        opacity: 0.5,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
        fog: false,
      }),
    );
    const glow = new THREE.Mesh(track(new THREE.PlaneGeometry(52, 52)), glowMaterial);
    glow.position.set(1.6, 0.4, -3.6);
    scene.add(glow);

    const geometry = track(
      new THREE.ExtrudeGeometry(roundedShape(CARD_W, CARD_H, 0.16), {
        depth: CARD_D,
        bevelEnabled: true,
        bevelThickness: 0.02,
        bevelSize: 0.02,
        bevelSegments: 4,
        curveSegments: 18,
      }),
    );
    geometry.center();
    const bb = geometry.boundingBox!;
    const uvAttr = geometry.attributes.uv;
    const sx = 1 / (bb.max.x - bb.min.x);
    const sy = 1 / (bb.max.y - bb.min.y);
    for (let i = 0; i < uvAttr.count; i++) {
      uvAttr.setXY(i, uvAttr.getX(i) * sx - bb.min.x * sx, uvAttr.getY(i) * sy - bb.min.y * sy);
    }
    uvAttr.needsUpdate = true;

    const edgeMaterial = track(
      new THREE.MeshStandardMaterial({ color: 0x0b0d14, metalness: 0.95, roughness: 0.28 }),
    );

    const stage = new THREE.Group();
    scene.add(stage);

    const cards: BuiltCard[] = CARDS.map(seed => {
      const art = seed.art();
      const map = track(new THREE.CanvasTexture(art.map));
      map.colorSpace = THREE.SRGBColorSpace;
      map.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy());
      const foilMap = track(new THREE.CanvasTexture(art.foil));
      foilMap.colorSpace = THREE.NoColorSpace;
      foilMap.anisotropy = map.anisotropy;

      const face = track(
        new THREE.MeshPhysicalMaterial({
          map,
          metalness: 1,
          metalnessMap: foilMap,
          roughness: 0.42,
          roughnessMap: foilMap,
          clearcoat: seed.hero ? 0.9 : 0.7,
          clearcoatRoughness: 0.3,
          iridescence: seed.hero ? 0.85 : 0.6,
          iridescenceIOR: 1.45,
          iridescenceThicknessRange: [160, 620],
          envMapIntensity: seed.hero ? 1.5 : 1.2,
        }),
      );
      const back = track(
        new THREE.MeshPhysicalMaterial({
          color: 0x0b0d14,
          metalness: 0.9,
          roughness: 0.42,
          clearcoat: 0.6,
          clearcoatRoughness: 0.2,
          iridescence: 0.4 * seed.foil,
          iridescenceIOR: 1.4,
          iridescenceThicknessRange: [200, 480],
        }),
      );

      const mesh = new THREE.Mesh(geometry, [face, edgeMaterial, back]);
      const group = new THREE.Group();
      group.add(mesh);
      group.position.set(...seed.position);
      group.rotation.set(...seed.rotation);
      group.scale.setScalar(seed.scale);
      stage.add(group);

      const spread = new THREE.Vector3(...seed.position);
      spread.x = seed.position[0] + (seed.position[0] - 1.5) * 0.55;
      spread.y = seed.position[1] + (seed.position[1] > 0 ? 0.9 : -0.9);
      spread.z = seed.position[2] - 2.2;

      return {
        group,
        base: { pos: group.position.clone(), rot: group.rotation.clone() },
        float: seed.float,
        spread,
      };
    });

    const dustCount = 170;
    const dustPositions = new Float32Array(dustCount * 3);
    for (let i = 0; i < dustCount; i++) {
      dustPositions[i * 3] = (Math.random() - 0.3) * 20;
      dustPositions[i * 3 + 1] = (Math.random() - 0.5) * 11;
      dustPositions[i * 3 + 2] = (Math.random() - 0.6) * 12;
    }
    const dustGeometry = track(new THREE.BufferGeometry());
    dustGeometry.setAttribute('position', new THREE.BufferAttribute(dustPositions, 3));
    const dustTexture = track(new THREE.CanvasTexture(createDustCanvas()));
    const dustMaterial = track(
      new THREE.PointsMaterial({
        map: dustTexture,
        size: 0.06,
        transparent: true,
        opacity: 0.42,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
        color: 0xe6c27a,
      }),
    );
    const dust = new THREE.Points(dustGeometry, dustMaterial);
    scene.add(dust);

    const pointer = { x: 0, y: 0, tx: 0, ty: 0 };
    const onPointerMove = (e: PointerEvent) => {
      pointer.tx = (e.clientX / window.innerWidth) * 2 - 1;
      pointer.ty = -((e.clientY / window.innerHeight) * 2 - 1);
    };
    const observer = new ResizeObserver(() => resize());
    observer.observe(el);
    window.addEventListener('pointermove', onPointerMove, { passive: true });

    let width = 0;
    let height = 0;
    const resize = () => {
      const box = el.getBoundingClientRect();
      width = Math.max(1, Math.round(box.width || window.innerWidth));
      height = Math.max(1, Math.round(box.height || window.innerHeight));
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      renderer.setSize(width, height, false);
      camera.aspect = width / height;
      const narrow = Math.max(0, 1.25 - camera.aspect);
      camera.fov = 34 + narrow * 20;
      camera.updateProjectionMatrix();

      // Fit the card group into its target rectangle on screen. The camera
      // looks at x = 0.5, so world x = 0.5 is the horizontal centre.
      const halfH = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)) * cameraBase.z;
      const halfW = halfH * camera.aspect;
      const frame = camera.aspect < 1 ? FRAMING.portrait : FRAMING.landscape;
      const targetW = (frame.x1 - frame.x0) * halfW;
      const targetH = (frame.y1 - frame.y0) * halfH;
      const scale = Math.min(targetW / CLUSTER.w, targetH / CLUSTER.h, frame.maxScale);
      const centerX = 0.5 + ((frame.x0 + frame.x1) / 2) * halfW;
      const centerY = ((frame.y0 + frame.y1) / 2) * halfH;

      stage.scale.setScalar(scale);
      stage.position.set(centerX - scale * CLUSTER.cx, centerY - scale * CLUSTER.cy, 0);
      glow.position.set(centerX, centerY, -3.4);
    };
    resize();
    window.addEventListener('resize', resize);

    // scroll-linked state, driven by GSAP ScrollTrigger
    const scroll = { depth: 0, intro: reduced ? 1 : 0 };
    const ctx = gsap.context(() => {
      if (!reduced) {
        ScrollTrigger.create({
          trigger: document.documentElement,
          start: 'top top',
          end: '+=75%',
          scrub: 0.6,
          onUpdate: self => {
            scroll.depth = self.progress;
          },
        });
      }
    });

    let raf = 0;
    let running = false;
    const clock = new THREE.Clock();

    const frameLoop = () => {
      if (!running) return;
      raf = requestAnimationFrame(frameLoop);
      const t = reduced ? 0 : clock.getElapsedTime();
      const depth = scroll.depth;
      const intro = scroll.intro;

      pointer.x += (pointer.tx - pointer.x) * 0.05;
      pointer.y += (pointer.ty - pointer.y) * 0.05;
      const live = (1 - depth) * intro;

      for (let i = 0; i < cards.length; i++) {
        const c = cards[i];
        const f = c.float;
        // entrance: cards start deep in the fog and settle into place
        const introZ = -(1 - intro) * (5 + i * 1.4);
        const introRot = (1 - intro) * (i % 2 === 0 ? 0.5 : -0.5);
        const spread = depth;

        c.group.position.set(
          THREE.MathUtils.lerp(c.base.pos.x, c.spread.x, spread) + pointer.x * 0.26 * live,
          THREE.MathUtils.lerp(c.base.pos.y, c.spread.y, spread) +
            Math.sin(t * f.speed + f.phase) * f.amp +
            pointer.y * 0.16 * live,
          THREE.MathUtils.lerp(c.base.pos.z, c.spread.z, spread) + introZ,
        );
        c.group.rotation.set(
          c.base.rot.x + Math.sin(t * f.speed * 0.8 + f.phase) * f.tilt - pointer.y * 0.12 * live,
          c.base.rot.y +
            Math.cos(t * f.speed * 0.6 + f.phase) * f.tilt +
            pointer.x * 0.2 * live +
            introRot +
            spread * (i % 2 === 0 ? -0.35 : 0.35),
          c.base.rot.z + Math.sin(t * f.speed * 0.5 + f.phase * 1.3) * f.tilt * 0.5,
        );
      }

      // light sweep: the key swings with the pointer, so the foil sheen slides
      key.position.set(
        -4.5 + pointer.x * 5.5,
        7.5 - pointer.y * 2.5,
        6,
      );
      key.intensity = (1.5 + Math.sin(t * 0.7) * 0.18) * intro;

      glowMaterial.opacity = 0.5 * intro * (1 - depth * 0.85);
      dust.rotation.y = t * 0.012;
      dustMaterial.opacity = 0.42 * (1 - depth * 0.9);

      renderer.toneMappingExposure = baseExposure * (1 - depth * 0.9);

      camera.position.set(
        cameraBase.x + pointer.x * 0.35,
        cameraBase.y + pointer.y * 0.22 - depth * 0.55,
        cameraBase.z + depth * 3.6 + (1 - intro) * 1.5,
      );
      camera.lookAt(0.5, -depth * 0.35, 0);

      renderer.render(scene, camera);
    };

    const start = () => {
      if (running || document.hidden) return;
      running = true;
      clock.getDelta();
      raf = requestAnimationFrame(frameLoop);
    };
    const stop = () => {
      running = false;
      cancelAnimationFrame(raf);
    };
    const onVisibility = () => (document.hidden ? stop() : start());
    document.addEventListener('visibilitychange', onVisibility);

    if (reduced) {
      clock.getDelta();
      frameLoop();
      running = false;
    } else {
      start();
      // entrance timeline: the card group unfolds out of the depth of field
      gsap.to(scroll, { intro: 1, duration: 1.5, ease: 'power3.out' });
    }

    return () => {
      stop();
      ctx.revert();
      window.removeEventListener('pointermove', onPointerMove);
      window.removeEventListener('resize', resize);
      observer.disconnect();
      document.removeEventListener('visibilitychange', onVisibility);
      for (const d of disposables) d.dispose();
      renderer.dispose();
    };
  });

  return (
    <canvas
      ref={el => (canvas = el)}
      aria-hidden="true"
      class="stage-canvas"
    />
  );
};

export type { Suit };
