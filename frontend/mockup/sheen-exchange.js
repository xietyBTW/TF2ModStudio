/*
 * Обмен узорами: код в буфере, файл .tf2sheen и гифка прохода
 * (sheen_share.py). Картинки слоёв едут внутри кода и файла
 */

import * as api from './api.js';
import { t } from './i18n.js';
import { ask } from './ask.js';
import { chooseFile } from './util.js';
import { contextMenu } from './menu.js';

//: Начало кода узора: по нему его узнают в буфере
export const CODE = 'TF2SHEEN1.';
export const FILE = '.tf2sheen';

/** `adopt(found)` - открыть полученный узор {name, length, spec},
 *  `say(text, warn)` - строка под превью */
export function createExchange(pattern, { adopt, say }) {
  const send = async (request) => {
    const res = await request.catch((err) => ({ error: err.message }));
    if (res.error) say(res.error);
    return res.error ? null : res;
  };
  async function take(from) {
    const found = await send(api.sheenPatternImport(from));
    if (found) await adopt(found);
  }
  async function copy() {
    const res = await send(api.sheenPatternCode(pattern.spec(), pattern.name, pattern.length));
    if (!res) return;
    try {
      await navigator.clipboard.writeText(res.code);
      say(t('Код узора в буфере обмена.'), false);
    } catch { say(t('Буфер обмена недоступен, сохраните узор файлом.')); }
  }
  async function save(kind) {
    say(t('Сохраняю…'), false);
    const res = await send(api.sheenPatternExport(pattern.spec(), pattern.name, pattern.length, kind));
    if (!res) return;
    say(t(`Сохранено: ${res.path}`), false);
    api.revealExportFile(res.path).catch(() => {});
  }
  const openFile = async (file) => {
    if (!file) return;
    try {
      await take({ path: await api.upload(file) });
    } catch (err) { say(err.message); }
  };

  return {
    take,
    openFile,
    async menu(e) {
      const pick = await contextMenu(e, [
        { value: 'copy', label: t('Скопировать код') },
        { value: 'file', label: t('Сохранить файлом') },
        { value: 'gif', label: t('Сохранить гифкой') },
        null,
        { value: 'paste', label: t('Вставить код') },
        { value: 'open', label: t('Открыть файл') },
      ]);
      if (pick === 'copy') await copy();
      else if (pick === 'file' || pick === 'gif') await save(pick);
      else if (pick === 'open') await openFile(await chooseFile(FILE));
      else if (pick === 'paste') {
        const code = await ask({ title: t('Код узора'), value: '', ok: t('Открыть') });
        if (code) await take({ code });
      }
    },
  };
}
