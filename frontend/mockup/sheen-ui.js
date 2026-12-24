/*
 * Общие кирпичики конструктора блеска (sheen-builder.js): узлы, кнопки,
 * CSS-фон слоя и циферблат угла.
 */

import * as api from './api.js';
import { t } from './i18n.js';

export function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

export const button = (text, className = 'textbtn textbtn--sm', title = '') => {
  const b = el('button', className, text);
  b.type = 'button';
  if (title) b.title = title;
  return b;
};

/** CSS-фон слоя: один цвет, градиент или сама картинка (для образца и шкалы времени) */
export function fillCss(layer) {
  if (layer.fill === 'image') {
    return layer.image ? `center / cover no-repeat url("${api.fileUrl(layer.image, true)}")` : '#888';
  }
  if (!layer.fill || layer.fill === 'solid' || !layer.stops) return layer.color;
  const stops = layer.stops.map(([pos, c]) => `${c} ${Math.round(pos * 100)}%`).join(', ');
  // У CSS 0° - вверх, у узора 0° - вправо (к дулу)
  const deg = layer.fill === 'space' || layer.fill === 'flow' ? (Number(layer.gangle) || 0) + 90 : 90;
  return `linear-gradient(${deg}deg, ${stops})`;
}

export const gradientCss = (colours) => (colours.length > 1
  ? `linear-gradient(90deg, ${colours.join(', ')})` : colours[0]);

/**
 * Циферблат направления: стрелку тянут мышью, шаг 15° (с Alt - любой угол),
 * число рядом - для точности. 0° - вдоль оружия к дулу, 90° - вниз, как на
 * плитке превью: показана слева (.is-left) - стрелка тоже зеркальная.
 * `onInput` зовётся на каждое движение.
 */
export function angleDial(value, onInput) {
  const box = el('div', 'sheenb__dial');
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  svg.setAttribute('viewBox', '-30 -30 60 60');
  svg.setAttribute('class', 'sheenb__dialsvg');
  svg.innerHTML = '<circle r="27" class="sheenb__dialring"/>'
    + [0, 90, 180, 270].map((a) => `<line x1="${23 * Math.cos(a * Math.PI / 180)}" `
      + `y1="${23 * Math.sin(a * Math.PI / 180)}" x2="${27 * Math.cos(a * Math.PI / 180)}" `
      + `y2="${27 * Math.sin(a * Math.PI / 180)}" class="sheenb__dialtick"/>`).join('')
    + '<g class="sheenb__dialarrow"><line x1="-14" y1="0" x2="16" y2="0"/>'
    + '<path d="M22 0 13 -6 13 6z"/></g><circle r="2.5" class="sheenb__dialhub"/>';
  const arrow = svg.querySelector('.sheenb__dialarrow');
  const num = Object.assign(el('input', 'input input--num sheenb__num'),
    { type: 'number', min: 0, max: 359, step: 1 });
  let angle = Number(value) || 0;
  const show = () => {
    arrow.setAttribute('transform', `rotate(${angle})`);
    num.value = String(Math.round(angle));
  };
  const set = (a) => {
    angle = ((Math.round(a) % 360) + 360) % 360;
    show();
    onInput(angle);
  };
  svg.addEventListener('pointerdown', (e) => {
    e.preventDefault();
    const pick = (ev) => {
      const r = svg.getBoundingClientRect();
      const way = svg.closest('.is-left') ? -1 : 1;
      const a = Math.atan2(ev.clientY - (r.top + r.height / 2), way * (ev.clientX - (r.left + r.width / 2)));
      const deg = (a * 180) / Math.PI;
      set(ev.altKey ? deg : Math.round(deg / 15) * 15);
    };
    pick(e);
    svg.setPointerCapture(e.pointerId);
    svg.addEventListener('pointermove', pick);
    const up = () => svg.removeEventListener('pointermove', pick);
    svg.addEventListener('pointerup', up, { once: true });
    svg.addEventListener('lostpointercapture', up, { once: true });
  });
  num.addEventListener('change', () => set(Number(num.value) || 0));
  box.title = t('Тяните стрелку: шаг 15°, с Alt - любой угол');
  show();
  box.append(svg, num);
  return box;
}
