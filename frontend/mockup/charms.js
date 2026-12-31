/*
 * Брелки на оружии: панель на месте альбома и связь с вьювером
 *
 * Rig считает Python (charms_editor), вьювер его только показывает и качает.
 * Точку крепления выбирают щелчком по модели, а пока выбирают, за курсором
 * едет призрак брелка. Список панели приходит из ответов на правку и из
 * события charms_scene: так его возвращает и Ctrl+Z
 *
 * Положение подвески правят в кадре: гизмо и кнопки у его левого края.
 * Экран выбора подвески - charms-pick.js, её картинки - charms-textures.js
 */

import * as api from './api.js';
import { t } from './i18n.js';
import { sayError, withViewer } from './stage.js';
import { modeControls } from './controls.js';
import { showHalves, work } from './layout.js';
import { closeParts } from './parts.js';
import { hintParts } from './parts-state.js';
import { staggerIn, still } from './motion.js';
import { dropCovers } from './catalog-cover.js';
import { PENDANTS, thumb, openPicker, closePicker, pickerOpen } from './charms-pick.js';
import { showTextures } from './charms-textures.js';
import { applyView } from './preview.js';
import { act, panelRow } from './panel-row.js';
import { typing } from './util.js';
import { loadPaints, paintCans, paintOf, paintsNow } from './paint-cans.js';

const $ = (id) => document.getElementById(id);
const panel = $('charmspanel');
const button = $('charms');
const addBtn = $('charms-add');
const props = $('charms-props');
const rows = $('charms-rows');
const dock = $('charmtools');

//: Юнит Source в масштабе персонажей - 1,905 см (developer.valvesoftware.com, Dimensions)
const CM = 1.905;
export const HANGERS = { chain: 'Цепочка', cord: 'Шнурок', ring: 'Кольцо', none: 'Без подвеса' };
const cm = (v) => t('{} см').replace('{}', (v * CM).toFixed(1));
const percent = (v) => String(Math.round(v * 100));
//: Как показывать число ручки
const SHOW = { length: cm, size: cm, weight: percent, liveliness: percent, settle: percent, detail: String };
//: Качание одной кнопкой. Подобрано прогоном анимаций ножа и обреза и бегом
//: игрока: после удара цепь замирает сразу, через 0,2-0,35 и через 1-1,5 с,
//: а при резком развороте на бегу отлетает на 30, 55 и 90 градусов
const SWING = {
  calm: { weight: 0.8, liveliness: 0.4, settle: 0.9, swing: 0.2 },
  normal: { weight: 0.9, liveliness: 0.6, settle: 0.5, swing: 0.5 },
  live: { weight: 0.9, liveliness: 0.8, settle: 0.25, swing: 0.8 },
};
const TOOLS = { KeyG: 'translate', KeyR: 'rotate', KeyS: 'scale' };

let list = [];
let sel = 0;
let picking = null;          // null, 'add' или 'move'
let raw = null;              // последний собранный Rig, с подсказками проверки
let scene = null;            // он же с картинками показанной команды
let blue = false;            // в кадре синяя команда
let cards = {};              // {карточка: [номер брелка, название]}
let pictures = {};           // {карточка: своя картинка показанной команды}
let uploaded = [];           // карточки, у которых есть что снять
let chosen = {};             // поля подвески для нового брелка
let tool = 'translate';      // инструмент гизмо на подвеске
let near = false;            // камера стоит у брелка
let running = false;         // в кадре «бегут»
let flyTo = null;            // приблизить этот брелок, когда приедет его сцена

/** Брелки из события - во вьювер и в панель. Пусто - брелков нет */
export function showCharms(ev) {
  raw = ev.scene || null;
  dress();
  document.dispatchEvent(new Event('charms:changed'));
  if (Array.isArray(ev.charms)) render(ev.charms);
  if (flyTo !== null && partOf(flyTo)) { const i = flyTo; flyTo = null; focusOn(i); }
}

/** Rig во вьювер, подвески - в цветах показанной команды */
function dress() {
  scene = withTextures(raw);
  withViewer((w) => w.setCharms && w.setCharms(scene));
}

/** Есть ли брелок, который у синих другой: тогда и у нейтрального оружия
 *  нужны кнопки команд */
export const charmsHaveTeams = () => Object.values((raw || {}).materials || {}).some((m) => m.blue);

