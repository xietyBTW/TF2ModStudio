/*
 * Кисть в кадре: ведут по голой коже - рисует, мимо неё - крутит камеру, как обычно
 *
 * Берётся только верхняя поверхность под мышью: рукав, перчатка и оружие закрывают
 * кожу и от кисти. Страница получает готовый мазок в win.onSkinStroke
 */

import { LINES, packed, rolled, unpacked, unrolled } from './viewer_skin_brush.js';

const GAP = 0.4;              // между касаниями, в радиусах
const LINE_GAP = 0.12;        // между точками линии, в мерах руки
const JUMP = 1.2;             // дальше это уже другое место, а не продолжение
const SLANT = 3;              // под острым углом тот же шаг мыши длиннее на руке
const STEP = 12;              // пикселей между лучами
const RATE = 12;              // касаний в секунду, пока кисть стоит
const WAIT = 90;              // мс до этого
const CASTS = 6;              // лучей за кадр
const LONG = 400;             // касаний в мазке, дальше начинается следующий

// env: { canvas, hits(событие), win, camera, hold(остановить ли анимацию), requestRender, places, live }
export function createSkinPen(THREE, env) {
  const { canvas, win, places, live } = env;
  let pen = null;             // { layer, size, power, kind, erase }
  let draw = null;            // мазок, который ведут: { stroke, path, tail, line, stood }
  let from = null, to = null; // где мышь была и где она сейчас
  let last = 0;
  const ring = document.createElement('div');
  ring.style.cssText = 'position:absolute;border:1px solid #fff;border-radius:50%;box-shadow:0 0 0 1px rgba(0,0,0,.45);'
    + 'pointer-events:none;box-sizing:border-box;display:none';
  const box = canvas.parentElement;
  box.append(ring);

  /** Место руки под мышью и сколько там пикселей в её единице. null - сверху не кожа */
  function under(x, y) {
    const hit = env.hits({ clientX: x, clientY: y })[0], place = places.onSkin(hit) ? places.at(hit) : null;
    if (!place) return null;
    const right = new THREE.Vector3().setFromMatrixColumn(env.camera.matrixWorld, 0).multiplyScalar(place.unit);
    const [a, b] = [hit.point.clone(), right.add(hit.point)].map((p) => p.project(env.camera));
    return { ...place, pixels: Math.abs(b.x - a.x) / 2 * canvas.getBoundingClientRect().width };
  }

  function showRing(x, y, place) {
    ring.style.display = place ? '' : 'none';
    canvas.style.cursor = place ? 'crosshair' : '';
    if (!place) return;
    const line = LINES.includes(pen.layer) && !pen.erase, r = canvas.getBoundingClientRect();
    const wide = Math.max(2 * place.pixels * pen.size * (line ? 0.25 : 1), 6);
    Object.assign(ring.style, { width: `${wide}px`, height: `${wide}px`,
      left: `${x - r.left + canvas.offsetLeft - wide / 2}px`, top: `${y - r.top + canvas.offsetTop - wide / 2}px` });
  }

  /** Место руки числами касания: округлено так же, как ляжет в работу */
  const dotOf = ({ along, turn, far, face }, times) => {
    const long = Math.hypot(...face) || 1, [x, y, z] = face.map((v) => v / long);
    return unpacked(packed([[along, turn, far, x, Math.atan2(z, y), times]]))[0];
  };

  function begin(place) {
    const stroke = { layer: pen.layer, left: place.left, size: pen.size, power: pen.power, kind: pen.kind, erase: pen.erase };
    if (!live.begin(stroke)) return false;
    const line = LINES.includes(pen.layer) && !pen.erase, dot = dotOf(place, 2);
    draw = { stroke, path: [dot], tail: { ...place }, line, stood: performance.now() };
    live.move(stroke.layer, [dot]);
    return true;
  }

  function finish() {
    if (!draw) return;
    const { stroke, path, line } = draw;
    draw = null;
    const out = line && path.length < 2 ? null : { ...stroke, dots: packed(path) };
    live.end(out);
    env.requestRender();
    if (out) win.onSkinStroke?.(out);
  }

  /** Довести мазок до места: касания ложатся через равные промежутки. `stride` - пикселей от прошлого луча */
  function reach(place, stride) {
    const { tail } = draw, [a, b] = [tail, place].map((p) => unrolled([p.along, p.turn, p.far]));
    const far = Math.hypot(...a.map((v, k) => b[k] - v)), gap = draw.line ? LINE_GAP : GAP * draw.stroke.size;
    if (place.left !== draw.stroke.left || far > Math.max(JUMP, SLANT * stride / place.pixels) || draw.path.length > LONG) {
      finish();
      begin(place);
      return;
    }
    if (far < gap) return;
    const dots = [], count = Math.floor(far / gap);
    for (let n = 1; n <= count; n++) {
      const part = n * gap / far, mixed = (p, q) => p + (q - p) * part;
      const [along, turn, off] = rolled(a.map((v, k) => mixed(v, b[k])));
      draw.tail = { along, turn, far: off, left: place.left, face: tail.face.map((v, k) => mixed(v, place.face[k])) };
      dots.push(dotOf(draw.tail, 1));
    }
    draw.path.push(...dots);
    draw.stood = performance.now();
    live.move(draw.stroke.layer, dots);
  }

  /** Кисть стоит: краска прибывает */
  function stand(now, passed) {
    if (draw.line || now - draw.stood < WAIT) return;
    const dot = [...draw.path.at(-1)];
    dot[5] = Math.round(Math.min(passed, 100) / 1000 * RATE * 100) / 100;
    if (!dot[5] || draw.path.at(-1)[5] > 200) return;
    draw.path.at(-1)[5] = Math.round((draw.path.at(-1)[5] + dot[5]) * 100) / 100;
    live.move(draw.stroke.layer, [dot]);
  }

  function step() {
    const now = performance.now(), passed = now - last;
    last = now;
    if (!pen || !to) return;
    if (!draw && !from) return;
    const [x0, y0] = from || to, [x1, y1] = to;
    from = draw ? to : null;
    const away = Math.hypot(x1 - x0, y1 - y0), casts = draw ? Math.min(Math.max(Math.ceil(away / STEP), 1), CASTS) : 1;
    if (draw && x0 === x1 && y0 === y1) { stand(now, passed); env.requestRender(); return; }
    let found = null;
    for (let n = 1; n <= casts; n++) {
      found = under(x0 + (x1 - x0) * n / casts, y0 + (y1 - y0) * n / casts);
      if (draw && found) reach(found, Math.max(away / casts, STEP));
    }
    showRing(x1, y1, found);
    env.requestRender();
  }

  box.addEventListener('pointerdown', (e) => {
    if (!pen || e.button !== 0) return;
    const found = under(e.clientX, e.clientY);
    if (!found) return;
    // Кожа ещё складывается: камера от этого вертеться не должна
    e.stopPropagation();
    e.preventDefault();
    if (!begin(found)) return;
    box.setPointerCapture(e.pointerId);
    env.hold(true);
    from = to = [e.clientX, e.clientY];
    env.requestRender();
  }, true);
  box.addEventListener('pointermove', (e) => {
    if (!pen) return;
    to = [e.clientX, e.clientY];
    if (draw) e.stopPropagation();
    else if (!e.buttons) from = to;
    else showRing(0, 0, null);
  }, true);
  const stop = (e) => {
    if (!draw) return;
    e.stopPropagation();
    to = [e.clientX, e.clientY];
    step();
    from = null;
    if (box.hasPointerCapture(e.pointerId)) box.releasePointerCapture(e.pointerId);
    finish();
    env.hold(false);
  };
  box.addEventListener('pointerup', stop, true);
  box.addEventListener('pointercancel', stop, true);
  // Рука под мышью стала дальше или ближе
  box.addEventListener('wheel', () => { if (pen && !draw) from = to; }, { capture: true, passive: true });
  box.addEventListener('pointerleave', () => { if (pen && !draw) { from = to = null; showRing(0, 0, null); } });

  return {
    /** null - кисть отложена */
    set(next) {
      if (!next && draw) { finish(); env.hold(false); }
      if (!next && pen) showRing(0, 0, null);
      pen = next;
      if (!draw) from = to;
    },
    step,
    debug: () => ({ pen, dots: draw?.path.length || 0 }),
  };
}
