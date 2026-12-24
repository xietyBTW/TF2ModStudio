/*
 * Панель кожи голых рук в кадре: вид, наколки и слои
 *
 * Открывает её строка «Кожа» в «Одежде» (arms.js). Правка сразу видна в кадре
 * (arm-skin-live.js), а в работу уходит, когда ручку отпустили
 */

import * as api from './api.js';
import { t } from './i18n.js';
import { sayError } from './stage.js';
import { work } from './layout.js';
import { closeParts } from './parts.js';
import { bindLive, closeLive, forgetLive, isLive, paintedLive, showLive, warmLayers } from './arm-skin-live.js';
import { staggerIn } from './motion.js';
import { chooseFile } from './util.js';

const $ = (id) => document.getElementById(id);
const panel = $('skinpanel');
const placed = $('skin-placed');
const gallery = $('skin-gallery');
const file = $('skin-own');
const own = $('skin-tattoo');
const color = $('skin-color');
const inks = $('skin-inks');

const MATERIAL = 'tf2sg_arm_bare_skin';
const KINDS = { own: 'Свои', classic: 'Старая школа', band: 'Вокруг руки' };
const INK = '#1c1c26';
//: Куда встаёт новая наколка, пока место свободно: [левая ли, вдоль руки].
//: Сначала правая: левой от первого лица часто нет в кадре
const PLACES = [[false, 5.5], [true, 5.5], [false, 2], [true, 2], [false, 9], [true, 9]];
const NEAR = 2.5;

const FIELDS = ['row', 'seed', 'power', 'layers', 'shuffle', 'tattoos'];

let skin = null;            // отметка голой кожи, {row, power, layers, tattoos, ...}
let team = '';
let send = async () => {};  // записать поля отметки в работу
let moving = false;         // ручку ещё тянут
let unsaved = false;
let saving = null;          // обещание идущей записи
let sketches = { most: 0, items: [] };
let tool = 'look';
let sel = -1;               // выбранная наколка, -1 - показаны эскизы

export const isSkinOpen = () => !panel.hidden;

/** Кто записывает правки. Зовёт arms.js */
export const bindSkin = (write) => { send = write; };

/** Кожа рук, имя вида у класса и команда. null - голых рук нет, и панели тоже */
export function showSkin(wear, look, side) {
  panel.dataset.look = look;
  team = side;
  if (!wear) { skin = null; closeSkin(); return; }
  // Своя правка новее записанной
  if (!skin || !(moving || unsaved || saving)) skin = wear;
  if (sel >= skin.tattoos.length) sel = -1;
  if (!panel.hidden) render(!saving);
}

/** Сменилась команда или картинка на карточке кожи: отметки те же, а рука другая */
export function renewSkin(side) {
  team = side;
  if (skin && !panel.hidden) show(true);
}

/** Кожа в кадре уже новая, а здесь она такой становится и в работе */
function edit(fields, done = true) {
  skin = { ...skin, ...fields };
  moving = !done;
  if (done) { render(); save(); } else { renderChosen(); show(); }
}

/** Правки, сделанные за время записи, уходят следующей */
function save() {
  unsaved = true;
  saving ??= (async () => {
    try {
      while (unsaved && skin) {
        unsaved = false;
        await send(Object.fromEntries(FIELDS.map((key) => [key, skin[key]])), isLive());
      }
    } catch (e) { unsaved = false; sayError(t(String(e.message || e))); } finally { saving = null; }
  })();
}

function show(renew = false) {
  showLive({ skin, team, chosen: sel, pick: tool === 'tattoo', periodOf: (id) => sketchOf(id)?.period || 0 }, renew);
}

export async function openSkin() {
  if (!skin || !panel.hidden) return;
  closeParts();
  if (work.dataset.view !== 'both') document.querySelector('.modes [data-view="both"]')?.click();
  panel.classList.remove('is-folded');
  panel.hidden = false;
  render(true);
  await loadSketches();
}

export async function closeSkin() {
  if (panel.hidden) return;
  panel.hidden = true;
  await saving;
  if (panel.hidden) closeLive();
}

/** Рамка в кадре двигает, крутит и растягивает выбранную наколку */
export function bindSkinViewer(w) {
  w.onSkinEdit = (fields, done) => change(sel, fields, done);
  w.onSkinSelect = (i) => { sel = i; render(); };
  w.onSkinKey = onKey;
  forgetLive();
  if (!panel.hidden) show(true);
}

/** Python дорисовал картинку кожи */
export const skinPainted = paintedLive;
bindLive((on) => $('skin-title').classList.toggle('is-busy', on));

async function loadSketches() {
  if (sketches.items.length) return;
  try { takeSketches(await api.armSkinSketches()); } catch (e) { sayError(String(e.message || e)); }
}

function takeSketches(res) {
  if (res.error) throw new Error(res.error);
  sketches = res;
  fillGallery();
  if (skin && !panel.hidden) render();
}

