/*
 * «Весь узор» в конструкторе блеска: отделка поверх всех слоёв и правки, что
 * меняют все слои разом (sheen-tools.js)
 */

import * as api from './api.js';
import { t } from './i18n.js';
import { el, button, gradientCss } from './sheen-ui.js';
import { fieldRow, row } from './sheen-fields.js';
import * as tools from './sheen-tools.js';

/** `edit(layers)` - новые слои вместо прежних, `changed()` - правка отделки */
export function createFinish(pattern, schema, { edit, changed }) {
  const box = el('section', 'sheenb__props');
  const group = (title, ...nodes) => [el('h4', 'label sheenb__grouphead', title), ...nodes];
  const act = (label, title, fn) => {
    const b = button(label, 'tag', title);
    b.addEventListener('click', () => { if (pattern.layers.length) edit(fn(pattern.layers)); });
    return b;
  };
  const ramp = (label, colours) => {
    const b = button('', 'sheenb__ramp', label);
    b.setAttribute('aria-label', label);
    b.style.background = gradientCss(colours);
    b.addEventListener('click', () => edit(tools.recolour(pattern.layers, colours)));
    return b;
  };

  const ramps = el('div', 'sheenb__ramps');
  ramps.append(...schema.palettes.map((p) => ramp(p.label, p.colours)));
  // Цвета показанного оружия встают первыми, когда их посчитают
  api.sheenWeaponColours().then(({ colours = [] }) => {
    if (colours.length) ramps.prepend(ramp(t('Цвета оружия'), colours.slice(0, 4)));
  }).catch(() => {});

  // Оттенок крутится от цветов, какими они были до первого касания ползунка:
  // иначе каждое движение поворачивало бы уже повёрнутое
  const hue = { hue: 0 };
  let base = null;
  const hueField = { key: 'hue', view: 'range', label: t('Сдвиг оттенка, °'), min: -180, max: 180, step: 5, default: 0 };
  const hueRow = () => fieldRow(hue, hueField, () => {
    base = base || structuredClone(pattern.layers);
    edit(tools.shiftHue(base, hue.hue), { live: true });
  });

  function render() {
    hue.hue = 0;
    base = null;
    const back = button(t('Сбросить'), 'textbtn textbtn--sm');
    const mark = () => { back.hidden = schema.finish.every((f) => pattern.finish[f.key] === f.default); };
    const edited = () => { mark(); changed(); };
    back.addEventListener('click', () => { pattern.finish = { ...pattern.plainFinish }; render(); changed(); });
    const title = el('h4', 'label sheenb__grouphead', t('Отделка'));
    title.append(back);
    box.replaceChildren(el('h3', 'sheenb__propstitle', t('Весь узор')),
      title, ...schema.finish.map((f) => fieldRow(pattern.finish, f, edited)),
      ...group(t('Цвета'), row(t('Палитра'), ramps), hueRow(),
        row('', act(t('Поменять местами'), t('Каждый слой берёт цвет следующего'), tools.rotateColours))),
      ...group(t('Время'), row(t('Слои'),
        act(t('Лесенкой'), t('Каждый слой начинается позже нижнего'), tools.stagger),
        act(t('По очереди'), t('Один слой кончился - начался следующий'), tools.inTurn),
        act(t('На весь проход'), t('Все слои от начала до конца'), tools.wholePass))),
      ...group(t('Направление'), row(t('Узор'),
        act(t('Задом наперёд'), t('Проход с конца к началу'), tools.backwards),
        act(t('В другую сторону'), t('Слои идут от дула к рукояти и наоборот'), tools.otherWay))));
    mark();
  }

  return { box, render };
}
