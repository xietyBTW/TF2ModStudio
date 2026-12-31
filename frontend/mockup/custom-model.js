/*
 * Своя модель и её QC
 *
 * Замена включается самим фактом загрузки - отдельной галочки нет ни здесь, ни
 * в приложении. Тип модели («готова» / «только геометрия») решает всё
 * дальнейшее, поэтому спрашиваем до показа.
 */

import * as api from './api.js';
import { ask } from './ask.js';
import { chooseFile } from './util.js';
import { t } from './i18n.js';
import { say, sayBusy, sayError, viewer, withViewer } from './stage.js';
import { applyView, lastView, refreshView, reloadSceneIfFp } from './preview.js';
import { closeParts } from './parts.js';
import { contextMenu } from './menu.js';
import { work } from './layout.js';

//: Гирлянды оружия - отдельные модели, и заменить можно каждую
const GARLANDS = { xmas: 'Праздничная гирлянда', festivizer: 'Гирлянда фестивайзера' };

//: Приставка цели «снаряд» в выборе, что заменить: `shell:<группа>`
const SHELL = 'shell:';
//: Приставка цели «состояние»: `state:<номер>:<группа>`
const STATE = 'state:';

/** Группы-снаряды показанной модели: все (замена) или со своей моделью (возврат) */
function shellGroups(st, ownOnly) {
  return (st.bodygroups || []).filter((g) => g.projectile && (!ownOnly || g.custom))
    .map((g) => g.name);
}

/** Состояния модели (целый / надкушенный Далокош) пунктами выбора: все,
 *  которым можно дать модель, или только со своей */
function stateTargets(st, ownOnly) {
  const groups = (st.bodygroups || []).filter((g) => g.own);
  return groups.flatMap((g) => g.variants
    .map((name, i) => ({ name, i }))
    .filter(({ i }) => g.own[i] !== null && (!ownOnly || g.own[i]))
    // Шаблоном целиком: словарь переведёт и подпись состояния внутри. Групп
    // несколько - с именем группы, как в ряду под кадром
    .map(({ name, i }) => ({
      label: t(groups.length > 1 ? `Состояние ${g.name}: ${name}` : `Состояние: ${name}`),
      value: `${STATE}${i}:${g.name}` })));
}

/** `state:<номер>:<группа>` -> [группа, номер] */
const stateOf = (value) => {
  const rest = value.slice(STATE.length);
  const at = rest.indexOf(':');
  return [rest.slice(at + 1), Number(rest.slice(0, at))];
};

/**
 * Что заменить или убрать: само оружие, одну из его гирлянд, заряженный
 * снаряд или состояние модели. Вопрос - только когда выбирать есть из чего;
 * `kinds` - виды гирлянд.
 */
async function pickTarget(title, withModel, kinds, ok, shells = [], states = []) {
  const list = [
    ...(withModel ? [{ label: 'Само оружие', value: '' }] : []),
    ...kinds.map((kind) => ({ label: GARLANDS[kind] || kind, value: kind })),
    // Снаряд, заряженный в оружие (граната, ракета, стрела): своя деталь
    // модели, меняется отдельно от самого оружия
    ...shells.map((group) => ({ label: 'Снаряд в оружии', value: `${SHELL}${group}` })),
    // Состояние, которое игра переключает сама: у каждого своя геометрия
    ...states,
  ];
  if (list.length < 2) return list.length ? list[0].value : null;
  return ask({ title, list, ok });
}

