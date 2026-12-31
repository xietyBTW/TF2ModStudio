/*
 * Редактор VMT: текст материала с подсветкой и подсказками по параметрам
 *
 * Открывается сохранённая правка, иначе - оригинал из игры. Синтаксис
 * проверяет Python при сохранении: сломанный VMT в игре даёт невидимый
 * материал, и ловить это лучше до сборки.
 *
 * Вкладка «Эффекты» (vmt-effects.js) правит тот же текст: применённый эффект
 * ложится в него и сразу сохраняется, если в тексте нет своих правок.
 */

import * as api from './api.js';
import { escapeHtml } from './util.js';
import { say, sayError } from './stage.js';
import { ask } from './ask.js';
import { dropForm, formDirty, formOpen, leaveForm, setApplied, showEffects } from './vmt-effects.js';
import { restoreBadges } from './controls.js';
import { refreshSheen } from './sheen-model.js';
import { staggerIn, still } from './motion.js';
import { currentMaterial, allMaterials } from './album.js';
import { charmTitle } from './preview-frames.js';
import { t } from './i18n.js';

// Редактор VMT
// Открывается сохранённая правка, иначе - оригинал из игры. Проверку
// синтаксиса делает Python при сохранении: сломанный VMT в игре даёт
// невидимый материал, и ловить это лучше до сборки

const vmtDlg = document.getElementById('vmtdlg');
const vmtText = document.getElementById('vmt-text');
const vmtHl = document.getElementById('vmt-hl');
const vmtStatus = document.getElementById('vmt-status');
//: `custom` - стоит ли своя правка: от неё зависит и строка состояния, и
//: кнопка «Как в игре». `all` - материалы, куда уходит правка без
//: шестерёнки (null - правка только этого материала)
let vmtState = { material: '', original: '', custom: false, all: null };
//: Чью правку материал берёт, пока нет своей: подписи окна и строки состояния
const LIKE = {
  red: { name: (m) => `${m} · как красная`, now: 'Как у красной: её правка на синей текстуре',
         reset: 'Правка синей удалена: как у красной' },
  weapon: { name: (m) => `${m} · как у оружия`, now: 'Как у оружия: вместе с его правкой',
            reset: 'Правка брелка удалена: как у оружия' },
};

//: {$параметр: описание} - для подсказок при наведении
let vmtDocs = {};
//: Тот же справочник по группам - для списка «Справочник»
let vmtRef = [];


/**
 * Перерисовывает зеркало под полем
 *
 * Подсветка тут вторична: главное - что $параметр становится отдельным
 * элементом, и на него можно навести мышь. Описание берётся из Python, поэтому
 * подсказка не может разойтись с тем, что редактор действительно знает.
 */
function paintVmt() {
  const text = vmtText.value;
  let html = '';
  // Один проход: комментарий до конца строки, строка в кавычках, $параметр
  const re = /(\/\/[^\n]*)|("(?:[^"\\\n]|\\.)*")|(\$\w+)/g;
  let last = 0;
  for (let m = re.exec(text); m; m = re.exec(text)) {
    html += escapeHtml(text.slice(last, m.index));
    const chunk = escapeHtml(m[0]);
    // Параметр в VMT почти всегда В КАВЫЧКАХ ("$basetexture" "models/..."),
    // поэтому кавычки с $-именем внутри - это параметр, а не строка значения
    const quotedParam = m[2] && m[2].match(/^"(\$\w+)"$/);
    const param = m[3] || (quotedParam && quotedParam[1]);
    if (m[1]) html += `<span class="vmt-com">${chunk}</span>`;
    else if (param) {
      const doc = vmtDocs[param.toLowerCase()];
      html += doc
        ? `<span class="vmt-par" data-doc="${escapeHtml(doc)}">${chunk}</span>`
        : `<span class="vmt-par">${chunk}</span>`;
    } else html += `<span class="vmt-str">${chunk}</span>`;
    last = m.index + m[0].length;
  }
  // <pre> съедает последний перевод строки, а поле его сохраняет: без добавки
  // зеркало короче на строку, и в самом низу подсветка отстаёт от текста
  vmtHl.innerHTML = html + escapeHtml(text.slice(last)) + '\n';
  vmtHl.scrollTop = vmtText.scrollTop;
  vmtHl.scrollLeft = vmtText.scrollLeft;
}

