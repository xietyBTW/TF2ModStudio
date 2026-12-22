/*
 * Банки краски из игры: одна сетка на шапку, одежду рук и брелок
 */

import * as api from './api.js';
import { t } from './i18n.js';

let list = null;

/** [{key, name, red, blu}], спрашиваются один раз за сеанс */
export async function loadPaints() {
  list = list || await api.paints();
  return list;
}

/** Уже спрошенные банки, до ответа - пусто */
export const paintsNow = () => list || [];

/** Кнопка «Без краски» и сетка банок. `chosen` - выбранная банка или null,
 *  `pick` получает банку, а от «Без краски» null */
export function paintCans(chosen, pick) {
  const none = document.createElement('button');
  none.type = 'button';
  none.className = 'textbtn textbtn--sm paints__none' + (chosen ? '' : ' is-active');
  none.textContent = t('Без краски');
  none.addEventListener('click', () => pick(null));
  const grid = document.createElement('div');
  grid.className = 'paints__grid';
  grid.append(...paintsNow().map((p) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'swatch' + (p === chosen ? ' is-active' : '');
    b.title = p.name;
    b.setAttribute('aria-label', p.name);
    b.style.setProperty('--c', p.red);
    b.style.setProperty('--c2', p.blu);
    b.addEventListener('click', () => pick(p));
    return b;
  }));
  return [none, grid];
}

/** Банка по цветам, записанным в работе: [красный, синий] */
export const paintOf = (colors) => (colors && colors.length
  ? paintsNow().find((p) => p.red === colors[0] && p.blu === colors[1]) || null : null);
