/*
 * Вопрос перед заменой мода в папке экспорта
 *
 * Когда спрашивать, решает Python (src/app/export_names.py), а окно одно на
 * все сборки: предмета, звуков, частиц и объединения
 */

import { ask } from './ask.js';

/** send(можно заменить) - запрос сборки. Возвращает его ответ, null - отказ */
export async function askOverwrite(send) {
  const res = await send(false);
  if (!res.confirm_overwrite) return res;
  const go = await ask({
    title: 'Заменить файл?',
    text: `${res.confirm_overwrite}\nТакой файл уже есть, и вернуть его после замены нельзя. Чтобы оставить оба, выберите другое имя.`,
    ok: 'Заменить',
  });
  return go ? send(true) : null;
}