vmtText.addEventListener('input', () => { paintVmt(); markVmtState(); });
// Зеркало прокручивается вместе с полем, иначе подсветка съезжает
vmtText.addEventListener('scroll', () => {
  vmtHl.scrollTop = vmtText.scrollTop;
  vmtHl.scrollLeft = vmtText.scrollLeft;
});

//: Что показывает строка состояния, когда мышь не на параметре
let vmtBaseStatus = { text: '', kind: '' };

function vmtSay(text, kind = '') {
  vmtBaseStatus = { text, kind };
  vmtStatus.textContent = text;
  vmtStatus.className = 'label vmt__status' + (kind ? ' is-' + kind : '');
}

/*
 * Наведение на $параметр объясняет, что он делает
 *
 * Мышь ловит ПОЛЕ: оно лежит поверх зеркала, и обработчики на самом зеркале
 * не получали ничего - подсказки молча пропали, когда редактор стал
 * прозрачным полем над подсветкой. Поэтому поле спрашивает, что под курсором
 * в зеркале (elementsFromPoint видит и то, что лежит ниже), и показывает
 * подсказку рядом с мышью, а не где-то в строке состояния.
 */
const vmtTip = document.getElementById('vmt-tip');
let tipFor = null;

function paramAt(x, y) {
  return document.elementsFromPoint(x, y)
    .find((el) => el.classList && el.classList.contains('vmt-par')) || null;
}

function hideTip() {
  tipFor = null;
  vmtTip.hidden = true;
}

