/*
 * Рамка выбранной наколки в кадре: перенос, размер и поворот мышью
 *
 * Рамка плоская, поверх кадра. Как она наклонена, видно по точкам руки вокруг
 * середины наколки: через них проводится плоскость. Поэтому рамка идёт за рукой
 * и в анимации. Место на руке - те же меры, что в arm_bare/looks/spot.py
 */

import { SPAN, bandOf } from './viewer_skin_live.js';

const STILL = 4;              // пикселей: дальше это уже вращение камеры
const SEEN = 0.45;            // косинус: под таким углом наколку уже видно хорошо
const LEAST = 0.3, MOST = 3;  // размер, границы skin_art._tattoo
const NARROW = 14;            // пикселей до ручки: у мелкой наколки они слиплись бы
const KNOB = 24;
const THIN = 0.3;             // под острым углом рамка сжимается не сильнее
const CELLS = 64;
const DEG = Math.PI / 180;

const wrap = (degrees) => ((degrees + 180) % 360 + 360) % 360 - 180;
const turned = ([x, y], angle) => {
  const c = Math.cos(angle * DEG), s = Math.sin(angle * DEG);
  return [x * c - y * s, x * s + y * c];
};

/** Место на руке от середины наколки: вправо и вниз, как смотрит игрок */
export const offset = (tattoo, [along, turn, far]) => [-wrap(turn - tattoo.turn) * DEG * far, along - tattoo.along];

/** Лежит ли точка руки на рисунке. `half` - половины его ширины и высоты в эскизе */
export function covers(tattoo, place, half) {
  if (place[3] !== tattoo.left) return false;
  const at = offset(tattoo, place), size = bandOf(tattoo).size;
  if (tattoo.period) return Math.abs(at[1]) < half[0] * size;
  const [x, y] = turned(at, -tattoo.angle);
  return Math.abs(x) < half[0] * size && Math.abs(y) < half[1] * size;
}

/** Плоскость через точки `[вес, вправо, вниз, x, y, z]`: [середина, шаг вправо, шаг вниз] */
export function plane(points) {
  const n = new Float64Array(9), r = new Float64Array(9);
  for (const [w, a, b, ...p] of points) {
    const f = [1, a, b];
    for (let i = 0; i < 3; i++) for (let j = 0; j < 3; j++) { n[3 * i + j] += w * f[i] * f[j]; r[3 * i + j] += w * f[i] * p[j]; }
  }
  const minor = (i, j) => {
    const [a, b] = [0, 1, 2].filter((k) => k !== i), [c, d] = [0, 1, 2].filter((k) => k !== j);
    return (n[3 * a + c] * n[3 * b + d] - n[3 * a + d] * n[3 * b + c]) * ((i + j) % 2 ? -1 : 1);
  };
  const whole = n[0] * minor(0, 0) + n[1] * minor(0, 1) + n[2] * minor(0, 2);
  if (!(Math.abs(whole) > 1e-9)) return null;
  return [0, 1, 2].map((i) => [0, 1, 2].map((k) => [0, 1, 2].reduce((sum, j) => sum + minor(j, i) * r[3 * j + k], 0) / whole));
}

/** Оси рамки на экране: сжатая почти в линию раздвигается, иначе ручки не взять */
export function opened([[a, c], [b, d]]) {
  const det = a * d - b * c, size = a * a + b * b + c * c + d * d;
  const long = Math.sqrt((size + Math.sqrt(Math.max(size * size - 4 * det * det, 0))) / 2);
  const short = Math.abs(det) / (long || 1);
  if (short >= THIN * long) return [[a, c], [b, d]];
  const sign = det < 0 ? -1 : 1, norm = long + short || 1;
  const near = [[(a + sign * d) / norm, (c - sign * b) / norm], [(b - sign * c) / norm, (d + sign * a) / norm]];
  const much = (THIN * long - short) / (long - short);
  return [[a, c], [b, d]].map((axis, i) => axis.map((v, k) => v * (1 - much) + near[i][k] * long * much));
}