/** Возвращает игровую модель (или стоковую гирлянду) вместо своей */
export async function dropModel() {
  const st = lastView || {};
  const kind = await pickTarget('Что вернуть к игровому?', Boolean(st.has_custom),
                                st.decor_models || [], 'Убрать', shellGroups(st, true),
                                stateTargets(st, true));
  if (kind === null) return;
  if (kind.startsWith(STATE)) {
    closeParts();
    dropFitSave();          // отложенная подгонка ушла бы уже без модели
    const res = await api.dropStateModel(...stateOf(kind));
    if (res.error) { sayError(res.error); return; }
    applyView(res);
    say('Состояние снова игровое');
    await reloadSceneIfFp();
    return;
  }
  if (kind.startsWith(SHELL)) {
    const res = await api.dropPartModel(kind.slice(SHELL.length));
    if (res.error) { sayError(res.error); return; }
    applyView(res);
    say('Снаряд снова игровой');
    return;
  }
  if (kind) {
    await leaveDecorFit();
    const res = await api.dropDecorModel(kind);
    if (res.error) { sayError(res.error); return; }
    applyView(res);            // сцену в руках пересоберёт приезд гирлянды
    say('Гирлянда снова стоковая');
    return;
  }
  dropFitSave();            // подгонки больше не будет - и записывать нечего
  const res = await api.dropCustomModel();
  if (res.error) { sayError(res.error); return; }
  say('Своя модель убрана');
  refreshView();
  await reloadSceneIfFp();
}

// Своя модель и её QC
// Замена включается самим фактом загрузки: отдельной галочки нет ни здесь, ни
// в приложении. Тип модели («готова» / «только геометрия») решает всё
// дальнейшее, поэтому спрашиваем до показа

/**
 * Файл модели. В окне приложения - системный выбор с фильтром по тому, что
 * приложение умеет (список у Python), и путь настоящий: MTL и текстуры OBJ,
 * .bin у glTF находятся рядом сами. В обычном браузере - свой выбор с тем
 * же фильтром и загрузка копии. null - отмена
 */
export async function chooseModelPath() {
  const res = await api.pickFile('model');
  if (res.error) { sayError(res.error); return null; }
  if (res.path !== undefined) return res.path || null;
  const file = await chooseFile((res.extensions || []).join(','));
  return file ? api.upload(file) : null;
}

/**
 * SMD - из Blender; OBJ/GLB/glTF - «из интернета», их приложение разбирает
 * само
 */
export async function replaceModel() {
  // У оружия с гирляндами заменить можно и её: каждая замена своя, так что
  // оружие и гирлянда меняются вместе - просто двумя заходами
  const kind = await pickTarget('Что заменить?', true,
                                (lastView || {}).festive_options || [], 'Выбрать файл',
                                shellGroups(lastView || {}, false),
                                stateTargets(lastView || {}, false));
  if (kind === null) return;
  const path = await chooseModelPath();
  if (!path) return;

  say(`Конвертация ${path.split(/[\\/]/).pop()}…`);
  if (kind.startsWith(STATE)) { await replaceState(kind, path); return; }
  if (kind.startsWith(SHELL)) { await replaceShell(kind.slice(SHELL.length), path); return; }
  if (kind) { await replaceGarland(kind, path); return; }
  const first = await api.loadCustomModel(path);
  if (first.error) { sayError(first.error); return; }

  let keep = true;
  if (first.ask_keep) {
    const answer = await ask({
      title: 'Как использовать модель?',
      text: first.materials.length
        ? 'Материалы модели: ' + first.materials.join(', ')
        : 'Материалов в модели не нашлось.',
      list: [
        { label: 'Со своими материалами и костями',
          value: 'keep',
          hint: 'Каждый материал модели получит свой слот текстуры. Кости с игровыми именами оживут в анимациях, свои кости модели останутся в ней. QC можно править. Для моделей, сделанных под этот предмет' },
        { label: 'Только форма - материалы предмета',
          value: 'geometry',
          hint: 'Все материалы модели схлопнутся в материал предмета: одна текстура на всё, кости игровые. Для моделей с сайта и простых замен' },
      ],
      ok: 'Загрузить',
    });
    // Отменили - модель не менялась (вопрос задан до конвертации), а
    // подпись «Конвертация…» иначе висела в кадре без конца
    if (!answer) { say(''); return; }
    keep = answer === 'keep';
  }

  const res = await api.loadCustomModel(path, keep);
  if (res.error) { sayError(res.error); return; }
  const notes = [keep ? 'Своя модель: материалы её собственные'
                      : 'Своя модель: геометрия ваша, текстуры игровые'];
  // Что приложение сделало само: скульпт из интернета упрощён до лимита
  // игры, базовый цвет из файла лёг в слоты
  if (res.simplified) {
    notes.push(`упрощено: ${res.simplified[0]} → ${res.simplified[1]} треугольников`);
  }
  if (res.textures) notes.push(`текстур из файла: ${res.textures}`);
  // Каждую заметку переводим отдельно: склеенную строку словарь не узнаёт
  say(notes.map(t).join('; '));
  refreshView();
  await reloadSceneIfFp();
}

