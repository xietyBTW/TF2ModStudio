/*
 * Превью конструктора блеска: запрос кадров у Python и проигрыватель
 *
 * Пока узор правят, показывается черновик в низком качестве: он готов за
 * десятую секунды и успевает за ползунком. Кадры в качестве узора считаются,
 * когда правки затихли
 */

import * as api from './api.js';
import { t } from './i18n.js';
import { loadImage } from './util.js';
import { still } from './motion.js';
import { el, button } from './sheen-ui.js';
import { createTransform } from './sheen-transform.js';
import { FPS, createFramePainter, fitCanvas, paintBack } from './sheen-frames.js';

//: Пауза между проходами, секунды. Игровые 5 с держали бы плитку пустой
const REST = 0.6;
//: Сколько ждать тишины перед кадрами в полном качестве, мс
const SETTLE = 250;
const DRAFT = 'low';

/**
 * `pattern` - SheenPattern. `onDropImage(file)` - картинку бросили на превью,
 * `onSheet()` - пришли новые кадры, `onPlayhead(pos)` - где идёт проход
 * (0..1, -1 - пауза между проходами), `onTransform()` - картинку слоя
 * подвинули, повернули или изменили размер рамкой на плитке.
 */
export function createPlayer(pattern, { onDropImage, onSheet, onPlayhead, onTransform }) {
  let alive = true;          // этот показ окна: после закрытия всё молчит
  const stage = el('div', 'sheenb__stage');
  const canvas = el('canvas', 'sheenb__canvas');
  const busy = el('span', 'sheenb__busy', t('Считаю…'));
  stage.append(canvas, busy, el('div', 'sheenb__drop', t('Отпустите - картинка станет слоем')));
  const xform = createTransform(stage, canvas, pattern, { onCommit: onTransform, onDrag: () => refresh() });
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
    const file = [...(e.dataTransfer?.files || [])].find((f) => f.type.startsWith('image/'));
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
  const transport = el('div', 'sheenb__transport');
  transport.append(stepBack, play, stepFwd, clockOut);
  const box = el('div', 'sheenb__preview');
  box.append(stage, transport, note);

  /** Перемотка в долю прохода `f` (0..1) с паузой. Без кадров - false */
  function seek(f) {
    if (!sheet) return false;
    setPlaying(false);
    setClock(1 / FPS + f * (sheet.frames / FPS - 2 / FPS));
    return true;
  }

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
      res = await api.sheenPatternPreview({ layers: pattern.previewLayers(), quality },
                                          pattern.length, pattern.spec());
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
      pattern.needs = res.needs || [];
      pattern.moving = res.moving || [];
      showNote();
    }
    onSheet();                 // пропорция оружия известна точно только теперь
    sizeCanvas();
  }

  /** Строка под превью - только когда есть что сказать */
  function showNote() {
    const lost = (sheet.lost || []).map((i) => pattern.layerName(i));
    if (lost.length) {
      say(t(`В игре не будет видно: ${lost.join(', ')}. Тёмные цвета не уживаются со светлыми в одном узоре.`));
    } else if (!sheet.weapon) {
      say(t('Оружие не выбрано: показана обычная пропорция ствола.'), false);
    } else {
      say('');
    }
  }

  function say(text, warn = true) {
    note.textContent = text;
    note.hidden = !text;
    note.classList.toggle('is-warn', Boolean(text) && warn);
  }

  function sizeCanvas() {
    if (sheet) fitCanvas(canvas, stage.clientWidth, sheet.aspect, 230);
  }
  const resizer = new ResizeObserver(() => requestAnimationFrame(() => { if (alive) sizeCanvas(); }));
  resizer.observe(stage);

  const painter = createFramePainter();
  let last = performance.now();
  function draw(now) {
    if (!alive) return;
    const dt = Math.min(0.2, (now - last) / 1000);
    last = now;
    const ctx = canvas.getContext('2d');
    const w = canvas.width;
    const h = canvas.height;
    paintBack(ctx, w, h);
    let pos = -1;
    if (sheet) {
      const pass = sheet.frames / FPS;
      if (playing) clock = (clock + dt) % (pass + REST);
      const frame = clock < pass ? Math.min(sheet.frames - 1, Math.floor(clock * FPS)) : 0;
      clockOut.textContent = t(`${Math.min(clock, pass).toFixed(1)} / ${pass.toFixed(1)} с`);
      if (frame > 0) {
        painter.paint(ctx, sheet, frame, { cold: sheet.palette === 'cold' }, w, h);
        pos = (frame - 1) / Math.max(1, sheet.frames - 2);
      }
    }
    xform.sync();
    onPlayhead(pos);
    requestAnimationFrame(draw);
  }

  return {
    box,
    get sheet() { return sheet; },
    refresh,
    seek,
    togglePlay,
    say,
    start() { requestAnimationFrame((now) => { last = now; draw(now); }); },
    dispose() {
      alive = false;
      clearTimeout(timer);
      resizer.disconnect();
    },
  };
}
