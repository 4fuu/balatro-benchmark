import type { Component } from 'solid-js';
import { onSettled } from 'solid-js';
import * as THREE from 'three';
import { gsap, reducedMotion } from '../lib/motion';
import { createBladeCookie, createDustCanvas, createGlowCanvas, type Suit } from './cardArt';
import {
  PIXEL_CARD_W,
  PIXEL_CLUSTER,
  PIXEL_HERO_SCALE,
  createPixelJokerDeck,
} from './pixelJokerDeck';

/** Distance from the hero card to the key light, in stage units. */
const KEY_DISTANCE = 13;
/** How far the pointer can slide the light band, in card half-widths. */
const KEY_SWEEP = 2.1;

const CARD_W = PIXEL_CARD_W;

/** Bounds of the card group in stage-local space, for viewport fitting. */
const CLUSTER = PIXEL_CLUSTER;

/**
 * Where the card group sits on screen, as fractions of the half viewport.
 * Landscape keeps it in the right half beside the copy; portrait lifts it into
 * the empty band above the copy.
 */
const FRAMING = {
  landscape: { x0: -0.02, x1: 0.55, y0: -0.62, y1: 0.72, maxScale: 1 },
  portrait: { x0: -0.9, x1: 0.9, y0: -0.2, y1: 0.78, maxScale: 0.8 },
};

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

    // A low front fill keeps every card readable; the blade below does the
    // dramatic work on the hero card.
    const fill = new THREE.DirectionalLight(0xfff0d8, 0.62);
    fill.position.set(-3, 4, 9);
    scene.add(fill);

    // Key: a spotlight carrying a half-plane cookie, so what lands on the foil
    // is a straight luminous edge rather than a round hotspot.
    const cookie = track(new THREE.CanvasTexture(createBladeCookie()));
    cookie.colorSpace = THREE.SRGBColorSpace;
    const key = new THREE.SpotLight(0xfff2de, 1, 0, 0.2, 0, 0);
    key.map = cookie;
    key.castShadow = false;
    scene.add(key);
    scene.add(key.target);

    // A cold glint that only exists while the stage is scrolling.
    const glint = new THREE.DirectionalLight(0xdce8ff, 0);
    glint.position.set(9, 3, 8);
    scene.add(glint);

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

    const stage = new THREE.Group();
    scene.add(stage);

    // The pixel-art Joker deck: card slab, card stock, drop shadow, hovering
    // character and edition glaze, each on its own depth plane.
    const deck = createPixelJokerDeck();
    const cards = deck.cards;
    for (const c of cards) stage.add(c.group);

    // The deal starts from this compact diagonal stack, in card order: main
    // card, blueprint, triboulet, perkeo. The back cards arc out and the main
    // card lands last. All angles stay well short of a half turn, so no card
    // ever shows a blank back.
    const DEAL_START = [
      { pos: [2.08, 0.56, 1.42], rot: [-0.12, 0.82, -0.24] },
      { pos: [1.9, 0.42, 1.24], rot: [-0.04, 0.3, 0.12] },
      { pos: [1.72, 0.28, 1.06], rot: [-0.04, 0.34, 0.08] },
      { pos: [1.54, 0.14, 0.88], rot: [-0.04, 0.38, 0.04] },
    ] as const;
    const cardEntrance = cards.map(() => ({ p: reduced ? 1 : 0 }));
    const entrance = { sweep: reduced ? 1 : 0 };
    let engaged = false;
    let entranceStarted = false;
    let entranceSettled = false;
    let entranceTl: gsap.core.Timeline | undefined;
    let settleTl: gsap.core.Timeline | undefined;
    let disposed = false;

    // A static frame (reduced motion, or a resize before the first tick) has to
    // wait for the sprites, otherwise it would paint empty card slabs. The
    // deal itself also waits, so its first pose is never missed.
    let spritesReady = false;
    void deck.ready.then(() => {
      if (disposed) return;
      spritesReady = true;
      if (reduced) {
        if (started) drawFrame();
        return;
      }
      if (engaged || window.scrollY > 1) {
        finishEntrance();
        drawFrame();
        return;
      }
      // Paint the opening stack before timing the deal. On a slow first
      // texture upload that frame can take a while, and without this pause the
      // timeline would jump straight to its final pose.
      drawFrame();
      requestAnimationFrame(() => requestAnimationFrame(() => maybeStartEntrance()));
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

    const hero = deck.hero;
    const heroPos = new THREE.Vector3();
    const heroNormal = new THREE.Vector3();
    const heroRight = new THREE.Vector3();
    const viewDir = new THREE.Vector3();
    const mirror = new THREE.Vector3();
    /** Half the hero card's width in world units, refreshed on resize. */
    let heroHalfW = CARD_W * 0.5;

    const pointer = { x: 0, y: 0, tx: 0, ty: 0 };
    let started = false;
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
      heroHalfW = CARD_W * 0.5 * PIXEL_HERO_SCALE * scale;
      if (reduced && started) drawFrame();
    };
    resize();
    window.addEventListener('resize', resize);

    const scroll = { depth: 0, intro: reduced ? 1 : 0 };
    const ctx = gsap.context(() => {
      if (!reduced) {
        gsap.to(scroll, {
          depth: 1,
          ease: 'none',
          scrollTrigger: {
            trigger: el.closest('.hero-runway') ?? document.documentElement,
            start: 'top top',
            end: 'bottom bottom',
            // The page position is already smoothed by Lenis, so the stage
            // follows it directly instead of easing it again.
            scrub: true,
          },
        });
      }
    });

    let raf = 0;
    let running = false;
    const clock = new THREE.Clock();

    const drawFrame = () => {
      if (scroll.depth > 0.001) engaged = true;
      // The card slabs are in the scene from the first tick, but the pixel art
      // arrives a moment later; drawing before then would only show bare slabs.
      if (!spritesReady) return;
      if (engaged && entranceStarted && !entranceSettled) settleEntrance();
      const t = reduced ? 0 : clock.getElapsedTime();
      const depth = scroll.depth;
      const intro = scroll.intro;

      pointer.x += (pointer.tx - pointer.x) * 0.08;
      pointer.y += (pointer.ty - pointer.y) * 0.08;
      const live = (1 - depth) * intro;
      // Fan: one-way unfold that eases to a stop at 78% depth, then hands over
      // to the recede. The zero slope there keeps the hand-off from snapping.
      const fan = 1 - Math.pow(1 - Math.min(1, depth / 0.78), 3);
      const recede = THREE.MathUtils.smoothstep(depth, 0.62, 1);

      for (let i = 0; i < cards.length; i++) {
        const c = cards[i];
        const f = c.float;
        const side = i % 2 === 0 ? -1 : 1;
        const p = cardEntrance[i].p;
        const q = 1 - p;
        const start = DEAL_START[i];
        const finalX =
          THREE.MathUtils.lerp(c.base.pos.x, c.spread.x, fan) + pointer.x * 0.26 * live;
        const finalY =
          THREE.MathUtils.lerp(c.base.pos.y, c.spread.y, fan) +
          Math.sin(t * f.speed + f.phase) * f.amp +
          pointer.y * 0.16 * live;
        const finalZ =
          THREE.MathUtils.lerp(c.base.pos.z, c.spread.z, fan) - recede * 2.4;
        // A quadratic arc lifts the back cards over the stack before they
        // settle; the main card takes a shallower path so its landing reads.
        const controlX =
          start.pos[0] + (finalX - start.pos[0]) * 0.55 + (finalX - CLUSTER.cx) * 0.12;
        const controlY = Math.max(start.pos[1], finalY) + (i === 0 ? 0.14 : 0.5);
        const controlZ = Math.max(start.pos[2], finalZ) + 0.1;

        c.group.position.set(
          q * q * start.pos[0] + 2 * q * p * controlX + p * p * finalX,
          q * q * start.pos[1] + 2 * q * p * controlY + p * p * finalY,
          q * q * start.pos[2] + 2 * q * p * controlZ + p * p * finalZ,
        );

        const rotX =
          c.base.rot.x +
          Math.sin(t * f.speed * 0.8 + f.phase) * f.tilt -
          pointer.y * 0.12 * live +
          fan * 0.22 * side;
        const rotY =
          c.base.rot.y +
          Math.cos(t * f.speed * 0.6 + f.phase) * f.tilt +
          pointer.x * 0.2 * live +
          fan * (i === 0 ? -0.5 : 0.62 * side);
        const rotZ =
          c.base.rot.z +
          Math.sin(t * f.speed * 0.5 + f.phase * 1.3) * f.tilt * 0.5 +
          fan * 0.16 * side;

        c.group.rotation.set(
          start.rot[0] + (rotX - start.rot[0]) * p,
          start.rot[1] + (rotY - start.rot[1]) * p,
          start.rot[2] + (rotZ - start.rot[2]) * p,
        );
      }

      // Layer parallax: the hovering character, its shadow and the edition
      // glaze all answer to the pointer, on top of the true perspective shift
      // the camera move already gives them.
      deck.updateParallax(pointer.x * live, pointer.y * live, t);

      // Key light: the mirror image of the camera about the hero card's face
      // normal, so on load the specular lobe sits dead centre on that card and
      // the cookie's hard edge splits the crown into a lit and an obsidian half.
      // The pointer slides light and target together along the card, which glides
      // the whole band across the foil.
      hero.group.updateWorldMatrix(true, false);
      hero.group.getWorldPosition(heroPos);
      heroNormal.set(0, 0, 1).transformDirection(hero.group.matrixWorld);
      heroRight.set(1, 0, 0).transformDirection(hero.group.matrixWorld);
      viewDir.copy(camera.position).sub(heroPos).normalize();
      mirror.copy(heroNormal).multiplyScalar(2 * viewDir.dot(heroNormal)).sub(viewDir);

      const sweepWave = Math.sin(Math.PI * entrance.sweep);
      const slide =
        (THREE.MathUtils.lerp(pointer.x, pointer.tx, 0.35) * KEY_SWEEP +
          Math.sin(t * 0.55) * 0.06) *
          heroHalfW *
          live +
        (1 - 2 * entrance.sweep) * sweepWave * 2.4 * heroHalfW;
      key.position
        .copy(heroPos)
        .addScaledVector(mirror, KEY_DISTANCE)
        .addScaledVector(heroRight, slide);
      key.target.position.copy(heroPos).addScaledVector(heroRight, slide);
      key.intensity =
        (0.95 + Math.sin(t * 0.7) * 0.08) *
        intro *
        (1 - recede * 0.6) *
        (1 + sweepWave * 0.35);
      deck.setKeyLight({
        position: key.position,
        target: key.target.position,
        intensity: key.intensity,
        cookie,
      });

      glint.position.set(9 - fan * 17, 3 + fan * 2.5, 8);
      glint.intensity = Math.sin(fan * Math.PI) * 1.3 * intro;

      glowMaterial.opacity = 0.5 * intro * (1 - recede * 0.8);
      dust.rotation.y = t * 0.012;
      dustMaterial.opacity = 0.42 * (1 - recede * 0.9);

      renderer.toneMappingExposure = baseExposure * (1 - recede * 0.72);

      camera.position.set(
        cameraBase.x + pointer.x * 0.35 + fan * 0.5,
        cameraBase.y + pointer.y * 0.22 - fan * 0.45,
        cameraBase.z + fan * 1.1 + recede * 3.2 + (1 - intro) * 1.5,
      );
      camera.lookAt(0.5 + fan * 0.25, -fan * 0.2, 0);

      renderer.render(scene, camera);
    };

    const frameLoop = () => {
      if (!running) return;
      raf = requestAnimationFrame(frameLoop);
      drawFrame();
    };

    /** Drop the deal straight to its final pose, without animating. */
    const finishEntrance = () => {
      entranceTl?.kill();
      settleTl?.kill();
      for (const e of cardEntrance) e.p = 1;
      entrance.sweep = 1;
      scroll.intro = 1;
      entranceStarted = true;
      entranceSettled = true;
    };

    /** Let scrolling take over mid-deal; never reverse or replay it. */
    const settleEntrance = () => {
      if (entranceSettled) return;
      entranceSettled = true;
      entranceTl?.kill();
      settleTl = gsap.timeline();
      for (const e of cardEntrance) {
        settleTl.to(e, { p: 1, duration: 0.34, ease: 'power2.out' }, 0);
      }
      settleTl.to(scroll, { intro: 1, duration: 0.34, ease: 'power2.out' }, 0);
      settleTl.to(entrance, { sweep: 1, duration: 0.24, ease: 'power2.out' }, 0);
    };

    const maybeStartEntrance = () => {
      if (disposed || reduced || entranceStarted || !started || !spritesReady) return;
      if (document.hidden) return;
      // A restored scroll position, or any scroll while the textures loaded,
      // means the first screen is already moving: skip the deal entirely.
      if (engaged || window.scrollY > 1) {
        finishEntrance();
        return;
      }
      entranceStarted = true;
      const tl = gsap.timeline({ onComplete: () => (entranceSettled = true) });
      entranceTl = tl;
      tl.to(scroll, { intro: 1, duration: 1.5, ease: 'power2.out' }, 0);
      tl.to(cardEntrance[3], { p: 1, duration: 0.86, ease: 'power2.out' }, 0.04);
      tl.to(cardEntrance[2], { p: 1, duration: 0.9, ease: 'power2.out' }, 0.14);
      tl.to(cardEntrance[1], { p: 1, duration: 0.94, ease: 'power2.out' }, 0.24);
      tl.to(cardEntrance[0], { p: 1, duration: 1.0, ease: 'power3.out' }, 0.42);
      // One foil pass across the main card as it lands; the envelope returns
      // the light to the pointer position when the sweep ends.
      tl.to(entrance, { sweep: 1, duration: 0.34, ease: 'power2.inOut' }, 1.14);
    };

    const start = () => {
      if (running || document.hidden) return;
      running = true;
      clock.getDelta();
      raf = requestAnimationFrame(frameLoop);
      maybeStartEntrance();
    };
    const stop = () => {
      running = false;
      cancelAnimationFrame(raf);
    };
    const onVisibility = () => (document.hidden ? stop() : start());
    document.addEventListener('visibilitychange', onVisibility);

    if (reduced) {
      // One static frame: nothing animates, but the stage stays visible. It is
      // redrawn once the sprites land, because `drawFrame` skips the frame
      // until then so a resize cannot paint empty card slabs.
      started = true;
      if (spritesReady) drawFrame();
    } else {
      started = true;
      start();
    }

    return () => {
      disposed = true;
      entranceTl?.kill();
      settleTl?.kill();
      stop();
      ctx.revert();
      window.removeEventListener('pointermove', onPointerMove);
      window.removeEventListener('resize', resize);
      observer.disconnect();
      document.removeEventListener('visibilitychange', onVisibility);
      deck.dispose();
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