/** Своя модель снаряда: кость игрового. SMD - как выставлен, на материале
 *  оружия; OBJ/GLB - по габаритам игрового, со своим материалом и картинкой
 *  из файла, когда приедет модель (Python: load_part_model) */
async function replaceShell(group, path) {
  const res = await api.loadPartModel(group, path);
  if (res.error) { sayError(res.error); return; }
  applyView(res);
  const notes = [res.texture ? 'Свой снаряд в оружии: текстура из файла'
                             : 'Свой снаряд в оружии'];
  if (res.simplified) {
    notes.push(`упрощено: ${res.simplified[0]} → ${res.simplified[1]} треугольников`);
  }
  // Каждую заметку переводим отдельно: склеенную строку словарь не узнаёт
  say(notes.map(t).join('; '));
}

/** Своя модель состояния: кости и материал игрового состояния, сразу в кадре
 *  (Python: bodygroups_editor.load_state_model) */
async function replaceState(kind, path) {
  closeParts();             // части размечены по основному состоянию
  const res = await api.loadStateModel(...stateOf(kind), path);
  if (res.error) { sayError(res.error); return; }
  applyView(res);
  // OBJ/GLB получает свой материал: своя карточка, картинка из файла или серая.
  // Главная карточка - только у своей модели всего оружия
  const notes = [t(res.own_material
    ? (res.texture ? 'Своя модель состояния: свой материал, текстура из файла'
                   : 'Своя модель состояния: свой материал')
    : (res.texture ? 'Своя модель состояния: текстура из файла' : 'Своя модель состояния'))];
  if (res.simplified) {
    notes.push(t(`упрощено: ${res.simplified[0]} → ${res.simplified[1]} треугольников`));
  }
  say(notes.join('; '));
  await reloadSceneIfFp();
}

/** Своя модель гирлянды: кости стоковой, материалы свои */
async function replaceGarland(kind, path) {
  await leaveDecorFit();
  const res = await api.loadDecorModel(kind, path);
  if (res.error) { sayError(res.error); return; }
  applyView(res);            // сцену в руках пересоберёт приезд гирлянды
  say(res.textures ? t(`Своя гирлянда; текстур из файла: ${res.textures}`) : 'Своя гирлянда');
}

// Подгонка своей модели и гирлянды
// Значения - в осях SMD оружия (Y вверх, ствол по +Z), теми же, что запекает
// Python. Вьювер крутит модель сам и сразу (гизмо в кадре, как в Blender);
// SMD пересобирается после паузы в правке - он нужен только сборке и виду от
// первого лица. Значок «Подогнать модель» в кадре включает режим: призрак оригинала в
// кадре, гизмо и палитра поверх кадра, как у частей. Режимы частей и
// подгонки взаимоисключающие: у обоих свой захват мыши в кадре
//
// Цель подгонки две: своя модель ('model') и гирлянда праздничной версии
// ('decor') - её сдвигают под свою модель, чтобы огоньки легли на неё, а не
// висели там, где их повесила бы стоковая. Панель и клавиши у них общие,
// числа и запись - у каждой свои

