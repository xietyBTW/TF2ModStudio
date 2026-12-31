/*
 * Мазки кисти на коже рук, посчитанные на видеокарте
 *
 * То же, что arm_bare/looks/brush.py: на каждом пикселе копится, сколько его касались,
 * а цвет берётся от накопленного. Перья, цвета и шум приходят оттуда, числа внутри
 * формул общие. Картинка поделена на плитки, и касание рисуется только на тех, что рядом
 */

import { createPainter } from './viewer_skin_gpu.js';

export const LINES = ['veins', 'scars'];
const TILE = 32;              // пикселей
const MARGIN = 4;             // рисунок выходит за край развёртки, ink._MARGIN и ещё пиксель
//: Касание - шесть int16, skin_art._SCALE
const SCALE = [1000, 10000, 1000, 10000, 10000, 100];

/** Место на выпрямленной руке: по нему считаются расстояния */
export const unrolled = ([along, turn, far]) => [along, far * Math.cos(turn), far * Math.sin(turn)];
export const rolled = ([x, y, z]) => [x, Math.atan2(z, y), Math.hypot(y, z)];

/** Касания в строку работы и обратно. Рисуют всегда разобранное: оно округлено */
export function packed(path) {
  const all = new Int16Array(path.flatMap((dot) => dot.map((v, k) => Math.round(v * SCALE[k]))));
  return btoa(Array.from(new Uint8Array(all.buffer), (b) => String.fromCharCode(b)).join(''));
}
export function unpacked(dots) {
  const all = new Int16Array(Uint8Array.from(atob(dots), (c) => c.charCodeAt(0)).buffer);
  return Array.from({ length: all.length / 6 }, (_, i) => SCALE.map((scale, k) => all[6 * i + k] / scale));
}

/** Половина толщины линии в каждой точке пути, brush.widths */
export function widths({ layer, size, power }, places) {
  let long = 0;
  const way = places.map((p, i) => (long += i ? Math.hypot(...p.map((v, k) => v - places[i - 1][k])) : 0));
  return way.map((at) => {
    const part = at / Math.max(long, 1e-9);
    if (layer === 'scars') {
      return (0.02 + 0.06 * size + 0.03 * power / 100) * (1 - Math.abs(2 * part - 1) ** 3) ** 0.7 + 0.006;
    }
    return (0.03 + 0.11 * size) * (1 - 0.55 * part);
  });
}

