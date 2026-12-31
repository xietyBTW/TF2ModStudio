/*
 * Одежда на руках от первого лица: панель на месте альбома
 *
 * Вещь берут из косметики, которая закрывает руки открытого класса, меняют ей
 * стиль и краску. Одевает руки Python, страница показывает готовую модель.
 * Список возвращает и Ctrl+Z: при каждом новом состоянии предмета он
 * перечитывается. В том же списке лежат отметки «без одежды» и «без перчаток» и
 * рисунок на коже: строк у них нет, их ставят кнопки сверху и меню кожи
 * (arm-skin.js), которое стоит в кадре, пока панель открыта
 */

import * as api from './api.js';
import { t } from './i18n.js';
import { hush, say, sayError } from './stage.js';
import { modeControls } from './controls.js';
import { closeParts } from './parts.js';
import { staggerIn } from './motion.js';
import { clearCovers, dropCovers, fillCover } from './catalog-cover.js';
import { contextMenu } from './menu.js';
import { matchTypos, wordsOf } from './typo-search.js';
import { act, panelRow } from './panel-row.js';
import { showHalves } from './layout.js';
import { CLEAN, bindSkin, closeSkin, openSkin, renewSkin, showSkin } from './arm-skin.js';
import { loadPaints, paintCans, paintOf, paintsNow } from './paint-cans.js';
import { applyView } from './preview.js';
import { reloadSceneIfFp } from './preview-scenes.js';
import { press } from './util.js';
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
const bare = $('arms-bare');

const SKIN = 'bare:skin';

let all = [];
let list = [];          // вещи из `all`, `at` - место там
let sel = 0;
let catalog = { cls: '', lang: '', items: [] };
let busy = false;
let look = '';           // свой вид кожи у класса, имя кнопки
let naked = false;       // на руках видно голую кожу
let cls = '';
let team = '';

const itemOf = (wear) => catalog.items.find((it) => it.key === wear.key);
const styleOf = (wear) => (itemOf(wear)?.styles || [])
  .find((s) => s.model === wear.model && s.row === wear.row);

/** «Одежда» - только у рук класса, когда они в кадре */
export function showArmsButton(st) {
  const can = Boolean(modeControls.arm_wear && st.team);
  team = st.team;
  button.hidden = !can;
  if (!can) setOpen(false);
  else if (!panel.hidden) refresh();
}

async function refresh() {
  const res = await api.armWearList();
  if (panel.hidden) return;
  offer(res);
  if (JSON.stringify(res.items) !== JSON.stringify(all)) render(res.items);
  else renewSkin(team);
  if (!knows(res.tf2_class)) await showCatalog(res.tf2_class);
}

async function setOpen(on) {
  if (on === !panel.hidden) return;
  if (on) { closeParts(); showHalves(); }
  panel.hidden = !on;
  panel.parentElement.classList.toggle('is-charms', on);
  button.classList.toggle('is-active', on);
  if (!on) { placeMenu(); pick(false); return; }
  const res = await api.armWearList();
  if (panel.hidden) return;
  offer(res);
  render(res.items);
  placeMenu();
  staggerIn([...rows.children, addBtn]);
  await showCatalog(res.tf2_class);
}

/** Меню кожи уходит вместе с панелью и уступает кадр частям и подгонке */
function placeMenu() {
  if (panel.hidden || !$('partsbar').hidden || !$('fitpanel').hidden) closeSkin().then((view) => reload(view, true));
  else openSkin();
}

/** Что у рук класса снимается и какая бывает кожа */
function offer(res) {
  bare.hidden = !res.bare.length;
  for (const b of bare.children) b.hidden = !res.bare.includes(b.dataset.v);
  ({ look, naked } = res);
  cls = res.tf2_class;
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
  render(all);
  if (list.length) $('arms-note').textContent = '';
  else pick(true);
}

