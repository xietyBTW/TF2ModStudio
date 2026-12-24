/*
 * Настройки выбранного слоя в конструкторе блеска: имя, цвет, главные поля
 * вида и свёрнутые группы общих. Какие поля главные и как они сгруппированы,
 * решает Python (sheen_layers)
 */

import * as api from './api.js';
import { t } from './i18n.js';
import { chooseFile } from './util.js';
import { el, button } from './sheen-ui.js';
import { row, fieldRow } from './sheen-fields.js';
import { colourRows } from './sheen-color.js';
import { pictureFields } from './sheen-pattern.js';
import { MIN_SPAN } from './sheen-tools.js';

//: Только то, что читает сборка (Pillow): SVG и HEIC она не откроет
export const IMAGE_TYPES = '.png,.jpg,.jpeg,.gif,.bmp,.webp,.tga';
//: Такому слою цвет не нужен: он только режет слои под собой
const SHAPE_ONLY = new Set(['mask', 'cut']);
const drawn = (l) => l.type === 'image' || l.type === 'text';
const swept = (l) => (drawn(l) ? l.mode === 'reveal' || (l.type === 'text' && l.mode === 'type') : l.show !== 'still');
//: Поля, от которых при этих значениях ничего не меняется, спрятаны
const USED = {
  spacing: (l) => l.count > 1,
  trail: (l) => l.count > 1,
  waves: (l) => l.wave > 0,
  bounce: (l) => l.repeat > 1,
  angle: (l) => swept(l) && !(l.type === 'grid' && l.show !== 'sweep') && !(l.type === 'text' && l.mode === 'type'),
  width: (l) => (drawn(l) ? l.mode === 'reveal' : l.type !== 'grid' || l.show === 'sweep'),
  play: (l, moving) => moving,
  // Одна строка на обе: ширину и высоту меняет рамка на превью
  wide: (l) => l.wide !== 1 || l.tall !== 1,
  tall: () => false,
  pos_x: (l) => l.type !== 'text' || l.mode !== 'run',
  rot: (l) => l.type !== 'text' || l.mode !== 'run',
  wobble_n: (l) => l.wobble > 0,
};

//: Раскрытые группы - между слоями и показами окна
const opened = new Set();

/** Колбэки: `changed({list})` - правка слоя (list - перерисовать строки),
 *  `syncColour()` - обновить цвет выбранного слоя в списке, `say` - ошибка,
 *  `onSide(side)` - выбрали, с какой стороны слой читается */
