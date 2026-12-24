/*
 * «Мои узоры» в конструкторе блеска: поиск, избранное, копия, имя, удаление и
 * слои чужого узора поверх нынешнего
 */

import * as api from './api.js';
import { t } from './i18n.js';
import { ask } from './ask.js';
import { contextMenu } from './menu.js';
import { el, button } from './sheen-ui.js';
import { search, setPicture, tile } from './sheen-presets.js';

const FIND_FROM = 7;

/** `open(id)` - открыть узор, `addLayers(id)` - взять его слои, `onDelete(id)` -
 *  узора в списке больше нет, `say(text)` - ошибка */
export function createMine(pattern, { open, addLayers, onDelete, say }) {
  const box = el('section', 'sheenb__presets');
  const find = Object.assign(el('input', 'input sheenb__find'), { type: 'search', placeholder: t('Поиск') });
  find.setAttribute('aria-label', t('Поиск'));
  const grid = el('div', 'sheenb__tiles');
  const note = el('p', 'sheenb__note');
  box.append(el('h3', 'sheenb__propstitle', t('Мои узоры')), note, find, grid);
  let list = [];
  let thumbs = {};

  async function run(request) {
    const res = await request.catch((err) => ({ error: err.message }));
    if (res.error) say(res.error);
    await refresh();
  }

  async function menu(e, p) {
    const pick = await contextMenu(e, [
      { value: 'open', label: t('Открыть') },
      { value: 'add', label: t('Добавить его слои'), disabled: pattern.full },
      null,
      { value: 'fav', label: p.fav ? t('Убрать из избранного') : t('В избранное') },
      { value: 'copy', label: t('Копия') },
      { value: 'name', label: t('Переименовать') },
      { value: 'delete', label: t('Удалить') },
    ]);
    if (pick === 'open') open(p.id);
    else if (pick === 'add') addLayers(p.id);
    else if (pick === 'fav') await run(api.sheenPatternUpdate(p.id, { fav: !p.fav }));
    else if (pick === 'copy') await run(api.sheenPatternDuplicate(p.id, t(`${p.name} (копия)`)));
    else if (pick === 'name') {
      const name = await ask({ title: t('Имя узора'), value: p.name });
      if (!name?.trim()) return;
      if (p.id === pattern.id) pattern.rename(name.trim());
      await run(api.sheenPatternUpdate(p.id, { name: name.trim() }));
    } else if (pick === 'delete') {
      if (!await ask({ title: t('Удалить узор'), text: t(`«${p.name}» пропадёт из списка узоров.`), ok: t('Удалить') })) return;
      await run(api.sheenPatternDelete(p.id));
      onDelete(p.id);
    }
  }

  function render() {
    find.hidden = list.length < FIND_FROM;
    note.textContent = list.length ? t('Щелчок открывает узор, остальное - правой кнопкой.')
      : t('Здесь появятся сохранённые узоры.');
    grid.replaceChildren(...search(list, find.value, (p) => p.name).map((p) => {
      const b = tile(p.name);
      b.classList.toggle('is-active', p.id === pattern.id);
      if (p.fav) b.lastChild.prepend(el('span', 'sheenb__fav', t('Избранное')));
      b.addEventListener('click', () => open(p.id));
      b.addEventListener('contextmenu', (e) => menu(e, p));
      const more = button('⋯', 'textbtn sheenb__tilemore', t('Ещё'));
      more.setAttribute('aria-label', t('Ещё'));
      more.addEventListener('click', (e) => menu(e, p));
      const cell = el('div', 'sheenb__cell');
      cell.append(b, more);
      setPicture(b, thumbs[p.id]);
      return cell;
    }));
  }
  find.addEventListener('input', render);

  async function refresh() {
    const [got, pics] = await Promise.all([api.sheenPatterns().catch(() => ({})),
                                           api.sheenPatternThumbs().catch(() => ({}))]);
    list = got.patterns || [];
    thumbs = pics.thumbs || {};
    render();
  }
  return { box, render: refresh };
}
