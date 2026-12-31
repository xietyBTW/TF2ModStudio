/*
 * Мелочи, которыми пользуются все части страницы
 *
 * Сюда попадает только то, что ничего не знает ни о каталоге, ни о превью, ни
 * о частицах: подсветка выбранного в ряду, экранирование, склонение, чтение
 * картинки, выбор файла. Всё остальное живёт в своём модуле - иначе util
 * превращается в свалку, куда стекается общее состояние.
 */

import { t } from './i18n.js';

/** Делает элементы внутри контейнера взаимоисключающими */
export function groupIn(root, itemSelector) {
  if (!root) return;
  root.addEventListener('click', (e) => {
    const target = e.target.closest(itemSelector);
    if (!target || !root.contains(target)) return;
    root.querySelectorAll(itemSelector).forEach((el) => el.classList.remove('is-active'));
    target.classList.add('is-active');
  });
}

/** То же по селектору контейнера */
export function group(selector, itemSelector) {
  groupIn(document.querySelector(selector), itemSelector);
}

/** Кнопка нажата или нет, и на вид, и для чтения с экрана */
export function press(b, on) {
  b.classList.toggle('is-active', on);
  b.setAttribute('aria-pressed', String(on));
}

/** Печатают ли в поле. Галке, списку, цвету и ползунку клавиши не нужны, а
 * фокус после щелчка остаётся на них */
export const typing = (node) => Boolean(node?.matches?.(
  'textarea, input:is(:not([type]), [type="text"], [type="search"], [type="number"])'));

//: Кавычки экранируем наравне со скобками: тот же текст уходит в атрибут
//: title, и незакрытая кавычка ломала бы разметку зеркала
export const escapeHtml = (text) => String(text).replace(/[&<>"']/g,
  (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;',
            '"': '&quot;', "'": '&#39;' }[c]));

export function fillSelect(id, options, value) {
  const el = document.getElementById(id);
  el.innerHTML = '';
  for (const o of options) el.append(new Option(o.label ?? o, o.value ?? o));
  el.value = value;
}

/** Размер файла человеческим языком: точность тут не нужна, порядок - да */
export function fileSize(bytes) {
  const mb = bytes / (1024 * 1024);
  return mb >= 1 ? mb.toFixed(1) + ' ' + t('МБ')
                 : Math.max(1, Math.round(bytes / 1024)) + ' ' + t('КБ');
}

/**
 * Русское склонение по числу: 1 часть, 2 части, 5 частей
 *
 * Выбранную форму переводим здесь же: её склеивают с числом («235 предметов»),
 * и в готовой строке словарь такое слово уже не найдёт. Английскому хватает
 * двух форм - они и стоят в словаре против трёх русских.
 */
export function plural(n, one, few, many) {
  return t(pick(n, one, few, many));
}

function pick(n, one, few, many) {
  const rest = n % 100;
  if (rest >= 11 && rest <= 14) return many;
  const d = n % 10;
  return d === 1 ? one : (d >= 2 && d <= 4 ? few : many);
}

/**
 * Закраска дорожки ползунка от нуля до ручки: видно, сколько выставлено, а у
 * знаковых (наклон -60..60) - в какую сторону. `zero` - где ноль на дорожке,
 * если он не в начале (кривые частиц). Следит за движением сам, после
 * присвоения value из кода - позвать ещё раз
 */
export function paintTrack(input, zero = null) {
  const min = Number(input.min) || 0;
  const max = Number(input.max);
  const span = max - min || 1;
  const frac = (v) => (Math.min(max, Math.max(min, v)) - min) / span;
  const base = zero !== null ? frac(zero) : (min < 0 && max > 0 ? frac(0) : 0);
  const at = frac(Number(input.value));
  input.style.setProperty('--fill-from', Math.min(base, at));
  input.style.setProperty('--fill-to', Math.max(base, at));
  if (!input.classList.contains('slider--fill')) {
    input.classList.add('slider--fill');
    input.addEventListener('input', () => paintTrack(input, zero));
  }
}

export function loadImage(src) {
  return new Promise((resolve) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => resolve(null);
    img.src = src;
  });
}

//: Скрытый выбор файла - один на все карточки
const pickFile = document.createElement('input');
pickFile.type = 'file';
pickFile.accept = 'image/*';
pickFile.hidden = true;
document.body.append(pickFile);

export function chooseFile(accept = 'image/*') {
  return chooseFiles(accept, false).then((files) => files[0] || null);
}

/** Несколько файлов разом (модель вместе с её MTL и текстурами) */
export function chooseFiles(accept = 'image/*', multiple = true) {
  return new Promise((resolve) => {
    pickFile.value = '';
    pickFile.accept = accept;
    pickFile.multiple = multiple;
    pickFile.onchange = () => resolve([...pickFile.files]);
    // Без ответа на отказ сборка ждала файл модели пять минут
    pickFile.oncancel = () => resolve([]);
    pickFile.click();
  });
}

/** Картинка ли файл. У TGA браузер типа не знает */
export const isImage = (file) => file.type.startsWith('image/') || /\.tga$/i.test(file.name);

export const chooseImage = () => chooseFile('image/*');

/** [номер, стиль] модельных стилей шапки, по одному на модель: «без шляпы» и
 * «со шляпой» в игре один файл, и две правки затёрли бы друг друга */
export function hatStyles(item) {
  const seen = new Set();
  return [...((item && item.styles) || []).entries()].filter(([, style]) => {
    const key = JSON.stringify(Object.entries(style.per_class || {}).sort());
    return !seen.has(key) && seen.add(key);
  });
}