export function createProps(pattern, schema, { changed, syncColour, say, onSide }) {
  const box = el('section', 'sheenb__props');
  let mark = () => {};

  function render() {
    const layer = pattern.current;
    mark = () => {};
    if (!layer) { box.replaceChildren(); return; }
    const type = pattern.types[layer.type];
    const built = [];
    const groups = [];
    const sync = () => {
      built.forEach(([f, node]) => {
        node.hidden = Boolean(USED[f.key]) && !USED[f.key](layer, pattern.moving[pattern.selected]);
      });
      groups.forEach((g) => g.mark());
    };
    const edited = () => { sync(); changed(); };
    const add = (f) => {
      const node = f.view === 'image' ? imageRow(layer, f)
        : f.view === 'free' ? freeRow(layer, f, edited)
          : fieldRow(layer, f, f.key === 'side' ? () => { onSide(layer.side); edited(); } : edited);
      built.push([f, node]);
      return node;
    };
    const common = (key) => schema.common.find((f) => f.key === key);

    /** Свёрнутая группа: сколько в ней изменено и возврат к началу */
    function group(id, label, fields, ...extra) {
      const sum = el('summary', 'label', label);
      const count = el('span', 'sheenb__count');
      const back = button(t('Сбросить'), 'textbtn textbtn--sm');
      back.addEventListener('click', (e) => {
        e.preventDefault();
        fields.forEach((f) => { layer[f.key] = structuredClone(type.defaults[f.key]); });
        render();
        changed({ list: true });
      });
      sum.append(count, back);
      const node = el('details', 'sheenb__tuning');
      node.open = opened.has(id);
      node.addEventListener('toggle', () => { if (node.open) opened.add(id); else opened.delete(id); });
      node.append(sum, ...extra, ...fields.map(add));
      groups.push({ mark: () => {
        const n = fields.filter((f) => layer[f.key] !== type.defaults[f.key]).length;
        count.textContent = n ? String(n) : '';
        back.hidden = !n;
      } });
      return node;
    }

    let colour = [];
    if (!SHAPE_ONLY.has(layer.blend)) {
      colour = colourRows(pattern, schema, row, {
        changed: () => { syncColour(); changed(); },
        redraw: () => { render(); syncColour(); changed(); },
      });
    }
    const main = type.main.map((key) => add(type.fields.find((f) => f.key === key)));
    const rest = type.fields.filter((f) => !type.main.includes(f.key));
    // Смешивание меняет и цвет, и метку слоя в списке
    const blend = fieldRow(layer, common('blend'), () => { render(); changed({ list: true }); });
    const power = fieldRow(layer, common('power'), edited);

    box.replaceChildren(titleRow(layer), ...colour, power, ...main,
      ...(rest.length ? [group('kind', t('Ещё настройки'), rest)] : []),
      ...schema.groups.map((g) => group(g.id, g.label, g.keys.map(common),
        ...(g.id === 'time' ? [timeRow(layer)] : []))),
      blend);
    // Живая ли картинка, известно только с её кадрами
    mark = sync;
    sync();
  }

  /** Имя слоя: своё или по виду. Пустое поле возвращает имя по виду */
  function titleRow(layer) {
    const own = layer.label || '';
    const input = Object.assign(el('input', 'sheenb__propstitle sheenb__rename'),
      { type: 'text', value: pattern.layerName(pattern.selected), maxLength: 40 });
    input.title = t('Имя слоя');
    input.setAttribute('aria-label', t('Имя слоя'));
    input.addEventListener('focus', () => input.select());
    input.addEventListener('change', () => {
      const name = input.value.trim();
      delete layer.label;
      if (name && name !== pattern.layerName(pattern.selected)) layer.label = name;
      if ((layer.label || '') !== own) changed({ list: true });
      else input.value = pattern.layerName(pattern.selected);
    });
    return input;
  }

  /** Начало и конец слоя в секундах - числами, точнее, чем мышью */
  function timeRow(layer) {
    const num = (key) => {
      const input = Object.assign(el('input', 'input input--num sheenb__num'),
        { type: 'number', min: 0, max: pattern.length, step: 0.1 });
      input.value = (layer[key] * pattern.length).toFixed(1);
      input.addEventListener('change', () => {
        const at = Math.min(1, Math.max(0, Number(input.value) / pattern.length));
        // Перейдя другой край, край толкает его, а не упирается
        if (key === 'start' && layer.end - at < MIN_SPAN) layer.end = Math.min(1, at + MIN_SPAN);
        if (key === 'end' && at - layer.start < MIN_SPAN) layer.start = Math.max(0, at - MIN_SPAN);
        pattern.setEdge(key, at);
        changed({ list: true });
      });
      return input;
    };
    return row(t('С и до'), num('start'), el('span', 'sheenb__unit', '-'), num('end'),
      el('span', 'sheenb__unit', t('с')));
  }

  function freeRow(layer, f, edited) {
    const back = button(layer.type === 'text' ? t('Вернуть как у шрифта') : t('Вернуть как у картинки'), 'tag');
    back.addEventListener('click', () => { layer.wide = layer.tall = 1; edited(); });
    return row(f.label, back);
  }

  function imageRow(layer, f) {
    const thumb = el('img', 'sheenb__thumb');
    thumb.alt = '';
    thumb.hidden = !layer.image;
    if (layer.image) thumb.src = api.fileUrl(layer.image, true);
    thumb.addEventListener('error', () => { thumb.hidden = true; });
    const pick = button(layer.image ? t('Заменить') : t('Выбрать'), 'tag');
    pick.addEventListener('click', async () => {
      const file = await chooseFile(IMAGE_TYPES);
      if (!file) return;
      try {
        const image = await api.upload(file);
        // Гифку сменили гифкой: как она появляется, уже выбрано
        Object.assign(layer, pattern.moving[pattern.selected] ? { image } : pictureFields(image));
      } catch (err) { say(err.message); return; }
      changed({ list: true });
    });
    const line = row(f.label, thumb, pick);
    line.title = t('Светлое и непрозрачное проявляется блеском, чёрное и прозрачное - нет.');
    return line;
  }

  return { box, render, mark: () => mark(), rename: () => box.querySelector('.sheenb__rename')?.focus() };
}
