/*
 * Голая кожа рук, сложенная на видеокарте
 *
 * Пока её правят, картинку материала заменяет сложенная здесь: Python рисует такую
 * больше секунды. Порядок и числа те же, что у Sheet._dressed (arm_bare/sheet.py):
 * кожа, свой вид класса, слои, наколки, волосы, грязь и кровь. Нарисованное кистью
 * (viewer_skin_brush.js) лежит вместе со своим слоем. Наколка ложится по месту
 * каждого пикселя на руке, а не по развёртке, поэтому на швах не рвётся
 */

import { patchShader } from './viewer_layers.js';
import { floatsOf } from './viewer_sheen.js';
import { COLORS, createSkinBrush } from './viewer_skin_brush.js';
import { createPainter } from './viewer_skin_gpu.js';

export const SPAN = 2.2;      // от середины до края эскиза, sketches.SPAN
export const GIRTH = 2.5;     // spot.GIRTH
const FINE = 60;              // stamp._FINE
const FRESH = 0.92;           // stamp._FRESH
const MARGIN = 3;             // ink._MARGIN: на столько рисунок выходит за край развёртки
const KEPT = 14;              // картинок в памяти видеокарты
const LATE = 6000;            // дольше картинку от Python не ждём
//: Слои до наколок и после, снизу вверх
const UNDER = ['alive', 'veins', 'bruises', 'scars'];
const OVER = ['hair', 'dirt', 'blood'];

const PLACE_VERTEX = `
attribute vec3 around, face; attribute vec2 far, shift;
uniform vec2 size;
varying vec3 vAround, vFace; varying vec2 vFar, vShift;
void main() {
  vAround = around; vFace = face; vFar = far; vShift = shift;
  gl_Position = vec4((position.xy + shift / size) * 2.0 - 1.0, 0.0, 1.0);
}`;
const PLACE_FRAGMENT = `
varying vec3 vAround; varying vec2 vFar, vShift;
void main() {
  // Сдвинутая копия продолжает свой треугольник, а не повторяет его край
  vec3 on = vAround + dFdx(vAround) * vShift.x + dFdy(vAround) * vShift.y;
  gl_FragColor = vec4(on.x, atan(on.z, on.y), vFar.x, vFar.y > 0.5 ? 2.0 : 1.0);
}`;
const FACING_FRAGMENT = `
varying vec3 vFace;
void main() { gl_FragColor = vec4(vFace * 0.5 + 0.5, 1.0); }`;
const LAYER_HEAD = `${COLORS}
uniform float whole; uniform vec2 size;
ivec2 at;
// Слой картинкой: во сколько раз он меняет кожу. Ластик её убирает
vec3 laid(vec3 skin, highp sampler2D layer, float much) {
  return much > 0.0 ? skin * (1.0 + (texelFetch(layer, at, 0).rgb * whole - 1.0) * much) : skin;
}
void begin() {
  at = ivec2(gl_FragCoord.xy);
  noise0 = texelFetch(grain0, at, 0).rgb;
  noise1 = texelFetch(grain1, at, 0).rgb;
}`;
const SKIN_FRAGMENT = `${LAYER_HEAD}
uniform highp sampler2D plain, drawn, alive, veins, bruises, scars, veinsState, bruisesState, scarsState;
uniform float power; uniform vec4 much;
void main() {
  begin();
  vec2 on = gl_FragCoord.xy / size;
  vec3 skin = texelFetch(plain, at, 0).rgb;
  if (power > 0.0) skin = mix(skin, texelFetch(drawn, at, 0).rgb, power);
  skin = laid(skin, alive, much.x);
  vec4 state = texture2D(veinsState, on);
  skin = veined(laid(skin, veins, much.y * state.a), state);
  state = texture2D(bruisesState, on);
  skin = bruised(laid(skin, bruises, much.z * state.a), state);
  state = texture2D(scarsState, on);
  skin = scarred(laid(skin, scars, much.w * state.a), state);
  gl_FragColor = vec4(skin, 1.0);
}`;
const OVER_FRAGMENT = `${LAYER_HEAD}
uniform highp sampler2D skin, hair, dirt, blood, hairState, dirtState, bloodState;
uniform vec4 much;
void main() {
  begin();
  vec2 on = gl_FragCoord.xy / size;
  vec3 color = texelFetch(skin, at, 0).rgb;
  vec4 state = texture2D(hairState, on);
  color = haired(laid(color, hair, much.x * state.a), state);
  state = texture2D(dirtState, on);
  color = dirty(laid(color, dirt, much.y * state.a), state);
  // У крови в слое, сколько её: ложится она цветом
  state = texture2D(bloodState, on);
  if (much.z > 0.0) state.r += texelFetch(blood, at, 0).r * whole * much.z * state.a;
  gl_FragColor = vec4(bloody(color, state), 1.0);
}`;
const COPY_FRAGMENT = `
uniform highp sampler2D skin;
void main() { gl_FragColor = texelFetch(skin, ivec2(gl_FragCoord.xy), 0); }`;
const TATTOO_FRAGMENT = `
uniform highp sampler2D place, skin; uniform sampler2D sketch, faded;
uniform vec4 at;        // вдоль руки, обход, наклон, размер
uniform vec4 band;      // повторов вокруг руки, период, какая рука, точек эскиза на пиксель кожи
uniform vec4 ink;       // цвет чернил и нужны ли они
uniform vec2 size; uniform float much, usual;
const float PI = 3.141592653589793;
const vec3 LIGHT = vec3(0.3, 0.6, 0.1);
void main() {
  ivec2 pixel = ivec2(gl_FragCoord.xy);
  vec4 arm = texelFetch(place, pixel, 0);
  if (arm.a != band.z) discard;
  float around = mod(arm.g - at.y + PI, 2.0 * PI) - PI, along = arm.r - at.x, high = band.y > 0.0 ? band.y : ${2 * SPAN};
  vec2 on;
  if (band.y > 0.0) on = vec2(along / at.w, around / (2.0 * PI) * band.x * band.y);
  else {
    float off = around * arm.b, c = cos(at.z), s = sin(at.z);
    on = vec2(along * s - off * c, off * s + along * c) / at.w;
    if (abs(on.y) >= ${SPAN}) discard;
  }
  if (abs(on.x) >= ${SPAN}) discard;
  vec4 drawn = textureLod(sketch, vec2(on.x / ${2 * SPAN} + 0.5, 0.5 - on.y / high), band.w);
  if (drawn.a <= 0.0) discard;
  vec3 color = drawn.rgb / drawn.a;
  float share = drawn.a;
  if (ink.a > 0.0) { share *= 1.0 - 0.8 * dot(color, LIGHT); color = ink.rgb; }
  float shade = (0.45 + 0.55 * dot(texelFetch(skin, pixel, 0).rgb, LIGHT) / usual) * (0.4 + 0.6 * min(1.0, usual * 255.0 / 160.0));
  gl_FragColor = vec4(color * shade, share * texture2D(faded, gl_FragCoord.xy / size).r * much);
}`;
// Картинка здесь без пометки sRGB, поэтому переводится в шейдере
const WORN = `
  vec4 sampledDiffuseColor = texture2D(skinLive, vMapUv);
  sampledDiffuseColor.rgb = mix(pow(sampledDiffuseColor.rgb * 0.9478672986 + vec3(0.0521327014), vec3(2.4)),
    sampledDiffuseColor.rgb * 0.0773993808, vec3(lessThanEqual(sampledDiffuseColor.rgb, vec3(0.04045))));
  diffuseColor.rgb *= sampledDiffuseColor.rgb;`;

