/*
 * Команды конструктора блеска: одна запись - и клавиша, и пункт меню слоя, и
 * строка в списке клавиш
 *
 * Команда: {id, group, label, code, keys, run, on}. code - «mod+KeyZ», где mod
 * - Ctrl или Cmd, а буква по месту на клавиатуре: в русской раскладке клавиши
 * те же. label - строка или функция, on - доступна ли сейчас
 */

import { t } from './i18n.js';
import { el } from './sheen-ui.js';

//: Поле, где свои Ctrl+Z, пробел и буквы
const typing = (node) => node.tagName === 'INPUT' && /^(text|number|search)$/.test(node.type);
//: Клавиши, которыми двигают ползунок в фокусе
const SLIDER = /^(Arrow|Home|End|Page)/;

const codeOf = (e) => [(e.ctrlKey || e.metaKey) && 'mod', e.shiftKey && 'shift', e.altKey && 'alt', e.code]
  .filter(Boolean).join('+');
const labelOf = (c) => (typeof c.label === 'function' ? c.label() : c.label);
const ready = (c) => !c.on || c.on();

/** `commands` - список команд, `dlg` - окно, где они слушаются, `body` - куда
 *  уходит фокус со щелчка мимо поля */
export function createActions(commands, dlg, body) {
  // После щелчка мышью фокус остаётся на кнопке, и пробел жал бы её снова: он
  // достаётся кнопке, только когда до неё дошли клавишей Tab
  let byKeyboard = false;
  const onPointer = (e) => {
    byKeyboard = false;
    // Рамка и шкала фокус не берут: останься он в имени, Ctrl+Z правил бы имя
    if (typing(document.activeElement) && !typing(e.target)) body.focus();
  };
  const onKey = (e) => {
    if (e.key === 'Tab') byKeyboard = true;
    if (typing(e.target) || (e.target.type === 'range' && SLIDER.test(e.code))) return;
    if (e.code === 'Space' && byKeyboard) return;
    const code = codeOf(e);
    const command = commands.find((c) => [c.code].flat().includes(code));
    if (!command) return;
    e.preventDefault();
    if (ready(command)) command.run();
  };
  dlg.addEventListener('pointerdown', onPointer, true);
  dlg.addEventListener('keydown', onKey);

  return {
    /** Пункты меню группы: null между подгруппами */
    menu: (group) => commands.filter((c) => c.group === group && !c.hidden).flatMap((c) => [
      ...(c.rule ? [null] : []),
      { label: labelOf(c), keys: c.keys, disabled: !ready(c), run: c.run }]),
    /** Список клавиш */
    sheet(groups) {
      const box = el('section', 'sheenb__keys');
      box.append(el('h3', 'sheenb__propstitle', t('Клавиши')));
      for (const [group, title] of groups) {
        const list = el('dl', 'sheenb__keylist');
        for (const c of commands.filter((x) => x.group === group && x.keys)) {
          list.append(el('dt', 'mono', c.keys), el('dd', '', c.help || labelOf(c)));
        }
        box.append(el('h4', 'label', title), list);
      }
      return box;
    },
    dispose() {
      dlg.removeEventListener('pointerdown', onPointer, true);
      dlg.removeEventListener('keydown', onKey);
    },
  };
}
