/*
 * Картинки выбранного брелка в панели: квадрат на каждую его карточку альбома
 *
 * Щелчок или брошенный файл кладёт свою картинку, крестик возвращает родную.
 * Картинку можно бросить и прямо на брелок в кадре (onCharmTexture)
 */

import { t } from './i18n.js';
import { cardTitle } from './preview-frames.js';

const line = document.getElementById('charms-textures');
const box = line.querySelector('.cpanel__swatches');
const input = document.createElement('input');
input.type = 'file';
input.accept = 'image/*,.tga,.vtf';

/** `looks` - {карточка: вид из сцены вьювера}, `own` - карточки со своей
 *  картинкой, `put(карточка, файл или null)` - правка */
export function showTextures(looks, own, put) {
  const cards = Object.entries(looks);
  line.hidden = !cards.length;
  box.replaceChildren(...cards.map(([card, look]) => {
    const cell = document.createElement('span');
    cell.className = 'cpanel__swatch';
    cell.classList.toggle('is-own', own.includes(card));
    const b = document.createElement('button');
    b.type = 'button';
    b.title = cardTitle(card);
    b.setAttribute('aria-label', t('Картинка материала {}').replace('{}', b.title));
    if (look.texture) b.style.backgroundImage = `url("${look.texture}&opaque=1")`;
    else b.style.background = look.color || '';
    b.addEventListener('click', () => {
      input.value = '';
      input.onchange = () => { if (input.files[0]) put(card, input.files[0]); };
      input.click();
    });
    cell.addEventListener('dragover', (e) => e.preventDefault());
    cell.addEventListener('drop', (e) => {
      e.preventDefault();
      if (e.dataTransfer.files[0]) put(card, e.dataTransfer.files[0]);
    });
    cell.append(b);
    if (own.includes(card)) {
      const x = document.createElement('button');
      x.type = 'button';
      x.className = 'cpanel__x';
      x.textContent = '×';
      x.title = t('Вернуть родную');
      x.setAttribute('aria-label', x.title);
      x.addEventListener('click', () => put(card, null));
      cell.append(x);
    }
    return cell;
  }));
}
