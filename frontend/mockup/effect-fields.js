/*
 * Поля форм эффектов: цвет, выбор из ряда, ползунок
 *
 * Описание поля приходит от Python (vmt_effects.fields), значение пишется в
 * `values[f.key]` сразу, `changed` зовётся на каждую правку
 */

import { t } from './i18n.js';
import { paintTrack } from './util.js';

export const node = (tag, props = {}, ...kids) => {
  const el = Object.assign(document.createElement(tag), props);
  el.append(...kids);
  return el;
};

/** Видно ли поле при этих значениях. «ключ!» в `show_if` - пока НЕ равно */
export function fieldVisible(f, values) {
  return Object.entries(f.show_if || {}).every(([k, v]) => (k.endsWith('!')
    ? values[k.slice(0, -1)] !== v
    : (Array.isArray(v) ? v.includes(values[k]) : values[k] === v)));
}

/** Строка поля: подпись над управлением. Без подписи - продолжает прошлое поле */
export function fieldRow(key, label, ...controls) {
  const row = node('div', { className: 'fxform__field' });
  row.dataset.key = key;
  if (label) row.append(node('span', { className: 'label fxform__label', textContent: label }));
  row.append(node('div', { className: 'fxform__ctl' }, ...controls));
  return row;
}

/** Ряд меток: выбрана одна. `get` - выбранное сейчас, `pick` - выбрать */
export function tagRow(choices, get, pick) {
  const tags = choices.map(({ value, label }) => {
    const b = node('button', { type: 'button', className: 'tag', textContent: label });
    b.dataset.value = value;
    b.addEventListener('click', () => { pick(value); mark(); });
    return b;
  });
  const mark = () => tags.forEach((b) => {
    const on = b.dataset.value === String(get());
    b.classList.toggle('is-active', on);
    b.setAttribute('aria-pressed', on);
  });
  mark();
  return { tags, mark };
}

/** Готовые цвета и свой: `f` - {key, presets} */
export function colorControls(f, values, changed) {
  const pick = node('input', { type: 'color', className: 'parts__color', value: values[f.key] });
  const code = node('span', { className: 'mono fxform__hex' });
  const own = node('label', { className: 'fxform__own' }, pick, t('Свой цвет'), code);
  const swatches = f.presets.map((hex) => {
    const s = node('button', { type: 'button', className: 'swatch', title: hex });
    s.style.setProperty('--c', hex);
    s.addEventListener('click', () => { pick.value = hex; set(hex); });
    return s;
  });
  const mark = () => {
    const now = String(values[f.key]).toLowerCase();
    swatches.forEach((s, i) => s.classList.toggle('is-active', f.presets[i] === now));
    own.classList.toggle('is-active', !f.presets.includes(now));
    code.textContent = now;
  };
  const set = (hex) => { values[f.key] = hex; mark(); changed(); };
  pick.addEventListener('input', () => set(pick.value));
  mark();
  return [...swatches, own];
}

function rangeControls(f, values, changed) {
  const input = node('input', { type: 'range', className: 'slider',
    min: f.min, max: f.max, step: f.step, value: values[f.key] });
  const out = node('span', { className: 'mono fxform__num' });
  const show = () => { out.textContent = Number(input.value).toFixed(1); };
  input.addEventListener('input', () => { values[f.key] = Number(input.value); show(); changed(); });
  input.setAttribute('aria-label', f.label);
  show();
  paintTrack(input);
  return [input, out];
}

/** Одно поле формы по описанию из Python */
export function buildField(f, values, changed) {
  let controls = [];
  if (f.type === 'color') controls = colorControls(f, values, changed);
  else if (f.type === 'range') controls = rangeControls(f, values, changed);
  else if (f.type === 'choice') {
    controls = tagRow(f.choices, () => values[f.key],
                      (v) => { values[f.key] = v; changed(); }).tags;
  }
  return fieldRow(f.key, f.label, ...controls);
}