const fitPanel = document.getElementById('fitpanel');
const fitBtn = document.getElementById('fitbtn');
const partsBtn = document.getElementById('parts');
const FIT_FIELDS = ['fit-scale', 'fit-rx', 'fit-ry', 'fit-rz', 'fit-x', 'fit-y', 'fit-z'];
const fitEl = (id) => document.getElementById(id);
let fitTimer = null;
let fitOn = false;
let fitAvailable = false;
//: Что подгоняют сейчас и последние числа каждой цели (null - единица).
//: 'state' - своя модель показанного состояния. Когда в кадре предмета
//: только оно (`gizmo`), вьювер подгоняет его как свою модель оружия (гизмо,
//: G/R/S, призрак), иначе - числами, и каждая правка пересобирает кадр
let fitTarget = 'model';
const fitValues = { model: null, decor: null, state: null };
//: Показанное состояние со своей моделью: {group, variant, fit, gizmo} или null
let stateFit = null;

//: Состояние крутит вьювер сам: в кадре предмета только оно
const stateGizmo = () => Boolean(stateFit && stateFit.gizmo
  && (work.dataset.scene || 'item') === 'item');
//: Цель во вьювере: у состояния с гизмо - своя модель
const viewerTarget = (target) => (target === 'state' ? 'model' : target);

const partsOpen = () => !document.getElementById('partsbar').hidden;
export const isFitOn = () => fitOn;
export const isDecorFitOn = () => fitOn && fitTarget === 'decor';

function fitRead() {
  const n = (id, d = 0) => { const v = Number(fitEl(id).value); return Number.isFinite(v) ? v : d; };
  const scale = n('fit-scale', 1) > 0 ? n('fit-scale', 1) : 1;
  return { scale, rotate: [n('fit-rx'), n('fit-ry'), n('fit-rz')],
           offset: [n('fit-x'), n('fit-y'), n('fit-z')] };
}

function fitWrite(fit) {
  const f = fit || { scale: 1, rotate: [0, 0, 0], offset: [0, 0, 0] };
  const vals = [f.scale, ...f.rotate, ...f.offset];
  FIT_FIELDS.forEach((id, i) => { fitEl(id).value = vals[i]; });
}

/** Кнопка подгонки доступна, когда в кадре своя модель; `fit` - её числа */
export function showFit(fit) {
  fitAvailable = Boolean(fit);
  if (!fit && fitTarget === 'model') setFitMode(false);
  fitButtons();
  // Без подгонки вьювер тоже надо вернуть в ноль: иначе старый трансформ
  // пережил бы смену модели
  applyTarget('model', fit);
}

/** Своя модель показанного состояния и её поправка (`sf`, null - нет) */
export function showStateFit(sf) {
  stateFit = sf || null;
  fitValues.state = stateFit ? stateFit.fit : null;
  if (!stateFit && fitTarget === 'state') setFitMode(false);
  if (fitOn && fitTarget === 'state') {
    if (!fitPending) fitWrite(fitValues.state);
    // Другое состояние со своей моделью: гизмо - только если в кадре оно одно
    const gizmo = stateGizmo();
    withViewer((w) => {
      if (!w.setFitMode) return;
      w.setFitMode(gizmo, 'model');
      if (gizmo) w.setFitTool(currentTool());
    });
    syncDecorButtons();
  }
  // В кадре основа состояния без подгонки - подгонку кладёт вьювер, как у
  // своей модели оружия (Python: BodygroupsEditor.view_overrides)
  if (stateGizmo() && !fitAvailable) {
    const f = stateFit.fit;
    withViewer((w) => w.setFitTransform
      && w.setFitTransform(f.scale, f.rotate, f.offset, false, 'model'));
  }
  fitButtons();
}

/**
 * Гирлянда показана (`available`) и её подгонка (`fit`, null - стоковая).
 * Вьюверу числа отдаются всегда: гирлянда пересобирается при каждом показе,
 * и без них вставала бы на стоковое место.
 */
export function showDecorFit(fit, available) {
  if (!available && fitTarget === 'decor') setFitMode(false);
  applyTarget('decor', available ? fit : null);
}

/** Числа цели - во вьювер, а в поля только если её сейчас и правят. Пока
 *  человек крутит гизмо, ответ сервера его не перебивает */