/** Картинка человека - в эскизы и сразу на руку */
async function addOwn(picture) {
  if (!picture || !skin) return;
  file.classList.add('is-active');
  try {
    const res = await api.armAddSketch(await api.upload(picture));
    takeSketches(res);
    if (skin && skin.tattoos.length < sketches.most) add(sketchOf(res.added));
  } catch (e) { sayError(t(String(e.message || e))); } finally { file.classList.remove('is-active'); }
}

/** Картинку бросили на руку: при открытых наколках это наколка, а не вся кожа */
export function dropTattoo(material, picture) {
  if (panel.hidden || tool !== 'tattoo' || material !== MATERIAL) return false;
  addOwn(picture);
  return true;
}

const chosen = () => (tool === 'tattoo' ? skin?.tattoos[sel] : null);

function press(b, on) {
  b.classList.toggle('is-active', on);
  b.setAttribute('aria-pressed', String(on));
}

function render(renew = false) {
  const { look } = panel.dataset;
  panel.querySelectorAll('[data-show]').forEach((b) => press(b, b.dataset.show === tool));
  panel.querySelectorAll('.skin__group').forEach((g) => { g.hidden = g.dataset.group !== tool; });
  $('skin-title').textContent = t({ look: 'Кожа', tattoo: 'Наколки', layers: 'Слои' }[tool]);

  $('skin-look').hidden = !look;
  $('skin-look').querySelector('[data-row="1"]').textContent = t(look);
  for (const b of $('skin-look').children) press(b, skin.row === Number(b.dataset.row));
  $('skin-pattern').hidden = !look || !skin.row;
  showRange($('skin-power'), skin.power);
  panel.querySelectorAll('[data-layer]').forEach((el) => showRange(el, skin.layers[el.dataset.layer] || 0));
  $('skin-shuffle').disabled = !Object.keys(skin.layers).some((name) => name !== 'alive');
  $('skin-reset').disabled = !(skin.row || skin.tattoos.length || Object.keys(skin.layers).length);
  renderTattoos();
  show(renew);
  if (tool !== 'tattoo') warmLayers(tool === 'look' ? ['alive'] : ['veins', 'bruises', 'scars', 'hair', 'dirt']);
}

function showRange(el, value) {
  el.value = String(value);
  el.nextElementSibling.textContent = `${el.value}${el.dataset.unit ?? '%'}`;
}

function tile(sketch, title, run) {
  const b = document.createElement('button');
  b.type = 'button';
  b.className = 'skin__tile';
  b.title = title;
  b.setAttribute('aria-label', title);
  const img = document.createElement('img');
  img.src = sketch.image;
  img.alt = '';
  b.append(img);
  b.addEventListener('click', run);
  return b;
}

const sketchOf = (id) => sketches.items.find((s) => s.id === id);

function renderTattoos() {
  const { items, most } = sketches;
  if (!items.length) return;
  const worn = skin.tattoos.map((tattoo, i) => {
    const b = tile(sketchOf(tattoo.sketch), t(sketchOf(tattoo.sketch).name), () => { sel = i; render(); });
    press(b, i === sel);
    return b;
  });
  const add = document.createElement('button');
  add.type = 'button';
  add.className = 'skin__tile skin__tile--add';
  add.textContent = '+';
  add.title = t('Добавить наколку');
  add.setAttribute('aria-label', add.title);
  add.hidden = worn.length >= most;
  add.addEventListener('click', () => { sel = -1; render(); });
  press(add, sel < 0);
  placed.replaceChildren(...worn, add);
  placed.hidden = !worn.length;

  $('skin-pick').hidden = sel >= 0 || worn.length >= most;
  own.hidden = !skin.tattoos[sel];
  renderChosen();
}

function renderChosen() {
  const tattoo = skin.tattoos[sel];
  if (!tattoo) return;
  const band = sketchOf(tattoo.sketch).kind === 'band';
  for (const b of $('skin-side').children) press(b, tattoo.left === (b.dataset.v === 'left'));
  own.querySelectorAll('[data-field]').forEach((el) => {
    showRange(el, Math.round(tattoo[el.dataset.field] * Number(el.dataset.by || 1)));
  });
  // Узор вокруг руки поворачивать некуда
  $('skin-angle').closest('label').hidden = band;
  press(inks.children[0], !tattoo.color);
  press(inks.children[1], Boolean(tattoo.color));
  color.hidden = !tattoo.color;
  if (tattoo.color) color.value = tattoo.color;
}

function fillGallery() {
  gallery.replaceChildren(...Object.entries(KINDS).flatMap(([kind, name]) => {
    const found = sketches.items.filter((s) => s.kind === kind && !s.hidden);
    if (!found.length) return [];
    const head = document.createElement('span');
    head.className = 'skin__kind';
    head.textContent = t(name);
    return [head, ...found.map((s) => (kind === 'own' ? ownTile(s) : tile(s, t(s.name), () => add(s))))];
  }));
  staggerIn(gallery.children);
}

