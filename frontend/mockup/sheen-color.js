/*
 * Цвет слоя в конструкторе блеска: один цвет, градиент по оружию, перелив
 * по ходу прохода или цвета самой картинки
 *
 * В игре у узора одна гамма (sheen_palette.py), поэтому готовые цвета,
 * которые не уживутся с другими слоями, зачёркнуты ещё до выбора
 */

import { t } from './i18n.js';
import { colorControls, tagRow } from './effect-fields.js';
import { stopsEditor } from './lightwarp.js';
import { el, angleDial } from './sheen-ui.js';

/** `row(label, ...nodes)` - строка поля. `changed()` - правка цвета,
 *  `redraw()` - сменился вид заливки. Отдаёт {rows, mark} */
export function colourRows(pattern, schema, row, { changed, redraw }) {
  const layer = pattern.current;
  const field = (key) => schema.common.find((f) => f.key === key);
  const modes = tagRow(field('fill').choices.filter((c) => c.value !== 'image' || layer.type === 'image'),
    () => layer.fill,
    (v) => { layer.fill = v; redraw(); }).tags;
  for (const b of modes) {
    if (b.dataset.value === 'space') b.title = t('Цвет меняется по оружию');
    if (b.dataset.value === 'time') b.title = t('Цвет меняется по ходу прохода');
  }
  const rows = [row(t('Цвет'), ...modes)];
  let mark = () => {};
  if (layer.fill === 'solid') {
    const nodes = colorControls({ key: 'color', presets: schema.colours.map((c) => c.hex) }, layer, changed);
    mark = () => schema.colours.forEach((c, i) => {
      const lost = pattern.clashes(c.cold);
      nodes[i].classList.toggle('is-lost', lost);
      nodes[i].setAttribute('aria-label', c.hex);
      nodes[i].title = lost ? t('Не уживётся с цветами других слоёв') : c.hex;
    });
    rows.push(row('', ...nodes));
  } else if (layer.fill !== 'image') {
    const editor = stopsEditor({
      point: t('Цвет точки'), position: t('Позиция, %'), remove_point: t('Убрать точку'),
      gradient_hint: '',
    }, field('stops').max_stops || 8, () => { layer.stops = editor.get(); changed(); });
    editor.set(layer.stops || field('stops').default);
    editor.node.title = t('Щёлкните по полосе - новая точка; точку можно тянуть, Delete убирает.');
    const wrap = el('div', 'sheenb__grad');
    wrap.append(editor.node);
    rows.push(wrap);
    if (layer.fill === 'space') {
      rows.push(row(field('gangle').label, angleDial(layer.gangle, (a) => { layer.gangle = a; changed(); })));
    }
  }
  return { rows, mark };
}
