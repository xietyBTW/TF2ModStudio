/*
 * Точка на кнопке VMT: у текущей карточки своя правка материала
 */

import * as api from './api.js';
import { allMaterials, currentMaterial } from './album.js';

const button = document.getElementById('vmt');
let edited = new Set();

function show() {
  button.classList.toggle('has-edit', edited.has(currentMaterial()));
}
document.addEventListener('album:changed', show);

let latest = 0;
export async function refreshVmtMark() {
  const mine = ++latest;
  const res = await api.vmtEdited(allMaterials()).catch(() => null);
  if (mine !== latest) return;
  edited = new Set(res?.materials || []);
  show();
}
