/*
 * Подборка «Вариантов» конструктора блеска: предложения с названиями вместо
 * случайных чисел. Что предлагать, знает Python (sheen_ideas.py и `ideas`
 * видов слоёв), здесь это прикладывается к открытому узору
 *
 * Направление, поворот и отражение слоёв предложения не меняют. Без DOM:
 * проверяется в Node
 */

import { t } from './i18n.js';
import { cuts, inTurn, onStep, random, recolour, stagger } from './sheen-tools.js';

//: Поля, у которых каждый вариант - готовое предложение
const FORMS = new Set(['form', 'font']);
//: Меньше чем на столько от прежнего правка на глаз не видна
const SEEN = 0.15;

const painted = (l) => !cuts(l) && l.fill !== 'image';
const coloursOf = (l) => (l.fill === 'solid' ? [l.color] : l.stops.map(([, c]) => c));
const light = (hex) => [[1, 0.3], [3, 0.59], [5, 0.11]]
  .reduce((sum, [i, k]) => sum + k * parseInt(hex.slice(i, i + 2), 16), 0);

/** Место предложения в колоде: одно и то же, пока окно открыто, иначе после
 *  каждого выбора соседние разделы показывали бы другое */
const rank = (seed, text) => random([...text].reduce((h, c) => Math.imul(h ^ c.charCodeAt(0), 16777619), seed))();
const shuffled = (list, seed) => list.map((x) => [rank(seed, x.label), x]).sort((a, b) => a[0] - b[0]).map(([, x]) => x);

/** Слой с новыми полями, null - на глаз ничего не изменилось */
function changed(layer, set, fields) {
  const next = structuredClone(layer);
  let seen = false;
  for (const [key, want] of Object.entries(set)) {
    const f = fields[key];
    const now = layer[key];
    const to = want?.times ? onStep(f, now * want.times) : want;
    next[key] = to;
    seen = seen || (f.view === 'range' ? Math.abs(to - now) > SEEN * Math.max(Math.abs(now), f.step) : to !== now);
  }
  return seen ? next : null;
}

/** Цвет дополнения - из самого узора, чтобы оно не спорило с ним: сверху
 *  самый светлый, под слоями самый тёмный из видимых */
function borrowed(layers, under) {
  const found = layers.filter(painted).flatMap(coloursOf).sort((a, b) => light(b) - light(a));
  if (under) return found.filter((c) => light(c) > 40).at(-1) || '#ffffff';
  // На сплошной заливке самый светлый цвет узора - сам фон
  if (layers.some((l) => l.type === 'fill' && painted(l))) return light(found[0]) > 128 ? '#2a4bff' : '#ffffff';
  return found[0] || '#ffffff';
}

/**
 * Разделы подборки: [{id, label, items: [{label, spec}]}], пустых нет.
 * `spec` - {layers, finish}, `nameOf(i)` - имя слоя, `seed` - порядок колоды
 */
