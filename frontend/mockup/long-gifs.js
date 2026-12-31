/*
 * Анимацию такой длины игра не прочитает
 *
 * Гифку можно исправить (как, решает Python в gif_fit), а готовый VTF идёт в
 * мод как есть, и про него только предупреждаем.
 */

import { ask } from './ask.js';
import { t } from './i18n.js';

//: Длиннее окно не читают
const SHOWN = 3;

const fill = (template, values) => values.reduce((s, v) => s.replace('{}', v), t(template));

/** Файлы по одному: имя, что сейчас и строка `about` */
function listed(items, about) {
  const lines = items.slice(0, SHOWN).map((one) => [
    one.name,
    fill('Сейчас: {}x{}, кадров {}', [...one.size, one.frames]),
    about(one),
  ].join('\n'));
  if (items.length > SHOWN) lines.push(fill('…и ещё {}', [items.length - SHOWN]));
  return lines;
}

/** `items` - ответ сборки confirm_vtfs. true - собирать как есть */
export async function askLongVtfs(items) {
  return Boolean(await ask({
    title: t('VTF слишком длинный для игры'),
    text: [t('Игра не прочитает такую текстуру. Готовый VTF приложение не меняет: уменьшите размер или число кадров в программе, где его делали.'),
      ...listed(items, (v) => fill('Предел при таком размере, кадров: {}', [v.limit]))].join('\n\n'),
    ok: t('Собрать как есть'),
  }));
}

/** `items` - ответ сборки confirm_gifs. true - согласны на исправление */
export async function askLongGifs(items, ok) {
  return Boolean(await ask({
    title: t('Гифка слишком длинная для игры'),
    text: [t('Игра не прочитает такую текстуру. Приложение уменьшит её размер или число кадров, скорость анимации останется прежней.'),
      ...listed(items, (g) => fill('Станет: {}x{}, кадров {}', [...g.to_size, g.to_frames]))].join('\n\n'),
    ok: t(ok),
  }));
}
