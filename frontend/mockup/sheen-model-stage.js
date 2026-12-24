/*
 * Узор конструктора прямо на модели: второе окно вьювера с тем же оружием
 *
 * Место плитки на модели даёт Python (sheen_stage), кадры - те же, что на
 * полосе. Окно создаётся при первом показе: до него оно не стоит ничего
 */

import * as api from './api.js';
import { t } from './i18n.js';
import { showCopy } from './preview.js';
import { still } from './motion.js';
import { el } from './sheen-ui.js';

/** `place` - ответ sheenStage(). `onState(text)` - что сказать, пока модели нет */
export function createModelStage(place, onState) {
  const box = el('iframe', 'sheenb__model');
  box.title = t('Узор на модели');
  box.src = '/viewer/viewer3d.html';
  let alive = true;
  let view = null;           // окно вьювера с моделью
  let sheet = null;

  box.addEventListener('load', async () => {
    const w = box.contentWindow;
    if (!alive || !w?.loadModelFromContent) return;
    w.setLanguage(api.lang());
    w.setViewerBackground(getComputedStyle(box).backgroundColor);
    w.setMotion(!still());
    w.setTightFrame(true);
    try {
      if (!await showCopy(w, () => alive)) return;
    } catch (err) { onState(err.message); return; }
    view = w;
    onState('');
    if (sheet) show(sheet);
  }, { once: true });

  /** Новые кадры: ответ sheenPatternPreview */
  function show(next) {
    sheet = next;
    view?.setSheen({ looks: [{
      gain: place.gain, level: place.level, uv: place.uv, meshes: Object.keys(place.uv), cube: '',
      tint: sheet.tint,
      rainbow: null, pause: 0, own: true,
      sheet: { frames: sheet.frames, cols: sheet.cols, cell_w: sheet.cell_w, cell_h: sheet.cell_h,
               url: api.fileUrl(sheet.image) },
    }] });
  }

  return {
    box,
    show,
    /** Кадр прохода, 0 - блеска нет */
    hold(frame) { view?.holdSheen(sheet ? frame / Math.max(1, sheet.frames - 1) : 0); },
    dispose() { alive = false; view = null; box.remove(); },
  };
}
