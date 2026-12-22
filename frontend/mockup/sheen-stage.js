/*
 * Проигрыватель блеска в форме эффекта: плитка в пропорциях оружия
 *
 * Кадры считает Python (sheen_effect_preview), цвет и яркость кладёт страница,
 * поэтому их правка видна сразу, без нового запроса
 */

import * as api from './api.js';
import { t } from './i18n.js';
import { loadImage } from './util.js';
import { still } from './motion.js';
import { node } from './effect-fields.js';
import { FPS, createFramePainter, fitCanvas, paintBack } from './sheen-frames.js';

//: Пауза между проходами, секунды. Игровые 5 с держали бы плитку пустой
const REST = 0.6;

/** `lookAt(palette, time)` - вид блеска сейчас (sheen-look.js) */
export function createSheenStage(lookAt) {
  const canvas = node('canvas', { className: 'sheenf__canvas' });
  const busy = node('span', { className: 'sheenf__busy', textContent: t('Считаю…'), hidden: true });
  const stage = node('div', { className: 'sheenf__stage' }, canvas, busy);
  const play = node('button', { type: 'button', className: 'sheenb__play' });
  const note = node('p', { className: 'sheenf__note' });
  const box = node('div', { className: 'sheenf__preview' }, stage,
                   node('div', { className: 'sheenf__foot' }, play, note));

  let alive = true;
  let sheet = null;
  let playing = !still();
  let clock = 0;
  let color = 0;
  let dirty = true;
  let timer = 0;
  let latest = 0;
  const painter = createFramePainter();

  const syncPlay = () => {
    play.textContent = playing ? '❚❚' : '▶';
    play.title = playing ? t('Пауза') : t('Играть');
    play.setAttribute('aria-label', play.title);
  };
  play.addEventListener('click', () => { playing = !playing; syncPlay(); });
  syncPlay();

  // Через кадр: холст меняет высоту самой плитки, и наблюдатель ругался бы на петлю
  const resizer = new ResizeObserver(() => requestAnimationFrame(() => {
    if (sheet) fitCanvas(canvas, stage.clientWidth, sheet.aspect, 300, 70);
    dirty = true;
  }));
  resizer.observe(stage);

  let last = performance.now();
  function draw(now) {
    if (!alive) return;
    requestAnimationFrame(draw);
    const dt = Math.min(0.2, (now - last) / 1000);
    last = now;
    if (!sheet || (!playing && !dirty)) return;
    dirty = false;
    const pass = sheet.frames / FPS;
    if (playing) { clock = (clock + dt) % (pass + REST); color += dt; }
    const ctx = canvas.getContext('2d');
    paintBack(ctx, canvas.width, canvas.height);
    const frame = clock < pass ? Math.floor(clock * FPS) : 0;
    if (frame > 0) {
      painter.paint(ctx, sheet, Math.min(frame, sheet.frames - 1), lookAt(sheet.palette, color),
                    canvas.width, canvas.height);
    }
  }
  requestAnimationFrame(draw);

  async function request(pattern, length) {
    const mine = ++latest;
    busy.hidden = false;
    let res;
    let img = null;
    try {
      res = await api.sheenEffectPreview(pattern, length);
      if (!res.error && !res.cancelled) img = await loadImage(`${api.fileUrl(res.image)}&v=${mine}`);
    } catch (err) {
      res = { error: err.message };
    }
    if (!alive || mine !== latest) return;
    busy.hidden = true;
    if (res.error) { note.textContent = res.error; return; }
    if (!img) return;
    sheet = { ...res, img };
    painter.reset();
    // На паузе - середина прохода: на краях узора ещё не видно
    clock = playing ? 0 : (sheet.frames / FPS) * 0.45;
    fitCanvas(canvas, stage.clientWidth, sheet.aspect, 300, 70);
    dirty = true;
    if (!still()) canvas.animate([{ opacity: 0.25 }, { opacity: 1 }], { duration: 260, easing: 'ease-out' });
  }

  return {
    box,
    /** Другой узор или длина. `wait` - пауза для ползунка */
    show(pattern, length, wait = 0) {
      clearTimeout(timer);
      timer = setTimeout(() => request(pattern, length), wait);
    },
    /** Сменился цвет или яркость */
    touch() { dirty = true; },
    say(text) { note.textContent = text; },
    dispose() {
      alive = false;
      clearTimeout(timer);
      resizer.disconnect();
    },
  };
}
