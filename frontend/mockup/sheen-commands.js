/*
 * Команды конструктора блеска: что умеет окно с клавиатуры и из меню слоя.
 * Как они слушаются и показываются - sheen-actions.js
 */

import { t } from './i18n.js';
import { wholePass } from './sheen-tools.js';

//: Слои, взятые Ctrl+C: переживают открытие другого узора
let taken = [];

/** `win` - действия окна: changed, player, travel, pasteLayers, save, add,
 *  help, random, rename, refreshLayers */
export function builderCommands(pattern, win) {
  const { player } = win;
  const has = () => Boolean(pattern.current);
  const redraw = () => win.changed({ list: true });
  const at = () => pattern.selected;
  const layer = (id, label, code, keys, run, more = {}) => ({
    id, group: 'layer', label, code, keys, run: () => { run(); }, on: has, ...more });
  const grab = () => { taken = [structuredClone(pattern.current)]; };
  const drop = () => { pattern.remove(at()); redraw(); };
  const edge = (side) => () => { pattern.setEdge(side, player.at); redraw(); };

  return [
    layer('solo', () => (pattern.solo === at() ? t('Показывать все слои') : t('Только этот слой в превью')),
      'KeyS', 'S', () => { pattern.toggleSolo(at()); win.refreshLayers(); }, { help: t('Только этот слой в превью') }),
    layer('hide', () => (pattern.current?.on === false ? t('Показать слой') : t('Скрыть слой')),
      'KeyH', 'H', () => { pattern.current.on = !pattern.current.on; redraw(); }, { help: t('Скрыть слой') }),
    layer('rename', t('Переименовать'), 'F2', 'F2', win.rename),
    layer('copy', t('Копировать'), 'mod+KeyC', 'Ctrl+C', grab, { rule: true }),
    layer('cut', t('Вырезать'), 'mod+KeyX', 'Ctrl+X', () => { grab(); drop(); }),
    // Клавишу ловит событие paste: в буфере может быть картинка или код узора
    layer('paste', t('Вставить'), [], 'Ctrl+V', () => win.pasteLayers(taken),
      { on: () => taken.length > 0 && !pattern.full }),
    layer('twin', t('Копия рядом'), 'mod+KeyD', 'Ctrl+D', () => { pattern.duplicate(at()); redraw(); },
      { on: () => has() && !pattern.full }),
    layer('up', t('Выше'), 'alt+ArrowUp', 'Alt+↑', () => { pattern.move(at(), at() - 1); redraw(); },
      { rule: true, on: () => at() > 0 }),
    layer('down', t('Ниже'), 'alt+ArrowDown', 'Alt+↓', () => { pattern.move(at(), at() + 1); redraw(); },
      { on: () => has() && at() < pattern.layers.length - 1 }),
    layer('from', t('Начать с бегунка'), 'BracketLeft', '[', edge('start')),
    layer('till', t('Закончить на бегунке'), 'BracketRight', ']', edge('end')),
    layer('whole', t('На весь проход'), 'KeyW', 'W', () => {
      [pattern.layers[at()]] = wholePass([pattern.current]);
      redraw();
    }),
    layer('delete', t('Удалить'), ['Delete', 'Backspace'], 'Del', drop, { rule: true }),
    layer('prev', t('Слой выше'), 'ArrowUp', '↑', () => { pattern.selected -= 1; win.refreshLayers(); },
      { hidden: true, on: () => at() > 0 }),
    layer('next', t('Слой ниже'), 'ArrowDown', '↓', () => { pattern.selected += 1; win.refreshLayers(); },
      { hidden: true, on: () => has() && at() < pattern.layers.length - 1 }),

    { group: 'pattern', label: t('Отменить'), code: 'mod+KeyZ', keys: 'Ctrl+Z', run: () => win.travel(-1) },
    { group: 'pattern', label: t('Вернуть отменённое'), code: ['mod+KeyY', 'mod+shift+KeyZ'], keys: 'Ctrl+Y',
      run: () => win.travel(1) },
    { group: 'pattern', label: t('Сохранить и остаться'), code: 'mod+KeyS', keys: 'Ctrl+S', run: win.save },
    { group: 'pattern', label: t('Новый слой'), code: 'KeyA', keys: 'A', run: win.add },
    { group: 'pattern', label: t('Случайный узор'), code: 'KeyR', keys: 'R', run: win.random },

    { group: 'view', label: t('Играть или пауза'), code: 'Space', keys: t('Пробел'), run: player.togglePlay },
    { group: 'view', label: t('Кадр назад'), code: 'ArrowLeft', keys: '←', run: () => player.step(-1) },
    { group: 'view', label: t('Кадр вперёд'), code: 'ArrowRight', keys: '→', run: () => player.step(1) },
    { group: 'view', label: t('К началу прохода'), code: 'Home', keys: 'Home', run: () => player.seek(0) },
    { group: 'view', label: t('Полоса или модель'), code: 'KeyM', keys: 'M', run: () => player.toggleModel() },
    { group: 'view', label: t('Сторона полосы'), code: 'KeyL', keys: 'L', run: () => player.toggleSide() },
    { group: 'view', label: t('Сравнить с открытым узором'), code: 'KeyB', keys: 'B', run: player.compare },
    { group: 'view', label: t('Клавиши'), code: ['F1', 'shift+Slash'], keys: 'F1', run: win.help },
  ];
}
