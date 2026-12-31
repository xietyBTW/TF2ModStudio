/*
 * Блеск Killstreak на модели в кадре
 *
 * Свой блеск из VMT виден сразу после сохранения. Игровой включают кнопкой
 * в углу кадра: он зависит от покупки игрока, и сам показываться не должен.
 * Что и чем красить, решает Python (app/sheen_view.py), рисует вьювер
 * (js/viewer_sheen.js).
 */

import * as api from './api.js';
import { withViewer } from './stage.js';
import { contextMenu } from './menu.js';
import { t } from './i18n.js';

const button = document.getElementById('sheenbtn');
const bar = document.getElementById('sheenbar');
const dot = button.querySelector('.paint__dot');

//: 'own' - только свой из VMT, 'off' - ничего, иначе id купленного блеска
let shown = 'own';
let gaps = false;
let timer = null;
//: Номер последнего запроса: ответ на прежнее состояние не нужен
let seq = 0;

/** Пересобрать блеск: сменилась модель, команда, стиль или VMT */
export function refreshSheen(delay = 120) {
  clearTimeout(timer);
  timer = setTimeout(run, delay);
}

/** Предмета в кадре больше нет: и кнопки, и ответа на прошлый запрос */
export function dropSheen() {
  clearTimeout(timer);
  seq += 1;
  bar.hidden = true;
}

async function run() {
  const mine = ++seq;
  const bought = shown === 'own' || shown === 'off' ? '' : shown;
  const [res, schema] = await Promise.all([api.sheenScene(bought), api.sheenBuilderSchema()])
    .catch(() => [{ looks: [], stock: false }, null]);
  if (mine !== seq) return;
  const own = res.looks.some((look) => look.own);
  bar.hidden = !own && !res.stock;
  const looks = shown === 'off' ? [] : res.looks;
  withViewer((w) => w.setSheen?.({ gaps, looks: looks.map(viewerLook) }));
  button.classList.toggle('is-active', looks.length > 0);
  const paid = schema?.sheens.find((s) => s.id === bought);
  dot.hidden = !paid;
  if (paid) {
    dot.style.setProperty('--c', paid.red);
    dot.style.setProperty('--c2', paid.blue);
  }
}

/** Блеск из ответа Python в том виде, в каком его ждёт вьювер */
export const viewerLook = (look) => ({
  ...look,
  sheet: { ...look.sheet, url: api.fileUrl(look.sheet.image) },
  cube: look.cube ? api.fileUrl(look.cube) : '',
});

button.addEventListener('click', async (e) => {
  const schema = await api.sheenBuilderSchema();
  const pick = (value, label, extra) => ({ value, label, checked: shown === value, ...extra });
  const value = await contextMenu(e, [
    pick('own', t('Из VMT')),
    pick('off', t('Не показывать')),
    null,
    { heading: t('Купленный блеск') },
    ...schema.sheens.map((s) => pick(s.id, s.label, { colours: [s.red, s.blue] })),
    null,
    { value: 'gaps', label: t('Паузы как в игре'), checked: gaps },
  ]);
  if (value === null) return;
  if (value === 'gaps') gaps = !gaps;
  else shown = value;
  refreshSheen(0);
});
