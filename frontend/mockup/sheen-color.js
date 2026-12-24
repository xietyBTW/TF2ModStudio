/*
 * Цвет слоя в конструкторе блеска: один цвет, градиент (по оружию, по ходу
 * прохода, бегущий, по яркости) или цвета самой картинки
 */

import { t } from './i18n.js';
import { colorControls, tagRow } from './effect-fields.js';
import { stopsEditor } from './lightwarp.js';
import { el, button, gradientCss } from './sheen-ui.js';
import { fieldRow } from './sheen-fields.js';

/** `row(label, ...nodes)` - строка поля. `changed()` - правка цвета,
 *  `redraw()` - сменился вид заливки */
export function colourRows(pattern, schema, row, { changed, redraw }) {
  const layer = pattern.current;
  const field = (key) => schema.common.find((f) => f.key === key);
  const modes = tagRow(field('fill').choices.filter((c) => c.value !== 'image' || layer.type === 'image'),
    () => layer.fill,
    (v) => { layer.fill = v; redraw(); }).tags;
  const hints = { space: t('Цвет меняется по оружию'), time: t('Цвет меняется по ходу прохода'),
                  flow: t('Градиент бежит по оружию'), heat: t('Слабое красится началом градиента, яркое - концом') };
  for (const b of modes) if (hints[b.dataset.value]) b.title = hints[b.dataset.value];
  const rows = [row(t('Цвет'), ...modes)];
  if (layer.fill === 'solid') {
    rows.push(row('', ...colorControls({ key: 'color', presets: schema.colours }, layer, changed)));
  } else if (layer.fill !== 'image') {
    const editor = stopsEditor({
      point: t('Цвет точки'), position: t('Позиция, %'), remove_point: t('Убрать точку'),
      gradient_hint: '',
    }, field('stops').max_stops || 8, () => { layer.stops = editor.get(); changed(); });
    editor.set(layer.stops || field('stops').default);
    editor.node.title = t('Щёлкните по полосе - новая точка; точку можно тянуть, Delete убирает.');
    const wrap = el('div', 'sheenb__grad');
    const ready = el('div', 'sheenb__ramps');
    for (const p of schema.palettes) {
      const b = button('', 'sheenb__ramp', p.label);
      b.setAttribute('aria-label', p.label);
      b.style.background = gradientCss(p.colours);
      b.addEventListener('click', () => {
        const last = Math.max(1, p.colours.length - 1);
        layer.stops = p.colours.map((c, i) => [i / last, c]);
        editor.set(layer.stops);
        changed();
      });
      ready.append(b);
    }
    wrap.append(editor.node, ready);
    rows.push(wrap);
    if (layer.fill === 'space' || layer.fill === 'flow') rows.push(fieldRow(layer, field('gangle'), changed));
    if (layer.fill === 'time' || layer.fill === 'flow') rows.push(fieldRow(layer, field('turns'), changed));
  }
  return rows;
}
