/*
 * «Варианты» конструктора блеска: подборка к открытому узору по разделам
 * (sheen-ideas.js) или совсем случайные узоры
 *
 * После выбора остальные разделы строятся уже от него: взял цвет - форма и
 * дополнения показаны в этом цвете. Свой раздел стоит как был, чтобы
 * сравнить соседей
 */

import * as api from './api.js';
import { t } from './i18n.js';
import { still } from './motion.js';
import { tagRow } from './effect-fields.js';
import { setPicture, tile } from './sheen-presets.js';
import { ideasFor } from './sheen-ideas.js';
import { random, randomPattern } from './sheen-tools.js';
import { el, button } from './sheen-ui.js';

//: Плиток в разделе за раз: один ряд. Сервер рисует не больше 24 картинок
const ROW = 3;
const RANDOM = 12;
//: Проехать по плитке мышью ещё не значит смотреть на неё
const HOVER_DELAY = 150;

const anySeed = () => Math.floor(Math.random() * 2 ** 32);
const same = (spec, pattern) => JSON.stringify([spec.layers, { ...pattern.plainFinish, ...spec.finish }])
  === JSON.stringify([pattern.layers, pattern.finish]);

/** Под мышью плитка показывает узор в движении */
function enliven(node, spec) {
  let timer = 0;
  let quiet = '';
  const picture = () => node.querySelector('img');
  const stop = () => {
    clearTimeout(timer);
    if (quiet && picture()) picture().src = quiet;
    quiet = '';
  };
  const start = () => {
    if (still()) return;
    clearTimeout(timer);
    timer = setTimeout(async () => {
      const { thumbs = [] } = await api.sheenSpecThumbs([spec], true).catch(() => ({}));
      if (!thumbs[0] || !picture() || quiet || !node.matches(':hover, :focus-visible')) return;
      quiet = picture().src;
      picture().src = api.fileUrl(thumbs[0]);
    }, HOVER_DELAY);
  };
  for (const kind of ['pointerenter', 'focus']) node.addEventListener(kind, start);
  for (const kind of ['pointerleave', 'blur']) node.addEventListener(kind, stop);
}

/** `onPick(spec)` - узор выбран, random() - один случайный узор сразу */
export function createVariants(pattern, schema, onPick) {
  let mode = 'near';
  // Похожее не на что, пока нет слоёв
  const shown = () => (pattern.layers.length ? mode : 'random');
  let seed = anySeed();
  const parts = new Map();       // раздел -> {box, grid, more, page, turn}
  const box = el('section', 'sheenb__presets');
  const modes = tagRow([{ value: 'near', label: t('Похожие') }, { value: 'random', label: t('Случайные') }],
    shown, (v) => { mode = v; render(); });
  const again = button(t('Ещё варианты'), 'tag');
  again.addEventListener('click', () => {
    if (shown() === 'random') render();
    else { for (const part of parts.values()) part.page += 1; draw(); }
  });
  const top = el('div', 'sheenb__rowctl');
  top.append(...modes.tags, again);
  const note = el('p', 'sheenb__note');
  const list = el('div', 'sheenb__presets');
  box.append(el('h3', 'sheenb__propstitle', t('Варианты')), note, top, list);

  function partOf(id, label) {
    if (parts.has(id)) return parts.get(id);
    const part = { box: el('div', 'sheenb__part'), grid: el('div', 'sheenb__tiles sheenb__tiles--dense'),
      more: button(t('Ещё'), 'textbtn textbtn--sm'), page: 0, turn: 0, shown: [] };
    part.more.addEventListener('click', () => { part.page += 1; draw((other) => other === id); });
    if (label) {
      const head = el('h4', 'label sheenb__grouphead', label);
      head.append(part.more);
      part.box.append(head);
    }
    part.box.append(part.grid);
    parts.set(id, part);
    return part;
  }

  const mark = () => {
    for (const { shown } of parts.values()) {
      for (const { node, spec } of shown) node.classList.toggle('is-active', same(spec, pattern));
    }
  };

  function fill(id, part, items) {
    // Прежняя картинка ждёт новую: раздел перекрашивается, а не мигает
    const was = part.shown.map(({ node }) => node.querySelector('img'));
    part.shown = items.map(({ label, spec }, i) => {
      const node = tile(label);
      if (was[i]) node.firstChild.append(was[i]);
      node.addEventListener('click', () => {
        onPick(spec);
        if (id !== 'random') draw((other) => other !== id);
        mark();
      });
      enliven(node, spec);
      return { node, spec };
    });
    part.grid.replaceChildren(...part.shown.map(({ node }) => node));
  }

  /** Строит разделы, которые назвал `wanted` */
  async function draw(wanted = () => true) {
    const near = shown() === 'near';
    const groups = near
      ? ideasFor({ layers: pattern.layers, finish: pattern.finish }, schema, (i) => pattern.layerName(i), seed)
      : [{ id: 'random', label: '', items: Array.from({ length: RANDOM }, () => ({ spec: randomPattern(schema, rand) })) }];
    const fresh = [];
    for (const { id, label, items } of groups) {
      const part = partOf(id, label);
      if (!wanted(id)) continue;
      const row = near ? ROW : RANDOM;
      const from = (part.page * row) % items.length;
      fill(id, part, [...items, ...items].slice(from, from + Math.min(row, items.length)));
      part.more.hidden = items.length <= row;
      fresh.push([part, ++part.turn]);
    }
    list.replaceChildren(...groups.map(({ id }) => parts.get(id).box));
    mark();
    const tiles = fresh.flatMap(([part, turn]) => part.shown.map((x) => ({ ...x, part, turn })));
    const { thumbs = [] } = await api.sheenSpecThumbs(tiles.map((x) => x.spec)).catch(() => ({}));
    tiles.forEach(({ node, part, turn }, i) => { if (turn === part.turn) setPicture(node, thumbs[i]); });
  }

  let rand = random(anySeed());
  function render() {
    modes.mark();
    modes.tags[0].disabled = !pattern.layers.length;
    note.textContent = shown() === 'near' ? t('После выбора остальные разделы подстраиваются под него.')
      : t('Щелчок применяет вариант, отменить - Ctrl+Z.');
    parts.clear();
    seed = anySeed();
    draw();
  }
  return { box, render, random: () => randomPattern(schema, rand) };
}
