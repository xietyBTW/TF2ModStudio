/*
 * Рамка картинки и надписи на превью конструктора блеска: как в редакторах
 * картинок. У колец и лучей вместо рамки - точка их центра
 *
 * Тянуть за середину - двигать, за сторону или угол - менять размер
 * (sheen-resize.js), за кружок - поворачивать (с Shift - шагом 15°), колесо -
 * размер целиком. Пока тянут, превью идёт черновиком
 *
 * Геометрия та же, что у sheen_builder._picture: «целиком» - вписать
 * картинку в бок оружия с её пропорцией, «растянуть» - на весь бок, потом
 * размер, поворот по часовой и центр в долях длины и высоты.
 */

import * as api from './api.js';
import { t } from './i18n.js';
import { MAX_ZOOM, resizeFrame } from './sheen-resize.js';

const SVG = 'http://www.w3.org/2000/svg';
//: Пределы - как у полей слоя (sheen_builder.LAYER_TYPES["image"])
const SCALE = [0.1, 2];
const HANDLE = 5;
const ARM = 18;
//: Ручки рамки: стороны и углы
const SIDES = [[0, -1], [1, 0], [0, 1], [-1, 0], [-1, -1], [1, -1], [1, 1], [-1, 1]];
const CURSORS = ['ew-resize', 'nwse-resize', 'ns-resize', 'nesw-resize'];

const svgEl = (name, attrs = {}) => {
  const node = document.createElementNS(SVG, name);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  return node;
};

/**
 * `stage` - сцена превью, `canvas` - плитка. `onCommit()` - правка
 * закончена: пересчитать кадры и свойства слоя, `onDrag()` - ещё тянут,
 * `mirrored()` - плитка показана зеркально.
 */
