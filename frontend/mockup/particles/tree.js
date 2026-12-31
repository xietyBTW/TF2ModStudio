/*
 * Каталог систем PCF: дерево слева и загрузка файла
 *
 * Разбор PCF идёт ОТВЕТОМ, а не событием: он занимает около секунды, зато
 * приезжает целиком (системы, материалы с развёрнутыми в PNG текстурами и
 * дерево вложенности), и показывать до этого всё равно нечего.
 */

import * as api from '../api.js';
import { t } from '../i18n.js';
import { stage, say, sayInfo, sayError, sayBusy, withParticles } from '../stage.js';
import { closeCat, freshStatus } from '../layout.js';
import { els, sel, fillFilters, applyToolsMenu } from '../catalog.js';
import { refreshDrops } from '../catalog-fold.js';
import { plural } from '../util.js';
import { ask } from '../ask.js';
import { contextMenu } from '../menu.js';
import { flipList, staggerIn } from '../motion.js';
import { pcfNodes, pcfTree, pcfCollapsed, pSystem, setSystem, setTree, pcfDiff, setDiff } from './state.js';
import { systemMenu, applyStructure } from './actions.js';
import { showParams } from './params.js';
import { syncHistory, editorKey, resumePlay } from './playback.js';
import { showParticleMaterials, loadEffectMaterials } from './materials.js';
import { cpBox, cpFillIndexes } from './points.js';

//: Имена эффектов из игры по имени системы: «Burning Flames» под
//: `superrare_burning1`. Наполняется каталогом эффектов
const fxNames = new Map();
//: Какой файл открыт - чтобы по щелчку в списке эффектов не перечитывать его
let loadedFile = '';
let loadedShort = '';
let loadedInstalled = false;
//: Файлы, которые человек выбрал править в установленном виде, - до конца сеанса
const installedFiles = new Set();
//: Что сейчас в списке слева: дерево открытого файла или эффекты игры. Эффект,
//: выбранный в «Все эффекты игры», открывает свой файл, но список остаётся
//: списком: человек смотрит эффекты подряд, и прыжок в дерево файла это
//: ломал. Правки (метки «изменено») перерисовывают дерево, только если оно
//: и показано
let treeShown = false;
//: Сетка и заголовок общие с предметами: ответ, пришедший после ухода из
//: частиц, рисовать в них нельзя
const inSection = () => sel.section === 'particles';

/** Подсвечивает выбранный эффект в списке эффектов игры */
function markEffect(system) {
  for (const b of els.grid.querySelectorAll('.fx')) {
    b.classList.toggle('is-active', b.dataset.system === system);
  }
}

/** Показывает дерево открытого файла (а не список эффектов игры) */
export function showTree(selected = pSystem) {
  treeShown = true;
  // Дерево файла запросом не сужается, оставшийся над ним текст обманывал бы
  sel.query = '';
  document.querySelector('.catalog__search').value = '';
  fillTree(pcfNodes, selected);
}

/**
 * Заголовок: имя из игры, если оно есть, иначе имя системы, в подписи -
 * система, файл и размер. «Язычки пламени» человек узнаёт сразу,
 * `superrare_burning1` - нет.
 */
export function setTitle(system) {
  if (!inSection()) return;
  const known = fxNames.get(system);
  const status = pcfDiff.get(system);
  document.querySelector('.title__name').textContent = known || system;
  document.querySelector('.title__meta').textContent =
    (known ? system + ' · ' : '') + loadedShort + ' · ' + pcfTree.length + ' '
    + plural(pcfTree.length, 'система', 'системы', 'систем')
    + t(', корней ') + pcfNodes.length
    + (status === 'changed' ? t(' · изменена относительно игры')
       : status === 'added' ? t(' · нет в игре') : '');
}
// ПКМ по пустому месту дерева: новый эффект верхнего уровня. Меню строк
// дерева гасит событие раньше, сюда доходят только промахи мимо строк.
// Через document: els из каталога к разбору этого модуля ещё нет
document.addEventListener('contextmenu', async (e) => {
  if (!treeShown || !loadedFile || e.defaultPrevented || !e.target.closest('#grid')
      || e.target.closest('.tree__row')) return;
  e.preventDefault();
  if (await contextMenu(e, [{ label: 'Создать эффект…', value: 'new' }]) !== 'new') return;
  let free = 'new_effect';
  for (let n = 2; pcfTree.some((x) => x.key === free); n += 1) free = `new_effect${n}`;
  const name = await ask({ title: 'Имя нового эффекта', value: free });
  if (name) await applyStructure(await api.addParticleSystem(name));
});