const TILE_VERTEX = `
attribute vec2 tile; attribute vec4 from, to; attribute vec3 face; attribute vec2 beside;
uniform vec2 size;
varying vec4 vFrom, vTo; varying vec3 vFace; varying vec2 vBeside;
void main() {
  vFrom = from; vTo = to; vFace = face; vBeside = beside;
  gl_Position = vec4((tile + position.xy) * ${TILE}.0 / size * 2.0 - 1.0, 0.0, 1.0);
}`;
const PIXEL = `
uniform highp sampler2D place, facing, grain0;
varying vec4 vFrom, vTo; varying vec3 vFace; varying vec2 vBeside;
uniform float side;
ivec2 at; vec3 here; float seen;
void begin() {
  at = ivec2(gl_FragCoord.xy);
  vec4 arm = texelFetch(place, at, 0);
  if (arm.a != side) discard;
  here = vec3(arm.r, arm.b * cos(arm.g), arm.b * sin(arm.g));
  // Сквозь палец кисть не красит
  seen = smoothstep(-0.2, 0.3, dot(texelFetch(facing, at, 0).xyz * 2.0 - 1.0, vFace));
}`;
const DOT_FRAGMENT = `${PIXEL}
uniform vec3 pen;       // где касание слабеет, где кончается, насколько край рваный
uniform float radius;
void main() {
  begin();
  float away = distance(here, vFrom.xyz) / radius + pen.z * (texelFetch(grain0, at, 0).r - 0.5);
  gl_FragColor = vec4(vFrom.w * (1.0 - smoothstep(pen.x, pen.y, away)) * seen, 0.0, 0.0, 0.0);
}`;
const LINE_FRAGMENT = `${PIXEL}
uniform float vein;     // сила вены, у шрама 0
float wide;
float along(vec3 a, vec3 b) {
  vec3 way = b - a, off = here - a;
  float part = clamp(dot(off, way) / max(dot(way, way), 1e-9), 0.0, 1.0);
  wide = mix(vFrom.w, vTo.w, part);
  return length(off - part * way);
}
vec3 turned(vec3 p, float by) { return vec3(p.x, p.y * cos(by) - p.z * sin(by), p.y * sin(by) + p.z * cos(by)); }
void main() {
  begin();
  float away = along(vFrom.xyz, vTo.xyz);
  vec2 much;
  if (vein > 0.0) {
    // Кромка сбоку: свет падает на вену сверху
    float mine = wide, beside = along(turned(vFrom.xyz, vBeside.x), turned(vTo.xyz, vBeside.y));
    much = vein * (1.0 - smoothstep(0.0, 1.8 * mine, vec2(away, beside)));
  } else {
    away += 0.023 * (texelFetch(grain0, at, 0).b - 0.5);
    much = vec2(1.0 - smoothstep(0.8 * wide, 2.4 * wide, away), 1.0 - smoothstep(0.4 * wide, wide, away));
  }
  gl_FragColor = vec4(much * seen, 0.0, 0.0);
}`;
const ADD_FRAGMENT = `
uniform highp sampler2D state, sum;
uniform vec3 pen;       // сколько кладёт касание, предел, стирают ли
uniform vec2 kind; uniform float lines;
void main() {
  ivec2 at = ivec2(gl_FragCoord.xy);
  vec4 was = texelFetch(state, at, 0);
  vec2 much = texelFetch(sum, at, 0).rg;
  vec4 now = was;
  if (pen.z > 0.0) {
    float left = max((exp(-pen.x * pen.y * much.x) - 0.02) / 0.98, 0.0);
    now.ra *= left;
    if (lines > 0.0) now.g *= left;
  } else if (lines > 0.0) now.rg = max(was.rg, much);
  else {
    now.r = max(was.r, min(pen.y, was.r + pen.x * much.x));
    float fresh = max((now.r - was.r) / max(now.r, 1e-3), 1.0 - exp(-0.12 * much.x));
    now.gb += (kind - was.gb) * fresh;
  }
  gl_FragColor = now;
}`;
const COPY_FRAGMENT = `
uniform highp sampler2D state;
void main() { gl_FragColor = texelFetch(state, ivec2(gl_FragCoord.xy), 0); }`;

/** Цвета накопленного, те же, что в brush.py: `was` - кожа, `noise` - шум пикселя */
export const COLORS = `
uniform highp sampler2D grain0, grain1;
uniform vec3 ages[24]; uniform float stops[6]; uniform vec3 reds[4];
vec3 noise0, noise1;
vec3 veined(vec3 skin, vec4 state) {
  float deep = state.r, lit = state.g;
  skin *= 1.0 + (vec3(1.10, 1.08, 1.05) - 1.0) * max(lit - deep, 0.0) * 0.9;
  return skin * (1.0 + (vec3(0.72, 0.87, 0.96) - 1.0) * deep * clamp(0.75 + 0.5 * noise0.g, 0.0, 1.0));
}
vec3 bruised(vec3 skin, vec4 state) {
  if (state.r <= 0.003) return skin;
  float much = min(state.r * (0.72 + 0.56 * noise0.g), 2.6);
  int first = min(int(state.g), 2), stop = 1;
  while (stop < 5 && much > stops[stop]) stop++;
  float part = state.g - float(first), way = (much - stops[stop - 1]) / (stops[stop] - stops[stop - 1]);
  int young = first * 6 + stop, old = young + 6;
  return skin * mix(mix(ages[young - 1], ages[young], way), mix(ages[old - 1], ages[old], way), part);
}
vec3 scarred(vec3 skin, vec4 state) {
  float edge = state.r, core = state.g;
  skin *= 1.0 + (vec3(0.76, 0.58, 0.60) - 1.0) * edge * (1.0 - core) * 0.8;
  return skin * (1.0 + (vec3(1.08, 1.16, 1.16) - 1.0) * core);
}
vec3 haired(vec3 skin, vec4 state) {
  if (state.r <= 0.003) return skin;
  float hair = noise1.b, bare = 1.0 - 0.85 * clamp(state.r, 0.0, 1.0);
  return skin * (1.0 + (vec3(0.36, 0.30, 0.28) - 1.0) * smoothstep(0.0, 0.15, hair - bare) * (0.5 + 0.5 * hair));
}
vec3 dirty(vec3 skin, vec4 state) {
  if (state.r <= 0.003) return skin;
  float much = state.r, soot = state.g, oil = state.b;
  float rough = (1.0 - 0.75 * oil) * (0.75 * (noise0.g - 0.5) + 0.45 * (noise0.b - 0.5));
  float share = smoothstep(0.22, 0.95, much + rough) * min(1.0, much * 3.0) * 0.94;
  vec3 tone = (1.0 - soot - oil) * vec3(0.52, 0.60, 0.67) + soot * vec3(0.80, 0.78, 0.74) + oil * vec3(0.80, 0.84, 0.88);
  return skin * (1.0 - tone * share);
}
vec3 bloody(vec3 skin, vec4 state) {
  if (state.r <= 0.003) return skin;
  float much = state.r, age = state.g;
  float ragged = 0.35 + noise1.r + 0.4 * noise1.g + 0.22 * (noise0.b - 0.5);
  float crack = 1.0 - 0.5 * clamp(age - 1.2, 0.0, 1.0) * smoothstep(0.5, 0.8, noise0.b);
  float share = smoothstep(0.62, 0.78, much * ragged) * 0.9 * crack;
  skin *= 1.0 + (vec3(1.0, 0.66, 0.62) - 1.0) * min(much, 1.0) * 0.8;
  int first = min(int(age), 2);
  return mix(skin, mix(reds[first], reds[first + 1], age - float(first)), share);
}`;