export function createTransform(stage, canvas, pattern, { onCommit, onDrag, mirrored }) {
  const svg = svgEl('svg', { class: 'sheenb__xform' });
  const box = svgEl('polygon', { class: 'sheenb__xbox' });
  const arm = svgEl('line', { class: 'sheenb__xarm' });
  const spin = svgEl('circle', { class: 'sheenb__xspin', r: HANDLE });
  const grips = SIDES.map(([sx, sy]) => {
    const grip = svgEl('rect', { class: 'sheenb__xgrip', width: HANDLE * 2, height: HANDLE * 2 });
    grip.append(svgEl('title'));
    grip.firstChild.textContent = sx && sy ? t('Тяните угол (Shift - с пропорциями)')
      : t('Тяните сторону');
    return grip;
  });
  box.append(svgEl('title'));
  box.firstChild.textContent = t('Тяните - двигать, колесо - размер');
  spin.append(svgEl('title'));
  spin.firstChild.textContent = t('Повернуть (Shift - шагом 15°)');
  const dot = svgEl('circle', { class: 'sheenb__xspin', r: HANDLE + 2 });
  dot.append(svgEl('title'));
  dot.firstChild.textContent = t('Тяните - центр слоя');
  svg.append(box, arm, ...grips, spin, dot);
  stage.append(svg);

  //: Пропорции картинок: путь -> {w, h}; грузятся один раз
  const sizes = new Map();
  function picture(path) {
    if (!sizes.has(path)) {
      sizes.set(path, null);
      const img = new Image();
      img.onload = () => sizes.set(path, { w: img.naturalWidth, h: img.naturalHeight });
      img.src = api.fileUrl(path, true);
    }
    return sizes.get(path);
  }

  const layer = () => (!pattern.was && pattern.current?.on ? pattern.current : null);
  /** Размер рисунка до вписывания: у картинки свой, у надписи его считает Python */
  const natural = (l) => {
    if (l.type === 'image') return l.image && picture(l.image);
    const size = l.type === 'text' && l.mode !== 'run' && pattern.sizes[pattern.selected];
    return size ? { w: size[0], h: size[1] } : null;
  };

  /** Центр, полуоси и угол рамки в пикселях плитки */
  function geometry(l) {
    const W = canvas.clientWidth;
    const H = canvas.clientHeight;
    const nat = natural(l);
    if (!W || !H || !nat) return null;
    let bw = W;
    let bh = H;
    if (l.fit !== 'stretch') {
      const k = Math.min(W / nat.w, H / nat.h);
      bw = nat.w * k;
      bh = nat.h * k;
    }
    const s = Number(l.scale) || 1;
    return { cx: l.pos_x * W, cy: l.pos_y * H, bw: bw * s, bh: bh * s,
             hw: Math.min(bw * s * (l.wide ?? 1), W * MAX_ZOOM) / 2,
             hh: Math.min(bh * s * (l.tall ?? 1), H * MAX_ZOOM) / 2,
             a: (Number(l.rot) || 0) * Math.PI / 180, W, H };
  }

  const turn = (g, x, y) => [g.cx + x * Math.cos(g.a) - y * Math.sin(g.a),
                             g.cy + x * Math.sin(g.a) + y * Math.cos(g.a)];

  /** Рамка по слою, зовётся каждый кадр проигрывателя - дёшево */
  function sync() {
    const l = drag ? drag.layer : layer();
    const g = l && geometry(l);
    const centre = Boolean(l && 'at_x' in l);
    svg.style.display = g || centre ? '' : 'none';
    for (const node of [box, arm, spin, ...grips]) node.style.visibility = g ? '' : 'hidden';
    dot.style.visibility = centre ? '' : 'hidden';
    if (!g && !centre) return;
    const [W, H] = [canvas.clientWidth, canvas.clientHeight];
    Object.assign(svg.style, { left: `${canvas.offsetLeft}px`, top: `${canvas.offsetTop}px`,
                               width: `${W}px`, height: `${H}px` });
    if (centre) {
      dot.setAttribute('cx', clamp(l.at_x * W, HANDLE, W - HANDLE));
      dot.setAttribute('cy', clamp(l.at_y * H, HANDLE, H - HANDLE));
      return;
    }
    const pts = [[-g.hw, -g.hh], [g.hw, -g.hh], [g.hw, g.hh], [-g.hw, g.hh]]
      .map(([x, y]) => turn(g, x, y));
    box.setAttribute('points', pts.map((p) => p.join(',')).join(' '));
    // Картинка бывает больше плитки: ручки остаются у её края, под мышью
    const inside = ([x, y]) => [clamp(x, HANDLE, g.W - HANDLE), clamp(y, HANDLE, g.H - HANDLE)];
    SIDES.forEach(([dx, dy], i) => {
      const [x, y] = inside(turn(g, dx * g.hw, dy * g.hh));
      const small = (!dx && g.hw < HANDLE * 3) || (!dy && g.hh < HANDLE * 3);
      grips[i].style.display = small ? 'none' : '';
      grips[i].style.cursor = CURSORS[(Math.round((Math.atan2(dy, dx) + g.a) / (Math.PI / 4)) + 16) % 4];
      grips[i].setAttribute('x', x - HANDLE);
      grips[i].setAttribute('y', y - HANDLE);
    });
    // Над рамкой места нет - кружок поворота встаёт внутрь
    let [sx, sy] = turn(g, 0, -g.hh - ARM);
    const [tx, ty] = inside(turn(g, 0, -g.hh));
    if (sx < HANDLE || sy < HANDLE || sx > g.W - HANDLE || sy > g.H - HANDLE) {
      sx = tx - ARM * Math.sin(g.a);
      sy = ty + ARM * Math.cos(g.a);
    }
    arm.setAttribute('x1', tx); arm.setAttribute('y1', ty);
    arm.setAttribute('x2', sx); arm.setAttribute('y2', sy);
    spin.setAttribute('cx', sx); spin.setAttribute('cy', sy);
  }

  // Мышь
  let drag = null;
  const local = (e) => {
    const r = svg.getBoundingClientRect();
    const x = e.clientX - r.left;
    return [mirrored() ? r.width - x : x, e.clientY - r.top];
  };
  const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

  function start(kind, e, side) {
    const l = layer();
    const g = l && geometry(l);
    if (!g) return;
    e.preventDefault();
    e.stopPropagation();
    const [x, y] = local(e);
    drag = { kind, side, layer: l, g, x, y, pos: [l.pos_x, l.pos_y], rot: Number(l.rot) || 0 };
    svg.setPointerCapture(e.pointerId);
  }
  box.addEventListener('pointerdown', (e) => start('move', e));
  spin.addEventListener('pointerdown', (e) => start('rotate', e));
  dot.addEventListener('pointerdown', (e) => {
    const l = layer();
    if (!l) return;
    e.preventDefault();
    drag = { kind: 'centre', layer: l };
    svg.setPointerCapture(e.pointerId);
  });
  grips.forEach((grip, i) => grip.addEventListener('pointerdown', (e) => start('size', e, SIDES[i])));

  svg.addEventListener('pointermove', (e) => {
    if (!drag) return;
    const [x, y] = local(e);
    const { g, layer: l } = drag;
    if (drag.kind === 'centre') {
      l.at_x = Number(clamp(x / canvas.clientWidth, 0, 1).toFixed(3));
      l.at_y = Number(clamp(y / canvas.clientHeight, 0, 1).toFixed(3));
    } else if (drag.kind === 'move') {
      l.pos_x = clamp(drag.pos[0] + (x - drag.x) / g.W, 0, 1);
      l.pos_y = clamp(drag.pos[1] + (y - drag.y) / g.H, 0, 1);
    } else if (drag.kind === 'size') {
      const to = resizeFrame(g, drag.side, x - drag.x, y - drag.y, e.shiftKey);
      l.wide = 2 * to.hw / g.bw;
      l.tall = 2 * to.hh / g.bh;
      l.pos_x = to.cx / g.W;
      l.pos_y = to.cy / g.H;
    } else {
      const d = Math.atan2(y - g.cy, x - g.cx) - Math.atan2(drag.y - g.cy, drag.x - g.cx);
      let rot = drag.rot + d * 180 / Math.PI;
      if (e.shiftKey) rot = Math.round(rot / 15) * 15;
      l.rot = Math.round(((rot + 540) % 360) - 180);
    }
    sync();
    onDrag();
  });
  const finish = () => {
    if (!drag) return;
    drag = null;
    onCommit();
  };
  svg.addEventListener('pointerup', finish);
  svg.addEventListener('pointercancel', finish);

  // Колесо над рамкой - размер, одна правка после паузы, а не на каждый щелчок
  let wheelTimer = null;
  box.addEventListener('wheel', (e) => {
    const l = layer();
    if (!l) return;
    e.preventDefault();
    l.scale = clamp((Number(l.scale) || 1) * (e.deltaY < 0 ? 1.08 : 1 / 1.08), ...SCALE);
    sync();
    clearTimeout(wheelTimer);
    wheelTimer = setTimeout(onCommit, 250);
  }, { passive: false });

  return { sync };
}
