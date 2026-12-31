/*
 * Карточки альбома: кадр на каждый материал, подписи и вкладки.
 */

import * as api from './api.js';
import { t } from './i18n.js';
import { sayError, stage } from './stage.js';
import { bindAlbum, goTo, SINGLE_TEX } from './album.js';
import { lastView, applyView, partsAnim } from './preview.js';
import { cardMenu } from './texture-export.js';
import { HANGERS } from './charms.js';
import { PENDANTS } from './charms-pick.js';
import { frameAt } from '/viewer/js/viewer_anims.js';

/**
 * Пустой кадр альбома
 *
 * Шестерёнка тут не для красоты: она переводит панель сборки в правку
 * настроек ЭТОГО материала (разрешение и формат бывают нужны свои - например
 * мелкой детали ни к чему 2048).
 */
//: Значок настроек кадра. Не шестерня U+2699: системный шрифт рисует её
//: сплошным пятном, чужим рядом с волосяными линиями. Две дорожки с ползунками -
//: та же толщина линии, что у рамок, и честнее по смыслу: за кнопкой параметры
//: сборки, а не механизм.
//: Рисуем 1:1 - единица `viewBox` равна точке экрана, а дорожки стоят на
//: половинах (4.5, 9.5). Линия толщиной 1 ложится тогда РОВНО в пиксельный
//: ряд, при 12 точках из шестнадцатеричной сетки она попадала между рядами и
//: размывалась неравномерно - значок выглядел косым
const GEAR = `<svg viewBox="0 0 14 14" width="14" height="14" fill="none"
                   stroke="currentColor" stroke-width="1" stroke-linecap="round"
                   aria-hidden="true">
                <path d="M1.5 4.5h11M1.5 9.5h11"/>
                <circle cx="4.5" cy="4.5" r="1.75" fill="var(--surface)"/>
                <circle cx="9.5" cy="9.5" r="1.75" fill="var(--surface)"/>
              </svg>`;

//: Какая картинка стояла на карточке при прошлой сборке альбома: проявляем
//: только сменившиеся, иначе каждое обновление состояния мигало бы всем рядом
const shownSrc = new Map();

/** Кладёт картинку в карточку. `is-new` - она не та, что была */
function putImage(box, name, png) {
  const img = document.createElement('img');
  // Пока кадры гифки готовятся, её крутит сам браузер. Без альфы сервер отдаёт один кадр
  const url = lastView?.play_gifs && /\.gif$/i.test(png) ? api.fileUrl : api.opaqueUrl;
  img.src = url(png);
  img.alt = name;
  if (shownSrc.get(name) !== img.src) img.classList.add('is-new');
  shownSrc.set(name, img.src);
  box.appendChild(img);
  const game = lastView?.card_animations?.[name];
  const own = [...Object.values(lastView?.animations || {}), partsAnim]
    .find((anim) => anim?.still === png);
  if (!game || document.documentElement.dataset.motion !== 'off') playFrames(img, game || own, url);
}

/** Кадры склейки частей приходят позже самой склейки: карточка с ней уже стоит */
export function playOnCards(anim) {
  const still = api.opaqueUrl(anim.still);
  for (const img of stage.album.querySelectorAll('.frame__img img')) {
    if (img.getAttribute('src') === still) playFrames(img, anim, api.opaqueUrl);
  }
}

//: Кадры карточек этой и прошлой сборки альбома: он пересобирается на каждый
//: ответ Python, и грузить их заново незачем
let cardFrames = new Map();
let oldFrames = new Map();

/** Листает на карточке те же кадры, что идут на модели, и по тем же часам.
 *  На холсте: смена адреса у <img> скачивала бы каждый кадр заново */
function playFrames(img, anim, url) {
  if (!anim || anim.frames.length < 2) return;
  const urls = anim.frames.map(url);
  const loaded = cardFrames.get(urls[0]) || oldFrames.get(urls[0])
    || urls.map((src) => Object.assign(new Image(), { src }));
  cardFrames.set(urls[0], loaded);
  // Ту же склейку могли пересчитать: прежний показ останавливается сам
  img.dataset.frames = urls[0];
  const canvas = img.hidden ? img.nextSibling : document.createElement('canvas');
  let at = -1;
  const step = () => {
    const next = frameAt(anim.fps, urls.length);
    if (next !== at && loaded.every((one) => one.naturalWidth)) {
      if (at < 0) {
        canvas.width = loaded[0].naturalWidth;
        canvas.height = loaded[0].naturalHeight;
        img.after(canvas);
        img.hidden = true;
      }
      at = next;
      const pen = canvas.getContext('2d');
      pen.clearRect(0, 0, canvas.width, canvas.height);
      pen.drawImage(loaded[at], 0, 0);
    }
    requestAnimationFrame(() => {
      if (img.isConnected && img.dataset.frames === urls[0]) step();
    });
  };
  step();
}