function applyTarget(target, fit) {
  fitValues[target] = fit || null;
  if (fitOn && fitTarget === target) {
    if (fitPending) return;              // своя правка ещё не записана
    fitWrite(fit);
  }
  const f = fit || { scale: 1, rotate: [0, 0, 0], offset: [0, 0, 0] };
  withViewer((w) => w.setFitTransform
    && w.setFitTransform(f.scale, f.rotate, f.offset, false, target));
}

/** Закрывает подгонку гирлянды, дождавшись записи её чисел */
export async function leaveDecorFit() {
  const writing = flushFitSave();           // забирает отложенное сразу
  if (fitOn && fitTarget === 'decor') setFitMode(false);
  await writing;
}

/** Подгонка гирлянды: включает режим с целью «гирлянда» или гасит его */
export function toggleDecorFit() {
  if (fitOn && fitTarget === 'decor') { setFitMode(false); return; }
  setFitMode(false);
  setFitMode(true, 'decor');
}

//: «Обтянуть» есть только у гирлянды на своей модели (preview-variants.js)
let decorWrap = false;

export function setDecorWrap(on) {
  decorWrap = Boolean(on);
  syncDecorButtons();
}

/** «Гнуть», «Выпрямить» и «Обтянуть» - только у гирлянды, автоподгонка к
 *  оригиналу - только у своей модели */
function syncDecorButtons() {
  fitPanel.querySelectorAll('[data-decor]').forEach((b) => {
    b.hidden = fitTarget !== 'decor' || (b.dataset.decor === 'custom' && !decorWrap);
  });
  // Автоподгонка - своей модели оружия и своей модели состояния
  fitPanel.querySelectorAll('[data-model]').forEach((b) => {
    b.hidden = fitTarget !== 'model' && fitTarget !== 'state';
  });
  // Гизмо у состояния - только когда в кадре предмета оно одно
  fitPanel.querySelectorAll('.ptools__btn[data-tool]').forEach((b) => {
    if (fitTarget === 'state' && !stateGizmo()) b.hidden = true;
    else if (!('decor' in b.dataset)) b.hidden = false;
  });
}

/** Кнопки режимов: каждая прячется, пока включён другой режим */
function fitButtons() {
  fitBtn.hidden = !(fitAvailable || stateFit) || partsOpen();
  if (fitOn) partsBtn.hidden = true;
}

function setFitMode(on, target = 'model') {
  const next = Boolean(on);
  if (next === fitOn) return;
  fitOn = next;
  if (fitOn) {
    // Кнопка «Подогнать модель» - своя модель оружия, а без неё - своя
    // модель показанного состояния
    fitTarget = target === 'decor' ? 'decor'
      : (fitAvailable || !stateFit ? 'model' : 'state');
    closeParts();
    fitWrite(fitValues[fitTarget]);
    syncDecorButtons();
    if (fitTarget !== 'decor' && currentTool() === 'bend') markTool('scale');
  }
  fitPanel.hidden = !fitOn;
  fitBtn.classList.toggle('is-active', fitOn && fitTarget !== 'decor');
  const aim = fitTarget;
  const gizmo = aim !== 'state' || stateGizmo();
  withViewer((w) => {
    // Выключать - всегда: состояние могли сменить, и гизмо прежнего
    // осталось бы во вьювере на новой модели
    if (!w.setFitMode || (fitOn && !gizmo)) return;
    w.setFitMode(fitOn, viewerTarget(aim));
    if (fitOn) w.setFitTool(currentTool());
  });
  if (fitOn) fitButtons();
  // «Разделить на части» возвращается по общему правилу. Строго после записи:
  // иначе состояние вернуло бы числа до последнего движения гизмо
  else {
    fitTarget = 'model';
    flushFitSave().then(refreshView);
  }
  document.dispatchEvent(new CustomEvent('fit:changed'));
}

fitBtn.addEventListener('click', () => setFitMode(!fitOn));
fitEl('fit-done').addEventListener('click', () => setFitMode(false));
// Части открываются - подгонка уходит первой (capture: раньше их обработчика)
partsBtn.addEventListener('click', () => setFitMode(false), true);
document.addEventListener('parts:changed', fitButtons);