//: Загруженный файл могли открыть с диска, тогда путь чужой, для поиска
//: важен только игровой
export const currentFile = () => loadedFile;

/**
 * Рисует дерево систем
 *
 * Ребёнок стоит под родителем с отступом, у родителя - треугольник. Плоским
 * списком 104 системы class_fx читаются как свалка, а вложенность в PCF
 * настоящая: родитель тянет детей за собой.
 */
export function fillTree(nodes, selected) {
  if (!inSection()) return;
  if (!treeShown) { markEffect(selected); return; }
  els.grid.innerHTML = '';
  // Источники - про список игры, у дерева файла им делать нечего
  els.fSource.hidden = true;
  els.fFxCat.hidden = true;
  shownSet = null;            // вернёмся к эффектам игры - список с начала
  let shown = 0;

  const walk = (list, depth) => {
    for (const node of list) {
      shown += 1;
      const row = document.createElement('div');
      row.className = 'tree__row';
      row.style.setProperty('--depth', depth);
      row.dataset.flip = node.key;

      const twist = document.createElement('button');
      twist.className = 'tree__twist';
      twist.type = 'button';
      if (node.kids.length) {
        const open = !pcfCollapsed.has(node.key);
        twist.textContent = open ? '−' : '+';
        twist.title = open ? 'Свернуть' : 'Развернуть';
        twist.addEventListener('click', (e) => {
          e.stopPropagation();
          if (open) pcfCollapsed.add(node.key);
          else pcfCollapsed.delete(node.key);
          // Строки ниже разъезжаются, дети проявляются лесенкой (motion.js)
          flipList(els.grid, () => fillTree(pcfNodes, pSystem));
        });
      } else {
        twist.disabled = true;
      }

      const name = document.createElement('button');
      name.className = 'tree__name' + (node.key === selected ? ' is-active' : '');
      name.type = 'button';
      name.textContent = node.name;
      // Имя из игры - рядом: `superrare_burning1` человеку ничего не
      // говорит, «Burning Flames» - всё
      const known = fxNames.get(node.key);
      if (known) {
        const tag = document.createElement('span');
        tag.className = 'tree__fx';
        tag.textContent = known;
        name.append(tag);
      }
      // Точка у изменённой системы: в чужом файле сразу видно, что трогали
      const status = pcfDiff.get(node.key);
      if (status && status !== 'same') {
        name.classList.add('is-' + status);
        name.title = (status === 'added' ? 'Нет в игре' : 'Изменена относительно игры');
      }
      name.title = node.kids.length
        ? `${node.name} · дочерних: ${node.kids.length}` : node.name;
      name.addEventListener('click', () => pickSystem(name, node));
      name.addEventListener('contextmenu', (e) => systemMenu(e, node.key));

      row.append(twist, name);
      els.grid.append(row);

      if (node.kids.length && !pcfCollapsed.has(node.key)) {
        walk(node.kids, depth + 1);
      }
    }
  };

  walk(nodes, 0);
  // Счётчик - общий с предметами, но считает системы, а не предметы
  const count = document.getElementById('cat-count');
  count.hidden = !shown;
  count.textContent = shown + ' ' + plural(shown, 'система', 'системы', 'систем');
}

