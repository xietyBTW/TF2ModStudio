/*
 * Строка поля в конструкторе блеска по описанию из Python
 * (sheen_layers/fields.py): ползунок, угол, выбор, надпись, случайное число.
 * Одни и те же строки у слоя (sheen-props.js) и у всего узора (sheen-finish.js)
 */

import { t } from './i18n.js';
import { paintTrack } from './util.js';
import { tagRow } from './effect-fields.js';
import { el, button, angleDial } from './sheen-ui.js';

export function row(label, ...nodes) {
  const box = el('div', 'sheenb__row');
  const ctl = el('div', 'sheenb__rowctl');
  ctl.append(...nodes);
  box.append(el('span', 'sheenb__lbl', label), ctl);
  return box;
}

/** Ползунок и число рядом. Двойной щелчок по ползунку - как было вначале */
export function rangeNodes(values, f, edited) {
  const input = Object.assign(el('input', 'slider'),
    { type: 'range', min: f.min, max: f.max, step: f.step, value: values[f.key] });
  const out = Object.assign(el('input', 'input input--num sheenb__num'),
    { type: 'number', min: f.min, max: f.max, step: f.step });
  for (const node of [input, out]) node.setAttribute('aria-label', f.label);
  input.title = t('Двойной щелчок - вернуть начальное');
  const digits = f.step >= 1 ? 0 : (f.step >= 0.1 ? 1 : 2);
  const show = () => { out.value = Number(values[f.key]).toFixed(digits); };
  const set = (v) => {
    values[f.key] = v;
    input.value = v;
    paintTrack(input);
    show();
    edited();
  };
  input.addEventListener('input', () => { values[f.key] = Number(input.value); show(); edited(); });
  input.addEventListener('dblclick', () => set(f.default));
  out.addEventListener('change', () => set(Math.min(f.max, Math.max(f.min, Number(out.value) || 0))));
  show();
  paintTrack(input);
  return [input, out];
}

function textNode(values, f, edited) {
  const input = Object.assign(el('input', 'input sheenb__text'),
    { type: 'text', value: values[f.key], maxLength: f.max });
  input.setAttribute('aria-label', f.label);
  input.addEventListener('input', () => { values[f.key] = input.value; edited(); });
  return input;
}

/** Строка поля. `values` - слой или отделка узора, `edited()` - правка */
export function fieldRow(values, f, edited) {
  // Единица из подписи («Наклон, °») - после числа, как в частицах
  const [, short, unit] = /^(.*?)(?:, (\S{1,3}))?$/.exec(f.label);
  if (f.view === 'angle') {
    return row(f.label, angleDial(values[f.key], (a) => { values[f.key] = a; edited(); }));
  }
  if (f.view === 'choice') {
    return row(f.label, ...tagRow(f.choices, () => values[f.key], (v) => {
      values[f.key] = v;
      edited();
    }).tags);
  }
  if (f.view === 'seed') {
    const again = button(t('Перемешать'), 'tag');
    again.addEventListener('click', () => { values[f.key] = Math.floor(Math.random() * 10000); edited(); });
    return row(f.label, again);
  }
  if (f.view === 'text') return row(f.label, textNode(values, f, edited));
  return row(short, ...rangeNodes(values, f, edited), ...(unit ? [el('span', 'sheenb__unit', unit)] : []));
}
