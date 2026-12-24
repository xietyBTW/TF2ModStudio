/*
 * Превью конструктора блеска: запрос кадров у Python и проигрыватель
 *
 * Пока узор правят, показывается черновик в низком качестве: он готов за
 * десятую секунды и успевает за ползунком. Кадры в качестве узора считаются,
 * когда правки затихли
 *
 * Одни и те же кадры видны полосой в пропорции оружия или на самой модели
 * (sheen-model-stage.js). Полоса бывает зеркальной: от первого лица оружие
 * видно слева
 */

import * as api from './api.js';
import { t } from './i18n.js';
import { isImage, loadImage } from './util.js';
import { still } from './motion.js';
import { contextMenu } from './menu.js';
import { el, button } from './sheen-ui.js';
import { createTransform } from './sheen-transform.js';
import { createModelStage } from './sheen-model-stage.js';
import { FPS, createFramePainter, createWeaponPainter, fitCanvas, paintBack } from './sheen-frames.js';

//: Пауза между проходами, секунды. Игровые 5 с держали бы плитку пустой
const REST = 0.6;
//: Сколько ждать тишины перед кадрами в полном качестве, мс
const SETTLE = 250;
const DRAFT = 'low';
//: Сколько видно сообщение под превью, мс
const TOLD = 6000;

//: Вид превью - между показами окна. aspect 0 - пропорция показанного оружия
const view = { model: false, left: false, back: 'weapon', speed: 1, aspect: 0 };

/**
 * `pattern` - SheenPattern. `onDropImage(file)` - картинку бросили на превью,
 * `onSheet()` - пришли новые кадры, `onPlayhead(pos)` - где идёт проход
 * (0..1, -1 - пауза между проходами), `onTransform()` - картинку слоя
 * подвинули, повернули или изменили размер рамкой на плитке, `onSide(left)` -
 * полосу показали с другой стороны.
 */
