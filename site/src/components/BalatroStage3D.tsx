import type { Component } from 'solid-js';
import { onSettled } from 'solid-js';
import * as THREE from 'three';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { createBackCanvas, createDustCanvas, createFaceCanvas, type FaceSpec } from './cardArt';

const CARD_W = 2.5;
const CARD_H = 3.5;
const CARD_D = 0.06;

interface CardSeed {
  face?: FaceSpec;
  back?: 'diamond' | 'joker';
  position: [number, number, number];
  rotation: [number, number, number];
  scale: number;
  float: { amp: number; speed: number; phase: number; tilt: number };
  foil: number;
}

const CARDS: CardSeed[] = [
  {
    face: { rank: 'A', suit: 'spade', foil: 1 },
    position: [2.15, 0.25, 0.6],
    rotation: [-0.16, -0.42, 0.1],
    scale: 1,
    float: { amp: 0.11, speed: 0.42, phase: 0.0, tilt: 0.035 },
    foil: 1,
  },
  {
    back: 'joker',
    position: [3.7, 1.0, -1.5],
    rotation: [0.1, -0.78, -0.14],
    scale: 0.92,
    float: { amp: 0.14, speed: 0.33, phase: 1.7, tilt: 0.05 },
    foil: 0.85,
  },
  {
    face: { rank: 'K', suit: 'heart', foil: 0.6 },
    position: [0.35, -1.15, -1.1],
    rotation: [0.22, 0.34, -0.24],
    scale: 0.86,
    float: { amp: 0.1, speed: 0.5, phase: 3.1, tilt: 0.045 },
    foil: 0.6,
  },
  {
    face: { rank: 'J', suit: 'diamond', foil: 0.8 },
    position: [4.6, -0.85, -3.2],
    rotation: [-0.08, -1.02, 0.2],
    scale: 0.8,
    float: { amp: 0.16, speed: 0.28, phase: 4.4, tilt: 0.06 },
    foil: 0.8,
  },
  {
    back: 'diamond',
    position: [1.2, 1.75, -4.6],
    rotation: [0.3, 0.5, 0.38],
    scale: 0.72,
    float: { amp: 0.18, speed: 0.25, phase: 5.6, tilt: 0.07 },
    foil: 0.7,
  },
];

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

interface BuiltCard {
  group: THREE.Group;
  materials: THREE.Material[];
  base: { pos: THREE.Vector3; rot: THREE.Euler };
  float: CardSeed['float'];
}

