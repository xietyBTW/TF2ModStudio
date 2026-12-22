/*
 * Экран выбора подвески брелка: фигуры, «Мои брелки» и предметы игры
 *
 * Стоит на месте списка брелков (charms.js). Выбор отдаёт поля подвески:
 * вместе с ней сбрасывается всё, что относилось к прошлой, - сдвиг, поворот
 * и картинки
 */

import * as api from './api.js';
import { t } from './i18n.js';
import { sayError } from './stage.js';
import { staggerIn } from './motion.js';
import { fillCover, clearCovers } from './catalog-cover.js';
import { chooseModelPath } from './custom-model.js';

const $ = (id) => document.getElementById(id);
const picker = $('charms-picker');
const tiles = $('charms-tiles');
const recent = $('charms-recent');
const recentRow = recent.querySelector('.cpanel__recentrow');
const fileBtn = $('charms-file');

export const PENDANTS = { cube: 'Кубик', octa: 'Кристалл', star: 'Звезда' };
//: Модель без иконки: кубик каркасом
const MODEL_SHAPE = 'M0 -4 L8 0 L8 10 L0 14 L-8 10 L-8 0Z M-8 0 L0 4 L8 0 M0 4 V14 M-4 2 V12 M4 2 V12';
const SHAPES = {
  cube: 'M0 -4 L8 0 L8 10 L0 14 L-8 10 L-8 0Z M-8 0 L0 4 L8 0 M0 4 V14',
  octa: 'M0 -5 L8 5 L0 15 L-8 5Z M-8 5 H8',
  star: 'M0 -5 L3 2 L10 2 L4.5 6.5 L6.5 14 L0 9.5 L-6.5 14 L-4.5 6.5 L-10 2 L-3 2Z',
};
//: Полуось в юнитах: кубик по умолчанию в 0,45, а шапка такого размера на
//: кольце не разглядеть
const SHAPE_SIZE = 0.45;
const MODEL_SIZE = 1.6;
const MODEL_FILE = /\.(obj|glb|gltf|smd)$/i;

let done = null;             // кому отдать выбор, null - экран закрыт
let tab = 'shapes', kind = 'hats', seq = 0;

//: Относится к подвеске, а не к брелку: у новой подвески всё своё
const FRESH = { offset: [0, 0, 0], rot: [0, 0, 0, 1], textures: {}, paint: [] };
const shapeFields = (pendant) =>
  ({ ...FRESH, pendant, size: SHAPE_SIZE, model: '', model_name: '', icon: '' });
const modelFields = (model, name, icon) =>
  ({ ...FRESH, pendant: 'model', model, model_name: name, icon, size: MODEL_SIZE });

/** Миниатюра подвески: снимок своей модели, иконка предмета или фигура */
export function thumb(c) {
  const box = document.createElement('span');
  box.className = 'cpanel__thumb';
  if (c.pendant === 'model' && c.icon) {
    if (c.model.startsWith('own:')) {
      const img = document.createElement('img');
      img.className = 'pick__icon is-loaded';
      img.alt = '';
      img.src = api.fileUrl(c.icon);
      box.append(img);
    } else fillCover(box, { icon: c.icon, key: c.icon });
    return box;
  }
  const model = c.pendant === 'model';
  box.innerHTML = `<svg viewBox="-20 -20 40 40" aria-hidden="true">
      <path d="M0 -18 V-5" stroke-width="1.5" fill="none"/>
      <path d="${model ? MODEL_SHAPE : (SHAPES[c.pendant] || SHAPES.cube)}" stroke="currentColor" stroke-width="1"/>
    </svg>`;
  const [string, shape] = box.querySelectorAll('path');
  string.setAttribute('stroke', c.hanger === 'none' ? 'none' : (c.hanger_color || '#b8b8b8'));
  shape.setAttribute('fill', model ? 'none' : (c.pendant_color || '#d8a848'));
  return box;
}

export const pickerOpen = () => Boolean(done);

/** Открывает экран; `choose(поля подвески)` - когда выбрали */
export function openPicker(choose) {
  done = choose;
  picker.hidden = false;
  setTab(tab);
  showRecent();
}

export function closePicker() {
  done = null;
  seq++;
  picker.hidden = true;
  clearCovers(tiles);
  clearCovers(recentRow);
}

function setTab(name) {
  tab = name;
  seq++;
  picker.querySelectorAll('.cpanel__tabs .tag').forEach((b) => b.classList.toggle('is-active', b.dataset.tab === name));
  picker.querySelectorAll('.cpanel__tab').forEach((el) => { el.hidden = el.dataset.tab !== name; });
  picker.querySelectorAll('.cpanel__kinds .tag').forEach((b) => b.classList.toggle('is-active', b.dataset.kind === kind));
  syncRecent();
  clearCovers(tiles);
  tiles.replaceChildren();
  $('charms-tiles-note').textContent = '';
  if (name === 'shapes') show(Object.keys(PENDANTS).map((p) => ({ fields: shapeFields(p), name: t(PENDANTS[p]) })));
  else if (name === 'own') showOwn(api.charmLibrary());
  else search();
}