function currentTool() {
  const b = fitPanel.querySelector('.ptools__btn[data-tool].is-active');
  return b ? b.dataset.tool : 'scale';
}

function markTool(tool) {
  fitPanel.querySelectorAll('.ptools__btn[data-tool]').forEach(
    (b) => b.classList.toggle('is-active', b.dataset.tool === tool));
  fitEl('fit-radius-box').hidden = tool !== 'bend';
}

fitPanel.addEventListener('click', (e) => {
  const b = e.target.closest('.ptools__btn[data-tool]');
  if (!b) return;
  markTool(b.dataset.tool);
  withViewer((w) => w.setFitTool && w.setFitTool(b.dataset.tool));
});

let fitPending = null;    // {target, fit} - числа, которые ждут записи

function fitSave(f) {
  // Другая цель - сначала записать прежнюю: иначе её правка потерялась бы
  if (fitPending && fitPending.target !== fitTarget) flushFitSave();
  clearTimeout(fitTimer);
  fitValues[fitTarget] = f;
  // Состояние - то, что правили, а не то, что окажется в кадре к записи
  fitPending = { target: fitTarget, fit: f, gizmo: stateGizmo(),
                 state: stateFit && { group: stateFit.group, variant: stateFit.variant } };
  fitTimer = setTimeout(flushFitSave, 600);
}

/**
 * Записать ожидающую подгонку сейчас. Зовут перед всем, что читает SMD или
 * состояние: выход из режима перечитывает числа у Python, а сцена в руках
 * собирается из SMD - оба видели бы правку до последнего движения.
 */
export async function flushFitSave() {
  clearTimeout(fitTimer);
  fitTimer = null;
  const pending = fitPending;
  fitPending = null;
  if (!pending) return;
  try {
    if (pending.target === 'state') {
      if (!pending.state) return;
      // SMD состояния пересобирается. С гизмо кадр уже показывает подгонку
      // сам, без него - модель в кадре пересобирается вместе с SMD
      if (!pending.gizmo) sayBusy('Подгонка состояния…');
      const res = await api.setStateFit(pending.state.group, pending.state.variant,
                                        pending.fit, !pending.gizmo);
      if (res.error) { sayError(res.error); return; }
      applyView(res);
      if (!pending.gizmo) say('');
      await reloadSceneIfFp();
      return;
    }
    const res = pending.target === 'decor'
      ? await api.setDecorFit(pending.fit)
      : await api.setCustomFit(pending.fit);
    if (res && res.error) sayError(res.error);
  } catch (err) {
    sayError(err.message);
  }
}

/**
 * Предмет сменился: отложенная запись подгонки принадлежала прошлому и на
 * новом либо падала ошибкой, либо запекла бы чужие числа в его модель.
 * Последние полсекунды правки теряются - они же и не были ещё записаны.
 */
export function dropFitSave() {
  clearTimeout(fitTimer);
  fitTimer = null;
  fitPending = null;
}

function fitPush(save = true, animate = false) {
  const f = fitRead();
  const aim = fitTarget;
  if (aim !== 'state' || stateGizmo()) {
    withViewer((w) => w.setFitTransform
      && w.setFitTransform(f.scale, f.rotate, f.offset, animate, viewerTarget(aim)));
  }
  if (save) fitSave(f);
}

