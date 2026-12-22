/*
 * Одежда на руках от первого лица: панель на месте альбома
 *
 * Вещь берут из косметики, которая закрывает руки открытого класса, меняют ей
 * стиль и краску. Одевает руки Python, страница показывает готовую модель.
 * Список возвращает и Ctrl+Z: при каждом новом состоянии предмета он
 * перечитывается
 */

import * as api from './api.js';
import { t } from './i18n.js';
import { say, sayError } from './stage.js';
import { modeControls } from './controls.js';
import { closeParts } from './parts.js';
import { staggerIn } from './motion.js';
import { clearCovers, dropCovers, fillCover } from './catalog-cover.js';
import { contextMenu } from './menu.js';
import { matchTypos, wordsOf } from './typo-search.js';
import { act, panelRow } from './panel-row.js';
import { applyView } from './preview.js';
import { reloadSceneIfFp } from './preview-scenes.js';
import { openItem } from './catalog.js';

const $ = (id) => document.getElementById(id);
const panel = $('armspanel');
const button = $('arms');
const addBtn = $('arms-add');
const rows = $('arms-rows');
const props = $('arms-props');
const picker = $('arms-picker');
const tiles = $('arms-tiles');
const query = $('arms-q');
const style = $('arms-style');
const swatches = $('arms-paints');
const hatButton = $('hat-arms');

let list = [];
let sel = 0;
let catalog = { cls: '', lang: '', items: [] };
let busy = false;
let paints = null;

const itemOf = (wear) => catalog.items.find((it) => it.key === wear.key);
const styleOf = (wear) => (itemOf(wear)?.styles || [])
  .find((s) => s.model === wear.model && s.row === wear.row);

/** «Одежда» - только у рук класса, когда они в кадре */
export function showArmsButton(st) {
  const can = Boolean(modeControls.arm_wear && st.team);
  button.hidden = !can;
  if (!can) setOpen(false);
  else if (!panel.hidden) refresh();
}

async function refresh() {
  const res = await api.armWearList();
  if (panel.hidden) return;
  if (JSON.stringify(res.items) !== JSON.stringify(list)) render(res.items);
  if (!knows(res.tf2_class)) await showCatalog(res.tf2_class);
}

async function setOpen(on) {
  if (on === !panel.hidden) return;
  if (on) closeParts();
  panel.hidden = !on;
  panel.parentElement.classList.toggle('is-charms', on);
  button.classList.toggle('is-active', on);
  if (!on) { pick(false); return; }
  const res = await api.armWearList();
  if (panel.hidden) return;
  render(res.items);
  staggerIn([...rows.children, addBtn]);
  await showCatalog(res.tf2_class);
}

const knows = (cls) => catalog.cls === cls && catalog.lang === api.lang();

/** Каталог класса: первый раз Python смотрит сами модели, это секунды */
async function showCatalog(cls) {
  if (!knows(cls)) {
    const mine = { cls, lang: api.lang(), items: [] };
    catalog = mine;
    $('arms-note').textContent = t('Ищу косметику, которая закрывает руки…');
    try {
      const res = await api.armWearCatalog();
      if (res.error) throw new Error(res.error);
      // Пока искали, открыли руки другого класса
      if (catalog !== mine || res.tf2_class !== cls) return;
      mine.items = res.items;
      $('arms-note').textContent = '';
    } catch (e) {
      if (catalog !== mine) return;
      catalog = { cls: '', lang: '', items: [] };
      $('arms-note').textContent = t(String(e.message || e));
      return;
    }
  }
  if (panel.hidden) return;
  render(list);
  if (list.length) $('arms-note').textContent = '';
  else pick(true);
}

/** Одна правка за раз: второй щелчок по «Снять» пришёлся бы уже по соседу */
async function apply(send, at = null) {
  if (busy) return;
  busy = true;
  try {
    const res = await send();
    if (res.error) throw new Error(res.error);
    if (at !== null) sel = at;
    render(res.items);
    if (!res.view) return;
    say(t('Одеваю руки…'));
    applyView(res.view);
    await reloadSceneIfFp();
  } catch (e) {
    sayError(t(String(e.message || e)));
  } finally { busy = false; }
}

function render(items) {
  list = items;
  sel = Math.min(Math.max(sel, 0), Math.max(list.length - 1, 0));
  dropCovers(rows);
  rows.replaceChildren(...list.map(row));
  const wear = list[sel];
  props.hidden = !wear || !picker.hidden;
  if (!wear) return;
  const styles = itemOf(wear)?.styles || [];
  $('arms-style-line').hidden = styles.length < 2;
  style.replaceChildren(...styles.map((s, i) => new Option(s.name || t('Стандартный'), String(i))));
  style.value = String(styles.indexOf(styleOf(wear)));
  $('arms-paint-line').hidden = !styleOf(wear)?.paint;
  showPaints(wear);
}

function row(wear, i) {
  const thumb = document.createElement('span');
  thumb.className = 'cpanel__thumb';
  if (wear.icon) fillCover(thumb, { icon: wear.icon, key: wear.icon });
  const paint = paintOf(wear);
  return panelRow({
    thumb, name: itemOf(wear)?.name || wear.name, off: !wear.visible, chosen: i === sel,
    note: [wear.style, paint && paint.name].filter(Boolean).join(' · '),
    acts: [
      act(wear.visible ? 'eye' : 'off', wear.visible ? t('Скрыть: в мод не попадёт') : t('Показать вещь'),
        () => apply(() => api.updateArmWear(i, { visible: !wear.visible }))),
      act('drop', t('Снять вещь'), () => remove(i))],
    choose: () => { sel = i; render(list); },
    drop: () => remove(i),
  });
}