/** Ответ, если экран за это время не закрыли и не переключили */
async function answer(request) {
  const at = ++seq;
  try {
    const res = await request;
    return at === seq && done ? res : null;
  } catch (e) { sayError(String(e.message || e)); return null; }
}

async function showOwn(request) {
  const res = await answer(request);
  if (!res) return;
  show(res.items.map((r) => ({ fields: modelFields(r.model, r.name, r.thumb), name: r.name, id: r.id })));
}

/** Недавние приносят весь свой вид: подвес, размер, цвета, краску. Видны на
 *  любой вкладке, но не в поиске: там ищут другое */
async function showRecent() {
  let items = [];
  try { items = (await api.charmRecent()).items; } catch { /* без недавних выбор работает как прежде */ }
  if (!done) return;
  clearCovers(recentRow);
  recentRow.replaceChildren(...items.map((r) => pickButton(r, r.model_name)));
  syncRecent();
}

function syncRecent() {
  recent.hidden = !recentRow.children.length || (tab === 'game' && Boolean($('charms-q').value.trim()));
}

async function search() {
  const res = await answer(api.charmCatalog($('charms-q').value.trim(), kind));
  if (!res) return;
  show(res.items.map((r) => ({ fields: modelFields(r.model, r.name, r.icon || r.key), name: r.name })));
  $('charms-tiles-note').textContent = res.total > res.items.length
    ? t('Показаны первые {} - уточните поиск').replace('{}', res.items.length)
    : (res.items.length ? '' : t('Ничего не нашлось'));
}

function show(items) {
  clearCovers(tiles);
  tiles.replaceChildren(...items.map(tile));
  staggerIn([...tiles.children].slice(0, 24));
}

function pickButton(fields, name) {
  const b = document.createElement('button');
  b.type = 'button';
  b.className = 'cpanel__tile';
  b.title = name;
  b.setAttribute('aria-label', name);
  b.append(thumb(fields));
  b.addEventListener('click', () => done && done(fields));
  return b;
}

function tile(it) {
  const box = document.createElement('div');
  box.className = 'cpanel__tilebox';
  const b = pickButton(it.fields, it.name);
  const name = document.createElement('span');
  name.className = 'cpanel__tilename';
  name.textContent = it.name;
  b.append(name);
  box.append(b);
  if (it.id) {
    const x = document.createElement('button');
    x.type = 'button';
    x.className = 'cpanel__x cpanel__tilex';
    x.textContent = '×';
    x.title = t('Убрать из списка');
    x.setAttribute('aria-label', x.title);
    x.addEventListener('click', async () => {
      await showOwn(api.hideCharmModel(it.id));
      showRecent();
    });
    box.append(x);
  }
  return box;
}

/** Файл модели - в «Мои брелки» и сразу на оружие */
async function take(path) {
  if (!path) return;
  fileBtn.classList.add('is-active');
  try {
    const res = await answer(api.addCharmModel(path));
    if (!res) return;
    if (res.error) { sayError(t(res.error)); return; }
    const { model, name, thumb: icon } = res.item;
    done(modelFields(model, name, icon));
  } finally { fileBtn.classList.remove('is-active'); }
}

picker.querySelector('.cpanel__tabs').addEventListener('click', (e) => {
  const b = e.target.closest('.tag');
  if (b) setTab(b.dataset.tab);
});
picker.querySelector('.cpanel__kinds').addEventListener('click', (e) => {
  const b = e.target.closest('.tag');
  if (b && b.dataset.kind !== kind) { kind = b.dataset.kind; setTab('game'); }
});
let typing = 0;
$('charms-q').addEventListener('input', () => {
  clearTimeout(typing);
  syncRecent();
  typing = setTimeout(() => { if (done && tab === 'game') search(); }, 200);
});
fileBtn.addEventListener('click', async () => take(await chooseModelPath()));
// Файл можно бросить на любую вкладку экрана
picker.addEventListener('dragover', (e) => { e.preventDefault(); picker.classList.add('is-drop'); });
picker.addEventListener('dragleave', (e) => {
  if (!picker.contains(e.relatedTarget)) picker.classList.remove('is-drop');
});
picker.addEventListener('drop', async (e) => {
  e.preventDefault();
  picker.classList.remove('is-drop');
  const file = e.dataTransfer.files[0];
  if (!file) return;
  if (!MODEL_FILE.test(file.name)) { sayError(t('Нужен файл OBJ, GLB или SMD')); return; }
  try { await take(await api.upload(file)); } catch (err) { sayError(String(err.message || err)); }
});
