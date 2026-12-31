/*
 * «Слои»: какой слой выбран и чем его рисуют кистью
 *
 * Мазок ведёт вьювер (viewer_skin_pen.js), в работу он уходит из arm-skin.js
 */

import { t } from './i18n.js';
import { press } from './util.js';

const $ = (id) => document.getElementById(id);
const options = $('skin-brush');
const picks = [...document.querySelectorAll('[data-coat]')];
const toggle = $('skin-pen');
const kinds = $('skin-dirt');
const age = $('skin-age');

const UNIT = 0.05;          // деление ползунка размера в мерах руки
//: С какого деления давность зовётся так
const AGES = {
  bruises: [[0, 'только что'], [0.5, 'пара дней'], [1.5, 'неделя'], [2.5, 'почти сошёл']],
  blood: [[0, 'свежая'], [0.6, 'подсохла'], [1.7, 'засохла']],
};
//: size - деления ползунка
const USUAL = { size: 9, power: 70, kind: 0 };
const FIRST = { bruises: { kind: 1 }, blood: { kind: 1 }, veins: { size: 6 } };

let layer = picks[0].dataset.coat;
let held = false;           // кисть в руке
let erase = false;
let changed = () => {};
const sets = new Map();     // слой -> чем его рисовали

export const layerNow = () => layer;
const now = () => sets.get(layer) || { ...USUAL, ...FIRST[layer] };

/** `run` - сменился слой или кисть, `clean(слой)` - стереть нарисованное */
export function bindBrush(run, clean) {
  changed = run;
  $('skin-unpaint').addEventListener('click', () => clean(layer));
}

/** Чем рисовать по руке. null - кисть отложена */
export const penNow = () => (held ? { layer, erase, ...now(), size: now().size * UNIT } : null);

export function dropBrush() {
  held = false;
  erase = false;
}

/** `layers` и `strokes` - что уже есть на коже */
export function renderBrush({ layers, strokes }) {
  const drawn = (name) => strokes.some((s) => s.layer === name);
  for (const b of picks) {
    press(b, b.dataset.coat === layer);
    b.classList.toggle('is-used', Boolean(layers[b.dataset.coat]) || drawn(b.dataset.coat));
  }
  options.hidden = !held;
  toggle.setAttribute('aria-expanded', String(held));
  for (const b of $('skin-erase').children) press(b, erase === (b.dataset.v === 'erase'));
  for (const el of options.querySelectorAll('[data-pen]')) {
    el.value = String(now()[el.dataset.pen]);
    el.nextElementSibling.textContent = `${el.value}${el.dataset.unit || ''}`;
  }
  age.hidden = erase || !AGES[layer];
  if (AGES[layer]) age.querySelector('output').textContent = t(AGES[layer].findLast(([from]) => now().kind >= from)[1]);
  kinds.hidden = erase || layer !== 'dirt';
  for (const b of kinds.children) press(b, now().kind === Number(b.dataset.v));
  $('skin-unpaint').hidden = !drawn(layer);
}

function set(fields) {
  sets.set(layer, { ...now(), ...fields });
  changed();
}

picks.forEach((b) => b.addEventListener('click', () => {
  layer = b.dataset.coat;
  erase = false;
  changed();
}));
toggle.addEventListener('click', () => {
  held = !held;
  erase = false;
  changed();
});
$('skin-erase').addEventListener('click', (e) => {
  const { v } = e.target.closest('.tag')?.dataset || {};
  if (v) { erase = v === 'erase'; changed(); }
});
options.querySelectorAll('[data-pen]').forEach((el) => {
  el.addEventListener('input', () => set({ [el.dataset.pen]: Number(el.value) }));
});
kinds.addEventListener('click', (e) => {
  const { v } = e.target.closest('.tag')?.dataset || {};
  if (v) set({ kind: Number(v) });
});