//: Номер последнего запроса эффектов: ответы приходят не по порядку
let fxTurn = 0;
//: Выбранный источник: оружие, постройки, игрок… Пусто - все
let source = '';
//: Раздел необычных: косметика, насмешки… Пусто - все
let category = '';
//: Последний запрос - чтобы смена источника перерисовала тот же список
let lastQuery = '';
//: Какой набор нарисован: другой - список с начала, а не с места прошлого
let shownSet = null;
//: Корни списка эффектов, развёрнутые рукой, держатся между перерисовками
const fxOpen = new Set();

/**
 * Каталог эффектов игры: по имени, а не по файлу
 *
 * Без запроса - необычные эффекты с именами из игры по категориям: это то,
 * за чем сюда приходят. С запросом - поиск по ним и по всем системам всех
 * 134 файлов: знать, что «Burning Flames» лежит в `item_fx.pcf` как
 * `superrare_burning1`, никто не обязан.
 */
export async function showEffects(query = '') {
  treeShown = false;
  const mine = ++fxTurn;
  lastQuery = query;
  const res = await api.particleEffects(query, source, category);
  if (mine !== fxTurn || !inSection()) return;
  for (const it of res.items) {
    for (const k of [it, ...it.kids]) if (k.name) fxNames.set(k.system, k.name);
  }

  // Виды источников - только те, что есть под этим запросом, выбор
  // держится, пока его не сняли. Раздел другого вида не бывает
  fillFilters(els.fSource, res.facets || [], source || null, (key) => {
    source = key || '';
    category = '';
    showEffects(lastQuery);
  });
  els.fSource.hidden = !(res.facets || []).length;
  const cats = res.categories || [];
  fillFilters(els.fFxCat, cats, category || null, (key) => {
    category = key || '';
    showEffects(lastQuery);
  });
  els.fFxCat.hidden = !cats.length;

  els.grid.innerHTML = '';
  // Другой набор (вкладка, раздел, запрос) - с начала: иначе новый список
  // открывался на месте, до которого листали прошлый. Тот же - на месте
  const set = `${query}|${source}|${category}`;
  if (set !== shownSet) els.grid.scrollTop = 0;
  shownSet = set;
  if (!res.ready) els.grid.append(indexProgress(res.progress));
  // Без запроса список идёт группами: необычные - по разделам, другой
  // источник - по предмету («Огнемёт», «Турель»), подписываем границы
  const byItem = source && source !== 'unusual';
  let group = null;
  for (const it of res.items) {
    // Группу под источником решает Python: предмет, а без него - файл PCF
    const key = byItem ? (it.group || it.labels[0] || '') : it.category_name;
    if (!query && key !== group) {
      group = key;
      const head = document.createElement('p');
      head.className = 'label fx__head';
      head.textContent = group || (byItem ? 'Без предмета' : 'Без названия');
      els.grid.append(head);
    }
    // Корень первым, дочерние системы под ним свёрнуты: у эффекта из
    // тридцати систем человеку нужна одна строка. При поиске раскрыты те,
    // где совпали именно дети - иначе непонятно, почему корень в списке
    const row = effectRow(it, 0, query, new Set(), byItem);
    els.grid.append(row);
    if (it.kids_n) {
      // Дочерние приходят только у раскрытых сразу (поиск), остальные -
      // по первому раскрытию: в каталоге они почти весь ответ
      const want = { query, source, category };
      foldable(row, async () => {
        if (!it.kids.length) {
          it.kids = await api.particleEffectKids(it.system, want.query, want.source,
                                                 want.category);
          for (const k of it.kids) if (k.name) fxNames.set(k.system, k.name);
        }
        return kidRows(it, query, byItem);
      }, it.open || fxOpen.has(it.system),
      (on) => (on ? fxOpen.add(it.system) : fxOpen.delete(it.system)));
    }
  }

  const count = document.getElementById('cat-count');
  count.hidden = !res.items.length;
  count.textContent = res.total > res.items.length
    ? `${res.items.length} из ${res.total}`
    : res.items.length + ' ' + plural(res.items.length, 'эффект', 'эффекта', 'эффектов');
  els.note.hidden = res.items.length > 0;
  els.note.textContent = res.ready
    ? 'Ничего не найдено.'
    : 'Индекс эффектов ещё строится - пока ищем только по именам из игры.';
  // Индекс достраивается в фоне (с запуска приложения): список обновится
  // сам, а не после «попробуйте ещё раз». Ушли в файл или сменили запрос -
  // этот повтор уже не нужен
  if (!res.ready) {
    setTimeout(async () => {
      if (mine !== fxTurn || treeShown) return;
      const top = els.grid.scrollTop;
      await showEffects(lastQuery);
      els.grid.scrollTop = top;
    }, 1000);
  }
}

