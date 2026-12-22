/*
 * Картинки подвески-модели в панели брелков: квадрат на каждый материал
 *
 * Щелчок или брошенный файл кладёт свою картинку, крестик возвращает родную.
 * Картинку можно бросить и прямо на брелок в кадре (onCharmTexture)
 */

import * as api from './api.js';
import { t } from './i18n.js';

const line = document.getElementById('charms-textures');
const box = line.querySelector('.cpanel__swatches');
const input = document.createElement('input');
input.type = 'file';
input.accept = 'image/*,.tga,.vtf';

/** `part` - подвеска из сцены вьювера, `put(материал, файл или null)` - правка */
export function showTextures(charm, part, materials, put) {
  const meshes = (charm.pendant === 'model' && part ? part.meshes : []).filter((m) => m.source);
  line.hidden = !meshes.length;
  box.replaceChildren(...meshes.map((m) => {
    const own = Boolean(charm.textures && charm.textures[m.source]);
    const cell = document.createElement('span');
    cell.className = 'cpanel__swatch';
    cell.classList.toggle('is-own', own);
    const b = document.createElement('button');
    b.type = 'button';
    b.title = m.source;
    b.setAttribute('aria-label', t('Картинка материала {}').replace('{}', m.source));
    const look = (materials || {})[m.material] || {};
    if (look.texture) b.style.backgroundImage = `url("${look.texture}&opaque=1")`;
    else b.style.background = look.color || '';
    b.addEventListener('click', () => {
      input.value = '';
      input.onchange = () => { if (input.files[0]) put(m.source, input.files[0]); };
      input.click();
    });
    cell.addEventListener('dragover', (e) => e.preventDefault());
    cell.addEventListener('drop', (e) => {
      e.preventDefault();
      if (e.dataTransfer.files[0]) put(m.source, e.dataTransfer.files[0]);
    });
    cell.append(b);
    if (own) {
      const x = document.createElement('button');
      x.type = 'button';
      x.className = 'cpanel__x';
      x.textContent = '×';
      x.title = t('Вернуть родную');
      x.setAttribute('aria-label', x.title);
      x.addEventListener('click', () => put(m.source, null));
      cell.append(x);
    }
    return cell;
  }));
}

/** Файл картинки - на материал брелка; null - вернуть родную */
export async function putTexture(index, material, file) {
  return api.charmTexture(index, material, file ? await api.upload(file) : '');
}
