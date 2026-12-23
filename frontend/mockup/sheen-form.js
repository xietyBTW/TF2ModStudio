/*
 * Настройка блеска киллстрика: слева узор проигрывается, справа выбор
 *
 * Узоры - картинками, цвет - одним рядом (sheen-look.js), редкие поля
 * свёрнуты в «Тонкую настройку». Свой узор открывает конструктор
 */

import * as api from './api.js';
import { t } from './i18n.js';
import { staggerIn } from './motion.js';
import { node, buildField, fieldRow, fieldVisible, tagRow } from './effect-fields.js';
import { openSheenBuilder } from './sheen-builder.js';
import { createSheenStage } from './sheen-stage.js';
import { colorMode, colorModes, lookOf, patternKind, setColorMode } from './sheen-look.js';

//: Поля, которые правят редко
const TUNING = ['bright', 'length', 'shine'];

/** Форма блеска: {box, dispose}. `touched` зовётся на каждую правку */
export function createSheenForm(fields, values, touched) {
  const spec = Object.fromEntries(fields.map((f) => [f.key, f]));
  const rows = {};
  const stage = createSheenStage((palette, time) => lookOf(values, palette, time));

  function changed() {
    sync();
    stage.touch();
    touched();
  }

  // Узоры картинками
  const grid = node('div', { className: 'sheenf__patterns' });
  let own = [];
  let thumbs = {};
  function patternTile(value, label) {
    const pic = node('span', { className: 'sheenf__pic' });
    if (thumbs[value]) pic.append(node('img', { alt: '', src: api.fileUrl(thumbs[value]) }));
    const b = node('button', { type: 'button', className: 'sheenf__tile' }, pic,
                   node('span', { className: 'sheenf__name', textContent: label }));
    b.dataset.value = value;
    b.addEventListener('click', () => pickPattern(value));
    return b;
  }
  const create = node('button', { type: 'button', className: 'sheenf__tile sheenf__tile--new' },
    node('span', { className: 'sheenf__pic', textContent: '+' }),
    node('span', { className: 'sheenf__name', textContent: t('Свой узор') }));
  create.addEventListener('click', () => build(''));
  const edit = node('button', { type: 'button', className: 'textbtn textbtn--sm',
    textContent: t('Изменить узор') });
  edit.addEventListener('click', () => build(values.pattern));

  function markPattern() {
    for (const b of grid.children) {
      const on = b.dataset.value === values.pattern;
      b.classList.toggle('is-active', on);
      if (b !== create) b.setAttribute('aria-pressed', on);
    }
    edit.hidden = patternKind(values.pattern) !== 'own';
  }
  function renderPatterns() {
    grid.replaceChildren(...spec.pattern.choices.map((c) => patternTile(c.value, c.label)),
                         ...own.map((p) => patternTile(p.id, p.name)), create);
    markPattern();
  }
  async function loadPatterns() {
    const [list, pics] = await Promise.all([api.sheenPatterns().catch(() => ({})),
                                            api.sheenPatternThumbs().catch(() => ({}))]);
    own = list.patterns || [];
    thumbs = pics.thumbs || {};
    renderPatterns();
  }
  function pickPattern(value) {
    values.pattern = value;
    markPattern();
    changed();
    stage.show(value, values.length);
  }
  let building = false;
  async function build(id) {
    if (building) return;
    building = true;
    const res = await openSheenBuilder({ patternId: id, length: values.length })
      .finally(() => { building = false; });
    if (!res) return;
    await loadPatterns();
    if (res.deleted) {
      if (values.pattern === res.deleted) pickPattern('game');
      return;
    }
    values.length = res.length;
    pickPattern(res.id);
  }

  // Цвет одним рядом
  const colorBox = node('div', { className: 'sheenf__modes' });
  let shownKind = '';
  function renderModes() {
    const kind = patternKind(values.pattern);
    if (kind === shownKind) return;
    shownKind = kind;
    const label = { solid: kind === 'own' ? t('Цвета узора') : t('Один цвет'),
                    rainbow: t('Радуга'), black: t('Чёрный'), bought: t('Как у купленного') };
    colorBox.replaceChildren(...tagRow(
      colorModes(kind).map((value) => ({ value, label: label[value] })),
      () => colorMode(values),
      (mode) => { setColorMode(values, mode); changed(); }).tags);
  }

  for (const key of ['color', 'speed', 'when', 'pause', ...TUNING]) {
    rows[key] = buildField(spec[key], values, () => {
      changed();
      if (key === 'length') stage.show(values.pattern, values.length, 200);
    });
  }
  const tuning = node('details', { className: 'sheenf__tuning' },
    node('summary', { className: 'label', textContent: t('Тонкая настройка') }),
    ...TUNING.map((key) => rows[key]));

  function sync() {
    renderModes();
    const mode = colorMode(values);
    for (const [key, row] of Object.entries(rows)) {
      row.hidden = key === 'color' ? mode !== 'solid' || patternKind(values.pattern) === 'own'
        : key === 'speed' ? mode !== 'rainbow'
          : !fieldVisible(spec[key], values);
    }
    tuning.hidden = TUNING.every((key) => rows[key].hidden);
    stage.say(mode === 'bought'
      ? t('Показан белым: цвет возьмётся у купленного блеска.')
      : patternKind(values.pattern) === 'game'
        ? t('Кадры из самой игры. Там отблеск пятнами, а между проходами пауза до 5 секунд.')
        : t('Плитка в пропорциях оружия. Цвет и яркость примерно как в игре.'));
  }

  const side = node('div', { className: 'sheenf__side' },
    fieldRow('pattern', spec.pattern.label, grid, edit),
    fieldRow('mode', t('Цвет'), colorBox), rows.color, rows.speed,
    rows.when, rows.pause, tuning);
  renderPatterns();
  sync();
  loadPatterns().then(() => staggerIn(grid.children));
  stage.show(values.pattern, values.length);
  return { box: node('div', { className: 'sheenf' }, stage.box, side), dispose: stage.dispose };
}
