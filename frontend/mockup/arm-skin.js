/*
 * Меню кожи в кадре: вид, наколки и слои, по которым рисуют и кистью (arm-skin-brush.js)
 *
 * Стоит, пока открыта «Одежда» (arms.js). Правка сразу видна в кадре
 * (arm-skin-live.js), а в работу уходит, когда ручку отпустили
 */

import * as api from './api.js';
import { t } from './i18n.js';
import { sayError } from './stage.js';
import {
  LAYERS, bindLive, closeLive, findRoom, forgetLive, isDrawn, isDressed, isLive, paintedLive, roomNow, showLive,
  warmLayers, warmNext, warmPens,
} from './arm-skin-live.js';
import { bindBrush, dropBrush, layerNow, penNow, renderBrush } from './arm-skin-brush.js';
import { isCovered, placeFor } from './arm-skin-room.js';
import { staggerIn } from './motion.js';
import { iconOf } from './panel-row.js';
import { chooseFile, press } from './util.js';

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
const DOTS = 8000;          // skin_art.DOTS
const SOME = 40;            // столько случайного ложится с первого нажатия
//: На коже ничего не нарисовано
export const CLEAN = { row: 0, seed: 0, power: 100, layers: {}, shuffle: {}, tattoos: [], strokes: [] };

let skin = null;            // что нарисовано на голой коже, поля как у CLEAN
let team = '';
let send = async () => {};  // записать поля отметки в работу
let dress = async () => {}; // свои руки в кадр
let moving = false;         // ручку ещё тянут
let unsaved = [];           // правки по порядку: каждая - свой шаг Ctrl+Z
let saving = null;          // обещание идущей записи
let sketches = { most: 0, items: [] };
let tool = 'look';
let sel = -1;               // выбранная наколка, -1 - показаны эскизы

/** Кто записывает правки и одевает руки в свою кожу. Зовёт arms.js */
export const bindSkin = (write, ready) => { send = write; dress = ready; };

/** Рисунок на коже, имя вида у класса и команда. null - кожи не видно, рисовать не на чем */
export function showSkin(wear, look, side) {
  panel.dataset.look = look;
  team = side;
  // Своя правка новее записанной
  if (!wear || !skin || !(moving || unsaved.length || saving)) skin = wear;
  if (!skin || sel >= skin.tattoos.length) sel = -1;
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

function save() {
  unsaved.push(skin);
  saving ??= (async () => {
    try {
      while (unsaved.length && skin) {
        const next = unsaved.shift();
        await send(Object.fromEntries(Object.keys(CLEAN).map((key) => [key, next[key]])), isLive());
      }
    } catch (e) { sayError(t(String(e.message || e))); } finally { unsaved = []; saving = null; }
  })();
}

function show(renew = false) {
  showLive({ skin, team, chosen: sel, pick: placing(), pen: painting(), periodOf: (id) => sketchOf(id)?.period || 0 }, renew);
}

/** Кисти нужны свои руки: в «Слоях» они встают раньше, чем её возьмут */
function dressEarly() {
  if (skin && tool === 'layers' && !isDressed()) dress();
}

export async function openSkin() {
  if (!panel.hidden) return;
  fold(false);
  panel.hidden = false;
  render(true);
  dressEarly();
  await loadSketches();
}

/** Вернёт состояние предмета, если в кадр едут другие руки */
export async function closeSkin() {
  if (panel.hidden) return null;
  panel.hidden = true;
  dropBrush();
  await saving;
  return panel.hidden ? closeLive() : null;
}

/** Рамка в кадре двигает, крутит и растягивает выбранную наколку */
export function bindSkinViewer(w) {
  w.onSkinEdit = (fields, done) => change(sel, fields, done);
  w.onSkinSelect = (i) => { sel = i; render(); };
  w.onSkinKey = onKey;
  w.onSkinStroke = paint;
  forgetLive();
  if (skin && !panel.hidden) show(true);
}

/** Python дорисовал картинку кожи */
export const skinPainted = paintedLive;
const waiting = (on) => $('skin-title').classList.toggle('is-busy', on);
bindLive(waiting, () => { if (skin && !panel.hidden) { renderTattoos(); warm(); } });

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
    await add(sketchOf(res.added));
  } catch (e) { sayError(t(String(e.message || e))); } finally { file.classList.remove('is-active'); }
}

