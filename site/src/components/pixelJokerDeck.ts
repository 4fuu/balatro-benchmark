import * as THREE from 'three';

/**
 * Pixel-art Joker deck for the hero stage.
 *
 * Every card is a real 3D stack of layers rather than a flat texture:
 *
 *   z + 0.092  edition glaze (additive iridescent sweep, shader)
 *   z + 0.085  floating pixel-art character (alpha-tested, hovers off the card)
 *   z + 0.020  drop shadow the character casts on the card face
 *   z + 0.004  card stock carrying the sprite's own frame and background print
 *   z  0       extruded rounded slab with a dark metallic bevel
 *
 * The sprites are the native 142x190 Balatro Wiki PNGs, split into a card-stock
 * layer and an isolated character layer, so the character can physically hover
 * above the card and slide against it as the pointer moves.
 *
 * The sprite layers are lit by their own shader instead of the scene's standard
 * materials. Bright pixel art would otherwise pick up the crimson and cobalt rim
 * lights as diffuse colour and the art would turn pink or blue; here those lights
 * only ever contribute a specular glint, so the sprites keep their true colours.
 */

/** Native pixel grid of the sprites. The card slab follows this ratio so the art is never stretched. */
const SPRITE_W = 142;
const SPRITE_H = 190;

export const PIXEL_CARD_H = 3.5;
export const PIXEL_CARD_W = (PIXEL_CARD_H * SPRITE_W) / SPRITE_H;
export const PIXEL_CARD_D = 0.055;

/** Layer heights above the card face, in card-local units. */
const BACK_Z = PIXEL_CARD_D / 2 + 0.004;
const SHADOW_Z = PIXEL_CARD_D / 2 + 0.02;
const FOREGROUND_Z = PIXEL_CARD_D / 2 + 0.085;
const GLAZE_Z = PIXEL_CARD_D / 2 + 0.092;

/** How far the floating character slides against the card, in card-local units. */
const FOREGROUND_REACH = { x: 0.055, y: 0.04 };
/** The shadow lags behind the character, so the gap between them reads as height. */
const SHADOW_REACH = { x: 0.034, y: 0.022 };
/** Light comes from above, so the shadow rests slightly below the character. */
const SHADOW_DROP = 0.03;

/** Half-angle of the stage's key spot, used to project the blade cookie. */
const KEY_HALF_ANGLE = 0.2;

export type PixelEdition = 'polychrome' | 'holographic' | 'foil';

export interface PixelJokerSeed {
  /** File stem of the sprite layers under `public/jokers/`. */
  id: 'joker' | 'blueprint' | 'triboulet' | 'perkeo';
  position: [number, number, number];
  rotation: [number, number, number];
  scale: number;
  float: { amp: number; speed: number; phase: number; tilt: number };
  edition: PixelEdition;
  /** Glaze opacity. Kept low so the half-lit studio stays the dominant mood. */
  glaze: number;
  hero?: boolean;
}

/**
 * The same four slots the procedural deck used: hero centre, left foreground,
 * right mid and upper back, so the framing and the scroll fan stay as tuned.
 */
export const PIXEL_JOKERS: PixelJokerSeed[] = [
  {
    id: 'joker',
    position: [1.55, 0.2, 0.9],
    rotation: [-0.06, -0.2, 0.04],
    scale: 1.08,
    float: { amp: 0.09, speed: 0.38, phase: 0, tilt: 0.03 },
    edition: 'polychrome',
    glaze: 0.55,
    hero: true,
  },
  {
    id: 'blueprint',
    position: [-0.55, -0.75, -0.5],
    rotation: [0.12, 0.3, -0.16],
    scale: 0.9,
    float: { amp: 0.11, speed: 0.44, phase: 1.9, tilt: 0.04 },
    edition: 'foil',
    glaze: 0.4,
  },
  {
    id: 'triboulet',
    position: [3.35, -0.6, -1.4],
    rotation: [0.08, -0.62, 0.12],
    scale: 0.84,
    float: { amp: 0.13, speed: 0.33, phase: 3.4, tilt: 0.05 },
    edition: 'holographic',
    glaze: 0.45,
  },
  {
    id: 'perkeo',
    position: [2.6, 1.55, -2.6],
    rotation: [-0.06, -0.2, -0.12],
    scale: 0.76,
    float: { amp: 0.15, speed: 0.28, phase: 5.1, tilt: 0.055 },
    edition: 'foil',
    glaze: 0.4,
  },
];