/**
 * Полоса над списком, пока строится индекс эффектов: сколько файлов игры
 * уже пройдено. Скан с нуля идёт секунд пятнадцать, и без счёта непонятно,
 * сколько ещё ждать. Скан ещё не начал файлы - полоса пустая
 */
function indexProgress(progress) {
  const [done, total] = progress?.length === 2 ? progress : [0, 0];
  const box = document.createElement('div');
  box.className = 'fxindex';
  const label = document.createElement('p');
  label.className = 'fxindex__label';
  label.textContent = total
    ? t('Индекс эффектов: {} из {} файлов').replace('{}', done).replace('{}', total)
    : t('Индекс эффектов строится');
  const bar = document.createElement('div');
  bar.className = 'fxindex__bar';
  const fill = document.createElement('i');
  fill.style.width = (total ? Math.round(100 * done / total) : 0) + '%';
  bar.append(fill);
  box.append(label, bar);
  return box;
}

/**
 * Треугольник строки списка эффектов. Дети строятся при первом раскрытии
 * (у необычных их тысячи, а смотрят единицы) и живут в своей обёртке:
 * свёрнутый корень прячет и внуков. `build` может отдать обещание - строки
 * тогда дописываются, когда придут
 */
function foldable(row, build, open, onToggle) {
  const twist = row.firstChild;
  twist.disabled = false;
  let box = null;
  //: Последнее, чего хотели. Строки грузятся, а щёлкнуть успевают ещё раз -
  //: применяется последний щелчок, а не тот, что начал загрузку
  let wanted = false;
  let loading = null;
  const paint = () => {
    twist.textContent = wanted ? '−' : '+';
    // Подпись на уже показанной кнопке: наблюдатель перевода её не
    // увидит, он смотрит только за добавленными узлами
    twist.title = t(wanted ? 'Свернуть' : 'Развернуть');
    if (box) box.hidden = !wanted;
  };
  const show = async (on) => {
    wanted = on;
    if (on && !box) {
      loading ||= Promise.resolve(build()).finally(() => { loading = null; });
      let rows;
      try {
        rows = await loading;
      } catch {
        // Не пришли - строка свёрнута, следующий щелчок попробует снова
        wanted = false;
        onToggle?.(false);
        paint();
        return;
      }
      if (!box) {
        box = document.createElement('div');
        box.className = 'fx__kids';
        box.append(...rows);
        row.after(box);
      }
    }
    paint();
    if (wanted && box) staggerIn([...box.children], Infinity);
  };
  show(open);
  twist.addEventListener('click', () => {
    const on = !wanted;
    show(on);
    onToggle?.(on);
  });
}

/**
 * Строки детей эффекта. Часть варианта (`via` - вариант «Жара» под
 * ракетомёт) встаёт под свой вариант, свёрнутой, а не сотней строк подряд
 */
function kidRows(it, query, byItem) {
  // У ребёнка не повторяем то, что уже сказано у корня: «Язычки пламени»
  // под «Язычками пламени» - шум
  const said = new Set([it.name, ...it.labels]);
  const here = new Set(it.kids.map((k) => k.system));
  const nested = (k) => k.via && here.has(k.via);
  const subs = new Map();
  for (const k of it.kids.filter(nested)) {
    if (!subs.has(k.via)) subs.set(k.via, []);
    subs.get(k.via).push(k);
  }
  return it.kids.filter((k) => !nested(k)).map((k) => {
    const row = effectRow(k, 1, query, said, byItem);
    const mine = subs.get(k.system);
    if (mine) foldable(row, () => mine.map((s) => effectRow(s, 2, query, said, byItem)), false);
    return row;
  });
}