/** Картинку бросили на руку: при открытых наколках это наколка, а не вся кожа */
export function dropTattoo(material, picture) {
  // У игровых рук материал ещё не свой
  const bare = isDressed() ? material === MATERIAL : /hand/i.test(material);
  if (panel.hidden || !skin || !placing() || !bare) return false;
  addOwn(picture);
  return true;
}

/** Наколки сейчас двигают. Свёрнутое меню убирает с руки и рамку */
const placing = () => tool === 'tattoo' && !panel.classList.contains('is-folded');
const chosen = () => (placing() ? skin?.tattoos[sel] : null);
const painting = () => (tool === 'layers' && !panel.classList.contains('is-folded') ? penNow() : null);

function render(renew = false) {
  const { look } = panel.dataset;
  if (!skin) tool = 'look';
  if (tool !== 'layers') dropBrush();
  panel.querySelectorAll('[data-show]').forEach((b) => {
    press(b, b.dataset.show === tool);
    b.disabled = !skin && b.dataset.show !== tool;
  });
  panel.querySelectorAll('.skin__group').forEach((g) => { g.hidden = g.dataset.group !== tool; });
  $('skin-title').textContent = t({ look: 'Кожа', tattoo: 'Наколки', layers: 'Слои' }[tool]);

  $('skin-clothed').hidden = Boolean(skin);
  $('skin-bare').hidden = !skin;
  if (!skin) { $('skin-reset').disabled = true; closeLive(); return; }

  $('skin-look').hidden = !look;
  $('skin-look').querySelector('[data-row="1"]').textContent = t(look);
  for (const b of $('skin-look').children) press(b, skin.row === Number(b.dataset.row));
  $('skin-pattern').hidden = !look || !skin.row;
  showRange($('skin-power'), skin.power);
  $('skin-amount').dataset.layer = layerNow();
  panel.querySelectorAll('[data-layer]').forEach((el) => showRange(el, skin.layers[el.dataset.layer] || 0));
  $('skin-shuffle').querySelector('span').textContent = t(skin.layers[layerNow()] ? 'Другой вариант' : 'Нанести случайно');
  $('skin-reset').disabled = !isDrawn(skin);
  renderTattoos();
  renderBrush(skin);
  show(renew);
  warm();
}