export const BalatroStage3D: Component = () => {
  let canvas: HTMLCanvasElement | undefined;

  onSettled(() => {
    const el = canvas;
    if (!el) return;

    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({
        canvas: el,
        antialias: true,
        alpha: true,
        powerPreference: 'high-performance',
      });
    } catch {
      // No WebGL: the page keeps its CSS backdrop, nothing else changes.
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
    renderer.toneMappingExposure = 0.9;
    renderer.setClearColor(0x000000, 0);

    const scene = new THREE.Scene();
    scene.fog = new THREE.FogExp2(0x06070a, 0.055);

    const pmrem = new THREE.PMREMGenerator(renderer);
    const roomScene = new RoomEnvironment();
    const envRT = pmrem.fromScene(roomScene, 0.04);
    scene.environment = envRT.texture;
    scene.environmentIntensity = 0.3;
    roomScene.traverse(o => {
      const mesh = o as THREE.Mesh;
      if (mesh.isMesh) {
        mesh.geometry?.dispose();
        const mat = mesh.material as THREE.Material | THREE.Material[];
        if (Array.isArray(mat)) mat.forEach(m => m.dispose());
        else mat?.dispose();
      }
    });
    pmrem.dispose();

    const camera = new THREE.PerspectiveCamera(34, 1, 0.1, 60);
    const cameraBase = new THREE.Vector3(0, 0, 11.2);
    camera.position.copy(cameraBase);
    camera.lookAt(0, 0, 0);

    // studio lighting
    const ambient = new THREE.HemisphereLight(0x1a2030, 0x05060a, 0.35);
    scene.add(ambient);

    const key = new THREE.DirectionalLight(0xffe2b0, 0.95);
    key.position.set(-6.5, 5.5, 7.5);
    scene.add(key);

    const crimson = new THREE.DirectionalLight(0xe5484d, 2.6);
    crimson.position.set(9, -2.5, -3.5);
    scene.add(crimson);

    const cobalt = new THREE.DirectionalLight(0x3b82f6, 3.0);
    cobalt.position.set(7, 6.5, -6);
    scene.add(cobalt);

    const sweep = new THREE.PointLight(0xfff1d6, 0, 14, 1.6);
    sweep.position.set(2, 1, 4);
    scene.add(sweep);

    // cards
    const geometry = track(
      new THREE.ExtrudeGeometry(roundedShape(CARD_W, CARD_H, 0.16), {
        depth: CARD_D,
        bevelEnabled: true,
        bevelThickness: 0.022,
        bevelSize: 0.022,
        bevelSegments: 4,
        curveSegments: 18,
      }),
    );
    geometry.center();
    geometry.computeBoundingBox();
    const bb = geometry.boundingBox!;
    const uvScaleX = 1 / (bb.max.x - bb.min.x);
    const uvScaleY = 1 / (bb.max.y - bb.min.y);
    const uvOffsetX = -bb.min.x * uvScaleX;
    const uvOffsetY = -bb.min.y * uvScaleY;
    const uvAttr = geometry.attributes.uv;
    for (let i = 0; i < uvAttr.count; i++) {
      uvAttr.setXY(i, uvAttr.getX(i) * uvScaleX + uvOffsetX, uvAttr.getY(i) * uvScaleY + uvOffsetY);
    }
    uvAttr.needsUpdate = true;

    const edgeMaterial = track(
      new THREE.MeshStandardMaterial({
        color: 0x1b1d24,
        metalness: 0.9,
        roughness: 0.3,
      }),
    );

    const stage = new THREE.Group();
    scene.add(stage);

    const cards: BuiltCard[] = CARDS.map(seed => {
      const art = seed.face ? createFaceCanvas(seed.face) : createBackCanvas({ emblem: seed.back!, foil: seed.foil });
      const map = track(new THREE.CanvasTexture(art));
      map.colorSpace = THREE.SRGBColorSpace;
      map.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy());
      map.needsUpdate = true;

      const faceMaterial = track(
        new THREE.MeshPhysicalMaterial({
          map,
          metalness: 0.6,
          roughness: 0.52,
          clearcoat: 0.55,
          clearcoatRoughness: 0.34,
          iridescence: 0.3,
          iridescenceIOR: 1.35,
          iridescenceThicknessRange: [260, 420],
          envMapIntensity: 0.7,
        }),
      );
      const backMaterial = track(
        new THREE.MeshPhysicalMaterial({
          color: 0x0b0d12,
          metalness: 0.7,
          roughness: 0.5,
          clearcoat: 0.6,
          clearcoatRoughness: 0.3,
          iridescence: 0.28 * seed.foil,
          iridescenceIOR: 1.35,
          iridescenceThicknessRange: [260, 420],
        }),
      );

      const mesh = new THREE.Mesh(geometry, [faceMaterial, edgeMaterial, backMaterial]);
      const group = new THREE.Group();
      group.add(mesh);
      group.position.set(...seed.position);
      group.rotation.set(...seed.rotation);
      group.scale.setScalar(seed.scale);
      stage.add(group);

      return {
        group,
        materials: [faceMaterial, backMaterial],
        base: { pos: group.position.clone(), rot: group.rotation.clone() },
        float: seed.float,
      };
    });

    // dust
    const dustCount = 150;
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
        size: 0.07,
        transparent: true,
        opacity: 0.4,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
        color: 0xe6c27a,
      }),
    );
    const dust = new THREE.Points(dustGeometry, dustMaterial);
    scene.add(dust);

    // pointer + scroll state
    const pointer = { x: 0, y: 0, tx: 0, ty: 0 };
    const onPointerMove = (e: PointerEvent) => {
      pointer.tx = (e.clientX / window.innerWidth) * 2 - 1;
      pointer.ty = -((e.clientY / window.innerHeight) * 2 - 1);
    };
    window.addEventListener('pointermove', onPointerMove, { passive: true });

    let scrollT = 0;
    const readScroll = () => {
      const vh = window.innerHeight || 1;
      scrollT = Math.max(0, Math.min(1, window.scrollY / (vh * 0.62)));
    };
    readScroll();
    window.addEventListener('scroll', readScroll, { passive: true });

    let width = 0;
    let height = 0;
    const resize = () => {
      width = window.innerWidth;
      height = window.innerHeight;
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      renderer.setSize(width, height, false);
      camera.aspect = width / height;
      // keep the card cluster framed on narrow viewports
      const narrow = Math.max(0, 1.25 - camera.aspect);
      camera.fov = 34 + narrow * 20;
      camera.updateProjectionMatrix();
      // wide: cards sit right of the copy; narrow: cards rise above it
      stage.position.set(0.75 - narrow * 1.55, 1.15 + narrow * 2.9, 0);
      stage.scale.setScalar(0.58 - narrow * 0.1);
    };
    resize();
    window.addEventListener('resize', resize);

    const baseExposure = renderer.toneMappingExposure;
    let raf = 0;
    let running = false;
    const clock = new THREE.Clock();

    const frameLoop = () => {
      if (!running) return;
      raf = requestAnimationFrame(frameLoop);
      const t = reduced ? 0 : clock.getElapsedTime();

      pointer.x += (pointer.tx - pointer.x) * 0.05;
      pointer.y += (pointer.ty - pointer.y) * 0.05;
      const depth = scrollT;

      for (const c of cards) {
        const f = c.float;
        c.group.position.set(
          c.base.pos.x + pointer.x * 0.26 * (1 - depth),
          c.base.pos.y + Math.sin(t * f.speed + f.phase) * f.amp + pointer.y * 0.16 * (1 - depth),
          c.base.pos.z,
        );
        c.group.rotation.set(
          c.base.rot.x + Math.sin(t * f.speed * 0.8 + f.phase) * f.tilt - pointer.y * 0.12 * (1 - depth),
          c.base.rot.y + Math.cos(t * f.speed * 0.6 + f.phase) * f.tilt + pointer.x * 0.2 * (1 - depth),
          c.base.rot.z + Math.sin(t * f.speed * 0.5 + f.phase * 1.3) * f.tilt * 0.5,
        );
      }

      // light sweep follows the pointer across the foil
      sweep.position.set(1.5 + pointer.x * 4.2, 0.6 + pointer.y * 2.6, 4.2);
      sweep.intensity = (1.5 + Math.sin(t * 0.7) * 0.4) * (1 - depth * 0.9);

      // recede and darken as the leaderboard scrolls into view
      renderer.toneMappingExposure = baseExposure * (1 - depth * 0.92);

      dust.rotation.y = t * 0.012;
      dustMaterial.opacity = 0.4 * (1 - depth * 0.9);

      camera.position.set(
        cameraBase.x + pointer.x * 0.35,
        cameraBase.y + pointer.y * 0.22,
        cameraBase.z + depth * 3.4,
      );
      camera.lookAt(0.5, 0, 0);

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
      // one settled frame, then idle
      clock.getDelta();
      frameLoop();
      running = false;
    } else {
      start();
    }

    return () => {
      stop();
      window.removeEventListener('pointermove', onPointerMove);
      window.removeEventListener('scroll', readScroll);
      window.removeEventListener('resize', resize);
      document.removeEventListener('visibilitychange', onVisibility);
      for (const c of cards) c.materials.forEach(m => m.dispose());
      geometry.dispose();
      edgeMaterial.dispose();
      dustGeometry.dispose();
      dustMaterial.dispose();
      dustTexture.dispose();
      envRT.dispose();
      for (const d of disposables) d.dispose();
      renderer.dispose();
    };
  });

  return (
    <canvas
      ref={el => (canvas = el)}
      aria-hidden="true"
      class="pointer-events-none fixed inset-0 h-full w-full"
    />
  );
};
