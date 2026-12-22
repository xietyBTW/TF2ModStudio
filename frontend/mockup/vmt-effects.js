/*
 * Вкладка «Эффекты» редактора VMT: список готовых эффектов и их настройки
 *
 * Строка - эффект. Настройки раскрываются под строкой, и только блеску
 * (`page`) нужно всё окно: там проигрывается узор. Текст собирает Python,
 * ставит vmt.js: сюда он отдаёт `act`, а мы ему - выбор {put}, {drop} или {text}
 */

import * as api from './api.js';
import { t } from './i18n.js';
import { ask } from './ask.js';
import { flash, still } from './motion.js';
import { node, buildField, fieldVisible } from './effect-fields.js';
import { createSheenForm } from './sheen-form.js';

const box = document.getElementById('vmt-fx');
const EASE = { duration: 220, easing: 'cubic-bezier(.2, .7, .2, 1)' };

//: Показ окна: {data, applied, getText, game, act}
let ctx = null;
let list = null;
//: Строки списка: ключ эффекта -> {el, head, sync}
let rows = new Map();
//: Открытая форма: {item, el, dirty, dispose, sync}
let form = null;
//: Идёт сохранение: второй щелчок посчитал бы эффект из прежнего текста
let busy = false;

/** Показывает список, `open` - сразу настройки этого эффекта */
export function showEffects(next, open = '') {
  ctx = next;
  dropForm();
  rows = new Map();
  list = node('div', { className: 'fxlist' }, ...ctx.data.groups.map((g) => (
    node('section', {}, node('h3', { className: 'label fxlist__title', textContent: g.name }),
         ...g.items.map(buildRow)))));
  box.replaceChildren(list);
  const item = open && ctx.data.groups.flatMap((g) => g.items).find((it) => it.key === open);
  if (item) openForm(item);
}

/** Материал изменился: какие эффекты стоят теперь */
export function setApplied(applied) {
  if (!ctx) return;
  const was = ctx.applied;
  ctx.applied = new Set(applied);
  form?.sync();
  for (const [key, row] of rows) {
    row.sync();
    if (was.has(key) !== ctx.applied.has(key)) flash(row.head);
  }
}

export const formOpen = () => Boolean(form);
/** Настройки в форме меняли, но не применили */
export const formDirty = () => Boolean(form?.dirty);

/** Закрывает настройки. False - человек решил их не терять */
export async function leaveForm() {
  if (formDirty() && !await ask({
    title: 'Настройки эффекта не применены',
    text: 'Закрыть и потерять их?',
    ok: 'Закрыть',
  })) return false;
  hideForm();
  return true;
}

function hideForm() {
  if (!form) return;
  const { item, el } = form;
  const row = rows.get(item.key);
  dropForm();
  if (item.page) {
    box.replaceChildren(list);
    slide(-1);
  } else {
    glide(row.el, () => el.remove());
  }
  row.sync();
  row.head.focus({ preventScroll: true });
}

/** Окно закрылось: проигрыватель не должен работать дальше */
export function dropForm() {
  form?.dispose();
  form = null;
}

/** Содержимое въезжает с той стороны, куда ушли: форма справа, список слева */
function slide(from) {
  box.scrollTop = 0;
  if (still()) return;
  box.firstElementChild?.animate(
    [{ opacity: 0, transform: `translateX(${from * 24}px)` }, { opacity: 1, transform: 'none' }], EASE);
}

/** Строка раскрывается и складывается, а не прыгает */
function glide(el, change) {
  const from = el.offsetHeight;
  change();
  if (still()) return;
  el.animate([{ height: `${from}px`, overflow: 'clip' },
              { height: `${el.offsetHeight}px`, overflow: 'clip' }], EASE);
}

async function act(choice) {
  if (busy) return false;
  busy = true;
  box.classList.add('is-busy');
  try {
    return await ctx.act(choice);
  } finally {
    busy = false;
    box.classList.remove('is-busy');
  }
}