/** Щелчки и броски по кадру: точка крепления, выбор брелка, картинка */
export function bindCharmsViewer(w) {
  near = false;
  if (w.runCharms) w.runCharms(running);
  // Гизмо отпустили: подвеска встаёт туда же и в сборке
  w.onCharmPendant = (index, fields) => apply(api.updateCharm(index, fields));
  w.onCharmPoint = (point) => {
    const mode = picking;
    setPicking(null);
    if (mode === 'move' && list[sel]) {
      flyTo = sel;
      apply(api.updateCharm(sel, { anchor: point }));
      return;
    }
    flyTo = list.length;
    apply(api.addCharm(point, newFields()), (n) => n - 1);
  };
  w.onCharmSelect = (index) => { if (index !== sel) select(index); };
  w.onCharmTexture = texture;
  w.onCharmKey = onKey;
}

/** «Брелки» - только у оружия в руках, когда модель в кадре */
export function showCharmsButton(st) {
  showLooks(st);
  const can = Boolean(modeControls.charms && st.can_split && st.can_bake_festive);
  button.hidden = !can;
  if (!can) setOpen(false);
}

/** Команда и свои картинки карточек: на брелок в кадре и в панель */
function showLooks(st) {
  const next = [st.team ? st.team.toUpperCase() === 'BLU' : blue, st.charm_cards || {}, st.charm_textures || {},
    (st.uploaded_cards || []).filter((c) => c in (st.charm_cards || {}))];
  if (JSON.stringify(next) === JSON.stringify([blue, cards, pictures, uploaded])) return;
  [blue, cards, pictures, uploaded] = next;
  if (!raw || !raw.materials) return;
  scene = withTextures(raw);
  withViewer((w) => w.setCharmLooks && w.setCharmLooks(scene.materials));
  if (!panel.hidden) render(list);
}

/** Новый брелок - как выбранный (подвес, цвета, физика), подвеска - выбранная на экране */
function newFields() {
  const { anchor, ...like } = list[sel] || SWING.normal;
  return { ...like, ...chosen, visible: true };
}

function setPicking(mode) {
  picking = mode;
  ghostSeq++;
  addBtn.classList.toggle('is-active', mode === 'add');
  addBtn.querySelector('span').textContent = t(mode === 'add'
    ? 'Щёлкните по модели, где повесить' : 'Добавить брелок');
  $('charms-move').classList.toggle('is-active', mode === 'move');
  hintParts(mode ? t(mode === 'move'
    ? 'Щёлкните по модели, куда переставить брелок. Esc - отмена'
    : 'Щёлкните по модели, чтобы повесить брелок. Esc - отмена') : '');
  // Точку ставят на обычной модели: в руках она движется
  if (mode && work.dataset.scene && work.dataset.scene !== 'item') {
    document.querySelector('.mattab[data-scene="item"]')?.click();
  }
  if (mode) focusOn(-1);
  withViewer((w) => w.setCharmPick && w.setCharmPick(Boolean(mode)));
  syncGizmo();
  if (mode) ghost(mode === 'move' ? { ...list[sel] } : newFields());
}

function cancelPicking() {
  setPicking(null);
  offerPick();
}

/** Брелков нет - показывать в списке нечего, сразу выбор подвески */
function offerPick() {
  if (!panel.hidden && !list.length && !picking && !pickerOpen()) pick('add');
}

/** Гизмо и кнопки кадра - пока открыта панель и точку не выбирают */
function syncGizmo() {
  const c = !panel.hidden && !pickerOpen() ? list[sel] : null;
  const on = Boolean(c && !picking && c.visible);
  withViewer((w) => w.setCharmEdit && w.setCharmEdit(on ? sel : -1, tool));
  dock.hidden = !c;
  dock.querySelectorAll('[data-tool]').forEach((b) => {
    b.hidden = !on;
    b.classList.toggle('is-active', b.dataset.tool === tool);
  });
  $('charms-reset').hidden = !on || isPlain(c);
  $('charms-shake').hidden = $('charms-run').hidden = !on;
  if (!on) run(false);
}

/** Пробежка: на бегу игра качает брелок сильнее, чем любая анимация */
function run(on) {
  if (on === running) return;
  running = on;
  $('charms-run').classList.toggle('is-active', on);
  $('charms-run').setAttribute('aria-pressed', String(on));
  withViewer((w) => w.runCharms && w.runCharms(on));
}

/** Подвеска ровно под подвесом: сбрасывать нечего */
const isPlain = (c) => !(c.offset || []).some(Boolean) && (c.rot || [0, 0, 0, 1])[3] === 1;

