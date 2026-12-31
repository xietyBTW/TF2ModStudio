/*
 * Меню инструментов над кадром
 *
 * Набор пунктов зависит от раздела (`applyToolsMenu` в каталоге): у эффекта
 * свои, у предмета свои. Здесь только то, что пункты делают.
 */

import * as api from './api.js';
import { ask } from './ask.js';
import { askOverwrite } from './overwrite.js';
import { chooseFile } from './util.js';
import { particles, say, sayError } from './stage.js';
import { notifyApp } from './app-note.js';
import { mergeMods } from './merge-dialog.js';
import { loadPcf, pSystem, currentFile } from './particles/index.js';
import { fillPcfFiles, ownPcfs } from './catalog.js';
import { floating, panel, closeCat } from './layout.js';

// Инструменты: пока подключён экспорт UV-шаблона - он нужен, чтобы глазами
// сверить, куда какой кусок текстуры садится на модель
document.getElementById('tools').addEventListener('click', async (e) => {
  const item = e.target.closest('.menu__item');
  if (!item) return;
  tools.hidden = true;

  if (item.dataset.tool === 'folder') {
    const res = await api.exportFolder();
    if (res.error) notifyApp(res.error, 'error');
    return;
  }
  if (item.dataset.tool === 'open') {
    // Файл с диска кладём во временную папку и грузим оттуда: Python берёт
    // путь, а страница пути к выбранному файлу не знает и знать не должна
    const file = await chooseFile('.pcf');
    if (!file) return;
    say(`Загрузка ${file.name}…`);
    try {
      await loadPcf(await api.upload(file), file.name);
    } catch (err) {
      sayError(`Не удалось открыть: ${err.message}`);
    }
    return;
  }
  if (item.dataset.tool === 'new') {
    const name = await ask({ title: 'Новый файл эффектов',
                             text: 'Имя латиницей: оно же станет именем файла в моде',
                             value: 'my_effects' });
    if (!name) return;
    const res = await api.newParticleFile(name);
    if (res.error) { notifyApp(res.error, 'error'); return; }
    await fillPcfFiles();
    await loadPcf(res.key, res.name);
    return;
  }
  if (item.dataset.tool === 'save') {
    // Свой файл сохраняется на место, без вопроса куда
    const own = ownPcfs.has(currentFile());
    // Имя без папки: относительный путь Python кладёт в папку экспорта
    const path = own ? currentFile() : await ask({ title: 'Куда сохранить PCF',
                                                   value: (pSystem || 'effect') + '.pcf' });
    if (!path) return;
    const res = await askOverwrite((overwrite) => api.saveParticles(path, overwrite));
    if (!res) return;
    if (res.error) notifyApp(res.error, 'error');
    else notifyApp(`Сохранено: ${res.path} (${res.size} Б)`);
    return;
  }
  if (item.dataset.tool === 'ref' || item.dataset.tool === 'ref-ai') {
    const forAi = item.dataset.tool === 'ref-ai';
    say('Сбор справочника…');
    // Какие модули отыгрывает превью, знает только его движок: без этого
    // справочник не может пометить остальные как previewed=false
    const supported = particles()?.implementedModules?.() ?? null;
    const res = await api.particleReference(forAi, supported);
    if (res.error) notifyApp(res.error, 'error');
    else notifyApp(`Справочник сохранён: ${res.path}`);
    return;
  }

  if (item.dataset.tool === 'uv') {
    say('Построение UV-шаблона…');
    const res = await api.exportUv(1024);
    if (res.error) notifyApp(res.error, 'error');
    return;
  }

  // Извлечение модели двухшаговое: сначала Python готовит файлы во временной
  // папке, потом человек выбирает, что сохранить (событие extract_files)
  if (item.dataset.tool === 'model') {
    say('Извлечение модели…');
    const res = await api.extractModel();
    if (res.error) notifyApp(res.error, 'error');
    return;
  }

  if (item.dataset.tool === 'texture') {
    const res = await api.extractTexture();
    if (res.error) { notifyApp(res.error, 'error'); return; }
    // У тела персонажа текстур два десятка - какие брать, решает человек
    if (res.need_textures) {
      const picked = await ask({
        title: 'Какие текстуры извлечь',
        list: res.need_textures, multi: true, chosen: res.need_textures,
        ok: 'Извлечь',
      });
      if (!picked || !picked.length) return;
      const again = await api.extractTexture(picked);
      if (again.error) notifyApp(again.error, 'error');
      return;
    }
    say('Извлечение текстуры…');
    return;
  }

  if (item.dataset.tool === 'merge') { await mergeMods(); return; }
});

// Меню инструментов
export const tools = document.getElementById('tools');
document.getElementById('opentools').addEventListener('click', (e) => {
  e.stopPropagation();
  tools.hidden = !tools.hidden;
});
document.addEventListener('click', (e) => {
  if (!tools.hidden && !e.target.closest('.menu')) tools.hidden = true;
});

document.addEventListener('keydown', (e) => {
  if (e.key !== 'Escape') return;
  if (!tools.hidden) { tools.hidden = true; return; }
  if (floating() && !panel().hidden) { panel().hidden = true; return; }
  closeCat();
});