const MARKUP = `<style>
.skinframe { position: absolute; inset: 0; width: 100%; height: 100%; overflow: hidden; pointer-events: none; }
.skinframe [data-do] { pointer-events: all; touch-action: none; }
.skinframe .box { fill: transparent; cursor: move; }
.skinframe .line { fill: none; stroke: #fff; stroke-width: 1.25; }
.skinframe .edge { fill: none; stroke: #000; stroke-opacity: .45; stroke-width: 3; }
.skinframe .dot { fill: #fff; stroke: #000; stroke-opacity: .55; }
.skinframe .grip { fill: transparent; }
.skinframe [data-do="size"] { cursor: nwse-resize; } .skinframe [data-do="size"].is-other { cursor: nesw-resize; }
.skinframe [data-do="angle"] { cursor: grab; } .skinframe.is-busy [data-do] { cursor: grabbing; }
</style><path class="edge"/><path class="line"/><path class="box" data-do="move"/>`
  + '<g data-do="angle"><circle class="grip" r="13"/><circle class="dot" r="5"/></g>'
  + '<g data-do="size"><circle class="grip" r="12"/><rect class="dot" x="-4" y="-4" width="8" height="8"/></g>'.repeat(4);

// env: { canvas, hits(событие), win, camera, orbit, fly, firstPerson(), model(), material,
//        image(адрес), hold(остановить ли анимацию) }
// Страница получает win.onSkinEdit(поля, отпустили ли), win.onSkinSelect(номер), win.onSkinKey(клавиша)
export function createSkinFrame(THREE, env) {
  const { canvas, win } = env;
  let kit = null, look = null, cells = null;
  let places = new WeakMap();       // геометрия -> место каждой её вершины
  let near = null;                  // точки руки под наколкой, пока она на том же месте
  let shape = null;                 // рамка в кадре: { c, axes }
  let drag = null;
  let from = null;
  const halves = new Map();
  let turnTo = false;               // выбрали другую наколку: показать её
  const ray = new THREE.Vector3();
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('class', 'skinframe');
  svg.innerHTML = MARKUP;
  svg.style.display = 'none';
  canvas.parentElement.append(svg);
  const [knob, ...corners] = svg.querySelectorAll('g');
  const [edge, line, box] = svg.querySelectorAll('path');

  const chosen = () => look?.tattoos[look.chosen];

  function meshes() {
    const out = [];
    env.model()?.traverse((o) => { if (o.isMesh && o.visible && o.material.name === env.material) out.push(o); });
    return out;
  }

  /** Место вершин меша: у той же точки картинки оно то же, что в наборе */
  function placesOf(geometry) {
    let out = places.get(geometry);
    if (out) return out;
    const uv = geometry.attributes.uv, cell = (v) => Math.min(Math.max(Math.floor(v * CELLS), 0), CELLS - 1);
    if (!cells) {
      cells = Array.from({ length: CELLS * CELLS }, () => []);
      for (let i = 0; i < kit.uv.length / 2; i++) cells[cell(kit.uv[2 * i + 1]) * CELLS + cell(kit.uv[2 * i])].push(i);
    }
    out = new Int32Array(uv.count);
    for (let i = 0; i < uv.count; i++) {
      const u = uv.getX(i) - Math.floor(uv.getX(i)), v = uv.getY(i) - Math.floor(uv.getY(i));
      let best = 0, least = Infinity;
      for (let y = Math.max(cell(v) - 1, 0); y <= Math.min(cell(v) + 1, CELLS - 1); y++) {
        for (let x = Math.max(cell(u) - 1, 0); x <= Math.min(cell(u) + 1, CELLS - 1); x++) {
          for (const k of cells[y * CELLS + x]) {
            const away = (kit.uv[2 * k] - u) ** 2 + (kit.uv[2 * k + 1] - v) ** 2;
            if (away < least) { least = away; best = k; }
          }
        }
      }
      out[i] = best;
    }
    places.set(geometry, out);
    return out;
  }

  /** [вдоль, обход в градусах, от оси, левая ли] из углов набора с их долями */
  function placeOf(ids, shares) {
    const sum = [0, 0, 0, 0];
    ids.forEach((id, n) => sum.forEach((_, k) => { sum[k] += kit.place[5 * id + k] * shares[n]; }));
    return [sum[0], Math.atan2(sum[2], sum[1]) / DEG, sum[3], kit.place[5 * ids[0] + 4] > 0.5];
  }

  function placeAt(hit) {
    const { a, b, c } = hit.face, mesh = hit.object, ids = placesOf(mesh.geometry);
    const at = [a, b, c].map((i) => mesh.getVertexPosition(i, new THREE.Vector3()));
    const share = THREE.Triangle.getBarycoord(mesh.worldToLocal(hit.point.clone()), ...at, new THREE.Vector3());
    return share && placeOf([ids[a], ids[b], ids[c]], share.toArray());
  }

  const onSkin = (hit) => hit?.face && hit.object.material?.name === env.material;

  /** Половины рисунка в эскизе: поля вокруг него в рамку не входят */
  function halfOf(tattoo) {
    const found = halves.get(tattoo.url);
    if (found) return found;
    const image = env.image(tattoo.url);
    if (!image) return [SPAN * 0.8, SPAN * 0.8];
    const side = 64, small = document.createElement('canvas');
    small.width = small.height = side;
    const pen = small.getContext('2d', { willReadFrequently: true });
    pen.drawImage(image, 0, 0, side, side);
    const { data } = pen.getImageData(0, 0, side, side), half = [0, 0];
    for (let i = 0; i < side * side; i++) {
      if (data[4 * i + 3] < 24) continue;
      half[0] = Math.max(half[0], Math.abs(i % side + 0.5 - side / 2) + 0.5);
      half[1] = Math.max(half[1], Math.abs(Math.floor(i / side) + 0.5 - side / 2) + 0.5);
    }
    const out = half.map((n) => Math.max(n / (side / 2) * SPAN, 0.3));
    halves.set(tattoo.url, out);
    return out;
  }

  /** Точки руки вокруг середины наколки, ближние весомее: { mesh, corners, shares, w, x, y }.
   *  Берутся с треугольников: одних вершин на грубой руке рядом не хватает */
  function around(tattoo) {
    const out = [], reach = Math.min(Math.max(tattoo.size, 0.7), 1.6);
    for (const mesh of meshes()) {
      const { index } = mesh.geometry, ids = placesOf(mesh.geometry), count = index ? index.count : ids.length;
      for (let i = 0; i < count; i += 3) {
        const corners = [i, i + 1, i + 2].map((n) => (index ? index.getX(n) : n));
        const at = corners.map((n) => placeOf([ids[n]], [1]));
        if (at[0][3] !== tattoo.left) continue;
        const [xs, ys] = [0, 1].map((k) => at.map((place) => offset(tattoo, place)[k]));
        const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
        // Шире - это треугольник на другой стороне руки, где обход начинается заново
        if (x0 > reach || x1 < -reach || y0 > reach || y1 < -reach || x1 - x0 > 5) continue;
        const parts = Math.min(Math.max(Math.ceil(Math.max(x1 - x0, y1 - y0) / reach * 4), 1), 16);
        for (let a = 0; a < parts; a++) {
          for (let b = 0; a + b < parts; b++) {
            const shares = [(a + 1 / 3) / parts, (b + 1 / 3) / parts];
            shares.push(1 - shares[0] - shares[1]);
            const [x, y] = [xs, ys].map((v) => v.reduce((sum, n, k) => sum + n * shares[k], 0));
            const near = 1 - (x * x + y * y) / (reach * reach);
            if (near > 0) out.push({ mesh, corners, shares, w: near * near / (parts * parts), x, y });
          }
        }
      }
    }
    const step = Math.ceil(out.length / 60);
    return out.filter((_, i) => i % step === 0);
  }

  function worldOf({ mesh, corners, shares }) {
    const sum = [0, 0, 0];
    corners.forEach((n, k) => mesh.getVertexPosition(n, ray).toArray().forEach((v, axis) => { sum[axis] += v * shares[k]; }));
    return ray.fromArray(sum).applyMatrix4(mesh.matrixWorld).toArray();
  }

  function project(point) {
    const { clientWidth: w, clientHeight: h } = canvas;
    ray.set(...point).project(env.camera);
    return ray.z > 1 ? null : [(ray.x + 1) / 2 * w, (1 - ray.y) / 2 * h];
  }

  /** Плоскость руки под наколкой, см. plane */
  function planeOf(tattoo) {
    const key = JSON.stringify([tattoo.left, tattoo.along, tattoo.turn, tattoo.size]);
    if (near?.key !== key || near.model !== env.model()) near = { key, model: env.model(), points: around(tattoo) };
    return plane(near.points.map((p) => [p.w, p.x, p.y, ...worldOf(p)]));
  }

  /** Где наколка в кадре. null - её не видно */
  function shapeOf(tattoo) {
    const found = planeOf(tattoo);
    if (!found) return null;
    const [middle, right, down] = found, step = 0.25;
    const [c, x, y] = [middle, middle.map((v, k) => v + right[k] * step), middle.map((v, k) => v + down[k] * step)].map(project);
    if (!c || !x || !y) return null;
    const axes = [x, y].map((p) => p.map((v, k) => (v - c[k]) / step));
    // Рисунок отвернулся: на экране он был бы зеркальным
    if (axes[0][0] * axes[1][1] - axes[0][1] * axes[1][0] <= 0) return null;
    return { c, axes: opened(axes) };
  }

  const toScreen = ({ c, axes: [x, y] }, [a, b]) => [c[0] + x[0] * a + y[0] * b, c[1] + x[1] * a + y[1] * b];
  function toArm({ c, axes: [x, y] }, e) {
    const r = canvas.getBoundingClientRect(), p = [e.clientX - r.left - c[0], e.clientY - r.top - c[1]];
    const det = x[0] * y[1] - x[1] * y[0];
    return [(p[0] * y[1] - p[1] * y[0]) / det, (x[0] * p[1] - x[1] * p[0]) / det];
  }

  /** Наколка на другой стороне руки: камера обходит руку сама */
  function face(tattoo) {
    const { camera, orbit: { target } } = env, found = planeOf(tattoo);
    if (!found || env.firstPerson()) return;
    const [, right, down] = found.map((p) => new THREE.Vector3(...p));
    const away = camera.position.clone().sub(target), far = away.length();
    const out = down.cross(right).normalize();
    if (out.dot(away.normalize()) > SEEN) return;
    // Чуть с прежней стороны: так видно, куда повернулась рука
    const at = out.addScaledVector(away, 0.25).normalize().multiplyScalar(far).add(target);
    env.fly(at.toArray(), target.toArray(), camera.fov, camera.up.toArray());
  }

  function draw() {
    const tattoo = look?.pick && kit && chosen();
    if (tattoo && turnTo && meshes().length) { turnTo = false; face(tattoo); }
    // Пока крутят и тянут, рамка меняется от одной и той же основы
    if (tattoo && !(drag && drag.kind !== 'move')) shape = shapeOf(tattoo) || (drag ? shape : null);
    const on = Boolean(tattoo && shape);
    svg.style.display = on ? '' : 'none';
    if (!on) return;
    const half = halfOf(tattoo), { size } = bandOf(tattoo), angle = tattoo.period ? 0 : tattoo.angle;
    const at = (a, b) => toScreen(shape, turned([a, b], angle));
    const long = (a, b) => Math.hypot(...at(a, b).map((v, k) => v - shape.c[k])) || 1;
    const [w, h] = (tattoo.period ? [1.4, half[0] * size] : half.map((v) => v * size))
      .map((v, k) => Math.max(v, NARROW / long(...(k ? [0, 1] : [1, 0]))));
    const path = [[-w, -h], [w, -h], [w, h], [-w, h]].map(([a, b]) => at(a, b));
    const top = at(0, -h), up = at(0, -h - 1), far = Math.hypot(up[0] - top[0], up[1] - top[1]) || 1;
    const tip = top.map((v, k) => v + (up[k] - v) / far * KNOB);
    const text = (list) => list.map((p) => p.map((v) => v.toFixed(1)).join(' ')).join('L');
    const outline = `M${text(path)}Z`, all = tattoo.period ? outline : `${outline}M${text([top, tip])}`;
    edge.setAttribute('d', all);
    line.setAttribute('d', all);
    box.setAttribute('d', outline);
    knob.style.display = tattoo.period ? 'none' : '';
    knob.setAttribute('transform', `translate(${tip})`);
    corners.forEach((g, i) => {
      g.setAttribute('transform', `translate(${path[i]})`);
      g.classList.toggle('is-other', (path[i][0] - shape.c[0]) * (path[i][1] - shape.c[1]) < 0);
    });
  }

  const tell = (fields, done) => win.onSkinEdit?.(fields, done);

  function begin(e) {
    const kind = e.target.closest('[data-do]')?.dataset.do, tattoo = chosen();
    if (!kind || !tattoo || e.button !== 0) return;
    e.preventDefault();
    e.stopPropagation();
    svg.setPointerCapture(e.pointerId);
    svg.classList.add('is-busy');
    env.hold(true);
    const place = kind === 'move' && placeUnder(e);
    drag = { kind, tattoo, shape, start: toArm(shape, e), fields: null,
             grip: place ? [tattoo.along - place[0], tattoo.turn - place[1]] : [0, 0] };
  }

  /** Место руки под мышью, даже если её закрыло оружие */
  function placeUnder(e) {
    const hit = env.hits(e).find(onSkin);
    return hit ? placeAt(hit) : null;
  }

  function move(e) {
    if (!drag) return;
    const { kind, tattoo, start } = drag;
    if (kind === 'move') {
      const place = placeUnder(e);
      if (!place) return;
      drag.fields = { left: place[3], along: place[0] + drag.grip[0], turn: wrap(place[1] + drag.grip[1]) };
    } else {
      const at = toArm(drag.shape, e);
      if (kind === 'size') {
        const more = Math.hypot(...at) / (Math.hypot(...start) || 1);
        drag.fields = { size: Math.round(Math.min(Math.max(tattoo.size * more, LEAST), MOST) * 100) / 100 };
      } else {
        const angle = tattoo.angle + (Math.atan2(at[1], at[0]) - Math.atan2(start[1], start[0])) / DEG;
        const step = e.shiftKey ? 15 : 1;
        drag.fields = { angle: wrap(Math.round(angle / step) * step) };
      }
    }
    tell(drag.fields, false);
  }

  function end() {
    if (!drag) return;
    const { fields } = drag;
    drag = null;
    svg.classList.remove('is-busy');
    env.hold(false);
    if (fields) tell(fields, true);
  }

  svg.addEventListener('pointerdown', begin);
  svg.addEventListener('pointermove', move);
  svg.addEventListener('pointerup', end);
  svg.addEventListener('pointercancel', end);
  // Над рамкой колесо по-прежнему приближает
  svg.addEventListener('wheel', (e) => { e.preventDefault(); canvas.dispatchEvent(new WheelEvent('wheel', e)); }, { passive: false });

  canvas.addEventListener('pointerdown', (e) => {
    from = look?.pick && kit && e.button === 0 ? [e.clientX, e.clientY] : null;
  }, { capture: true });
  canvas.addEventListener('pointerup', (e) => {
    const start = from;
    from = null;
    if (!start || Math.hypot(e.clientX - start[0], e.clientY - start[1]) > STILL) return;
    // Оружие и вещь поверх руки закрывают её и от щелчка
    const hit = env.hits(e)[0];
    const place = onSkin(hit) && placeAt(hit);
    if (!place) return;
    const under = look.tattoos.findLastIndex((t) => covers(t, place, halfOf(t)));
    if (under >= 0) win.onSkinSelect?.(under);
    else if (chosen()) tell({ left: place[3], along: place[0], turn: place[1] }, true);
  }, { capture: true });
  // После щелчка по кадру клавиши приходят сюда, а не странице
  win.addEventListener('keydown', (e) => {
    if (look?.pick && !e.ctrlKey && !e.metaKey && !e.altKey && win.onSkinKey?.(e.key)) e.preventDefault();
  });

  return {
    kit(next) { if (next !== kit) { kit = next; cells = near = null; places = new WeakMap(); } },
    /** То же, что у viewer_skin_live, и ещё `chosen` - выбранная наколка, `pick` - открыты ли наколки */
    set(next) {
      const [was, now] = [look, next].map((l) => l?.pick && l.tattoos[l.chosen]);
      if (now && !drag && (!was || was.left !== now.left || look.chosen !== next.chosen)) turnTo = true;
      look = next;
      if (!next?.pick) end();
    },
    draw,
    debug: () => ({ shape, near: near?.points.length, drag }),
  };
}