function remove(i) {
  apply(() => api.removeArmWear(i), i < sel ? sel - 1 : sel);
}

const fieldsOf = (it, s) => ({
  key: it.key, name: it.name, icon: it.icon, style: s.name, model: s.model, row: s.row, visible: true,
});

style.addEventListener('change', () => {
  const wear = list[sel];
  const s = itemOf(wear)?.styles[Number(style.value)];
  if (s) apply(() => api.updateArmWear(sel, { style: s.name, model: s.model, row: s.row, ...(s.paint ? {} : { paint: [] }) }));
});

const paintOf = (wear) => wear.paint.length
  && (paints || []).find((p) => p.red === wear.paint[0] && p.blu === wear.paint[1]);

async function showPaints(wear) {
  if (!paints) {
    paints = await api.paints();
    if (!panel.hidden) render(list);
    return;
  }
  const none = document.createElement('button');
  none.type = 'button';
  none.className = 'textbtn textbtn--sm paints__none' + (wear.paint.length ? '' : ' is-active');
  none.textContent = t('Без краски');
  none.addEventListener('click', () => apply(() => api.updateArmWear(sel, { paint: [] })));
  const grid = document.createElement('div');
  grid.className = 'paints__grid';
  grid.append(...paints.map((p) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'swatch' + (p === paintOf(wear) ? ' is-active' : '');
    b.title = p.name;
    b.setAttribute('aria-label', p.name);
    b.style.setProperty('--c', p.red);
    b.style.setProperty('--c2', p.blu);
    b.addEventListener('click', () => apply(() => api.updateArmWear(sel, { paint: [p.red, p.blu] })));
    return b;
  }));
  swatches.replaceChildren(none, grid);
}

/** Экран выбора вещи на месте списка */
function pick(on) {
  picker.hidden = !on;
  rows.hidden = addBtn.hidden = on;
  props.hidden = on || !list[sel];
  $('arms-pick-back').hidden = !list.length;
  clearCovers(tiles);
  if (!on) { tiles.replaceChildren(); return; }
  query.value = '';
  showTiles();
  query.focus();
}

function showTiles() {
  clearCovers(tiles);
  const words = wordsOf(query.value);
  const found = catalog.items
    .map((it) => ({ it, typos: matchTypos(`${it.name} ${it.en}`.toLowerCase(), words) }))
    .filter((f) => f.typos >= 0).sort((a, b) => a.typos - b.typos);
  tiles.replaceChildren(...found.map(({ it }) => tile(it)));
  $('arms-note').textContent = found.length ? '' : t('Ничего не найдено');
  staggerIn(tiles.children);
}

function tile(it) {
  const b = document.createElement('button');
  b.type = 'button';
  b.className = 'cpanel__tile';
  b.title = it.name;
  const thumb = document.createElement('span');
  thumb.className = 'cpanel__thumb';
  if (it.icon) fillCover(thumb, { icon: it.icon, key: it.icon });
  const name = document.createElement('span');
  name.className = 'cpanel__tilename';
  name.textContent = it.name;
  b.append(thumb, name);
  b.addEventListener('click', () => { pick(false); add(it, it.styles[0]); });
  return b;
}

const add = (it, s) => apply(() => api.addArmWear(fieldsOf(it, s)), list.length);

query.addEventListener('input', showTiles);
button.addEventListener('click', () => setOpen(panel.hidden));
$('arms-close').addEventListener('click', () => setOpen(false));
addBtn.addEventListener('click', () => pick(true));
$('arms-pick-back').addEventListener('click', () => pick(false));
document.addEventListener('keydown', (e) => {
  if (e.key !== 'Escape' || panel.hidden || picker.hidden) return;
  e.stopPropagation();
  if (list.length) pick(false);
  else setOpen(false);
}, true);

/* Дорога со страницы шапок: та же вещь на руках её класса */

let hat = null;

/** Кнопка у шапки, которая закрывает руки. Пусто - не шапка или не закрывает */
export async function offerHat(item) {
  hat = null;
  hatButton.hidden = true;
  if (!item || item.type !== 'hat' || !item.key) return;
  const mine = { key: item.key, classes: [] };
  hat = mine;
  try { mine.classes = (await api.armWearClasses(item.key)).classes; } catch { return; }
  if (hat === mine) hatButton.hidden = !mine.classes.length;
}

hatButton.addEventListener('click', async (e) => {
  const { key, classes } = hat;
  const name = (c) => c[0].toUpperCase() + c.slice(1);
  const cls = classes.length > 1
    ? await contextMenu(e, classes.map((c) => ({ label: name(c), value: c }))) : classes[0];
  if (!cls) return;
  await openItem({ mode: `${cls}_hands`, key: 'hands', name: t('Руки'), cls: name(cls), type: 'hands' });
  if (panel.hidden) await setOpen(true);
  else await refresh();
  if (panel.hidden || !knows(cls)) return;
  const it = catalog.items.find((i) => i.key === key);
  if (it) { pick(false); await add(it, it.styles[0]); }
});
