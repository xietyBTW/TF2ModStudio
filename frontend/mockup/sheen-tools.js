/*
 * Правки узора блеска целиком: случайный узор, варианты, перекраска, лесенка
 *
 * Каждая функция берёт слои и отдаёт новые, старые не трогает: узор меняет
 * окно, и любая такая правка - один шаг отмены. Без DOM: проверяется в Node
 */

//: Короче слой не бывает, доля прохода
export const MIN_SPAN = 0.03;
//: Чем задан цвет слоя (sheen_layers/fields.py)
export const COLOUR_KEYS = ['fill', 'color', 'stops', 'gangle'];
//: Слои, которым случайные числа не помогут: картинку и слова выбирает человек
const NOT_RANDOM = new Set(['image', 'text', 'game', 'life']);

export const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
const copy = (x) => structuredClone(x);
/** Слой режет нижние, а не светит сам */
export const cuts = (layer) => layer.blend === 'mask' || layer.blend === 'cut';

/** Число поля в его пределах и по его шагу */
export function onStep(f, v) {
  const step = f.step || 0.01;
  return Number(clamp(Math.round(v / step) * step, f.min, f.max).toFixed(3));
}

/** Повторяемые случайные числа 0..1 (mulberry32) */
export function random(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let x = Math.imul(a ^ (a >>> 15), 1 | a);
    x = (x + Math.imul(x ^ (x >>> 7), 61 | x)) ^ x;
    return ((x ^ (x >>> 14)) >>> 0) / 4294967296;
  };
}
const pick = (list, rand) => list[Math.floor(rand() * list.length)];

/** Значение поля рядом с `now`: `far` 0..1 - как далеко можно уйти */
function near(f, now, far, rand) {
  if (f.view === 'seed') return Math.floor(rand() * 10000);
  if (f.view === 'choice') return rand() < far * 0.6 ? pick(f.choices, rand).value : now;
  if (f.view === 'angle') return rand() < far ? Math.floor(rand() * 24) * 15 : now;
  if (f.view !== 'range') return now;
  // Сумма двух случайных чаще даёт середину: крайности редки
  const v = now + (rand() + rand() - 1) * (f.max - f.min) * far;
  // Размер, ушедший в ноль, даёт пустой узор: убавляем не больше чем вдвое
  const least = f.min >= 0 ? now / 2 : f.min;
  return onStep(f, Math.max(v, least));
}

// Цвет

const rgbOf = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
const hexOf = (rgb) => '#' + rgb.map((c) => Math.round(clamp(c, 0, 1) * 255).toString(16).padStart(2, '0')).join('');

/** Цвет с повёрнутым оттенком, градусы */
export function turnHue(hex, degrees) {
  const [r, g, b] = rgbOf(hex);
  const max = Math.max(r, g, b);
  const range = max - Math.min(r, g, b);
  if (!range) return hex;
  const h = max === r ? (g - b) / range : max === g ? 2 + (b - r) / range : 4 + (r - g) / range;
  const at = (((h * 60 + degrees) % 360) + 360) % 360;
  const f = (n) => {
    const k = (n + at / 60) % 6;
    return max - range * clamp(Math.min(k, 4 - k), 0, 1);
  };
  return hexOf([f(5), f(3), f(1)]);
}

const eachColour = (layer, fn) => ({
  ...layer, color: fn(layer.color), stops: (layer.stops || []).map(([at, c]) => [at, fn(c)]),
});

export const shiftHue = (layers, degrees) => layers.map((l) => eachColour(l, (c) => turnHue(c, degrees)));

/** Красит слои палитрой: сплошные - по кругу, градиенты - всей палитрой */
export function recolour(layers, colours) {
  if (!colours.length) return copy(layers);
  let next = 0;
  return layers.map((l) => {
    if (cuts(l) || l.fill === 'image') return copy(l);
    if (l.fill === 'solid') return { ...copy(l), color: colours[next++ % colours.length] };
    const last = Math.max(1, colours.length - 1);
    return { ...copy(l), stops: colours.map((c, i) => [Number((i / last).toFixed(3)), c]) };
  });
}

/** Случайная палитра. Чёрный - только по просьбе человека: на тёмной плитке
 *  такой вариант выглядит пустым */