function ownTile(sketch) {
  const box = document.createElement('div');
  box.className = 'skin__own';
  const x = document.createElement('button');
  x.type = 'button';
  x.className = 'cpanel__x cpanel__tilex';
  x.textContent = '×';
  x.title = t('Убрать из списка');
  x.setAttribute('aria-label', x.title);
  x.addEventListener('click', async () => {
    try { takeSketches(await api.armHideSketch(sketch.id)); } catch (e) { sayError(String(e.message || e)); }
  });
  box.append(tile(sketch, sketch.name, () => add(sketch)), x);
  return box;
}

function add(sketch) {
  const free = ([left, along]) => !skin.tattoos.some((o) => o.left === left && Math.abs(o.along - along) < NEAR);
  // Узору вокруг руки место у запястья
  const order = sketch.kind === 'band' ? [...PLACES.slice(2), ...PLACES.slice(0, 2)] : PLACES;
  const [left, along] = order.find(free) || order[0];
  sel = skin.tattoos.length;
  edit({ tattoos: [...skin.tattoos, { sketch: sketch.id, left, along, turn: 0, size: sketch.kind === 'band' ? 0.7 : 0.8,
    angle: 0, color: '', power: 100 }] });
}

/** Правка наколки `i`: поля поверх прежних, null - убрать */
function change(i, fields, done = true) {
  if (!skin?.tattoos[i]) return;
  if (!fields) sel = -1;
  edit({ tattoos: skin.tattoos.flatMap((o, n) => (n !== i ? [o] : fields ? [{ ...o, ...fields }] : [])) }, done);
}

panel.querySelector('.ptools__bar').addEventListener('click', (e) => {
  const b = e.target.closest('[data-show]');
  if (!b) return;
  tool = b.dataset.show;
  panel.classList.remove('is-folded');
  render();
});
$('skin-fold').addEventListener('click', () => {
  const folded = panel.classList.toggle('is-folded');
  const title = t(folded ? 'Развернуть палитру' : 'Свернуть палитру');
  $('skin-fold').title = title;
  $('skin-fold').setAttribute('aria-label', title);
});
$('skin-done').addEventListener('click', closeSkin);
$('skin-reset').addEventListener('click', () => {
  sel = -1;
  edit({ row: 0, seed: 0, power: 100, layers: {}, shuffle: 0, tattoos: [] });
});

$('skin-look').addEventListener('click', (e) => {
  const row = Number(e.target.closest('.tag')?.dataset.row ?? NaN);
  if (row >= 0 && row !== skin.row) edit({ row });
});
$('skin-other').addEventListener('click', () => edit({ seed: skin.seed + 1 }));
$('skin-shuffle').addEventListener('click', () => edit({ shuffle: skin.shuffle + 1 }));

panel.querySelectorAll('input[type="range"]').forEach((el) => {
  const set = (done) => {
    const value = Number(el.value);
    showRange(el, value);
    if (el.dataset.layer) edit({ layers: { ...skin.layers, [el.dataset.layer]: value } }, done);
    else if (el.dataset.field) change(sel, { [el.dataset.field]: value / Number(el.dataset.by || 1) }, done);
    else edit({ power: value }, done);
  };
  el.addEventListener('input', () => set(false));
  el.addEventListener('change', () => set(true));
});

file.addEventListener('click', async () => addOwn(await chooseFile('image/*,.vtf')));
panel.addEventListener('dragover', () => panel.classList.toggle('is-drop', tool === 'tattoo'));
panel.addEventListener('dragleave', (e) => { if (!panel.contains(e.relatedTarget)) panel.classList.remove('is-drop'); });
panel.addEventListener('drop', (e) => {
  panel.classList.remove('is-drop');
  if (tool === 'tattoo') addOwn(e.dataTransfer.files[0]);
});

$('skin-side').addEventListener('click', (e) => {
  const side = e.target.closest('.tag')?.dataset.v;
  if (side) change(sel, { left: side === 'left' });
});
inks.children[0].addEventListener('click', () => change(sel, { color: '' }));
inks.children[1].addEventListener('click', () => { if (color.hidden) change(sel, { color: INK }); });
color.addEventListener('input', () => change(sel, { color: color.value }, false));
color.addEventListener('change', () => change(sel, { color: color.value }));
$('skin-remove').addEventListener('click', () => change(sel, null));

/** true - клавиша была для панели */
function onKey(key) {
  if (key === 'Escape') { if (chosen()) { sel = -1; render(); } else closeSkin(); }
  else if (key === 'Delete' && chosen()) change(sel, null);
  else return false;
  return true;
}

// Ручка, вернувшаяся на прежнее место, `change` не присылает
document.addEventListener('pointerup', () => { moving = false; });

document.addEventListener('keydown', (e) => {
  if (panel.hidden || /^(TEXTAREA|SELECT)$/.test(e.target?.tagName || '') || e.target?.matches?.('input:not([type="range"])')) return;
  if (!onKey(e.key)) return;
  e.preventDefault();
  // Esc слушает и сама «Одежда»: она закрылась бы вместе с панелью
  e.stopImmediatePropagation();
}, true);
// Части ловят мышь в кадре по-своему
document.addEventListener('parts:changed', () => { if (!$('partsbar').hidden) closeSkin(); });