vmtText.addEventListener('mousemove', (e) => {
  const par = paramAt(e.clientX, e.clientY);
  if (!par || !par.dataset.doc) { hideTip(); return; }
  if (par !== tipFor) {
    tipFor = par;
    const name = document.createElement('b');
    name.className = 'mono';
    name.textContent = par.textContent.replace(/"/g, '');
    const doc = document.createElement('span');
    doc.textContent = par.dataset.doc;
    vmtTip.replaceChildren(name, doc);
    vmtTip.hidden = false;
  }
  // У курсора, но не за краем окна: у правого и нижнего края - с другой стороны
  const box = vmtTip.getBoundingClientRect();
  const x = e.clientX + 16 + box.width > innerWidth - 8 ? e.clientX - 16 - box.width : e.clientX + 16;
  const y = e.clientY + 20 + box.height > innerHeight - 8 ? e.clientY - 12 - box.height : e.clientY + 20;
  vmtTip.style.left = Math.max(8, x) + 'px';
  vmtTip.style.top = Math.max(8, y) + 'px';
});
vmtText.addEventListener('mouseleave', hideTip);
// Печатают - подсказка мешает видеть строку
vmtText.addEventListener('keydown', hideTip);

// Вкладки
const vmtFx = document.getElementById('vmt-fx');
const vmtCode = document.getElementById('vmt-code');
const vmtSave = document.getElementById('vmt-save');
const tabBar = document.getElementById('vmt-tabs');
const tabLine = document.getElementById('vmt-tabline');
let tab = 'text';

function setTab(name, move = true) {
  const from = tab;
  tab = name;
  vmtFx.hidden = name !== 'effects';
  vmtCode.hidden = name !== 'text';
  hideTip();
  vmtDlg.querySelectorAll('[data-for]').forEach((el) => { el.hidden = el.dataset.for !== name; });
  for (const b of tabBar.querySelectorAll('[data-tab]')) {
    const on = b.dataset.tab === name;
    b.classList.toggle('is-active', on);
    b.setAttribute('aria-selected', on);
    if (on) {
      tabLine.style.width = `${b.offsetWidth}px`;
      tabLine.style.transform = `translateX(${b.offsetLeft}px)`;
    }
  }
  syncSave();
  if (move && from !== name && !still()) {
    const pane = name === 'text' ? vmtCode : vmtFx;
    pane.animate([{ opacity: 0, transform: `translateX(${name === 'text' ? -24 : 24}px)` },
                  { opacity: 1, transform: 'none' }],
                 { duration: 220, easing: 'cubic-bezier(.2, .7, .2, 1)' });
  }
}

/** Эффекты сохраняются сами: кнопка нужна тексту и тому, что в нём осталось */
function syncSave() {
  vmtSave.hidden = tab === 'effects' && vmtText.value === vmtState.saved;
}

const appliedOf = (changes) => changes.filter((c) => c.kind === 'effect').map((c) => c.name);

/** Заполняет вкладку «Эффекты» по нынешнему тексту. `open` - сразу форму */
async function fillEffects(open = '') {
  const material = vmtState;
  const [data, on] = await Promise.all([api.vmtSnippets(), readChanges()]);
  if (vmtState !== material) return;         // пока ждали, открыли другой материал
  showEffects({ data, applied: new Set(appliedOf(on)), game: vmtState.game,
                getText: () => vmtText.value, act: applyEffect }, open);
}

tabBar.addEventListener('click', (e) => {
  const name = e.target.closest('[data-tab]')?.dataset.tab;
  if (!name || name === tab) return;
  setTab(name);
  // Текст могли править руками; открытую форму не сбрасываем
  if (name === 'effects' && !formDirty()) fillEffects();
});

/**
 * Ставит или снимает эффект и сохраняет. Не сохранилось - текст прежний
 *
 * Есть несохранённая правка текста - эффект ложится рядом, а сохраняет всё
 * вместе человек: недописанный текст сам в мод уйти не должен
 */
async function applyEffect({ drop, put, text }) {
  const before = vmtText.value;
  const mixed = before !== vmtState.saved;
  if (drop) await dropChange(`effect:${drop}`);
  else replaceText(put ? (await api.vmtPutEffect(put, before)).text : text);
  if (vmtText.value === before) return text !== undefined;
  if (!mixed && !await saveVmt()) {
    const why = { ...vmtBaseStatus };
    replaceText(before);
    vmtSay(why.text, why.kind);
    return false;
  }
  setApplied(appliedOf(await readChanges()));
  return true;
}

/**
 * Меняет текст так, чтобы Ctrl+Z его вернул
 *
 * Запись в value стирает историю правок поля, а вставка командой ввода ложится
 * в неё наравне с набранным. Меняется только отличие: поле остаётся на месте
 */
function replaceText(text) {
  const next = text.replace(/\r\n?/g, '\n');
  const now = vmtText.value;
  if (next === now) return;
  let from = 0;
  while (from < now.length && now[from] === next[from]) from++;
  let tail = 0;
  while (tail < Math.min(now.length, next.length) - from
         && now[now.length - 1 - tail] === next[next.length - 1 - tail]) tail++;
  // Команда ввода работает только у видимого поля в фокусе. На вкладке
  // «Эффекты» оно открывается на этот вызов: до отрисовки дело не дойдёт
  const { activeElement } = document;
  const { hidden } = vmtCode;
  vmtCode.hidden = false;
  vmtText.focus({ preventScroll: true });
  vmtText.setSelectionRange(from, now.length - tail);
  const piece = next.slice(from, next.length - tail);
  // Не insertText: он вставляет построчно, и четыреста строк свечения крита
  // вешали окно на четыре секунды
  document.execCommand(piece ? 'insertHTML' : 'delete', false, escapeHtml(piece));
  vmtCode.hidden = hidden;
  if (hidden) activeElement?.focus({ preventScroll: true });
  if (vmtText.value !== next) vmtText.value = next;
  paintVmt();
  markVmtState();
}

// Что изменено
// Всё, чем материал отличается от игрового, - метками под текстом. Крестик
// снимает одну, остальное не трогает. Список читается из самого текста
// (vmt_applied.py), поэтому верен и после ручных правок

const changesBox = document.getElementById('vmt-changes');
let changesSeq = 0;
let changesTimer = 0;

async function readChanges() {
  const res = await api.vmtChanges(vmtText.value, vmtState.game || '').catch(() => null);
  return res?.changes || [];
}

/** Список после паузы в наборе: на каждую букву его не пересчитывать */
function refreshChanges(wait = 200) {
  clearTimeout(changesTimer);
  const seq = ++changesSeq;
  changesTimer = setTimeout(async () => {
    const list = await readChanges();
    if (seq === changesSeq) renderChanges(list);
  }, wait);
}

//: Метки, что уже на экране: проявляются только новые
let shownChanges = new Set();

function renderChanges(list) {
  changesBox.hidden = !list.length;
  const title = Object.assign(document.createElement('span'),
    { className: 'label vmt__changes-title', textContent: t(`Изменено: ${list.length}`) });
  const chips = list.map(changeChip);
  changesBox.replaceChildren(title, ...chips);
  staggerIn(chips.filter((_, i) => !shownChanges.has(list[i].id)));
  shownChanges = new Set(list.map((c) => c.id));
}

function changeChip(c) {
  const chip = document.createElement('span');
  chip.className = `vmt__change is-${c.kind}`;
  const name = document.createElement('button');
  name.type = 'button';
  name.className = 'vmt__change-name';
  name.textContent = c.kind === 'all' ? t('Весь материал') : c.label;
  if (c.kind === 'key') {
    const gone = t('нет');
    name.title = [t(`Было: ${c.was || gone}`), t(`Стало: ${c.now || gone}`)].join('\n');
    name.addEventListener('click', () => showKey(c.name));
  } else if (c.form) {
    name.title = t('Изменить настройки');
    name.addEventListener('click', () => { setTab('effects'); fillEffects(c.name); });
  }
  const off = document.createElement('button');
  off.type = 'button';
  off.className = 'vmt__change-off';
  off.title = t('Убрать');
  off.setAttribute('aria-label', t('Убрать'));
  off.textContent = '×';
  off.addEventListener('click', () => dropChange(c.id));
  chip.append(name, off);
  return chip;
}

//: Быстрые щелчки по крестикам идут по очереди: второй, посчитанный из
//: прежнего текста, вернул бы то, что убрал первый
let dropping = Promise.resolve();
function dropChange(id) {
  dropping = dropping.then(async () => {
    const before = vmtText.value;
    const res = await api.vmtDropChange(id, before, vmtState.game || '');
    if (vmtText.value === before) replaceText(res.text);
  }).catch((err) => vmtSay(err.message, 'bad'));
  return dropping;
}

//: Строка «"$ключ" значение» в начале строки (с любыми отступами, кавычки
//: у ключа не обязательны). `$envmap` не ловит `$envmaptint`: после ключа
//: обязателен пробел либо закрывающая кавычка
const keyLine = (key) => new RegExp(
  '^([ \t]*)"?' + key.replace(/[$]/g, '[$]') + '"?[ \t]+[^\n]*$', 'im');

/** Позиция сразу после открывающей скобки блока, её нет - конец файла */
function afterBrace(text) {
  const at = text.indexOf('{');
  return at < 0 ? text.length : at + 1;
}

/**
 * Строка состояния: что сейчас в окне - оригинал игры, сохранённая правка или
 * несохранённые изменения.
 */
function markVmtState() {
  refreshChanges();
  syncSave();
  const changed = vmtText.value !== vmtState.saved;
  if (changed) { vmtSay('● Есть несохранённые изменения', 'warn'); return; }
  vmtSay(vmtState.custom ? 'Используется свой VMT'
    : vmtState.like ? LIKE[vmtState.like].now
      : vmtState.mod ? 'Показывается материал мода' : 'Показывается оригинал из игры');
}

/** Имя сброса: у мода из VPK исходный материал лежит в нём, а не в игре */
const resetName = () => t(vmtState.mod ? 'Как в моде' : 'Как в игре');

/**
 * `only` - материал под горящей шестерёнкой: правка только его. Без неё
 * правка общая: в окне VMT текущей карточки, а сохранение разносит её во все
 * материалы предмета (vmt_spread.py).
 */
export async function openVmtEditor({ only } = {}) {
  const single = only !== undefined;
  const [res, groups] = await Promise.all([api.openVmt(single ? only : currentMaterial()),
                                           api.vmtParams()]);
  if (res.error) { sayError(res.error); return; }
  vmtRef = groups;
  vmtDocs = Object.fromEntries(groups.flatMap((g) => g.params)
    .map((p) => [p.param.toLowerCase(), p.doc]));
  renderRef();

  // `game` - игровой оригинал на всё время окна: `original` после сохранения
  // становится сохранённым текстом, а эффекту нужна родная текстура
  const all = single ? null : allMaterials();
  // `saved` - что сейчас уходит в сборку: от него считается «есть
  // несохранённые». У синего без своей правки это правка красного
  vmtState = { material: res.material, saved: res.content, like: res.like || '',
               custom: Boolean(res.edited), game: res.original, mod: Boolean(res.mod),
               all: all && all.length > 1 ? all : null,
               // Текст до правки: из разницы с ним остальным материалам
               // уходят изменённые ключи и эффекты
               before: res.content };
  // Куда пойдёт правка - видно сразу: режим задаёт шестерёнка, а её на
  // экране редактора нет
  // Синий без своей правки показан с правкой красного: сохранишь - станет своим
  const shown = charmTitle(res.material) || res.material;
  const name = res.like ? t(LIKE[res.like].name(shown)) : shown;
  document.getElementById('vmt-mat').textContent = vmtState.all
    ? t(`${name} · все материалы (${vmtState.all.length})`) : name;
  vmtText.value = res.content;
  changesBox.hidden = true;
  shownChanges = new Set();
  paintVmt();
  markVmtState();
  // В общем режиме правки могут быть у других материалов, даже если у
  // этого их нет
  document.getElementById('vmt-reset').hidden = !res.edited && !vmtState.all;
  document.getElementById('vmt-reset').textContent = resetName();
  vmtFx.replaceChildren();
  vmtDlg.showModal();
  setTab('text', false);
  fillEffects();
  // Прокрутка сбрасывается ТОЛЬКО после показа: у скрытого поля нет раскладки,
  // и присвоение до showModal терялось - файл открывался на хвосте
  vmtText.scrollTop = 0;
  vmtText.setSelectionRange(0, 0);
}

/** Сохраняет текст окна. False - не вышло, причина в строке состояния */
async function saveVmt() {
  // Игровой оригинал отправляем вместе с правкой: Python фиксирует его
  // бэкапом один раз, по нему работает «как в игре»
  const sent = vmtText.value;
  const res = await (vmtState.all
    ? api.saveVmtAll(vmtState.material, sent, vmtState.before,
                     vmtState.game, vmtState.all)
    : api.saveVmt(vmtState.material, sent, vmtState.game)
  ).catch((err) => ({ error: err.message }));
  if (res.error) { vmtSay(res.error, 'bad'); return false; }
  // Набранное, пока шла запись, остаётся в поле несохранённым
  if (vmtText.value === sent) replaceText(res.content);
  paintVmt();
  vmtState.saved = vmtState.before = res.content.replace(/\r\n?/g, '\n');
  vmtState.custom = Boolean(res.edited);
  vmtState.like = '';
  document.getElementById('vmt-reset').hidden = !vmtState.custom && !vmtState.all;
  syncSave();
  restoreBadges();
  refreshSheen(0);
  vmtSay(...spreadReport(res.spread));
  return true;
}
vmtSave.addEventListener('click', saveVmt);

/** Итог переноса правки в остальные материалы - одной строкой состояния */
function spreadReport(spread) {
  if (!spread) return ['Сохранено', 'good'];
  const parts = [spread.updated.length ? t(`Сохранено, ещё в ${spread.updated.length} мат.`)
    : t('Сохранено')];
  if (spread.notes.length) {
    parts.push(t('не перенесено: ') + t('правки в Proxies'));
  }
  if (spread.skipped.length) {
    parts.push(t('не легло: ') + spread.skipped.map((x) => `${x.material} (${x.reason})`).join('; '));
  }
  return [parts.join(' · '), spread.notes.length || spread.skipped.length ? 'warn' : 'good'];
}

document.getElementById('vmt-reset').addEventListener('click', async () => {
  if (vmtState.all) {
    const go = await ask({ title: resetName(),
                           text: t(`Правки VMT снимутся у всех материалов предмета (${vmtState.all.length}).`),
                           ok: 'Снять' });
    if (!go) return;
  }
  const res = vmtState.all ? await api.resetVmtAll(vmtState.all)
                           : await api.resetVmt(vmtState.material);
  if (res.error) { vmtSay(res.error, 'bad'); return; }
  // Что теперь уйдёт в сборку - у Python: синий без своей правки снова
  // берёт правку красного, остальные - игровой оригинал
  const now = await api.openVmt(vmtState.material);
  replaceText(now.error ? vmtState.game : now.content);
  vmtState.saved = vmtText.value;
  vmtState.before = vmtText.value;
  vmtState.like = now.like || '';
  vmtState.custom = false;
  document.getElementById('vmt-reset').hidden = !vmtState.all;
  syncSave();
  restoreBadges();
  refreshSheen(0);
  fillEffects();
  vmtSay(vmtState.like ? LIKE[vmtState.like].reset
    : vmtState.mod ? 'Правка удалена, показан материал мода'
      : 'Правка удалена, показан игровой оригинал');
});

for (const [id, command] of [['vmt-undo', 'undo'], ['vmt-redo', 'redo']]) {
  document.getElementById(id).addEventListener('click', () => {
    vmtText.focus();
    document.execCommand(command);
  });
}
vmtDlg.addEventListener('close', dropForm);

// Справочник
// Все известные параметры по группам: узнать, что вообще бывает, и добавить
// нужный, не выходя из окна. Поиск - и по имени, и по описанию: «блики»
// находит $phong, хотя в имени этого слова нет
const refPanel = document.getElementById('vmt-ref');
const refFind = document.getElementById('vmt-find');

function renderRef() {
  const box = document.getElementById('vmt-refs');
  const q = refFind.value.trim().toLowerCase();
  box.replaceChildren();
  for (const group of vmtRef) {
    const rows = group.params.filter((p) => !q
      || p.param.includes(q) || p.doc.toLowerCase().includes(q));
    if (!rows.length) continue;
    const head = document.createElement('p');
    head.className = 'label vmt__refgroup';
    head.textContent = group.group;
    box.append(head);
    for (const p of rows) {
      const row = document.createElement('button');
      row.type = 'button';
      row.className = 'vmt__refrow';
      const name = document.createElement('span');
      name.className = 'mono vmt__refname';
      name.textContent = p.param;
      const doc = document.createElement('span');
      doc.className = 'vmt__refdoc';
      doc.textContent = p.doc;
      row.append(name, doc);
      row.addEventListener('click', () => useParam(p.param));
      box.append(row);
    }
  }
  if (!box.children.length) {
    const none = document.createElement('p');
    none.className = 'vmt__refdoc';
    none.textContent = 'Ничего не нашлось';
    box.append(none);
  }
}

/**
 * Щелчок по параметру справочника. Уже есть в материале - ставим курсор на
 * его значение: второй такой же ключ только запутал бы. Нет - добавляем
 * строку с пустым значением и курсором внутри кавычек.
 */
function useParam(param) {
  showKey(param, true);
}

/** Ставит курсор на значение ключа. `add` - нет такого, добавить строку */
function showKey(param, add = false) {
  const text = vmtText.value;
  const found = keyLine(param).exec(text);
  if (!found && !add) return;
  let caret;
  let until = null;
  if (found) {
    // Выделяем значение: начатый ввод его заменит. Значение бывает и без
    // кавычек ("$phong" 1) - тогда последняя кавычка строки принадлежит
    // ключу, и каретка встала бы внутрь имени
    const m = /^([ \t]*"?\$\w+"?[ \t]+)(.*?)[ \t]*(?:\/\/.*)?$/.exec(found[0]);
    const start = found.index + (m ? m[1].length : found[0].length);
    let value = m ? m[2] : '';
    let from = start;
    if (value.startsWith('"')) {
      const close = value.indexOf('"', 1);
      from = start + 1;
      value = value.slice(1, close > 0 ? close : value.length);
    }
    caret = from;
    until = from + value.length;
    if (add) vmtSay('Уже есть в материале - курсор на нём');
  } else {
    const at = afterBrace(text);
    const block = `\n\t"${param}" ""`;
    replaceText(text.slice(0, at) + block + text.slice(at));
    caret = at + block.length - 1;
  }
  vmtText.focus();
  vmtText.setSelectionRange(caret, until ?? caret);
  // Прокрутить к строке: сама установка каретки поле не двигает
  const line = vmtText.value.slice(0, caret).split('\n').length - 1;
  const lh = parseFloat(getComputedStyle(vmtText).lineHeight) || 19;
  vmtText.scrollTop = Math.max(0, line * lh - vmtText.clientHeight / 3);
}

refFind.addEventListener('input', renderRef);
document.getElementById('vmt-help').addEventListener('click', (e) => {
  refPanel.hidden = !refPanel.hidden;
  e.currentTarget.classList.toggle('is-active', !refPanel.hidden);
  if (!refPanel.hidden) refFind.focus();
});
// Готовый эффект ставится одним щелчком, а теряется так же: окно закрыли,
// не сохранив, и правки нет
async function closeVmt() {
  if (vmtText.value !== vmtState.saved && !await ask({
    title: 'Правка VMT не сохранена',
    text: 'Закрыть окно и потерять её?',
    ok: 'Закрыть без сохранения',
  })) return;
  if (!await leaveForm()) return;
  vmtDlg.close();
}
document.getElementById('vmt-close').addEventListener('click', closeVmt);
// Esc в настройках эффекта закрывает их, а не окно. Нажатие ловим сами: второе
// подряд Chromium закрывает без события cancel, вместе с несохранённой правкой
const onEsc = (e) => {
  e.preventDefault();
  if (tab === 'effects' && formOpen()) leaveForm();
  else closeVmt();
};
vmtDlg.addEventListener('keydown', (e) => { if (e.key === 'Escape') onEsc(e); });
vmtDlg.addEventListener('cancel', onEsc);

// Ctrl+S - привычка любого, кто правит текст. Браузерное «сохранить страницу»
// здесь ни к чему.
// По коду клавиши, а не по символу: в русской раскладке S - это «ы»
vmtText.addEventListener('keydown', (e) => {
  if ((e.ctrlKey || e.metaKey) && e.code === 'KeyS') {
    e.preventDefault();
    saveVmt();
  }
});