/** Bounds of the card group in stage-local space, for viewport fitting. */
export const PIXEL_CLUSTER = (() => {
  let minX = Infinity;
  let maxX = -Infinity;
  let minY = Infinity;
  let maxY = -Infinity;
  for (const c of PIXEL_JOKERS) {
    // generous half extents so a rotated card stays inside the fitted box
    const hx = c.scale * PIXEL_CARD_W * 0.62;
    const hy = c.scale * PIXEL_CARD_H * 0.62;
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

/** Hero card scale, used to slide the key light in card half-widths. */
export const PIXEL_HERO_SCALE = PIXEL_JOKERS[0].scale;

interface EditionPalette {
  a: number;
  b: number;
  c: number;
}

const EDITIONS: Record<PixelEdition, EditionPalette> = {
  // Balatro's polychrome: the whole card shifts hue, so keep every stop muted
  // and let the champagne one dominate, otherwise the card reads purple.
  polychrome: { a: 0xe8c27a, b: 0x9fb6ff, c: 0xf2d6a4 },
  holographic: { a: 0x9fd0f0, b: 0xb9a8f0, c: 0xe6f0ff },
  foil: { a: 0xa9c0f5, b: 0xe6ecff, c: 0xe8c27a },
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
 * Card slab whose outer bounds are exactly CARD_W x CARD_H x CARD_D: the bevel
 * is taken out of the outline and the depth, so the sprite plane laid over the
 * face lines up with the slab edge. The corner radius follows the sprite's own
 * rounded corner so the two never disagree.
 */
function buildSlabGeometry(): THREE.ExtrudeGeometry {
  const bevel = 0.016;
  const radius = 0.13;
  const geometry = new THREE.ExtrudeGeometry(
    roundedShape(PIXEL_CARD_W - bevel * 2, PIXEL_CARD_H - bevel * 2, radius - bevel),
    {
      depth: PIXEL_CARD_D - bevel * 2,
      bevelEnabled: true,
      bevelThickness: bevel,
      bevelSize: bevel,
      bevelSegments: 4,
      curveSegments: 18,
    },
  );
  geometry.center();
  return geometry;
}

/**
 * Every sprite layer is sampled with nearest-neighbour filtering and no mip
 * chain, so a pixel edge stays a hard step at any distance or angle.
 */
function asPixelTexture(texture: THREE.Texture): THREE.Texture {
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.magFilter = THREE.NearestFilter;
  texture.minFilter = THREE.NearestFilter;
  texture.generateMipmaps = false;
  texture.needsUpdate = true;
  return texture;
}

/** The shadow silhouette is a mask, not colour, so it stays in linear space. */
function asMaskTexture(texture: THREE.Texture): THREE.Texture {
  texture.colorSpace = THREE.NoColorSpace;
  texture.magFilter = THREE.LinearFilter;
  texture.minFilter = THREE.LinearFilter;
  texture.generateMipmaps = false;
  texture.needsUpdate = true;
  return texture;
}

const FACE_VERTEX = /* glsl */ `
  varying vec2 vUv;
  varying vec3 vWorldPosition;
  varying vec3 vWorldNormal;

  #include <fog_pars_vertex>

  void main() {
    vUv = uv;
    vec4 world = modelMatrix * vec4(position, 1.0);
    vWorldPosition = world.xyz;
    vWorldNormal = normalize(mat3(modelMatrix) * normal);
    vec4 mvPosition = viewMatrix * world;
    gl_Position = projectionMatrix * mvPosition;
    #include <fog_vertex>
  }
`;

const FACE_FRAGMENT = /* glsl */ `
  uniform sampler2D uMap;
  uniform sampler2D uCookie;
  uniform float uAlphaTest;
  uniform float uAmbient;

  uniform vec3 uKeyPosition;
  uniform vec3 uKeyDirection;
  uniform vec3 uKeyColor;
  uniform float uKeyIntensity;
  uniform float uKeyTan;

  uniform vec3 uFillDirection;
  uniform vec3 uFillColor;

  uniform vec3 uRimColorA;
  uniform vec3 uRimDirectionA;
  uniform vec3 uRimColorB;
  uniform vec3 uRimDirectionB;

  varying vec2 vUv;
  varying vec3 vWorldPosition;
  varying vec3 vWorldNormal;

  #include <common>
  #include <fog_pars_fragment>

  void main() {
    vec4 texel = texture2D(uMap, vUv);
    if (texel.a < uAlphaTest) discard;
    vec3 albedo = texel.rgb;

    vec3 normal = normalize(vWorldNormal);
    vec3 view = normalize(cameraPosition - vWorldPosition);

    // The key is a spot carrying a half-plane cookie. Rebuild its projection so
    // the same blade that the stage aims at the hero card lands on every layer.
    vec3 toFragment = vWorldPosition - uKeyPosition;
    float along = dot(toFragment, uKeyDirection);
    vec3 right = normalize(cross(uKeyDirection, vec3(0.0, 1.0, 0.0)));
    vec3 up = cross(right, uKeyDirection);
    vec2 frame = vec2(dot(toFragment, right), dot(toFragment, up)) / (max(along, 0.0001) * uKeyTan);

    float blade = 0.0;
    if (along > 0.0 && abs(frame.x) < 1.0 && abs(frame.y) < 1.0) {
      blade = texture2D(uCookie, frame * 0.5 + 0.5).r;
    }

    vec3 toLight = -normalize(toFragment);
    float facing = max(dot(normal, toLight), 0.0);
    vec3 key = uKeyColor * (uKeyIntensity * blade * facing);

    // A low front fill keeps the shadow half readable without lifting it.
    vec3 fill = uFillColor * max(dot(normal, uFillDirection), 0.0);

    // The key's blade has to split the card without bleaching the pixel art, so
    // the lit side is allowed to approach, not exceed, the sprite's own colour.
    float shade = uAmbient + min(key.r * 0.52 + fill.r, 1.0);
    vec3 lit = albedo * shade;

    // The key sits at the mirror of the camera about the hero card, so its lobe
    // lands dead centre there and puts a rich highlight on the lit half.
    vec3 halfVector = normalize(toLight + view);
    float lobe = pow(max(dot(normal, halfVector), 0.0), 42.0) * blade * uKeyIntensity;
    lit += uKeyColor * lobe * 0.05;

    // The crimson and cobalt rims stay specular: they glint across the face at
    // grazing angles but never tint the pixel art.
    vec3 mirror = reflect(-view, normal);
    float rimA = pow(max(dot(mirror, uRimDirectionA), 0.0), 16.0);
    float rimB = pow(max(dot(mirror, uRimDirectionB), 0.0), 16.0);
    lit += uRimColorA * rimA * 0.05 + uRimColorB * rimB * 0.05;

    gl_FragColor = vec4(lit, 1.0);

    #include <tonemapping_fragment>
    #include <colorspace_fragment>
    #include <fog_fragment>
  }
`;

const GLAZE_VERTEX = /* glsl */ `
  varying vec2 vUv;
  varying vec3 vWorldPosition;
  varying vec3 vWorldNormal;

  void main() {
    vUv = uv;
    vec4 world = modelMatrix * vec4(position, 1.0);
    vWorldPosition = world.xyz;
    vWorldNormal = normalize(mat3(modelMatrix) * normal);
    gl_Position = projectionMatrix * viewMatrix * world;
  }
`;

const GLAZE_FRAGMENT = /* glsl */ `
  uniform sampler2D uMask;
  uniform float uTime;
  uniform vec2 uPointer;
  uniform float uStrength;
  uniform vec3 uTintA;
  uniform vec3 uTintB;
  uniform vec3 uTintC;

  varying vec2 vUv;
  varying vec3 vWorldPosition;
  varying vec3 vWorldNormal;

  void main() {
    // The sprite's own alpha keeps the glaze inside the card's rounded corners.
    float mask = texture2D(uMask, vUv).a;
    if (mask < 0.01) discard;

    vec3 view = normalize(cameraPosition - vWorldPosition);
    float facing = clamp(dot(normalize(vWorldNormal), view), 0.0, 1.0);
    float grazing = pow(1.0 - facing, 2.2);

    // A slow diagonal sweep that the pointer pushes across the card.
    float sweep = vUv.x * 0.9 + vUv.y * 0.55 - uPointer.x * 0.5 - uPointer.y * 0.3 + uTime * 0.045;
    float band = 0.5 + 0.5 * sin(sweep * 6.2831853);
    band = band * band * (3.0 - 2.0 * band);

    vec3 tint = mix(uTintA, uTintB, band);
    tint = mix(tint, uTintC, 0.5 + 0.5 * sin(sweep * 12.566371 + 1.7));

    float alpha = (0.02 + 0.06 * band + 0.12 * grazing) * uStrength * mask;
    gl_FragColor = vec4(tint, alpha);

    #include <tonemapping_fragment>
    #include <colorspace_fragment>
  }
`;

type LayerName = 'bg' | 'fg' | 'shadow';

const LAYERS: LayerName[] = ['bg', 'fg', 'shadow'];

export interface PixelJokerCard {
  group: THREE.Group;
  base: { pos: THREE.Vector3; rot: THREE.Euler };
  float: PixelJokerSeed['float'];
  spread: THREE.Vector3;
  seed: PixelJokerSeed;
}

/** The stage's key light, handed to the deck every frame. */
export interface PixelKeyLight {
  position: THREE.Vector3;
  target: THREE.Vector3;
  intensity: number;
  /** The half-plane blade cookie the spot projects. */
  cookie: THREE.Texture;
}

export interface PixelJokerDeck {
  cards: PixelJokerCard[];
  /** The card the stage aims its half-plane key light at. */
  hero: PixelJokerCard;
  /** Resolves once the pixel art has been uploaded to the GPU. */
  ready: Promise<void>;
  /** Slides the floating character, its shadow and the glaze for this frame. */
  updateParallax(pointerX: number, pointerY: number, time: number): void;
  /** Points the sprite layers at the stage's key light for this frame. */
  setKeyLight(light: PixelKeyLight): void;
  dispose(): void;
}

interface CardLayers {
  back: THREE.Mesh<THREE.PlaneGeometry, THREE.ShaderMaterial>;
  shadow: THREE.Mesh<THREE.PlaneGeometry, THREE.MeshBasicMaterial>;
  foreground: THREE.Mesh<THREE.PlaneGeometry, THREE.ShaderMaterial>;
  glaze: THREE.Mesh<THREE.PlaneGeometry, THREE.ShaderMaterial>;
}

/**
 * Builds the four card groups. The geometry and materials exist immediately so
 * the stage can start its entrance; the sprites arrive a moment later and are
 * swapped onto the waiting materials.
 */
export function createPixelJokerDeck(): PixelJokerDeck {
  const disposables: Array<{ dispose: () => void }> = [];
  const track = <T extends { dispose: () => void }>(x: T): T => {
    disposables.push(x);
    return x;
  };

  const slabGeometry = track(buildSlabGeometry());
  const planeGeometry = track(new THREE.PlaneGeometry(PIXEL_CARD_W, PIXEL_CARD_H));
  const edgeMaterial = track(
    new THREE.MeshStandardMaterial({ color: 0x0b0d14, metalness: 0.95, roughness: 0.28 }),
  );
  const capMaterial = track(
    new THREE.MeshStandardMaterial({ color: 0x0b0d14, metalness: 0.7, roughness: 0.48 }),
  );

  // Shared across every sprite layer; only the texture and the ambient differ.
  const keyPosition = new THREE.Vector3(0, 6, 12);
  const keyDirection = new THREE.Vector3(0, -0.4, -0.9).normalize();
  const keyColor = new THREE.Color(0xfff2de);
  const fillDirection = new THREE.Vector3(-3, 4, 9).normalize();
  const fillColor = new THREE.Color(0xfff0d8).multiplyScalar(0.2);
  const rimColorA = new THREE.Color(0xff3b4e);
  const rimDirectionA = new THREE.Vector3(-8, 0.5, -5.5).normalize();
  const rimColorB = new THREE.Color(0x3b82f6);
  const rimDirectionB = new THREE.Vector3(8, 0.5, -5).normalize();

  const faceMaterial = (ambient: number): THREE.ShaderMaterial =>
    track(
      new THREE.ShaderMaterial({
        uniforms: {
          ...THREE.UniformsUtils.clone(THREE.UniformsLib.fog),
          uMap: { value: null },
          uCookie: { value: null },
          uAlphaTest: { value: 0.5 },
          uAmbient: { value: ambient },
          uKeyPosition: { value: keyPosition },
          uKeyDirection: { value: keyDirection },
          uKeyColor: { value: keyColor },
          uKeyIntensity: { value: 1 },
          uKeyTan: { value: Math.tan(KEY_HALF_ANGLE) },
          uFillDirection: { value: fillDirection },
          uFillColor: { value: fillColor },
          uRimColorA: { value: rimColorA },
          uRimDirectionA: { value: rimDirectionA },
          uRimColorB: { value: rimColorB },
          uRimDirectionB: { value: rimDirectionB },
        },
        vertexShader: FACE_VERTEX,
        fragmentShader: FACE_FRAGMENT,
        fog: true,
      }),
    );

  const cards: PixelJokerCard[] = [];
  const layers: CardLayers[] = [];

  for (const seed of PIXEL_JOKERS) {
    const group = new THREE.Group();
    group.position.set(...seed.position);
    group.rotation.set(...seed.rotation);
    group.scale.setScalar(seed.scale);

    const slab = new THREE.Mesh(slabGeometry, [capMaterial, edgeMaterial]);
    group.add(slab);

    // Card stock: the sprite's own frame, print and background. Its alpha keeps
    // the rounded corners of the card, so the slab's bevel shows around it.
    const back = new THREE.Mesh(planeGeometry, faceMaterial(0.07));
    back.position.z = BACK_Z;
    group.add(back);

    const shadowMaterial = track(
      new THREE.MeshBasicMaterial({
        color: 0x04050a,
        transparent: true,
        opacity: 0.62,
        depthWrite: false,
        fog: false,
      }),
    );
    const shadow = new THREE.Mesh(planeGeometry, shadowMaterial);
    shadow.position.set(0, -SHADOW_DROP, SHADOW_Z);
    group.add(shadow);

    // The character hovers off the face: alpha-tested so its silhouette stays a
    // hard pixel edge and it still writes depth for the layers behind it.
    const foreground = new THREE.Mesh(planeGeometry, faceMaterial(0.1));
    foreground.position.z = FOREGROUND_Z;
    group.add(foreground);

    const palette = EDITIONS[seed.edition];
    const glazeMaterial = track(
      new THREE.ShaderMaterial({
        uniforms: {
          uMask: { value: null },
          uTime: { value: 0 },
          uPointer: { value: new THREE.Vector2() },
          uStrength: { value: seed.glaze },
          uTintA: { value: new THREE.Color(palette.a) },
          uTintB: { value: new THREE.Color(palette.b) },
          uTintC: { value: new THREE.Color(palette.c) },
        },
        vertexShader: GLAZE_VERTEX,
        fragmentShader: GLAZE_FRAGMENT,
        transparent: true,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
        fog: false,
      }),
    );
    const glaze = new THREE.Mesh(planeGeometry, glazeMaterial);
    glaze.position.z = GLAZE_Z;
    group.add(glaze);

    layers.push({ back, shadow, foreground, glaze });

    const spread = new THREE.Vector3(...seed.position);
    spread.x = seed.position[0] + (seed.position[0] - 1.5) * 0.55;
    spread.y = seed.position[1] + (seed.position[1] > 0 ? 0.9 : -0.9);
    spread.z = seed.position[2] - 2.2;

    cards.push({
      group,
      base: { pos: group.position.clone(), rot: group.rotation.clone() },
      float: seed.float,
      spread,
      seed,
    });
  }

  const loader = new THREE.TextureLoader();
  const ready = Promise.all(
    PIXEL_JOKERS.flatMap((seed, index) =>
      LAYERS.map(async layer => {
        const url = `${import.meta.env.BASE_URL}jokers/${seed.id}-${layer}.png`;
        try {
          const texture = await loader.loadAsync(url);
          const target = layers[index];
          if (layer === 'bg') {
            track(asPixelTexture(texture));
            target.back.material.uniforms.uMap.value = texture;
            target.glaze.material.uniforms.uMask.value = texture;
          } else if (layer === 'fg') {
            track(asPixelTexture(texture));
            target.foreground.material.uniforms.uMap.value = texture;
          } else {
            track(asMaskTexture(texture));
            target.shadow.material.alphaMap = texture;
            target.shadow.material.needsUpdate = true;
          }
        } catch {
          // A missing sprite only costs that layer; the slab and the other
          // layers still render, so the stage never blanks out.
        }
      }),
    ),
  ).then(() => undefined);

  const updateParallax = (pointerX: number, pointerY: number, time: number): void => {
    for (let i = 0; i < layers.length; i++) {
      const { foreground, shadow, glaze } = layers[i];
      // The viewer moves with the pointer, so the hovering character slides the
      // other way across the card, and its shadow slides less: the growing gap
      // between the two is what reads as height.
      foreground.position.x = -pointerX * FOREGROUND_REACH.x;
      foreground.position.y = -pointerY * FOREGROUND_REACH.y;
      shadow.position.x = pointerX * SHADOW_REACH.x;
      shadow.position.y = -SHADOW_DROP - pointerY * SHADOW_REACH.y;

      const uniforms = glaze.material.uniforms;
      uniforms.uPointer.value.set(pointerX, pointerY);
      uniforms.uTime.value = time;
    }
  };

  const setKeyLight = (light: PixelKeyLight): void => {
    keyPosition.copy(light.position);
    keyDirection.copy(light.target).sub(light.position).normalize();
    for (let i = 0; i < layers.length; i++) {
      const { back, foreground } = layers[i];
      for (const mesh of [back, foreground]) {
        mesh.material.uniforms.uKeyIntensity.value = light.intensity;
        mesh.material.uniforms.uCookie.value = light.cookie;
      }
    }
  };

  return {
    cards,
    hero: cards[0],
    ready,
    updateParallax,
    setKeyLight,
    dispose: () => {
      for (const d of disposables) d.dispose();
    },
  };
}