export function ideasFor(spec, schema, nameOf, seed) {
  const common = Object.fromEntries(schema.common.map((f) => [f.key, f]));
  const types = Object.fromEntries(schema.types.map((x) => [x.id, x]));
  const fieldsOf = (type) => ({ ...common, ...Object.fromEntries(types[type].fields.map((f) => [f.key, f])) });
  const plain = Object.fromEntries(schema.finish.map((f) => [f.key, f.default]));

  const relayer = (fn) => (s) => {
    const layers = fn(s.layers);
    return layers && { ...s, layers };
  };
  /** Одинаковая правка всех слоёв: маска и вырезание остаются собой */
  const everywhere = ({ label, set, finish }) => ({ label, apply: (s) => {
    let any = Object.entries(finish).some(([k, v]) => ({ ...plain, ...s.finish })[k] !== v);
    const layers = s.layers.map((l) => {
      const own = Object.entries(set).filter(([key]) => !types[l.type].ignores.includes(key));
      const next = cuts(l) ? null : changed(l, Object.fromEntries(own), common);
      any = any || Boolean(next);
      return next || l;
    });
    return any ? { layers, finish: { ...s.finish, ...finish } } : null;
  } });

  const styles = [
    ['space', (name) => t(`${name}: градиент`)],
    ['heat', (name) => t(`${name}: светлая середина`)],
    ['flow', (name) => t(`${name}: цвета бегут`)],
    ['time', (name) => t(`${name}: перелив`)],
  ];
  const palettes = shuffled(schema.palettes, seed);
  const paint = (p, [fill, name]) => ({ label: name(p.label), short: p.label, apply: relayer((layers) => {
    // Белая середина не отличалась бы от белого узора
    const colours = fill === 'heat' ? p.colours.filter((c) => c !== '#ffffff') : p.colours;
    return layers.some(painted) ? recolour(layers.map((l) => (painted(l) ? { ...l, fill, turns: 1 } : l)), colours) : null;
  }) });
  // Соседние плитки отличаются и палитрой, и заливкой
  const paints = styles.flatMap((_, round) => palettes.map((p, i) => paint(p, styles[(i + round) % styles.length])));

  const forms = spec.layers.flatMap((layer, i) => {
    const kind = types[layer.type];
    const named = (label) => (spec.layers.length > 1 ? `${nameOf(i)}: ${label}` : label);
    const form = (label, set) => ({ label: named(label), short: label, apply: relayer((layers) => {
      const next = changed(layers[i], set, fieldsOf(layer.type));
      return next && layers.map((l, k) => (k === i ? next : l));
    }) });
    return [...kind.ideas.map((x) => form(x.label, x.set)),
      ...kind.fields.filter((f) => FORMS.has(f.key)).flatMap((f) => f.choices.map((c) => form(c.label, { [f.key]: c.value })))];
  });

  const accents = schema.ideas.accents.map(({ label, layer, under }) => ({ label, apply: relayer((layers) => {
    if (layers.length >= schema.max_layers
      || (under && layers.some((l) => l.type === 'fill' && painted(l)))
      || layers.some((l) => l.type === layer.type && cuts(l) === cuts(layer))) return null;
    const extra = { ...structuredClone(layer), color: borrowed(layers, under) };
    return under ? [...layers, extra] : [extra, ...layers];
  }) }));

  const looks = schema.ideas.looks.map(everywhere);
  const moves = [...schema.ideas.moves.map(everywhere), ...(spec.layers.length > 1 ? [
    { label: t('Лесенкой'), apply: relayer(stagger) }, { label: t('По очереди'), apply: relayer(inTurn) }] : [])];

  const fit = (list) => shuffled(list.filter((x) => x.apply(spec)), seed);
  const deck = { forms: fit(forms), accents: fit(accents), looks: fit(looks) };
  /** Смелые: новые цвета, а к ним форма, дополнение или обработка */
  const mixes = paints.map((first, i) => {
    const more = [['accents', 'looks'], ['forms', 'accents'], ['forms', 'looks']][i % 3]
      .filter((k) => deck[k].length).map((k) => deck[k][i % deck[k].length]);
    const parts = [first, ...more];
    return { label: parts.map((x) => x.short || x.label).join(' + '),
      apply: (s) => parts.reduce((made, x) => made && (x.apply(made) || made), s) };
  });

  const ready = (list) => [...new Map(list.map((x) => [x.label, x])).values()]
    .map(({ label, apply }) => ({ label, spec: apply(spec) })).filter((x) => x.spec);
  return [
    { id: 'colour', label: t('Цвет'), items: ready(paints) },
    { id: 'form', label: t('Форма'), items: ready(deck.forms) },
    { id: 'accent', label: t('Дополнить'), items: ready(deck.accents) },
    { id: 'look', label: t('Обработка'), items: ready(deck.looks) },
    { id: 'move', label: t('Движение'), items: ready(fit(moves)) },
    { id: 'mix', label: t('Всё сразу'), items: ready(mixes) },
  ].filter((group) => group.items.length);
}