/** Камера к брелку, -1 - назад к оружию целиком */
function focusOn(i) {
  if (i < 0 && !near) return;
  near = i >= 0;
  withViewer((w) => w.focusCharm && w.focusCharm(i));
}

/** Призрак под курсором - тот же брелок, что повиснет. Ответ старого
 *  выбора точки новому не мешает: номер запроса */
let ghostSeq = 0;
async function ghost(fields) {
  const seq = ++ghostSeq;
  let res;
  try { res = await api.charmGhost(fields); } catch { return; }
  if (seq !== ghostSeq || !picking || !res) return;
  if (res.error) { sayError(t(res.error)); cancelPicking(); return; }
  withViewer((w) => w.setCharmGhost && w.setCharmGhost(withTextures(res.scene)));
}

/** Картинки карточек - адресами для вьювера */
function withTextures(sc) {
  if (!sc || !sc.materials) return sc;
  const materials = Object.entries(sc.materials).map(([name, m]) => {
    const file = pictures[name] || (blue && m.blue) || m.texture;
    return [name, file ? { ...m, texture: api.fileUrl(file) } : m];
  });
  return { ...sc, materials: Object.fromEntries(materials) };
}

function setOpen(on) {
  const open = Boolean(on);
  if (open === !panel.hidden) return;
  if (open) {
    if (!$('fitpanel').hidden) $('fit-done').click();
    if (!$('warpaintpanel').hidden) $('warpaintpanel').querySelector('.wpanel__close').click();
    closeParts();
    showHalves();
  }
  panel.hidden = !open;
  panel.parentElement.classList.toggle('is-charms', open);
  button.classList.toggle('is-active', open);
  if (!open) { setPicking(null); pick(null); focusOn(-1); return; }
  render(list, true);
  staggerIn([...rows.children, addBtn]);
}

/** Ответ правки - в панель; `at` выбирает брелок по длине нового списка */
async function apply(request, at = null) {
  try {
    const res = await request;
    if (res && res.error) { flyTo = null; sayError(t(res.error)); offerPick(); return; }
    if (at) sel = at(res.charms.length);
    render(res.charms, Boolean(at));
  } catch (e) {
    flyTo = null;
    sayError(String(e.message || e));
    offerPick();
  }
}

function select(i) {
  sel = i;
  render(list, true);
  focusOn(i);
}

function render(charms, fresh = false) {
  const was = list[sel];
  // Брелки вернула отмена или другой предмет: выбор открывали под пустой список
  const filled = !list.length && charms.length;
  list = charms;
  if (filled && pickerOpen()) pick(null);
  sel = Math.min(Math.max(sel, 0), Math.max(list.length - 1, 0));
  dropCovers(rows);
  rows.replaceChildren(...list.map(row));
  const c = list[sel];
  props.hidden = !c || pickerOpen();
  syncGizmo();
  if (!c) { offerPick(); return; }
  if ((fresh || !was) && !still()) {
    props.classList.remove('is-new');
    void props.offsetWidth;
    props.classList.add('is-new');
  }
  const model = c.pendant === 'model';
  const looks = Object.fromEntries(Object.entries((scene || {}).materials || {})
    .filter(([card]) => cards[card] && cards[card][0] === sel));
  const pendant = ((partOf(sel) || {}).meshes || []).map((m) => m.material);
  // Цветом красится то, у чего нет картинки
  const plain = (card) => looks[card] && looks[card].finish !== 'model' && !uploaded.includes(card);
  const kinds = [model ? 'model' : '', pendant.some(plain) ? 'color' : '', c.hanger === 'none' ? '' : 'hanger',
    Object.keys(looks).some((card) => !pendant.includes(card) && plain(card)) ? 'hangercolor' : '',
    pendant.some((card) => (looks[card] || {}).paintable) ? 'paint' : ''];
  props.querySelectorAll('[data-for]').forEach((el) => { el.hidden = !kinds.includes(el.dataset.for); });
  props.querySelectorAll('[data-field]').forEach((el) => {
    const v = c[el.dataset.field];
    if (el.classList.contains('cpanel__seg')) { mark(el, v); return; }
    if (document.activeElement !== el) el.value = v;
    showValue(el);
  });
  mark($('charms-swing'), Object.keys(SWING).find((k) => sameSwing(c, SWING[k])));
  if (kinds.includes('paint')) showPaints(c);
  showTextures(looks, uploaded, texture);
  showNotes();
}