export function frameNode(name) {
  const fig = document.createElement('figure');
  fig.className = 'frame';
  fig.dataset.mat = name;
  fig.innerHTML = `<div class="frame__img">
                     <div class="frame__tools">
                       <button class="frame__tool" type="button"
                               title="Настройки этой текстуры">${GEAR}</button>
                       <button class="frame__tool frame__off" type="button" hidden
                               title="Убрать материал из стиля">×</button>
                     </div>
                   </div>
                   <figcaption class="frame__name"></figcaption>`;
  // Своя картинка снимается тем же путём, что и кладётся: куда именно
  // (команда, стиль), решает домен
  const reset = async () => applyView(await api.setTexture(name, null));
  // Карточка австралия: своя картинка (на ней или обычная) в золото этого оружия
  const gild = async () => {
    const res = await api.gildFromBase();
    if (res.error) sayError(res.error); else applyView(res);
  };
  fig.addEventListener('contextmenu', (e) => {
    const variant = lastView?.variant_choice;
    cardMenu(e, name, (lastView?.own_cards || []).includes(name),
             Boolean(fig.querySelector('.frame__img img')),
             (lastView?.uploaded_cards || []).includes(name) ? reset : null,
             variant?.card === name && variant.can_gild ? gild : null);
  });
  return fig;
}

//: {имя_карточки: подпись} - мод из VPK называет текстуры по VTF, а человеку
//: показывает понятное имя. Пусто у обычных моделей
export let cardTitles = {};

/** Подписи карточек мода из VPK: он называет текстуры по VTF, а человеку
 *  показывает понятное имя */
export function setCardTitles(titles) { cardTitles = titles; }

/** Подпись карточки брелка, у остальных - пусто. Номер нужен, когда их несколько */
export function charmTitle(name) {
  const cards = lastView?.charm_cards || {};
  if (!cards[name]) return '';
  const [index, label] = cards[name];
  const what = t(HANGERS[label] || PENDANTS[label] || label);
  return new Set(Object.values(cards).map(([i]) => i)).size > 1
    ? t('Брелок {}: {}').replace('{}', index + 1).replace('{}', what) : t('Брелок: {}').replace('{}', what);
}

/** Как подписать карточку: служебный ключ и имена мода - особые случаи */
export function cardTitle(name) {
  // Ключ служебный, настоящее имя материала знает Python
  if (name === SINGLE_TEX) return lastView?.single_name || 'текстура';
  // Карточка гирлянды: `deco:<вид>/<материал>` - вид подписью, материал как есть
  const decor = /^deco:([^/]+)\/(.+)$/.exec(name || '');
  if (decor) return t('Гирлянда: {}').replace('{}', decor[2]);
  // Материал вещи на руках и брелка - по самой вещи
  const worn = lastView?.wear_cards?.[name] || charmTitle(name);
  if (worn) return worn;
  // Свой материал состояния (надкушенная плитка из OBJ) - по состоянию
  const state = lastView?.state_cards?.[name];
  if (state) return t(`Состояние: ${state}`);
  // Материал части: номер тот же, что метка на её чипах в списке частей;
  // имя материала (оно нужно для VMT) - в подсказке
  for (const spec of Object.values(lastView?.part_materials || {})) {
    const at = (spec.parts || []).findIndex((p) => p.name === name);
    if (at >= 0) return t('Материал части {}').replace('{}', at + 1);
  }
  return cardTitles[name] || name;
}

/** Перерисовывает вкладки и альбом под материалы, пришедшие от воркера */
export function showMaterials(names, textures = {}, inStyle = false) {
  stage.tabs.innerHTML = '';
  stage.album.innerHTML = '';
  oldFrames = cardFrames;
  cardFrames = new Map();

  for (const name of names) {
    const tab = document.createElement('button');
    tab.className = 'mattab';
    tab.textContent = cardTitle(name);
    stage.tabs.appendChild(tab);
    // Убрать из стиля можно только то, что в стиль добавляли

    const fig = frameNode(name);
    const png = textures[name];
    // Служебный ключ одноматериальной модели показывать как имя нельзя
    const label = fig.querySelector('.frame__name');
    label.textContent = cardTitle(name);
    // Подпись бывает не именем материала (вариант): имя - в подсказке
    if (name !== SINGLE_TEX && label.textContent !== name) label.title = name;
    if (png) putImage(fig.querySelector('.frame__img'), name, png);
    fig.querySelector('.frame__off').hidden = !inStyle;
    stage.album.appendChild(fig);
  }
  oldFrames = new Map();
  bindAlbum();
}
