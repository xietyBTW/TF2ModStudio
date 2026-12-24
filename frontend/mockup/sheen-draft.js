/*
 * Черновик конструктора блеска: правки переживают закрытое или упавшее окно
 * приложения. Лежит в localStorage одним узором, без него всё работает
 */

const KEY = 'sheen-draft';

export function putDraft(fields) {
  try { localStorage.setItem(KEY, JSON.stringify(fields)); } catch { /* места нет: узор всё равно открыт */ }
}

export const keepDraft = (pattern) => putDraft(
  { id: pattern.id, name: pattern.name, length: pattern.length, ...pattern.spec() });

export function dropDraft() {
  try { localStorage.removeItem(KEY); } catch { /* нечего забывать */ }
}

/** Оставшийся узор или null. Вид чужой версии приложения не берём, а чего
 *  слою не хватает после обновления, встаёт начальным */
export function leftDraft(schema) {
  try {
    const was = JSON.parse(localStorage.getItem(KEY) || 'null');
    const kinds = Object.fromEntries(schema.types.map((x) => [x.id, x.defaults]));
    if (!was?.layers?.length || !was.layers.every((l) => kinds[l.type])) return null;
    return { ...was, layers: was.layers.map((l) => ({ ...structuredClone(kinds[l.type]), ...l })) };
  } catch { return null; }
}
