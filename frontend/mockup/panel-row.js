/*
 * Строка списка в панели на месте альбома (брелки, одежда на руках):
 * миниатюра, название с подписью и действия. Строку выбирают щелчком или с
 * клавиатуры, Delete убирает
 */

const ICONS = {
  eye: '<path d="M1.5 8S4 3.8 8 3.8 14.5 8 14.5 8 12 12.2 8 12.2 1.5 8 1.5 8Z"/><circle cx="8" cy="8" r="1.9"/>',
  off: '<path d="M1.5 8S4 3.8 8 3.8 14.5 8 14.5 8 12 12.2 8 12.2 1.5 8 1.5 8Z"/><path d="M3 13 13 3"/>',
  change: '<path d="M2.5 6h9M9 3.5 11.5 6 9 8.5M13.5 10.5h-9M7 8l-2.5 2.5L7 13"/>',
  copy: '<path d="M5.5 5.5h8v8h-8z"/><path d="M10.5 5.5v-3h-8v8h3"/>',
  drop: '<path d="M4 4l8 8M12 4l-8 8"/>',
};

export const iconOf = (name) => `<svg viewBox="0 0 16 16" aria-hidden="true">${ICONS[name]}</svg>`;

/** Кнопка-значок в конце строки */
export function act(icon, title, run) {
  const b = document.createElement('button');
  b.type = 'button';
  b.className = 'cpanel__act';
  b.dataset.act = icon;
  b.title = title;
  b.setAttribute('aria-label', title);
  b.innerHTML = iconOf(icon);
  b.addEventListener('click', run);
  return b;
}

export function panelRow({ thumb, name, note, off, chosen, acts, choose, drop }) {
  const b = document.createElement('div');
  b.className = 'cpanel__row';
  b.classList.toggle('is-off', off);
  b.setAttribute('role', 'option');
  b.setAttribute('aria-selected', String(chosen));
  b.tabIndex = 0;
  const text = document.createElement('span');
  text.className = 'cpanel__text';
  for (const [cls, value] of [['cpanel__name', name], ['cpanel__src', note]]) {
    const el = document.createElement('div');
    el.className = cls;
    el.textContent = value;
    text.append(el);
  }
  const box = document.createElement('span');
  box.className = 'cpanel__acts';
  box.append(...acts);
  b.append(thumb, text, box);
  b.addEventListener('click', (e) => { if (!e.target.closest('.cpanel__act')) choose(); });
  b.addEventListener('keydown', (e) => {
    if (e.target !== b) return;
    if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); choose(); }
    if (e.key === 'Delete') drop();
  });
  return b;
}