async function showPaints(c) {
  if (!paintsNow().length) {
    await loadPaints();
    if (!panel.hidden) render(list);
    return;
  }
  $('charms-paints').replaceChildren(...paintCans(paintOf(c.paint),
    (p) => update({ paint: p ? [p.red, p.blu] : [] })));
}

const mark = (seg, v) => seg.querySelectorAll('.tag')
  .forEach((b) => b.classList.toggle('is-active', b.dataset.v === v));
const sameSwing = (c, s) => Object.entries(s).every(([k, v]) =>
  Math.abs((c[k] ?? 0.5) - v) < 0.005);
const partOf = (i) => ((scene && scene.parts) || []).find((p) => p.charm === i);

/** Что проверка нашла у выбранного брелка и сколько всего костей */
function showNotes() {
  const clip = ((scene || {}).clips || {})[sel];
  const s = (scene || {}).stats;
  const over = s && (s.bones > s.maxBones || s.materials > s.maxMaterials);
  const bare = list[sel].hanger === 'none';
  let note = '';
  if (over) note = 'Модель не соберётся: слишком много костей или материалов';
  else if (clip === 'rest' && bare) note = 'Брелок уходит в оружие. Уменьшите его или сдвиньте в кадре';
  else if (clip === 'rest') note = 'Брелок уходит в оружие. Удлините подвес или переставьте точку';
  else if (clip === 'moves') note = 'В анимациях брелок часто задевает оружие';
  $('charms-note').textContent = note && t(note);
  $('charms-note').hidden = !note;
  $('charms-slow').hidden = bare || !(partOf(sel) || {}).slowed;
  $('charms-stats').textContent = s ? t('Кости {} из {}, материалы {} из {}')
    .replace('{}', s.bones).replace('{}', s.maxBones)
    .replace('{}', s.materials).replace('{}', s.maxMaterials) : '';
}

function row(c, i) {
  return panelRow({
    thumb: thumb(c), name: pendantName(c), note: hangerName(c), off: !c.visible, chosen: i === sel,
    acts: [
      act('change', t('Сменить подвеску'), () => { sel = i; render(list); pick('replace'); }),
      act('copy', t('Ещё один такой же'), () => duplicate(i)),
      act(c.visible ? 'eye' : 'off', c.visible ? t('Скрыть: в мод не попадёт') : t('Показать брелок'),
        () => apply(api.updateCharm(i, { visible: !c.visible }))),
      act('drop', t('Снять брелок'), () => remove(i))],
    choose: () => {
      if (sel !== i) select(i);
      else focusOn(near ? -1 : i);
    },
    drop: () => remove(i),
  });
}

const pendantName = (c) => (c.pendant === 'model'
  ? (c.model_name || t('Своя модель')) : t(PENDANTS[c.pendant] || c.pendant));
const hangerName = (c) => (c.hanger === 'none' ? t(HANGERS.none)
  : `${t(HANGERS[c.hanger] || c.hanger)} · ${cm(c.length)}`);

function remove(i) {
  if (i < sel) sel -= 1;
  focusOn(-1);
  apply(api.removeCharm(i));
}

/** Копия ставится щелчком, как новый: в той же точке её было бы не видно */
function duplicate(i) {
  sel = i;
  render(list);
  const { anchor, ...same } = list[i];
  chosen = same;
  setPicking('add');
}

/** Файл картинки - на карточку брелка, null - вернуть родную */
async function texture(card, file) {
  try {
    const res = await api.setTexture(card, file ? await api.upload(file) : null);
    if (res.error) sayError(res.error); else applyView(res);
  } catch (e) { sayError(String(e.message || e)); }
}

function showValue(el) {
  const out = el.nextElementSibling;
  const show = SHOW[el.dataset.field];
  if (out && out.tagName === 'OUTPUT' && show) out.textContent = show(Number(el.value));
}

/* Пока ползунок тянут, брелок пересобирается без записи в работу. Запрос в
   пути один, за ним - только последнее положение */
const live = { seq: 0, next: null, busy: false };

function update(fields) {
  live.seq++;
  live.next = null;
  if (list[sel]) apply(api.updateCharm(sel, fields));
}

