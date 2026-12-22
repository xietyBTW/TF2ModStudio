/*
 * FOV вида от первого лица: ползунок в углу кадра
 *
 * Все сцены от первого лица ставят камеру отсюда, поэтому и выбор у них один.
 * Число игровое (viewmodel_fov), откуда оно взялось - viewmodel_fov.py
 */

import * as api from './api.js';
import { t } from './i18n.js';
import { withViewer } from './stage.js';
import { work } from './layout.js';

const bar = document.getElementById('fovbar');
const range = document.getElementById('fov');
const value = document.getElementById('fovvalue');
const reset = document.getElementById('fovreset');

let rig = null;
//: Выбор на странице новее рига: сцена могла собираться, пока его меняли
let chosen = 0;

/** Ставит камеру сцены от первого лица */
export function setFpRig(w, next) {
  rig = { ...next, fov: chosen || next.fov };
  w.setViewRig(rig);
  range.value = rig.fov;
  value.value = rig.fov;
  showReset();
  bar.hidden = work.dataset.scene !== 'fp';
}

function turn(fov) {
  chosen = fov;
  rig = { ...rig, fov };
  value.value = fov;
  withViewer((w) => w.setViewRig(rig, true));
}

// Зажатая стрелка шлёт change на каждый шаг, а в настройки нужен последний
let saving = 0;
function save() {
  showReset();
  const own = rig.fov === rig.game_fov ? 0 : rig.fov;
  clearTimeout(saving);
  saving = setTimeout(() => api.setUiState('viewmodel_fov', own).catch(() => {}), 300);
}

/** Не во время движения: появившись, кнопка сдвинула бы ползунок под рукой */
function showReset() {
  reset.hidden = rig.fov === rig.game_fov;
  reset.title = t('Как в игре: {}').replace('{}', rig.game_fov);
}

range.addEventListener('input', () => turn(Number(range.value)));
range.addEventListener('change', save);
reset.addEventListener('click', () => {
  range.value = rig.game_fov;
  turn(rig.game_fov);
  save();
  range.focus();
});
document.addEventListener('scene:changed', () => {
  if (work.dataset.scene !== 'fp') bar.hidden = true;
});