/** Одна правка за раз: второй щелчок по «Снять» пришёлся бы уже по соседу */
async function apply(send, at = null, quiet = false) {
  if (busy) return;
  busy = true;
  try {
    const res = await send();
    if (res.error) throw new Error(res.error);
    if (at !== null) sel = at;
    offer(res);
    render(res.items);
    await reload(res.view, quiet);
  } catch (e) {
    sayError(t(String(e.message || e)));
  } finally { busy = false; }
}

/** Руки собираются заново. `quiet` - одежда на них та же, и говорить не о чем */
async function reload(view, quiet = false) {
  if (!view) return;
  if (quiet) hush(true); else say(t('Одеваю руки…'));
  applyView(view);
  await reloadSceneIfFp();
}

const isBare = (wear) => wear.model.startsWith('bare:');

function render(items) {
  all = items;
  list = items.map((wear, at) => ({ ...wear, at })).filter((wear) => !isBare(wear));
  for (const b of bare.children) press(b, all.some((wear) => wear.model === b.dataset.v));
  showSkin(naked ? all.find((wear) => wear.model === SKIN) || CLEAN : null, look, team);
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
  const paint = paintOf(wear.paint);
  return panelRow({
    thumb, name: itemOf(wear)?.name || wear.name, off: !wear.visible, chosen: i === sel,
    note: [wear.style, paint && paint.name].filter(Boolean).join(' · '),
    acts: [
      act(wear.visible ? 'eye' : 'off', wear.visible ? t('Скрыть: в мод не попадёт') : t('Показать вещь'),
        () => apply(() => api.updateArmWear(wear.at, { visible: !wear.visible }))),
      act('drop', t('Снять вещь'), () => remove(i))],
    choose: () => { sel = i; render(all); },
    drop: () => remove(i),
  });
}

function remove(i) {
  apply(() => api.removeArmWear(list[i].at), i < sel ? sel - 1 : sel);
}

const fieldsOf = (it, s) => ({
  key: it.key, name: it.name, icon: it.icon, style: s.name, model: s.model, row: s.row, visible: true,
});

style.addEventListener('change', () => {
  const wear = list[sel];
  const s = itemOf(wear)?.styles[Number(style.value)];
  if (s) apply(() => api.updateArmWear(wear.at, { style: s.name, model: s.model, row: s.row, ...(s.paint ? {} : { paint: [] }) }));
});

async function showPaints(wear) {
  if (!paintsNow().length) {
    await loadPaints();
    if (!panel.hidden) render(all);
    return;
  }
  swatches.replaceChildren(...paintCans(paintOf(wear.paint),
    (p) => apply(() => api.updateArmWear(wear.at, { paint: p ? [p.red, p.blu] : [] }))));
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

/** Вещь, которая уже на руках, только выбирается в списке */
async function add(it, s) {
  const at = list.findIndex((wear) => wear.key === it.key);
  if (at < 0) { await apply(() => api.addArmWear(fieldsOf(it, s)), list.length); return; }
  sel = at;
  render(all);
}

bare.addEventListener('click', (e) => {
  const model = e.target.closest('.tag')?.dataset.v;
  if (!model) return;
  const at = all.findIndex((wear) => wear.model === model);
  apply(() => (at < 0 ? api.addArmWear({ model, name: t('Кожа рук') }) : api.removeArmWear(at)));
});

/** Вещь ещё одевается, и номер отметки может съехать */
async function idle() {
  while (busy) await new Promise((done) => { setTimeout(done, 50); });
}

bindSkin(async (fields, late) => {
  await idle();
  const at = all.findIndex((wear) => wear.model === SKIN);
  await apply(() => (at < 0 ? api.addArmWear({ model: SKIN, name: t('Кожа рук'), ...fields }, late)
    : api.updateArmWear(at, fields, late)), null, true);
}, async () => {
  await idle();
  await apply(api.armSkinReady, null, true);
});
for (const ev of ['fit:changed', 'parts:changed']) document.addEventListener(ev, placeMenu);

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