async function preview(fields) {
  live.next = fields;
  if (live.busy) return;
  live.busy = true;
  try {
    while (live.next && list[sel]) {
      const { seq, next } = live;
      live.next = null;
      const res = await api.charmPreview(sel, next);
      if (seq !== live.seq || !res.scene.bones) continue;
      withViewer((w) => w.setCharms && w.setCharms(withTextures(res.scene)));
    }
  } catch { /* отпустят ползунок - придёт обычная правка со своей ошибкой */ } finally { live.busy = false; }
}

const valueOf = (el) => (el.type === 'range' ? Number(el.value) : el.value);
props.querySelectorAll('[data-field]').forEach((el) => {
  if (el.classList.contains('cpanel__seg')) {
    el.addEventListener('click', (e) => {
      const b = e.target.closest('.tag');
      if (b && !b.classList.contains('is-active')) update({ [el.dataset.field]: b.dataset.v });
    });
    return;
  }
  el.addEventListener('input', () => { showValue(el); preview({ [el.dataset.field]: valueOf(el) }); });
  el.addEventListener('change', () => update({ [el.dataset.field]: valueOf(el) }));
});
$('charms-swing').addEventListener('click', (e) => {
  const b = e.target.closest('.tag');
  if (b && !b.classList.contains('is-active')) update(SWING[b.dataset.v]);
});

button.addEventListener('click', () => setOpen(panel.hidden));
$('charms-close').addEventListener('click', () => setOpen(false));
addBtn.addEventListener('click', () => {
  if (picking === 'add') cancelPicking();
  else pick('add');
});
dock.addEventListener('click', (e) => {
  const b = e.target.closest('[data-tool]');
  if (b) { tool = b.dataset.tool; syncGizmo(); }
});
$('charms-reset').addEventListener('click', () => update({ offset: [0, 0, 0], rot: [0, 0, 0, 1] }));
$('charms-move').addEventListener('click', () => setPicking(picking === 'move' ? null : 'move'));
$('charms-shake').addEventListener('click', () => withViewer((w) => w.shakeCharm && w.shakeCharm(sel)));
$('charms-run').addEventListener('click', () => run(!running));
$('charms-pick-back').addEventListener('click', () => pick(null));

/** Клавиши панели: Esc отменяет выбор, G/R/S - инструмент. true - нажатие наше.
 *  Из кадра их пересылает вьювер */
function onKey(code) {
  if (panel.hidden) return false;
  if (code === 'Escape' && picking) { cancelPicking(); return true; }
  if (code === 'Escape' && pickerOpen()) { if (list.length) pick(null); else setOpen(false); return true; }
  if (!TOOLS[code] || dock.hidden || picking) return false;
  tool = TOOLS[code];
  syncGizmo();
  return true;
}
document.addEventListener('keydown', (e) => {
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  if (typing(e.target) && e.code !== 'Escape') return;
  if (onKey(e.code)) { e.preventDefault(); e.stopPropagation(); }
}, true);
// Части и подгонка ловят мышь в кадре по-своему: открылись они - выбор точки гаснет
for (const ev of ['fit:changed', 'parts:changed']) {
  document.addEventListener(ev, () => {
    if (!$('fitpanel').hidden || !$('partspaint').hidden) setPicking(null);
  });
}

/** Экран выбора подвески: 'add' - новому брелку, 'replace' - выбранному, null - закрыть */
function pick(for_) {
  if (for_) {
    setPicking(null);
    openPicker((fields) => {
      pick(null);
      if (for_ === 'replace') { if (list[sel]) replacePendant(sel, fields); return; }
      chosen = fields;
      setPicking('add');
    });
  } else closePicker();
  rows.hidden = addBtn.hidden = Boolean(for_);
  // Без брелков возвращаться некуда
  $('charms-pick-back').hidden = !list.length;
  props.hidden = Boolean(for_) || !list[sel];
  syncGizmo();
}

/** Модель, которая не читается, не должна молча стать кубиком: сперва проверка */
async function replacePendant(i, fields) {
  const was = list[i];
  if (fields.pendant === 'model') {
    let res;
    try { res = await api.charmGhost({ ...was, ...fields }); } catch (e) { sayError(String(e.message || e)); return; }
    if (res && res.error) { sayError(t(res.error)); return; }
  }
  // Пока проверяли, список могли поменять: правим тот же брелок, если он ещё есть
  const at = list.indexOf(was) >= 0 ? list.indexOf(was)
    : list.findIndex((c) => JSON.stringify(c) === JSON.stringify(was));
  if (at < 0) return;
  flyTo = at;
  apply(api.updateCharm(at, fields));
}