for (const id of FIT_FIELDS) {
  fitEl(id).addEventListener('input', () => fitPush());
  // Пустое поле и масштаб меньше нуля читаются иначе, чем написаны
  fitEl(id).addEventListener('change', () => fitWrite(fitRead()));
}
// Сброс - с движением: видно, откуда и куда вернулась модель
fitEl('fit-reset').addEventListener('click', () => { fitWrite(null); fitPush(true, true); });
// Автоподгонка к оригиналу: числа считает Python и сам их записывает, сюда
// они приходят ответом - с движением, как сброс. Отложенная ручная правка
// больше не нужна: её перекрывает расчёт
fitEl('fit-auto').addEventListener('click', async () => {
  dropFitSave();
  sayBusy('Подгоняю модель к оригиналу…');
  const state = fitTarget === 'state' && stateFit;
  const res = state ? await api.autoFitState(state.group, state.variant)
                    : await api.autoFitCustomModel();
  if (res.error) { sayError(res.error); return; }
  fitValues[fitTarget] = res.fit;
  fitWrite(res.fit);
  if (state) {
    applyView(res);
    await reloadSceneIfFp();
  }
  fitPush(false, true);
  say('Модель встала на место оригинала - подправьте, если нужно');
});

// Те же клавиши на странице: фокус после щелчка по кнопке остаётся у неё, а
// не у кадра. Как в Blender: G/R/S начинают операцию - модель идёт за
// мышью, X/Y/Z ограничивают ось, клик подтверждает, Esc отменяет; Esc без
// операции (или Enter) закрывает подгонку. В полях ввода буквы - текст, там
// не перехватываем
const FIT_KEYS = { KeyG: 'translate', KeyR: 'rotate', KeyS: 'scale' };
const FIT_AXES = { KeyX: 'x', KeyY: 'y', KeyZ: 'z' };
document.addEventListener('keydown', (e) => {
  if (!fitOn || e.ctrlKey || e.metaKey || e.altKey) return;
  const tag = (e.target && e.target.tagName) || '';
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
  const w = viewer();
  if (e.code === 'Escape') { if (!(w && w.cancelFitOp && w.cancelFitOp())) setFitMode(false); return; }
  if (e.code === 'Enter') { setFitMode(false); return; }
  if (fitTarget === 'state' && !stateGizmo()) return;   // гизмо нет - только числа
  if (FIT_AXES[e.code]) { if (w && w.setFitAxis) w.setFitAxis(FIT_AXES[e.code]); return; }
  const tool = FIT_KEYS[e.code];
  if (!tool || !w || !w.startFitOp) return;
  e.preventDefault();
  w.startFitOp(tool);
});

// Изгибы гирлянды
// Вьювер гнёт сам и после каждого движения присылает весь список, пишем его
// по очереди - ответы не должны обгонять друг друга
let bendWrite = Promise.resolve();
//: Сколько списков ещё пишется. Пока > 0, состояние от Python старше того,
//: что во вьювере, и отдавать его вьюверу нельзя: он откатил бы последний
//: изгиб, а следующий дописал бы к откаченному - и тот пропал бы совсем
let bendsPending = 0;

function saveBends(bends) {
  bendsPending += 1;
  bendWrite = bendWrite.then(async () => {
    try {
      await api.setDecorBends(bends);
    } catch (err) {
      sayError(err.message);
    } finally {
      bendsPending -= 1;
    }
  }).then(refreshView);
}

/** Дождаться записи всех изгибов: иначе запоздалый список лёг бы поверх
 *  того, что пришло после него */
export const flushBends = () => bendWrite;

fitEl('fit-straighten').addEventListener('click', () => {
  withViewer((w) => w.setDecorBends && w.setDecorBends([]));
  saveBends([]);
});

fitEl('fit-radius').addEventListener('input', () => {
  const r = Number(fitEl('fit-radius').value);
  withViewer((w) => w.setBendRadius && w.setBendRadius(r));
});

/** Изгибы из состояния - вьюверу (отмена, возврат работы, новая гирлянда) */
export function showDecorBends(bends) {
  if (bendsPending) return;
  withViewer((w) => w.setDecorBends && w.setDecorBends(bends || []));
}

/** Гизмо в кадре сдвинули: числа и SMD - за ним */
export function bindFitViewer(w) {
  w.onDecorBends = (bends) => saveBends(bends);
  w.onBendRadius = (r) => { fitEl('fit-radius').value = Math.round(r * 10) / 10; };
  w.onFitChanged = (f, target = 'model') => {
    if (!fitOn || target !== viewerTarget(fitTarget)) return;
    fitWrite(f);
    fitSave(f);
  };
  w.onFitTool = (tool) => markTool(tool);
}