/** Строка списка эффектов: имя, чем вызывается, система, файл */
function effectRow(it, depth, query, said, byItem) {
  const row = document.createElement('div');
  row.className = 'tree__row';
  row.style.setProperty('--depth', depth);
  const twist = document.createElement('button');
  twist.className = 'tree__twist';
  twist.type = 'button';
  twist.disabled = true;

  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'fx' + (depth ? ' fx--kid' : '')
                + (it.system === pSystem ? ' is-active' : '');
  btn.innerHTML = '<span class="fx__what"><b class="fx__name"></b>'
                + '<span class="fx__who"></span></span>'
                + '<span class="fx__sys mono"></span>'
                + '<span class="fx__file mono"></span>';
  btn.dataset.system = it.system;
  btn.querySelector('.fx__name').textContent = it.name || it.system;
  // Чем вызывается - словами: «Огнемёт», «Турель». В группе по предмету
  // первый уже в заголовке, остальные (общие эффекты) - при строке
  const who = it.labels.filter((l, i) => !(byItem && !query && i === 0) && !said.has(l));
  btn.querySelector('.fx__who').textContent = who.join(', ');
  btn.querySelector('.fx__sys').textContent = it.name ? it.system : '';
  btn.querySelector('.fx__file').textContent =
    (it.file || '').replace(/^particles\//, '');
  // У «Жара» своей системы нет, только варианты под оружие - их и показываем
  btn.addEventListener('click', () => (it.file || !(it.kids_n || it.kids?.length)
    ? openEffect(it) : twist.click()));
  btn.addEventListener('contextmenu', (e) => effectMenu(e, it));
  row.append(twist, btn);
  return row;
}

/**
 * Меню строки списка эффектов игры. «Перейти к файлу» есть всегда, у
 * эффекта из уже открытого файла под ним - меню системы целиком.
 */
async function effectMenu(e, it) {
  // Файл ещё не известен (индекс строится) - предложить нечего
  if (!it.file) { e.preventDefault(); return; }
  const go = { label: 'Перейти к файлу', hint: it.file.replace(/^particles\//, ''),
               value: 'goto', run: () => goToFile(it) };
  if (it.file && it.file === loadedFile) {
    await systemMenu(e, it.system, [go]);
    return;
  }
  if (await contextMenu(e, [go]) === 'goto') await go.run();
}

/** Раскрывает в дереве родителей системы, чтобы её строку было видно */
function revealInTree(system) {
  const walk = (nodes) => nodes.some((n) => n.key === system
    || (walk(n.kids) && (pcfCollapsed.delete(n.key), true)));
  walk(pcfNodes);
}

/**
 * «Перейти к файлу»: список слева становится деревом файла эффекта, эффект
 * в нём выбран и виден. Каталог остаётся открытым - за этим и переходили.
 */
async function goToFile(it) {
  if (it.file !== loadedFile) {
    await loadPcf(it.file, '', it.system);
    if (loadedFile !== it.file) return;
  } else {
    if ([...els.cat.options].some((o) => o.value === it.file)) els.cat.value = it.file;
    refreshDrops();
    const node = pcfTree.find((n) => n.key === it.system);
    if (node && pSystem !== it.system) await pickSystem(null, node, { keepOpen: true });
  }
  els.note.hidden = true;
  revealInTree(it.system);
  showTree(it.system);
  els.grid.querySelector('.tree__name.is-active')?.scrollIntoView({ block: 'center' });
}

/** Открывает эффект из списка: файл, если он другой, затем систему */
async function openEffect(it) {
  if (!it.file) {
    sayInfo('Индекс эффектов ещё строится - попробуйте через несколько секунд');
    return;
  }
  if (it.file !== loadedFile) {
    // Файл открывается сразу на этом эффекте, без первой системы файла:
    // иначе лишняя секунда и мелькание чужого эффекта
    await loadPcf(it.file, '', it.system, { keepList: true });
    // Файл не открылся (или его обогнал следующий щелчок) - выбирать не из чего
    if (loadedFile !== it.file) return;
    if (pSystem === it.system) {
      markEffect(it.system);
      closeCat();
      if (!cpBox.hidden) cpFillIndexes();
      return;
    }
  }
  const node = pcfTree.find((n) => n.key === it.system);
  if (!node) { sayError('В файле нет такой системы'); return; }
  markEffect(it.system);
  await pickSystem(null, node);
}

/** Переводит кадр на движок частиц (или обратно на вьювер моделей) */
export function showParticleFrame(on) {
  // Адрес ставим при первом входе: второй three.js на неоткрытой вкладке
  // грузить незачем
  if (on && !stage.pframe.src) {
    stage.pframe.src = '/viewer/particles3d.html';
    // Язык - сразу: подсказка «выберите систему» стоит в кадре до первого
    // файла, а до него движок говорил по-английски при любой настройке
    withParticles((w) => w.setLanguage && w.setLanguage(api.lang()));
  }
  stage.pframe.hidden = !on;
  stage.frame.hidden = on;
  if (!stage.pframe.src) return;
  // Уход из раздела - уход от эффекта, как у оружия: страница его забыла, и
  // движок не должен ни показывать его на возврате, ни крутить в спрятанном окне
  if (!on) setSystem('');
  withParticles((w) => {
    if (!on) w.resetViewer();
    w.setActive(on);
  });
}

//: Номер последнего открытия файла и выбора системы: ответы на прежние
//: щелчки приходят позже и не должны перебивать выбранное следом
let loadTurn = 0;
let pickTurn = 0;

const sourceBox = document.getElementById('psource');

function showSource(data) {
  sourceBox.hidden = !data.patched;
  for (const b of sourceBox.querySelectorAll('[data-psource]')) {
    b.classList.toggle('is-active', (b.dataset.psource === 'installed') === !!data.installed);
  }
}

// Тот же файл в другом виде: открываем заново на той же системе
sourceBox.addEventListener('click', async (e) => {
  const want = e.target.closest('[data-psource]')?.dataset.psource;
  if (!want || !loadedFile || (want === 'installed') === loadedInstalled) return;
  const file = loadedFile;
  if (want === 'installed') installedFiles.add(file); else installedFiles.delete(file);
  await loadPcf(file, '', pSystem, { keepList: !treeShown });
  // Отказался в «Открыть другой файл?» - выбор остаётся прежним
  if (loadedInstalled !== (want === 'installed')) {
    if (want === 'installed') installedFiles.delete(file); else installedFiles.add(file);
  }
});

/** Выпадашка называет файл, чьё дерево на экране. У списка эффектов игры это
 *  «Все эффекты», даже если открытый эффект лежит в известном файле */
function showFileName() {
  els.cat.value = treeShown ? loadedFile : '';
  refreshDrops();
}

/**
 * Загружает PCF и показывает эффект `system` (пусто - первый). `keepList` -
 * открыли из списка эффектов игры: список остаётся, дерево файла не рисуем.
 */
export async function loadPcf(source, label = '', system = '', { keepList = false } = {}) {
  const installed = installedFiles.has(source);
  // Правки частиц живут только в открытом файле: другой файл их выбросит
  if (loadedFile && (source !== loadedFile || installed !== loadedInstalled)
      && (await api.particleHistory()).unsaved) {
    const go = await ask({
      title: t('Открыть другой файл?'),
      text: t(`Правки в ${loadedShort} не сохранены и пропадут.`),
      ok: t('Открыть'),
    });
    if (!go) { showFileName(); return; }
  }
  const mine = ++loadTurn;
  pickTurn += 1;                 // выбор системы в старом файле уже не нужен
  const short = label || source.split(/[\\/]/).pop();
  say(`Разбор ${short}…`);
  if (!keepList) els.grid.innerHTML = '';
  const data = await api.loadParticles(source, system, installed);
  if (mine !== loadTurn || data.cancelled) return;
  if (data.error) {
    // Открытым остаётся прежний файл: возвращаем и его список
    if (!keepList) {
      if (treeShown) fillTree(pcfNodes, pSystem);
      else showEffects(lastQuery);
      showFileName();
    }
    sayError(data.error);
    return;
  }

  freshStatus();
  setTree(data.tree || []);
  setDiff(data.diff || {});
  loadedFile = data.source || source;
  loadedInstalled = !!data.installed;
  showSource(data);
  applyToolsMenu();            // «Сохранить PCF» - теперь есть что
  if (!keepList) treeShown = true;
  // Файла с диска в выпадашке нет: без своей строки она называла прежний
  if (treeShown && ![...els.cat.options].some((o) => o.value === loadedFile)) {
    els.cat.add(new Option(short, loadedFile), 1);
  }
  showFileName();
  // Новый файл - свои узлы, старое состояние свёрнутости к ним не относится
  pcfCollapsed.clear();
  // Дочерние сворачиваем сразу: сверху видно корни эффектов, а не всё подряд
  for (const n of pcfNodes) if (n.kids.length) pcfCollapsed.add(n.key);

  resumePlay();
  withParticles((w) => {
    w.setLanguage && w.setLanguage(api.lang());
    // Клавиши принадлежат странице, а фокус после щелчка по кадру - движку:
    // он передаёт нажатие сюда (см. playback.js -> editorKey)
    w.onEditorKey = editorKey;
    // Отпустили ручку гизмо: правка уже видна в кадре, в документ - здесь
    w.onGizmoEdit = async (system, edits) =>
      applyStructure(await api.applyParticleGizmo(system, edits), { soft: true });
    // Первый сдвиг всего эффекта: документ ставит точку «начало эффекта».
    // Эффекту, который считает свои точки, её не ставят - едут места рождения
    w.onGizmoPrepare = async (system) => {
      const res = await api.applyParticleGizmo(system, [], true);
      return res?.noOrigin ? 'fallback' : applyStructure(res);
    };
    w.loadParticleData(data);
  });
  loadedShort = short;
  setTitle(data.rootName || short.replace(/\.pcf$/, ''));

  if (keepList) {
    markEffect(data.rootName);
  } else {
    showTree(data.rootName);
    if (inSection()) {
      els.note.hidden = pcfTree.length > 0;
      els.note.textContent = 'В этом файле систем нет.';
    }
  }
  if (!inSection()) return;      // ушли, пока файл читался: панели уже чужие
  say('');
  await panels(data.rootName, syncHistory());
}

/**
 * Панели выбранной системы: параметры и карточки материалов - разом, а не
 * по очереди. showParams ставит выбранную систему до первого ожидания,
 * поэтому карточки, запрошенные следом, берут уже её.
 */
async function panels(system, ...more) {
  await Promise.all([system ? showParams(system) : null, showParticleMaterials(), ...more]);
}

/** Выбор системы: движок строит эффект от названного узла. `keepOpen` - не
 *  закрывать каталог (выбор из меню, а не щелчком по строке) */
export async function pickSystem(button, item, { keepOpen = false } = {}) {
  if (button) {
    els.grid.querySelectorAll('.tree__name, .pick')
            .forEach((b) => b.classList.remove('is-active'));
    button.classList.add('is-active');
  }
  setTitle(item.key);
  if (!keepOpen) closeCat();
  // Пока собирается, кадр остаётся прежним: у эффекта распаковываются
  // текстуры, и без единого слова это читается как «ничего не произошло».
  // sayBusy, а не say: маленький эффект успевает раньше, чем подпись нужна
  sayBusy('Собираю эффект…');
  // Файл пришёл с текстурами только открытого эффекта - этому свои, и
  // до постройки: эффект берёт текстуры в момент создания
  const mine = ++pickTurn;
  await loadEffectMaterials(item.key);
  if (mine !== pickTurn || !inSection()) return;
  resumePlay();
  withParticles((w) => w.setRootSystem(item.key));
  await panels(item.key);
  if (mine !== pickTurn) return;
  say('');
  if (!cpBox.hidden) cpFillIndexes();
}