const anyPalette = (schema, rand) => pick(schema.palettes, rand).colours.filter((c) => c !== '#000000');

/** Цвета слоёв по кругу: каждый берёт цвет следующего */
export function rotateColours(layers) {
  return layers.map((l, i) => {
    const from = layers[(i + 1) % layers.length];
    return { ...copy(l), ...Object.fromEntries(COLOUR_KEYS.map((k) => [k, copy(from[k])])) };
  });
}

// Время

/** Слои друг за другом: снизу вверх, каждый начинается позже */
export function stagger(layers) {
  const n = layers.length;
  const gap = n > 1 ? Math.min(0.25, 0.6 / (n - 1)) : 0;
  const long = 1 - gap * (n - 1);
  return layers.map((l, i) => {
    const start = Number((gap * (n - 1 - i)).toFixed(3));
    return { ...copy(l), start, end: Number(Math.min(1, start + long).toFixed(3)) };
  });
}

/** Слои встык: у каждого своя доля прохода */
export function inTurn(layers) {
  const n = Math.max(1, layers.length);
  return layers.map((l, i) => ({
    ...copy(l), start: Number(((n - 1 - i) / n).toFixed(3)), end: Number(((n - i) / n).toFixed(3)) }));
}

export const wholePass = (layers) => layers.map((l) => ({ ...copy(l), start: 0, end: 1 }));

/** Проход задом наперёд */
export const backwards = (layers) => layers.map((l) => ({
  ...copy(l), start: Number((1 - l.end).toFixed(3)), end: Number((1 - l.start).toFixed(3)),
  reverse: l.reverse === 'yes' ? 'no' : 'yes' }));

/** Узор в другую сторону: от дула к рукояти */
export const otherWay = (layers) => layers.map((l) => {
  const out = copy(l);
  if ('angle' in out) out.angle = (540 - out.angle) % 360;
  for (const key of ['at_x', 'pos_x']) if (key in out) out[key] = Number((1 - out[key]).toFixed(3));
  if (out.shift_x) out.shift_x = -out.shift_x;
  return out;
});

/** Ближайшая из точек не дальше `within`, иначе само значение */
export function snapTo(value, points, within) {
  let best = value;
  let gap = within;
  for (const p of points) {
    const d = Math.abs(p - value);
    if (d <= gap) { best = p; gap = d; }
  }
  return best;
}

/** Доли прохода, на которые приходятся удары ритма */
export function beatsOf(bpm, length) {
  const out = [];
  if (bpm > 0) for (let s = 0; s <= length + 1e-6; s += 60 / bpm) out.push(s / length);
  return out;
}

/** Ритм по щелчкам, удары в минуту. Времена в мс, пауза больше двух секунд
 *  начинает счёт заново */
export function tapTempo(times) {
  let from = 0;
  for (let i = 1; i < times.length; i++) if (times[i] - times[i - 1] > 2000) from = i;
  const run = times.slice(from);
  if (run.length < 2) return 0;
  return Math.round(60000 * (run.length - 1) / (run.at(-1) - run[0]));
}

// Случай

/** Новый узор наугад: 1-3 слоя разных видов в одной палитре */
export function randomPattern(schema, rand) {
  const kinds = schema.types.filter((x) => !NOT_RANDOM.has(x.id));
  const count = 1 + Math.floor(rand() * 2.4);
  const used = new Set();
  let layers = [];
  for (let i = 0; i < count; i++) {
    const type = pick(kinds.filter((k) => !used.has(k.id)), rand);
    used.add(type.id);
    const layer = copy(type.defaults);
    for (const f of type.fields) layer[f.key] = near(f, layer[f.key], 0.45, rand);
    layer.fill = layer.fill === 'heat' ? 'heat' : pick(['solid', 'space', 'flow', 'time'], rand);
    if (rand() < 0.3) layer.glow = 0.4;
    if (rand() < 0.2) layer.mirror = 'x';
    if (rand() < 0.2) layer.ease = 'both';
    // Нижние слои светят приглушённо: иначе верхний на них не виден
    if (i) layer.power = 0.55;
    layers.push(layer);
  }
  layers = recolour(layers, anyPalette(schema, rand));
  return { layers: rand() < 0.4 ? stagger(layers) : layers };
}