/** Что понадобится в открытой группе, готовится заранее */
function warm() {
  if (tool === 'layers') { warmPens(); warmNext(layerNow()); }
  if (tool !== 'tattoo') warmLayers(LAYERS.filter((name) => (name === 'alive') === (tool === 'look')));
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
const isBand = (sketch) => sketch.kind === 'band';
const isUnder = (tattoo) => isCovered(roomNow(), tattoo, isBand(sketchOf(tattoo.sketch)));

function renderTattoos() {
  const { items, most } = sketches;
  if (!items.length) return;
  const worn = skin.tattoos.map((tattoo, i) => {
    const under = isUnder(tattoo), name = t(sketchOf(tattoo.sketch).name);
    const b = tile(sketchOf(tattoo.sketch), under ? t('{}: под одеждой').replace('{}', name) : name, () => { sel = i; render(); });
    b.classList.toggle('is-under', under);
    if (under) b.insertAdjacentHTML('beforeend', iconOf('off'));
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
  $('skin-hint').textContent = t(isUnder(tattoo) ? 'Наколка под одеждой, здесь её не видно'
    : 'Двигайте, крутите и растягивайте наколку прямо на руке');
  for (const b of $('skin-side').children) press(b, tattoo.left === (b.dataset.v === 'left'));
  own.querySelectorAll('[data-field]').forEach((el) => {
    showRange(el, Math.round(tattoo[el.dataset.field] * Number(el.dataset.by || 1)));
  });
  // Узор вокруг руки поворачивать некуда
  $('skin-angle').closest('label').hidden = isBand(sketchOf(tattoo.sketch));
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

async function add(sketch) {
  waiting(true);
  const room = await findRoom();
  waiting(false);
  if (!skin || skin.tattoos.length >= sketches.most) return;
  sel = skin.tattoos.length;
  edit({ tattoos: [...skin.tattoos, { sketch: sketch.id, ...placeFor(room, skin.tattoos, isBand(sketch)),
    angle: 0, color: '', power: 100 }] });
}

/** Правка наколки `i`: поля поверх прежних, null - убрать */
function change(i, fields, done = true) {
  if (!skin?.tattoos[i]) return;
  if (!fields) sel = -1;
  edit({ tattoos: skin.tattoos.flatMap((o, n) => (n !== i ? [o] : fields ? [{ ...o, ...fields }] : [])) }, done);
}

/** Мазок из кадра. Ластику по чистому месту делать нечего */
function paint(stroke) {
  if (!skin) return;
  const same = skin.strokes.some((s) => s.layer === stroke.layer);
  const strokes = stroke.erase && !same && !skin.layers[stroke.layer] ? skin.strokes : [...skin.strokes, stroke];
  // Касание - 12 байт, в строке их 16
  if (strokes.reduce((sum, s) => sum + s.dots.length / 16, 0) <= DOTS) { edit({ strokes }); return; }
  sayError(t('Столько нарисовать нельзя, сотрите часть'));
  show();
}

bindBrush(() => {
  if (penNow() && !isDressed()) { waiting(true); dress(); }
  render();
}, (layer) => edit({ strokes: skin.strokes.filter((s) => s.layer !== layer) }));

panel.querySelector('.ptools__bar').addEventListener('click', (e) => {
  const b = e.target.closest('[data-show]');
  if (!b) return;
  tool = b.dataset.show;
  if (tool !== 'look') findRoom();
  render();
  dressEarly();
});
function fold(on) {
  panel.classList.toggle('is-folded', on);
  const title = t(on ? 'Развернуть палитру' : 'Свернуть палитру');
  $('skin-fold').title = title;
  $('skin-fold').setAttribute('aria-label', title);
  if (skin && !panel.hidden) show();
}
$('skin-fold').addEventListener('click', () => fold(!panel.classList.contains('is-folded')));
$('skin-reset').addEventListener('click', () => {
  sel = -1;
  edit(CLEAN);
});

$('skin-look').addEventListener('click', (e) => {
  const row = Number(e.target.closest('.tag')?.dataset.row ?? NaN);
  if (row >= 0 && row !== skin.row) edit({ row });
});
$('skin-other').addEventListener('click', () => edit({ seed: skin.seed + 1 }));
$('skin-shuffle').addEventListener('click', () => {
  const name = layerNow();
  edit(skin.layers[name] ? { shuffle: { ...skin.shuffle, [name]: (skin.shuffle[name] || 0) + 1 } }
    : { layers: { ...skin.layers, [name]: SOME } });
});

panel.querySelectorAll('input[type="range"]:not([data-pen])').forEach((el) => {
  const set = (done) => {
    const value = Number(el.value);
    showRange(el, value);
    if (el.dataset.layer) {
      const { [el.dataset.layer]: _was, ...rest } = skin.layers;
      edit({ layers: value ? { ...rest, [el.dataset.layer]: value } : rest }, done);
    } else if (el.dataset.field) change(sel, { [el.dataset.field]: value / Number(el.dataset.by || 1) }, done);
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
  if (key === 'Escape' && painting()) { dropBrush(); render(); return true; }
  if (!chosen() || !['Escape', 'Delete'].includes(key)) return false;
  if (key === 'Delete') change(sel, null);
  else { sel = -1; render(); }
  return true;
}

// Ручка, вернувшаяся на прежнее место, `change` не присылает
document.addEventListener('pointerup', () => { moving = false; });

document.addEventListener('keydown', (e) => {
  // В списке вещей рядом те же клавиши снимают вещь
  if (panel.hidden || e.target?.closest?.('.cpanel, textarea, select, input:not([type="range"])')) return;
  if (!onKey(e.key)) return;
  e.preventDefault();
  // Esc слушает и сама «Одежда»: вместе с наколкой он закрыл бы и выбор вещи
  e.stopImmediatePropagation();
}, true);