export function createPlayer(pattern, { onDropImage, onSheet, onPlayhead, onTransform, onSide }) {
  let alive = true;          // этот показ окна: после закрытия всё молчит
  const stage = el('div', 'sheenb__stage');
  const canvas = el('canvas', 'sheenb__canvas');
  const busy = el('span', 'sheenb__busy', t('Считаю…'));
  stage.append(canvas, busy, el('div', 'sheenb__drop', t('Отпустите - картинка станет слоем')));
  const xform = createTransform(stage, canvas, pattern, {
    onCommit: onTransform, onDrag: () => refresh(), mirrored: () => view.left });
  const note = el('p', 'sheenb__note');
  note.hidden = true;

  // Картинку можно бросить прямо на превью
  stage.addEventListener('dragover', (e) => {
    if (![...(e.dataTransfer?.types || [])].includes('Files')) return;
    e.preventDefault();
    stage.classList.add('is-over');
  });
  stage.addEventListener('dragleave', () => stage.classList.remove('is-over'));
  stage.addEventListener('drop', (e) => {
    e.preventDefault();
    stage.classList.remove('is-over');
    const file = [...(e.dataTransfer?.files || [])].find(isImage);
    if (file) onDropImage(file);
  });

  // Проигрыватель: кадр назад, играть, кадр вперёд и время прохода
  let sheet = null;          // {img, frames, cols, size, aspect}
  let clock = 0;
  let playing = !still();
  const play = button('', 'sheenb__play');
  const syncPlay = () => {
    play.textContent = playing ? '❚❚' : '▶';
    play.title = playing ? t('Пауза (пробел)') : t('Играть (пробел)');
    play.setAttribute('aria-label', play.title);
  };
  const setPlaying = (on) => { playing = on; syncPlay(); };
  const togglePlay = () => setPlaying(!playing);
  play.addEventListener('click', togglePlay);
  syncPlay();

  /** Время в пределах видимых кадров: кадр 0 игра не рисует */
  const setClock = (sec) => {
    clock = Math.max(1 / FPS, Math.min(sheet.frames / FPS - 1e-3, sec));
  };
  const step = (d) => {
    setPlaying(false);
    if (sheet) setClock((Math.floor(clock * FPS) + d + 0.5) / FPS);
  };
  const stepBack = button('◀', 'textbtn sheenb__step', t('Кадр назад'));
  const stepFwd = button('▶', 'textbtn sheenb__step', t('Кадр вперёд'));
  stepBack.addEventListener('click', () => step(-1));
  stepFwd.addEventListener('click', () => step(1));
  const clockOut = el('span', 'mono sheenb__clock');

  // Вид: полоса или модель, сторона, «было», а редкое - в меню
  let place = null;          // место плитки на модели (sheenStage), null - оружия нет
  let weapon = null;         // картинка оружия сбоку
  let model = null;
  const flat = button(t('Полосой'), 'tag');
  const solid = button(t('На модели'), 'tag');
  const side = button('', 'tag');
  const was = button(t('Было'), 'tag', t('Узор, каким его открыли (B)'));
  const more = button(t('Вид'), 'tag', t('Фон, скорость и пропорция полосы'));
  function syncView() {
    const on = view.model && Boolean(place);
    flat.hidden = solid.hidden = !place;
    flat.classList.toggle('is-active', !on);
    solid.classList.toggle('is-active', on);
    side.hidden = on;
    side.textContent = view.left ? t('Вид слева') : t('Вид справа');
    side.title = view.left ? t('Так оружие видно от первого лица') : t('Так оружие видно справа');
    was.classList.toggle('is-active', pattern.was);
    stage.classList.toggle('is-model', on);
    if (on && !model) {
      model = createModelStage(place, say);
      stage.prepend(model.box);
      if (sheet) model.show(sheet);
    }
    onSide(view.left && !on);
  }
  const setModel = (on) => {
    const other = view.aspect && view.model !== on;
    view.model = on;
    syncView();
    if (other) refresh();       // на модели чужая пропорция ни к чему
  };
  const setLeft = (on) => { view.left = on; syncView(); };
  const compare = () => { pattern.was = !pattern.was; syncView(); refresh(); };
  flat.addEventListener('click', () => setModel(false));
  solid.addEventListener('click', () => setModel(true));
  side.addEventListener('click', () => setLeft(!view.left));
  was.addEventListener('click', compare);
  more.addEventListener('click', async (e) => {
    const pick = (key, v, label) => ({ value: [key, v], label, checked: view[key] === v });
    const got = await contextMenu(e, [
      { heading: t('Скорость') },
      ...[0.25, 0.5, 1, 2].map((v) => pick('speed', v, `${v}×`)),
      { heading: t('Фон') },
      ...(weapon ? [pick('back', 'weapon', t('Силуэт оружия'))] : []),
      pick('back', 'metal', t('Металл')), pick('back', 'dark', t('Тёмный')),
      pick('back', 'light', t('Светлый')), pick('back', 'wood', t('Дерево')),
      { heading: t('Примерить на оружие') },
      pick('aspect', 0, t('Показанное')), pick('aspect', 1.2, t('Короткое, 1:1')),
      pick('aspect', 2.5, t('Среднее, 5:2')), pick('aspect', 5, t('Длинное, 5:1')),
      pick('aspect', 9, t('Клинок, 9:1')),
    ]);
    if (!got || !alive) return;
    view[got[0]] = got[1];
    if (got[0] === 'aspect') refresh();
  });

  const views = el('div', 'sheenb__views');
  views.append(flat, solid, side, was, more);
  const transport = el('div', 'sheenb__transport');
  transport.append(stepBack, play, stepFwd, views, clockOut);
  const box = el('div', 'sheenb__preview');
  box.append(stage, transport, note);
  syncView();
  api.sheenStage().catch(() => ({})).then(async (res) => {
    if (!alive || !res.uv) return;
    place = res;
    syncView();
    if (res.side) weapon = await loadImage(api.fileUrl(res.side));
  });

  /** Перемотка в долю прохода `f` (0..1) с паузой. Без кадров - false */
  function seek(f) {
    if (!sheet) return false;
    setPlaying(false);
    setClock(1 / FPS + f * (sheet.frames / FPS - 2 / FPS));
    return true;
  }

  //: Отрезок прохода, который крутится по кругу, null - весь
  let loop = null;

  // Кадры
  let version = 0;           // номер последней правки
  let drawn = 0;             // какая правка уже на плитке черновиком
  let drafting = false;
  let timer = null;

  function refresh() {
    version += 1;
    clearTimeout(timer);
    draft();
  }

  /** Черновики по одному: следующий - уже на самую свежую правку */
  async function draft() {
    if (drafting) return;
    drafting = true;
    while (alive && drawn !== version) {
      const mine = version;
      await load(DRAFT, mine, true);
      drawn = mine;
    }
    drafting = false;
    if (!alive || pattern.quality === DRAFT) { busy.hidden = true; return; }
    timer = setTimeout(full, SETTLE);
  }

  async function full() {
    const mine = version;
    busy.hidden = false;
    await load(pattern.quality, mine, false);
    if (mine === version) busy.hidden = true;
  }

  /** `late` - годится и ответ на правку, которую уже сменила новая: за
   *  ползунком видно движение, а не последнее положение */
  async function load(quality, mine, late) {
    let res;
    let img = null;
    try {
      // Гамму решает весь узор, даже когда в превью один слой «соло»
      const { spec, length } = pattern.preview(quality);
      res = await api.sheenPatternPreview(spec, length, pattern.was ? spec : pattern.spec(),
                                          view.model && place ? 0 : view.aspect);
      if (!res.error && !res.cancelled) img = await loadImage(api.fileUrl(res.image));
      if (!res.error && !res.cancelled && !img) res = { error: t('Кадры не загрузились.') };
    } catch (err) {
      res = { error: err.message };
    }
    if (!alive || (mine !== version && !late)) return;
    if (res.error) { say(res.error); return; }
    if (!img) return;
    const first = !sheet;
    sheet = { ...res, img };
    // Не играет - середина прохода: на краях узора ещё не видно
    if (first && !playing) clock = (sheet.frames / FPS) * 0.45;
    painter.reset();
    if (mine === version) {
      if (!pattern.was) {
        for (const key of ['moving', 'sizes']) pattern[key] = res[key] || [];
      }
      showNote();
    }
    model?.show(sheet);
    onSheet();                 // пропорция оружия известна точно только теперь
    sizeCanvas();
  }

  /** Строка под превью - только когда есть что сказать */
  function showNote() {
    if (told || !sheet) return;
    if (pattern.was) {
      put(t('Показан узор, каким его открыли.'), false);
    } else if (!sheet.weapon) {
      put(t('Оружие не выбрано: показана обычная пропорция ствола.'), false);
    } else {
      put('');
    }
  }

  function put(text, warn = true) {
    note.textContent = text;
    note.hidden = !text;
    note.classList.toggle('is-warn', Boolean(text) && warn);
  }

  //: Сообщение держится, пока его успеют прочесть: кадры приходят чаще
  let told = null;
  function say(text, warn = true) {
    clearTimeout(told);
    told = text ? setTimeout(() => { told = null; if (alive) { put(''); showNote(); } }, TOLD) : null;
    put(text, warn);
  }

  function sizeCanvas() {
    if (sheet) fitCanvas(canvas, stage.clientWidth, sheet.aspect, 230);
  }
  const resizer = new ResizeObserver(() => requestAnimationFrame(() => { if (alive) sizeCanvas(); }));
  resizer.observe(stage);

  const painter = createFramePainter();
  const onWeapon = createWeaponPainter();

  /** Время за `dt` секунд: весь проход с паузой или отрезок по кругу */
  function tick(dt) {
    const pass = sheet.frames / FPS;
    const [from, to] = loop ? [loop[0] * pass, loop[1] * pass] : [0, pass + REST];
    clock += dt * view.speed;
    if (clock >= to || clock < from) clock = from + Math.max(0, clock - to) % (to - from);
  }

  function paint(frame) {
    const ctx = canvas.getContext('2d');
    const { width: w, height: h } = canvas;
    const cover = frame > 0 && ((to) => painter.paint(to, sheet, frame, { tint: sheet.tint }, w, h));
    // Чужая пропорция - чужое оружие, своё под ней вытянулось бы
    if (view.back === 'weapon' && weapon && !view.aspect) { onWeapon(ctx, weapon, w, h, cover); return; }
    paintBack(ctx, w, h, view.back === 'weapon' ? 'metal' : view.back);
    if (cover) cover(ctx);
  }

  let last = performance.now();
  function draw(now) {
    if (!alive) return;
    const dt = Math.min(0.2, (now - last) / 1000);
    last = now;
    let frame = 0;
    if (sheet) {
      if (playing) tick(dt);
      const pass = sheet.frames / FPS;
      frame = clock < pass ? Math.min(sheet.frames - 1, Math.floor(clock * FPS)) : 0;
      clockOut.textContent = t(`${Math.min(clock, pass).toFixed(1)} / ${pass.toFixed(1)} с`);
    }
    if (view.model && model) model.hold(frame);
    else { paint(frame); xform.sync(); }
    onPlayhead(frame > 0 ? (frame - 1) / Math.max(1, sheet.frames - 2) : -1);
    requestAnimationFrame(draw);
  }

  return {
    box,
    get sheet() { return sheet; },
    refresh,
    seek,
    step,
    togglePlay,
    compare,
    /** Правка: дальше показывается сам узор, а не «было» */
    leaveCompare() { if (pattern.was) { pattern.was = false; syncView(); } },
    /** Показать полосу с той стороны, с которой слой читается */
    lookFrom(where) { if (where && !view.model) setLeft(where === 'left'); },
    toggleModel() { if (place) setModel(!view.model); },
    toggleSide() { if (!view.model) setLeft(!view.left); },
    /** Где проход сейчас, доля */
    get at() { return sheet ? Math.min(1, clock / (sheet.frames / FPS)) : 0; },
    /** Крутить только отрезок [от, до] в долях прохода, null - весь */
    set loop(range) { loop = range; },
    say,
    start() { requestAnimationFrame((now) => { last = now; draw(now); }); },
    dispose() {
      alive = false;
      clearTimeout(timer);
      clearTimeout(told);
      model?.dispose();
      resizer.disconnect();
    },
  };
}
