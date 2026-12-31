/*
 * Блеск Killstreak поверх раскраски, как его рисует игра
 *
 * Формула - weapon_sheen_pass_ps2x.fxc (Source SDK 2013), её разбор в
 * sheen_look.py. Проход смешивается с готовым цветом в линейном пространстве,
 * поэтому второй меш не нужен: то же самое делает конец шейдера материала.
 *
 * Python присылает лист кадров маски, грани кубмапы и место вершин в маске.
 * Место посчитано по исходным точкам модели: в игре блеск не ползёт по
 * оружию, когда его двигают руки.
 */

import { patchShader } from './viewer_layers.js';

export const FPS = 25;
//: Пауза между проходами без «как в игре», секунды: пять секунд пустоты
//: в превью выглядели бы поломкой
export const SHORT_REST = 0.6;

/** Кадр маски в секунду `clock`: 0 - пауза, проход не рисуется */
export function frameOf(clock, frames, rest) {
  const pass = frames / FPS;
  const at = clock % (pass + Math.max(0, rest));
  return at < pass ? Math.min(frames - 1, Math.floor(at * FPS)) : 0;
}

/** Оттенок радуги: три прокси Sine со сдвигом на треть периода */
export function rainbowAt(clock, { period, peak }) {
  return [0, 1, 2].map((k) => peak * (0.5 + 0.5 * Math.sin(2 * Math.PI * (clock / period + k / 3))));
}

/** Место в маске у куска меша: номера его треугольников в исходном */
export function pickFaces(uv, faces) {
  const out = new Float32Array(faces.length * 6);
  faces.forEach((face, i) => out.set(uv.subarray(face * 6, face * 6 + 6), i * 6));
  return out;
}

/** Числа, как их пишут sheen_view.py и skin_kit.py */
export function floatsOf(base64) {
  const bytes = Uint8Array.from(atob(base64), (c) => c.charCodeAt(0));
  return new Float32Array(bytes.buffer);
}

const VERTEX_HEAD = 'attribute vec2 sheenUv;\nvarying vec2 vSheenUv;\n';
const FRAGMENT_HEAD = `uniform sampler2D sheenMask;
uniform samplerCube sheenCube;
uniform vec3 sheenTint;
uniform float sheenGain;
uniform float sheenLevel;
uniform float sheenOn;
varying vec2 vSheenUv;
`;
//: sheenLevel - ровная кубмапа (одно отражение в любую сторону), меньше нуля -
//: настоящая. Оси three.js переводятся в оси Source: по ним стоят её грани
const FRAGMENT_BODY = `	if ( sheenOn > 0.5 ) {
		vec3 sheenN = normalize( vNormal );
		vec3 sheenE = normalize( vViewPosition );
		vec3 sheenR = inverseTransformDirection( 2.0 * dot( sheenN, sheenE ) * sheenN - sheenE, viewMatrix );
		vec3 sheenEnv = sheenLevel >= 0.0 ? vec3( sheenLevel )
			: textureCube( sheenCube, vec3( sheenR.x, - sheenR.z, sheenR.y ) ).rgb;
		sheenEnv *= sheenTint * sheenGain;
		vec3 sheenShape = texture2D( sheenMask, vSheenUv ).rgb;
		float sheenAlpha = max( sheenEnv.r, max( sheenEnv.g, sheenEnv.b ) ) * sheenShape.r;
		outgoingLight = mix( outgoingLight, clamp( sheenEnv * sheenShape, 0.0, 1.0 ),
			clamp( sheenAlpha, 0.0, 1.0 ) );
	}
	#include <opaque_fragment>`;

/** Правка шейдера с этими uniform. Отдельно: проверяется в Node */
export const sheenPatch = (uniforms) => (shader) => {
  Object.assign(shader.uniforms, uniforms);
  shader.vertexShader = VERTEX_HEAD + shader.vertexShader.replace(
    '#include <begin_vertex>', '#include <begin_vertex>\n\tvSheenUv = sheenUv;');
  shader.fragmentShader = FRAGMENT_HEAD + shader.fragmentShader.replace(
    '#include <opaque_fragment>', FRAGMENT_BODY);
};

const nameOf = (mesh) => (mesh.material && mesh.material.name) || mesh.name;

/**
 * Слой блеска. `model()` - модель в кадре, `still()` - анимации выключены.
 *
 * set({looks, gaps}): look - {meshes, uv: {меш: base64}, sheet: {url, frames,
 * cols, cell_w, cell_h}, cube: url или '', level, gain, tint, rainbow, pause},
 * gaps - паузы между проходами как в игре. Пусто или null - убрать
 */