export function createSkinBrush(THREE, renderer) {
  const gpu = createPainter(THREE, renderer);
  let kit = null, place = null, facing = null, tiles = null, pens = null, grain = null;
  let sum = null, next = null, fresh = '';      // `next` - накопленное с текущим мазком, `fresh` - чьё оно
  let live = null;                              // мазок, который ведут: { stroke, path, tiles }
  let done = [];                                // мазки, что уже легли
  const states = new Map();                     // слой -> накопленное
  const blank = new THREE.DataTexture(new Uint8Array([0, 0, 0, 255]), 1, 1);
  blank.needsUpdate = true;
  const mats = {};

  const target = () => gpu.target(kit.size, { type: THREE.HalfFloatType });
  const keyOf = (s) => `${s.layer} ${s.left} ${s.size} ${s.power} ${s.kind} ${s.erase} ${s.dots}`;

  /** Какие места руки лежат на каждой плитке: [левая ли] -> [{ x, y, low, high }] */
  function cut() {
    const [wide, high] = kit.size, found = [new Map(), new Map()];
    for (let t = 0; t < kit.uv.length / 6; t++) {
      const corners = [0, 1, 2].map((k) => {
        const p = 5 * (3 * t + k), v = kit.place;
        return [v[p], v[p + 3] * v[p + 1], v[p + 3] * v[p + 2]];
      });
      const [us, vs] = [0, 1].map((k) => [0, 1, 2].map((n) => kit.uv[6 * t + 2 * n + k] * (k ? high : wide)));
      const mine = found[kit.place[15 * t + 4] > 0.5 ? 1 : 0];
      const cell = (v, most) => Math.min(Math.max(Math.floor(v / TILE), 0), most / TILE - 1);
      for (let y = cell(Math.min(...vs) - MARGIN, high); y <= cell(Math.max(...vs) + MARGIN, high); y++) {
        for (let x = cell(Math.min(...us) - MARGIN, wide); x <= cell(Math.max(...us) + MARGIN, wide); x++) {
          const key = y * wide + x;
          let one = mine.get(key);
          if (!one) mine.set(key, one = { x, y, low: [Infinity, Infinity, Infinity], high: [-Infinity, -Infinity, -Infinity] });
          for (const p of corners) {
            for (let k = 0; k < 3; k++) { one.low[k] = Math.min(one.low[k], p[k]); one.high[k] = Math.max(one.high[k], p[k]); }
          }
        }
      }
    }
    return found.map((m) => [...m.values()]);
  }

  function near(left, low, high) {
    return tiles[left ? 1 : 0].filter((t) => [0, 1, 2].every((k) => t.high[k] >= low[k] && t.low[k] <= high[k]));
  }

  /** `rows` - [плитка, from, to, face, beside] */
  function sheetOf(rows) {
    const geometry = new THREE.InstancedBufferGeometry();
    geometry.setAttribute('position', new THREE.BufferAttribute(new Float32Array([0, 0, 0, 1, 0, 0, 0, 1, 0, 1, 1, 0]), 3));
    geometry.setIndex([0, 1, 2, 2, 1, 3]);
    const put = (name, count, of) => geometry.setAttribute(name,
      new THREE.InstancedBufferAttribute(new Float32Array(rows.flatMap(of)), count));
    put('tile', 2, ([t]) => [t.x, t.y]);
    if (rows[0].length > 1) {
      put('from', 4, (r) => r[1]);
      put('to', 4, (r) => r[2]);
      put('face', 3, (r) => r[3]);
      put('beside', 2, (r) => r[4]);
    }
    geometry.instanceCount = rows.length;
    return geometry;
  }

  function run(mat, rows, into, values) {
    if (!rows.length) return;
    for (const [name, value] of Object.entries(values)) mat.uniforms[name].value = value;
    const mesh = new THREE.Mesh(sheetOf(rows), mat);
    mesh.frustumCulled = false;
    gpu.draw(mesh, into);
    mesh.geometry.dispose();
  }

  function ready() {
    if (sum) return;
    tiles = cut();
    sum = target();
    next = target();
    gpu.clear(next, 1);
    const size = new THREE.Vector2(...kit.size), over = { vertexShader: TILE_VERTEX, transparent: true, blending: THREE.CustomBlending,
      blendSrc: THREE.OneFactor, blendDst: THREE.OneFactor, blendSrcAlpha: THREE.OneFactor, blendDstAlpha: THREE.OneFactor };
    const pixel = { size, place, facing, grain0: null, side: 1 };
    mats.dot = gpu.material(DOT_FRAGMENT, { ...pixel, pen: null, radius: 1 }, over);
    mats.line = gpu.material(LINE_FRAGMENT, { ...pixel, vein: 0 }, { ...over, blendEquation: THREE.MaxEquation });
    mats.add = gpu.material(ADD_FRAGMENT, { size, state: null, sum: sum.texture, pen: null, kind: null, lines: 0 },
      { vertexShader: TILE_VERTEX, blending: THREE.NoBlending });
    mats.copy = gpu.material(COPY_FRAGMENT, { size, state: null }, { vertexShader: TILE_VERTEX, blending: THREE.NoBlending });
  }

  const isLine = (stroke) => LINES.includes(stroke.layer) && !stroke.erase;
  const faceOf = ([, , , tilt, around]) => {
    const flat = Math.sqrt(Math.max(1 - tilt * tilt, 0));
    return [tilt, flat * Math.cos(around), flat * Math.sin(around)];
  };

  /** Касания `path` в сумму мазка. Вернёт задетые плитки */
  function touch(stroke, path) {
    const rows = [], common = { side: stroke.left ? 2 : 1, grain0: grain[0], place, facing };
    const places = path.map(unrolled);
    if (isLine(stroke)) {
      const thick = widths(stroke, places);
      for (let n = 0; n + 1 < places.length; n++) {
        const [a, b] = [places[n], places[n + 1]], reach = 2.4 * Math.max(thick[n], thick[n + 1]) + 0.2;
        const beside = [n, n + 1].map((k) => 0.15 / Math.max(path[k][2], 0.3));
        for (const t of near(stroke.left, a.map((v, k) => Math.min(v, b[k]) - reach), a.map((v, k) => Math.max(v, b[k]) + reach))) {
          rows.push([t, [...a, thick[n]], [...b, thick[n + 1]], faceOf(path[n]), beside]);
        }
      }
      run(mats.line, rows, sum, { ...common, vein: stroke.layer === 'veins' ? stroke.power / 100 : 0 });
    } else {
      const pen = pens[stroke.erase ? 'erase' : stroke.layer], reach = stroke.size * (pen.high + pen.bend / 2);
      path.forEach((dot, n) => {
        for (const t of near(stroke.left, places[n].map((v) => v - reach), places[n].map((v) => v + reach))) {
          rows.push([t, [...places[n], dot[5]], [0, 0, 0, 0], faceOf(dot), [0, 0]]);
        }
      });
      run(mats.dot, rows, sum, { ...common, radius: stroke.size, pen: new THREE.Vector3(pen.low, pen.high, pen.bend) });
    }
    return new Set(rows.map(([t]) => t));
  }

  /** Сумма мазка поверх накопленного, на плитках `where` */
  function add(stroke, where) {
    const pen = pens[stroke.erase ? 'erase' : stroke.layer], power = stroke.power / 100, oil = stroke.kind >= 1.5;
    run(mats.add, [...where].map((t) => [t]), next, {
      state: states.get(stroke.layer).texture, lines: LINES.includes(stroke.layer) ? 1 : 0,
      kind: stroke.layer === 'dirt' ? new THREE.Vector2(oil ? 0 : Math.min(stroke.kind, 1), oil ? 1 : 0) : new THREE.Vector2(stroke.kind, 0),
      pen: pen ? new THREE.Vector3(pen.add, pen.least + pen.most * power ** pen.curve, stroke.erase ? 1 : 0) : new THREE.Vector3(),
    });
  }

  function open(stroke) {
    ready();
    if (!states.has(stroke.layer)) {
      states.set(stroke.layer, target());
      gpu.clear(states.get(stroke.layer), 1);
      if (fresh === stroke.layer) fresh = '';
    }
    if (fresh !== stroke.layer) {
      fresh = stroke.layer;
      run(mats.copy, tiles.flat().map((t) => [t]), next, { state: states.get(stroke.layer).texture });
    }
    gpu.clear(sum);
  }

  const settle = (layer, where, from = next, into = states.get(layer)) => run(mats.copy, [...where].map((t) => [t]), into, { state: from.texture });

  function lay(stroke) {
    open(stroke);
    const where = touch(stroke, unpacked(stroke.dots));
    add(stroke, where);
    settle(stroke.layer, where);
  }

  function forget() {
    states.forEach((t) => t.dispose());
    states.clear();
    done = [];
    fresh = '';
  }

  return {
    /** Руки другие: `spot` и `side` - места пикселей и куда смотрит кожа */
    kit(value, spot, side) { kit = value; place = spot; facing = side; },
    /** Перья, см. skin_kit.pens, и шум картинками */
    pens(value, pictures) { pens = value; grain = pictures; },
    /** Кладёт недостающее. true - что-то изменилось */
    sync(strokes) {
      if (live || !kit || (!strokes.length && !done.length)) return false;
      const keys = strokes.map(keyOf);
      const known = done.length <= keys.length && done.every((key, i) => key === keys[i]);
      if (known && done.length === keys.length) return false;
      if (!known) forget();
      strokes.slice(done.length).forEach(lay);
      done = keys;
      return true;
    },
    /** Мазок ведут: `dots` - новые касания */
    begin(stroke) { open(stroke); live = { stroke, path: [], where: new Set() }; },
    move(dots) {
      const { stroke, path, where } = live;
      path.push(...dots);
      if (isLine(stroke)) {
        // Линия сходит на нет к концам, и с каждой точкой меняется вся
        gpu.clear(sum);
        touch(stroke, path).forEach((t) => where.add(t));
        add(stroke, where);
      } else {
        const now = touch(stroke, dots);
        now.forEach((t) => where.add(t));
        add(stroke, now);
      }
    },
    /** Мазок окончен. `stroke` - каким он ушёл в работу, null - бросили */
    end(stroke) {
      const { stroke: { layer }, where } = live;
      live = null;
      if (stroke) { settle(layer, where); done.push(keyOf(stroke)); }
      else settle(layer, where, states.get(layer), next);
    },
    /** Накопленное слоя, вместе с мазком, который ведут */
    state: (layer) => (live?.stroke.layer === layer ? next : states.get(layer))?.texture || blank,
    get busy() { return Boolean(live); },
    drop() {
      live = null;
      forget();
      [sum, next].forEach((t) => t?.dispose());
      Object.values(mats).forEach((m) => m.dispose());
      sum = next = tiles = kit = null;
    },
  };
}