function buildRow(it) {
  const tuned = it.fields.length > 0;
  const does = node('span', { className: 'fxrow__act' });
  const head = node('button', { type: 'button', className: 'fxrow__head' },
    node('i', { className: 'fxrow__dot' }),
    node('span', { className: 'fxrow__name', textContent: it.label }),
    node('span', { className: 'fxrow__hint', textContent: it.hint }), does);
  const el = node('div', { className: 'fxrow' }, head);
  const sync = () => {
    const on = ctx.applied.has(it.key);
    const open = form?.item === it;
    el.classList.toggle('is-on', on);
    head.title = on ? t('Стоит на материале') : '';
    if (!tuned) {
      does.textContent = on ? t('Убрать') : t('Добавить');
      head.setAttribute('aria-pressed', on);
      return;
    }
    does.textContent = it.page ? t('Открыть') : open ? t('Свернуть') : t('Настройки');
    if (!it.page) head.setAttribute('aria-expanded', open);
  };
  head.addEventListener('click', () => {
    if (!tuned) act(ctx.applied.has(it.key) ? { drop: it.key } : { put: it.key });
    else if (form?.item === it) leaveForm();
    else openForm(it);
  });
  rows.set(it.key, { el, head, sync });
  sync();
  return el;
}

/** Настройки эффекта: поля по описанию из Python, значения - из материала */
async function openForm(item) {
  if (!await leaveForm()) return;
  const shown = ctx;
  let values = {};
  try {
    values = (await api.vmtEffectValues(item.key, ctx.getText())).values || {};
  } catch { /* не прочиталось - умолчания формы */ }
  if (ctx !== shown || form) return;         // пока ждали, открыли другое
  for (const f of item.fields) if (!(f.key in values)) values[f.key] = f.default;

  const say = node('p', { className: 'fxform__say', hidden: true });
  const apply = node('button', { type: 'button', className: 'btn--primary fxform__apply' });
  const off = node('button', { type: 'button', className: 'textbtn', textContent: t('Убрать эффект') });
  const mine = { item, dirty: false, dispose: () => {}, sync: () => {
    off.hidden = !ctx.applied.has(item.key);
    const done = !off.hidden && !mine.dirty;
    apply.textContent = done ? t('Применено') : t('Применить');
    apply.classList.toggle('is-done', done);
  } };
  const touched = () => { mine.dirty = true; mine.sync(); };

  let body;
  if (item.page) {
    const sheen = createSheenForm(item.fields, values, touched);
    mine.dispose = sheen.dispose;
    body = sheen.box;
  } else {
    body = plainBody(item, values, touched);
  }
  const notes = [item.note, item.replace
    && t('Заменит весь материал. Вернуть игровой - «Как в игре».')].filter(Boolean);

  apply.addEventListener('click', async () => {
    const sent = JSON.stringify(values);
    let res;
    try {
      res = await api.vmtApplyEffect(item.key, values, ctx.getText(), ctx.game);
    } catch (err) {
      res = { error: err.message };
    }
    if (form !== mine) return;
    say.textContent = res.error || '';
    say.hidden = !res.error;
    if (res.error || !await act({ text: res.text })) return;
    // Пока сохранялось, настройки могли поменять снова
    mine.dirty = JSON.stringify(values) !== sent;
    mine.sync();
  });
  off.addEventListener('click', async () => {
    if (await act({ drop: item.key })) hideForm();
  });

  mine.el = node('div', { className: `fxform${item.page ? ' fxform--page' : ''}` }, body, say,
    node('div', { className: 'fxform__acts' },
         node('p', { className: 'fxform__note', textContent: notes.join(' ') }), off, apply));
  form = mine;
  mine.sync();
  const row = rows.get(item.key);
  row.sync();
  if (item.page) {
    const back = node('button', { type: 'button', className: 'textbtn', textContent: t('← Назад') });
    back.addEventListener('click', leaveForm);
    mine.el.prepend(node('div', { className: 'fxform__head' }, back,
      node('p', { className: 'fxform__title', textContent: item.label })));
    box.replaceChildren(mine.el);
    slide(1);
  } else {
    glide(row.el, () => {
      row.el.append(mine.el);
      row.el.scrollIntoView({ block: 'nearest' });
    });
  }
}

function plainBody(item, values, touched) {
  const fields = item.fields.map((f) => [f, buildField(f, values, () => { sync(); touched(); })]);
  const sync = () => fields.forEach(([f, row]) => { row.hidden = !fieldVisible(f, values); });
  sync();
  return node('div', { className: 'fxform__fields' }, ...fields.map(([, row]) => row));
}