export function createSheenLayer(THREE, { model, still, requestRender }) {
  let looks = [];
  let gaps = false;
  let clock = 0;
  let held = -1;             // доля прохода, на которой держит страница: 0 - блеска нет, -1 - идёт сам
  let generation = 0;
  let dirty = false;
  let seen = null;
  let worn = [];             // [{material, uniforms, look}] в кадре

  const image = (url) => new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error('sheen image: ' + url));
    img.src = url;
  });

  function maskOf(sheet) {
    const canvas = document.createElement('canvas');
    canvas.width = sheet.cell_w;
    canvas.height = sheet.cell_h;
    const tex = new THREE.CanvasTexture(canvas);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
    tex.flipY = false;       // верх маски - v 0, как в игре
    return tex;
  }

  function cubeOf(strip) {
    const side = strip.height;
    const faces = [0, 1, 2, 3, 4, 5].map((i) => {
      const canvas = document.createElement('canvas');
      canvas.width = canvas.height = side;
      canvas.getContext('2d').drawImage(strip, i * side, 0, side, side, 0, 0, side, side);
      return canvas;
    });
    const tex = new THREE.CubeTexture(faces);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.needsUpdate = true;
    return tex;
  }

  async function ready(spec) {
    const [sheet, strip] = await Promise.all([
      image(spec.sheet.url), spec.cube ? image(spec.cube) : null]);
    return {
      ...spec, img: sheet, shown: -1,
      places: Object.fromEntries(Object.entries(spec.uv).map(([name, v]) => [name, floatsOf(v)])),
      mask: maskOf(spec.sheet),
      env: strip && cubeOf(strip),
    };
  }

  function drop(list) {
    for (const look of list) {
      look.mask.dispose();
      look.env?.dispose();
    }
  }

  async function set(scene) {
    const mine = ++generation;
    const specs = (scene && scene.looks) || [];
    const next = (await Promise.all(specs.map((spec) => ready(spec).catch((err) => {
      console.warn('[3D viewer] sheen:', err);
      return null;
    })))).filter(Boolean);
    // Пока грузилось, блеск сменили
    if (mine !== generation) { drop(next); return; }
    const past = looks;
    looks = next;
    gaps = Boolean(scene && scene.gaps);
    if (!past.length) clock = 0;
    dress();
    drop(past);
    requestRender();
  }

  /** Место вершин меша в маске или null: геометрия не та, что прислана */
  function placeOf(mesh, look) {
    const split = mesh.userData.partSplit;
    const uv = look.places[nameOf(split ? split.from : mesh)];
    if (!uv) return null;
    const count = mesh.geometry.attributes.position.count;
    const whole = split ? split.from.geometry.attributes.position.count : count;
    if (uv.length !== whole * 2) return null;
    return split ? pickFaces(uv, split.faces) : uv;
  }

  function dress() {
    dirty = false;
    seen = model();
    const before = worn;
    worn = [];
    if (seen) seen.traverse((mesh) => {
      const material = mesh.material;
      if (!mesh.isMesh || !material || Array.isArray(material) || !material.isMeshLambertMaterial) return;
      const look = looks.find((l) => l.meshes.includes(nameOf(mesh)));
      const place = look && placeOf(mesh, look);
      if (!place) return;
      if (mesh.geometry.userData.sheen !== look.places) {
        // Новый атрибут на живой геометрии оставил бы прежний буфер на видеокарте
        const old = mesh.geometry.attributes.sheenUv;
        if (old && old.array.length === place.length) { old.array.set(place); old.needsUpdate = true; }
        else mesh.geometry.setAttribute('sheenUv', new THREE.BufferAttribute(place.slice(), 2));
        mesh.geometry.userData.sheen = look.places;
      }
      const uniforms = before.find((w) => w.material === material)?.uniforms || {
        sheenMask: { value: null }, sheenCube: { value: null },
        sheenTint: { value: new THREE.Vector3() }, sheenGain: { value: 1 },
        sheenLevel: { value: -1 }, sheenOn: { value: 0 } };
      uniforms.sheenMask.value = look.mask;
      uniforms.sheenCube.value = look.env;
      uniforms.sheenGain.value = look.gain;
      uniforms.sheenLevel.value = look.env ? -1 : look.level;
      worn.push({ material, uniforms, look });
      if (!before.some((w) => w.material === material)) patchShader(material, 'sheen', sheenPatch(uniforms));
    });
    for (const { material } of before) {
      if (!worn.some((w) => w.material === material)) patchShader(material, 'sheen', null);
    }
    show();
  }

  const restOf = (look) => (gaps ? look.pause : SHORT_REST);

  /** Кадр и оттенок на сейчас. true - картинка сменилась */
  function show() {
    let changed = false;
    for (const look of looks) {
      const { cols, cell_w: w, cell_h: h, frames } = look.sheet;
      const at = held >= 0 ? held : still() ? 0.45 : -1;
      const frame = at >= 0 ? Math.round(at * (frames - 1)) : frameOf(clock, frames, restOf(look));
      if (frame !== look.shown) {
        look.shown = frame;
        changed = true;
        if (frame > 0) {
          look.mask.image.getContext('2d').drawImage(look.img, (frame % cols) * w,
            Math.floor(frame / cols) * h, w, h, 0, 0, w, h);
          look.mask.needsUpdate = true;
        }
      }
      look.now = look.rainbow ? rainbowAt(clock, look.rainbow) : look.tint;
    }
    for (const { uniforms, look } of worn) {
      uniforms.sheenOn.value = look.shown > 0 ? 1 : 0;
      uniforms.sheenTint.value.set(...look.now);
    }
    return changed;
  }

  return {
    set,
    /** Материал пересоздан: слой ляжет на него перед ближайшим кадром */
    wear(material) { dirty = true; return material; },
    /** Доля прохода, на которой стоять: 0 - пауза, -1 - идти самому */
    hold(at) { held = at; },
    /** Гасит блеск до вызова возвращённой функции: снимок на обложку */
    mute() {
      worn.forEach(({ uniforms }) => { uniforms.sheenOn.value = 0; });
      return show;
    },
    /** Шаг времени. true - кадр надо перерисовать */
    step(delta) {
      if (!looks.length) return false;
      if (dirty || model() !== seen) { dress(); return true; }
      clock += delta;
      return show() && worn.length > 0;
    },
    debug: () => ({ looks: looks.length, worn: worn.map((w) => w.material.name),
                    frames: looks.map((l) => l.shown), clock }),
  };
}