// Редактор QC
const qcDlg = document.getElementById('qcdlg');
const qcText = document.getElementById('qc-text');
let qcSaved = '';

function qcSay(text, kind = '') {
  const el = document.getElementById('qc-status');
  el.textContent = text;
  el.className = 'label vmt__status' + (kind ? ' is-' + kind : '');
}

export async function openQcEditor() {
  const res = await api.qcText();
  if (res.error) { sayError(res.error); return; }
  qcText.value = res.text;
  qcSaved = qcText.value;
  document.getElementById('qc-state').textContent =
    res.edited ? 'своя правка' : 'авто-QC';
  qcSay(res.edited ? 'Показана ваша правка' : 'Показан исправленный авто-QC');
  document.getElementById('qc-reset').hidden = !res.edited;
  qcDlg.showModal();
  qcText.scrollTop = 0;
  qcText.setSelectionRange(0, 0);
}

document.getElementById('qc-save').addEventListener('click', async () => {
  const sent = qcText.value;
  const res = await api.saveQc(sent);
  if (res.error) { qcSay(res.error, 'bad'); return; }
  qcSaved = sent;
  document.getElementById('qc-reset').hidden = !res.edited;
  document.getElementById('qc-state').textContent = res.edited ? 'своя правка' : 'авто-QC';
  qcSay('Сохранено', 'good');
});

document.getElementById('qc-reset').addEventListener('click', async () => {
  await api.saveQc('');
  const res = await api.qcText();
  qcText.value = res.text || '';
  qcSaved = qcText.value;
  document.getElementById('qc-reset').hidden = true;
  document.getElementById('qc-state').textContent = 'авто-QC';
  qcSay('Возвращён авто-QC');
});

async function closeQc() {
  if (qcText.value !== qcSaved && !await ask({
    title: 'Правка QC не сохранена',
    text: 'Закрыть окно и потерять её?',
    ok: 'Закрыть без сохранения',
  })) return;
  qcDlg.close();
}
document.getElementById('qc-close').addEventListener('click', closeQc);
// Не через cancel: второе подряд нажатие Chromium закрывает без него
qcDlg.addEventListener('keydown', (e) => {
  if (e.key !== 'Escape') return;
  e.preventDefault();
  closeQc();
});

// По коду клавиши, а не по символу: в русской раскладке S - это «ы»
qcText.addEventListener('keydown', (e) => {
  if ((e.ctrlKey || e.metaKey) && e.code === 'KeyS') {
    e.preventDefault();
    document.getElementById('qc-save').click();
  }
});

// Меню «Модель» под вьюпортом. Его пункты - спрятанные кнопки: видимость
// каждой по-прежнему решают data-cond и applyView, меню берёт видимые
const menuBtn = document.getElementById('modelmenu');
const menuItems = [...document.querySelectorAll('#modelmenu-items > .textbtn')];
const MODEL_ACTIONS = { replace: replaceModel, qc: openQcEditor, drop: dropModel };
const actionOf = (b) => (b.id === 'dropmodel' ? 'drop' : b.dataset.cond);

const syncModelMenu = () => { menuBtn.hidden = menuItems.every((b) => b.hidden); };
new MutationObserver(syncModelMenu).observe(
  document.getElementById('modelmenu-items'), { attributes: true, subtree: true,
                                                attributeFilter: ['hidden'] });
syncModelMenu();

menuBtn.addEventListener('click', async () => {
  const r = menuBtn.getBoundingClientRect();
  // Меню - под кнопкой, а не там, где щёлкнули
  const at = { preventDefault() {}, clientX: r.left, clientY: r.bottom + 4 };
  const chosen = await contextMenu(at, menuItems.filter((b) => !b.hidden).map(
    (b) => ({ label: b.textContent.trim(), value: actionOf(b), hint: b.title || '' })));
  MODEL_ACTIONS[chosen]?.();
});
