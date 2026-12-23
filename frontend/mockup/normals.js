/*
 * Карта нормалей: галка «Normal Map», её настройки и живое превью на модели
 *
 * Рельеф виден сразу, а не только в игре после сборки. Картинку строит
 * Python (normal_map.py), та же уйдёт в мод. Каким материалам она положена,
 * тоже решает он (app/relief.py), вьювер только кладёт её (setNormalMaps).
 */

import * as api from './api.js';
import { withViewer } from './stage.js';
import { buildParams } from './build.js';
import { texEdit } from './controls.js';

const box = document.querySelector('.nmap');
const on = document.getElementById('normal-on');
const body = box.querySelector('.nmap__body');
const range = document.getElementById('normal-strength');
const value = document.getElementById('normal-strength-val');
const invert = body.querySelector('[data-name="normal_invert"]').closest('.check').querySelector('input');
const stockBox = document.getElementById('normal-stock');
const replace = stockBox.querySelector('input');

let timer = null;
//: Номер последнего запроса: ответ на прежние настройки не нужен
let seq = 0;

const active = () => !box.hidden && on.checked;

/** Показ настроек по галке и пересборка превью (после любой смены извне) */
export function syncNormal() {
  body.hidden = !active();
  value.textContent = `${range.value}%`;
  refreshNormal();
}

/** Пересобрать превью: сменилась текстура, предмет или настройки */
export function refreshNormal(delay = 120) {
  clearTimeout(timer);
  timer = setTimeout(run, delay);
}

async function run() {
  const mine = ++seq;
  // Режим без нормалей - снять. Остальное решает Python: у карточек бывают
  // свои настройки сборки, и тогда рельеф в моде - по ним, а не по галкам
  // на экране
  if (box.hidden) {
    withViewer((w) => w.setNormalMaps?.([]));
    return;
  }
  const screen = buildParams({ live: true }).options;
  let res;
  try {
    res = await api.normalPreview(screen, texEdit ? texEdit.global.options : screen,
                                  texEdit ? texEdit.key : null);
  } catch {
    return;
  }
  if (mine !== seq) return;
  // «Заменить родной рельеф» имеет смысл, только если он есть
  if (res.maps.length) {
    stockBox.hidden = !res.stock;
    if (!res.stock) replace.checked = false;
  }
  const maps = res.maps.map((m) => ({ url: api.fileUrl(m.png), material: m.material }));
  withViewer((w) => w.setNormalMaps?.(maps));
}

on.addEventListener('change', syncNormal);
range.addEventListener('input', () => {
  value.textContent = `${range.value}%`;
  refreshNormal(160);
});
invert.addEventListener('change', () => refreshNormal(0));
replace.addEventListener('change', () => refreshNormal(0));