/** Узор вокруг руки сходится сам с собой: сколько повторов и какой они величины */
export function bandOf(tattoo) {
  if (!tattoo.period) return { count: 0, size: tattoo.size };
  const count = Math.max(Math.round(2 * Math.PI * GIRTH / (tattoo.period * tattoo.size)), 1);
  return { count, size: 2 * Math.PI * GIRTH / count / tattoo.period };
}

// env: { renderer, model(), requestRender, material - имя материала кожи }
export function createSkinLive(THREE, env) {
  const { renderer } = env;
  const { material, quad, target, draw, clear } = createPainter(THREE, renderer);
  const brush = createSkinBrush(THREE, renderer);
  let kit = null;           // { key, size, whole, uv, place, facing }
  let look = null;          // что показать, см. set
  let stale = false;        // сложенное отстало от look
  let dirty = false;        // меши или материалы новые
  let seen = null;
  let leaving = null;       // { paths, since }: ждём картинку от Python
  let gpu = null;
  const worn = new Set();   // материалы, на которых сейчас сложенная кожа
  const shown = { skinLive: { value: null } };
  const pictures = new Map();       // адрес -> { tex, ready }, давно не нужные первыми
  const patch = (shader) => {
    shader.uniforms.skinLive = shown.skinLive;
    shader.fragmentShader = 'uniform sampler2D skinLive;\n' + shader.fragmentShader.replace('#include <map_fragment>', WORN);
  };

  function picture(url, sketch = false) {
    let found = pictures.get(url);
    if (found) pictures.delete(url);
    else {
      found = { ready: false, tex: new THREE.TextureLoader().load(url, () => { found.ready = true; stale = true; env.requestRender(); },
        undefined, () => console.warn('[3D viewer] skin picture failed:', url)) };
      // Слои читаются пиксель в пиксель, уменьшается только эскиз
      found.tex.minFilter = sketch ? THREE.LinearMipmapLinearFilter : THREE.LinearFilter;
      found.tex.generateMipmaps = sketch;
      found.tex.premultiplyAlpha = sketch;
      if (sketch) found.tex.wrapT = THREE.RepeatWrapping;
    }
    pictures.set(url, found);
    return found;
  }

  const wanted = () => [look.plain, look.power > 0 && look.drawn, look.faded,
    ...look.layers.map((l) => l.url), ...(look.pens?.grain || [])].filter(Boolean);

  /** Проход со слоями `names`: у каждого своя картинка и нарисованное */
  function layered(fragment, names, uniforms) {
    const own = Object.fromEntries(names.flatMap((name) => [[name, null], [`${name}State`, null]]));
    return material(fragment, { ...own, ...uniforms, whole: 255 / kit.whole, size: new THREE.Vector2(...kit.size),
      much: new THREE.Vector4(), grain0: null, grain1: null, ages: new Array(72).fill(1), stops: [0, 1, 2, 3, 4, 5], reds: new Array(12).fill(0) });
  }

  function build() {
    const { size } = kit;
    gpu = {
      skin: target(size), inked: target(size),
      out: target(size, { generateMipmaps: true, minFilter: THREE.LinearMipmapLinearFilter, magFilter: THREE.LinearFilter,
        anisotropy: Math.min(4, renderer.capabilities.getMaxAnisotropy()) }),
      place: target(size, { type: THREE.FloatType }), facing: target(size), ink: new THREE.Scene(), tattoos: [], base: '',
    };
    drawPlaces();
    brush.kit(kit, gpu.place.texture, gpu.facing.texture);
    gpu.under = quad(layered(SKIN_FRAGMENT, UNDER, { plain: null, drawn: null, power: 0 }));
    gpu.ink.add(quad(material(COPY_FRAGMENT, { skin: gpu.skin.texture }, { transparent: true, blending: THREE.NoBlending }), -1));
    gpu.over = quad(layered(OVER_FRAGMENT, OVER, { skin: gpu.inked.texture }));
    shown.skinLive.value = gpu.out.texture;
    dirty = true;
  }

  /** Место каждого пикселя и куда он смотрит. За край развёртки оно выходит сдвинутыми копиями, своё ложится последним */
  function drawPlaces() {
    const geometry = new THREE.InstancedBufferGeometry();
    const count = kit.uv.length / 2, at = new Float32Array(count * 3), around = new Float32Array(count * 3),
      far = new Float32Array(count * 2), face = new Float32Array(count * 3);
    for (let i = 0; i < count; i++) {
      at.set([kit.uv[2 * i], kit.uv[2 * i + 1], 0], 3 * i);
      around.set(kit.place.subarray(5 * i, 5 * i + 3), 3 * i);
      far.set(kit.place.subarray(5 * i + 3, 5 * i + 5), 2 * i);
      const own = 3 * Math.floor(i / 3);
      face.set(kit.facing.subarray(own, own + 3), 3 * i);
    }
    const shift = [];
    for (let r = MARGIN; r > 0; r--) for (let a = 0; a < 8; a++) shift.push(r * Math.cos(a * Math.PI / 4), r * Math.sin(a * Math.PI / 4));
    shift.push(0, 0);
    geometry.setAttribute('position', new THREE.BufferAttribute(at, 3));
    geometry.setAttribute('around', new THREE.BufferAttribute(around, 3));
    geometry.setAttribute('far', new THREE.BufferAttribute(far, 2));
    geometry.setAttribute('face', new THREE.BufferAttribute(face, 3));
    geometry.setAttribute('shift', new THREE.InstancedBufferAttribute(new Float32Array(shift), 2));
    geometry.instanceCount = shift.length / 2;
    for (const [fragment, into] of [[PLACE_FRAGMENT, gpu.place], [FACING_FRAGMENT, gpu.facing]]) {
      const mesh = new THREE.Mesh(geometry, material(fragment, { size: new THREE.Vector2(...kit.size) },
        { vertexShader: PLACE_VERTEX, side: THREE.DoubleSide, blending: THREE.NoBlending }));
      mesh.frustumCulled = false;
      clear(into);
      draw(mesh, into);
      mesh.material.dispose();
    }
    geometry.dispose();
  }

  /** Полоса картинки, где наколка может лежать: по всей рисовать дорого */
  function stripOf(tattoo, size) {
    const reach = SPAN * size * (tattoo.period ? 1 : Math.SQRT2);
    let [x0, y0, x1, y1] = [1, 1, 0, 0];
    for (let t = 0; t < kit.uv.length; t += 6) {
      const p = t / 2 * 5, a = kit.place[p], b = kit.place[p + 5], c = kit.place[p + 10];
      if ((kit.place[p + 4] > 0.5) !== tattoo.left || Math.min(a, b, c) > tattoo.along + reach
          || Math.max(a, b, c) < tattoo.along - reach) continue;
      for (let i = t; i < t + 6; i += 2) {
        x0 = Math.min(x0, kit.uv[i]); x1 = Math.max(x1, kit.uv[i]);
        y0 = Math.min(y0, kit.uv[i + 1]); y1 = Math.max(y1, kit.uv[i + 1]);
      }
    }
    const [mx, my] = kit.size.map((n) => (MARGIN + 1) / n);
    return [x0 - mx, y0 - my, x1 + mx, y1 + my].map((v) => Math.min(Math.max(v, 0), 1) * 2 - 1);
  }

  function showTattoo(i, tattoo, tex) {
    let mesh = gpu.tattoos[i];
    if (!mesh) {
      mesh = gpu.tattoos[i] = quad(material(TATTOO_FRAGMENT, { place: gpu.place.texture, skin: gpu.skin.texture, sketch: null,
        faded: null, at: new THREE.Vector4(), band: new THREE.Vector4(), ink: new THREE.Vector4(),
        size: new THREE.Vector2(...kit.size), much: 0, usual: 1 },
      { transparent: true, blending: THREE.CustomBlending, blendSrc: THREE.SrcAlphaFactor, blendDst: THREE.OneMinusSrcAlphaFactor,
        blendSrcAlpha: THREE.ZeroFactor, blendDstAlpha: THREE.OneFactor }), i);
      gpu.ink.add(mesh);
    }
    mesh.visible = Boolean(tattoo);
    if (!tattoo) return;
    const { count, size } = bandOf(tattoo);
    const u = mesh.material.uniforms, turn = Math.PI / 180;
    u.sketch.value = tex;
    u.faded.value = picture(look.faded).tex;
    u.at.value.set(tattoo.along, tattoo.turn * turn, tattoo.angle * turn, size);
    u.band.value.set(count, tattoo.period, tattoo.left ? 2 : 1, Math.max(Math.log2(tex.image.width / (2 * SPAN * FINE * size)), 0));
    const c = parseInt((tattoo.color || '#000000').slice(1), 16);
    u.ink.value.set((c >> 16) / 255, (c >> 8 & 255) / 255, (c & 255) / 255, tattoo.color ? 1 : 0);
    u.much.value = tattoo.power / 100 * FRESH;
    u.usual.value = look.usual / 255;
    const [x0, y0, x1, y1] = stripOf(tattoo, size);
    const at = mesh.geometry.attributes.position;
    [[x0, y1], [x1, y1], [x0, y0], [x1, y0]].forEach(([x, y], n) => at.setXYZ(n, x, y, 0));
    at.needsUpdate = true;
  }

  /** Картинки, силы и нарисованное слоёв `names` */
  function lay(mat, names) {
    const u = mat.uniforms, { pens } = look;
    names.forEach((name, i) => {
      const layer = look.layers.find((l) => l.name === name);
      u[name].value = layer ? picture(layer.url).tex : null;
      u.much.value.setComponent(i, layer?.power || 0);
      if (u[`${name}State`]) u[`${name}State`].value = brush.state(name);
    });
    if (!pens) return;
    [u.grain0.value, u.grain1.value] = pens.grain.map((url) => picture(url).tex);
    [u.ages.value, u.stops.value, u.reds.value] = [pens.ages.flat(2), pens.much, pens.reds.flat().map((v) => v / 255)];
  }

  function compose() {
    stale = false;
    if (!gpu) build();
    if (look.pens) {
      brush.pens(look.pens.pens, look.pens.grain.map((url) => picture(url).tex));
      if (brush.sync(look.strokes)) gpu.base = '';
    }
    // Наколку водят по той же коже: заново она не складывается
    const base = JSON.stringify([look.plain, look.drawn, look.power, look.layers.filter((l) => UNDER.includes(l.name))]);
    if (base !== gpu.base) {
      gpu.base = base;
      const u = gpu.under.material.uniforms;
      u.plain.value = picture(look.plain).tex;
      u.drawn.value = look.power > 0 ? picture(look.drawn).tex : u.plain.value;
      u.power.value = look.power;
      lay(gpu.under.material, UNDER);
      draw(gpu.under, gpu.skin);
    }
    for (let i = 0; i < Math.max(look.tattoos.length, gpu.tattoos.length); i++) {
      const tattoo = look.tattoos[i];
      showTattoo(i, tattoo, tattoo && picture(tattoo.url, true).tex);
    }
    draw(gpu.ink, gpu.inked);
    lay(gpu.over.material, OVER);
    draw(gpu.over, gpu.out);
    const used = new Set([...wanted(), ...look.tattoos.map((t) => t.url)]);
    for (const [url, { tex }] of pictures) {
      if (pictures.size <= KEPT) break;
      if (!used.has(url)) { tex.dispose(); pictures.delete(url); }
    }
  }

  function dress() {
    dirty = false;
    seen = env.model();
    const found = new Set();
    if (seen) seen.traverse((o) => { if (o.isMesh && o.material.name === env.material && o.material.map) found.add(o.material); });
    for (const m of worn) if (!found.has(m)) { patchShader(m, 'skin', null); worn.delete(m); }
    for (const m of found) if (!worn.has(m)) { patchShader(m, 'skin', patch); worn.add(m); }
  }

  function off() {
    worn.forEach((m) => patchShader(m, 'skin', null));
    worn.clear();
    look = leaving = null;
    pictures.forEach(({ tex }) => tex.dispose());
    pictures.clear();
    if (!gpu) return;
    brush.drop();
    [gpu.under, gpu.over, ...gpu.ink.children].forEach((m) => { m.geometry.dispose(); m.material.dispose(); });
    [gpu.skin, gpu.inked, gpu.out, gpu.place, gpu.facing].forEach((t) => t.dispose());
    gpu = null;
  }

  const ready = () => [...wanted().map((url) => picture(url)), ...look.tattoos.map((t) => picture(t.url, true))].every((p) => p.ready);
  const painted = ({ paths, since }) => performance.now() - since > LATE || [...worn].every(
    (m) => paths.some((path) => String(m.map?.userData.url).includes(encodeURIComponent(path))));

  return {
    /** Руки другие: `next` - ответ arm_skin_kit, места в нём есть не всегда */
    kit(next) {
      if (kit?.key === next.key) return kit;
      off();
      return (kit = { ...next, uv: floatsOf(next.uv), place: floatsOf(next.place), facing: floatsOf(next.facing) });
    },
    /** `next`: { plain, drawn, power, usual, faded, layers, tattoos, strokes, pens }, картинки адресами,
     *  силы от 0 до 1, кроме наколок и мазков. `pens` - см. skin_kit.pens, без кисти их нет.
     *  Кадр сменится, когда загрузится всё */
    set(next) { look = next; leaving = null; stale = true; },
    /** Сложенное уходит, когда на модели картинка из `paths`. Пусто - сразу */
    drop(paths) { if (!look) return; if (paths.length) leaving = { paths, since: performance.now() }; else off(); },
    /** Материал пересоздан */
    wear(m) { if (m.name === env.material) dirty = true; return m; },
    /** Картинка эскиза, если уже загружена */
    image(url) { const p = picture(url, true); return p.ready ? p.tex.image : null; },
    /** true - кадр надо перерисовать */
    step() {
      if (!look || !kit) return false;
      if (leaving && painted(leaving)) { off(); return true; }
      const fresh = stale && ready();
      if (fresh) compose();
      if (gpu && (dirty || env.model() !== seen)) { dress(); return true; }
      return fresh;
    },
    /** Мазок ведут, см. viewer_skin_brush.js. false - кожа ещё не сложена */
    begin(stroke) {
      if (!look?.pens || !kit) return false;
      if (stale && ready()) compose();
      if (stale) return false;
      brush.begin(stroke);
      return true;
    },
    move(layer, dots) { brush.move(dots); if (UNDER.includes(layer)) gpu.base = ''; stale = true; },
    end(stroke) { brush.end(stroke); gpu.base = ''; stale = true; },
    debug: () => ({ worn: worn.size, pictures: pictures.size, stale, leaving }),
    /** Сложенная картинка, строки снизу вверх: сверить с той, что рисует Python */
    pixels() {
      const [wide, high] = kit.size, out = new Uint8Array(wide * high * 4);
      renderer.readRenderTargetPixels(gpu.out, 0, 0, wide, high, out);
      return out;
    },
  };
}
