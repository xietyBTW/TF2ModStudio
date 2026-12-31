/*
 * Действия над эффектом: модули, атрибуты, системы, дети, сборка мода
 *
 * Один разбор ответа на всех: правка структуры отдаёт свежие systems и tree,
 * и после неё надо обновить и кадр, и каталог, и панель свойств.
 */

import * as api from '../api.js';
import { ask } from '../ask.js';
import { askOverwrite } from '../overwrite.js';
import { contextMenu } from '../menu.js';
import { say, sayInfo, sayError, withParticles } from '../stage.js';
import { setBusy, setStatus, showResult } from '../layout.js';
import { dockFx } from '../buildfx.js';
import { pcfNodes, pcfTree, pSystem, setTree, setSystem, pcfDiff, setDiff } from './state.js';
import { fillTree, setTitle } from './tree.js';
import { syncHistory } from './playback.js';
import { showParams } from './params.js';
import { ensureEffectMaterials, takeMaterials } from './materials.js';


// Действия над системой
// Один разбор ответа на всех: правка структуры отдаёт свежие systems и tree,
// и после неё надо обновить и кадр, и каталог, и панель свойств

//: Сколько раз панель показала новую структуру (см. systemMenu)
let applied = 0;

export async function applyStructure(res, { reselect = null, soft = false } = {}) {
  if (!res || res.error) { sayError(res?.error || 'не получилось'); return false; }
  applied += 1;
  if (res.diff) setDiff(res.diff);
  if (res.tree) {
    setTree(res.tree);
    const keep = reselect || res.selected || pSystem;
    // Систему могли переименовать или удалить - тогда показываем первую
    setSystem(pcfTree.some((n) => n.key === keep) ? keep
                : (pcfTree[0] ? pcfTree[0].key : ''));
    fillTree(pcfNodes, pSystem);
    setTitle(pSystem);
  }
  if (res.systems) {
    withParticles((w) => w.updateSystems(res.systems, pSystem, { soft }));
    ensureEffectMaterials();
  }
  if (pSystem) await showParams(pSystem);
  await syncHistory();
  return true;
}

/** Выбор группы и модуля для «Модуль +» */
export async function askModule() {
  const group = await ask({
    title: 'В какую группу',
    list: [
      { label: 'operators - что делает с частицей по ходу жизни', value: 'operators' },
      { label: 'initializers - каким рождается', value: 'initializers' },
      { label: 'renderers - чем рисуется', value: 'renderers' },
      { label: 'emitters - как выпускаются', value: 'emitters' },
      { label: 'forces - что на неё давит', value: 'forces' },
      { label: 'constraints - что ограничивает', value: 'constraints' },
    ],
    ok: 'Дальше',
  });
  if (!group) return null;
  const names = await api.particleModules(group);
  const fn = await ask({
    title: 'Какой модуль',
    text: 'Сверху - ходовые, ниже всё, что встречается в эффектах игры.',
    list: names.map((n) => ({ label: n, value: n })),
    ok: 'Добавить',
  });
  return fn ? { group, fn } : null;
}

/** Адрес модуля для действий: тот узел, на котором открыли меню */
export function currentModule() {
  if (ctxNode && ctxNode.index !== null) {
    return { group: ctxNode.group || null, index: ctxNode.index };
  }
  const open = document.querySelector('.expert__mod[open]');
  return open && open.dataset.group !== undefined
    ? { group: open.dataset.group || null, index: Number(open.dataset.index) }
    : null;
}

export const PACTS = {
  async module() {
    // Меню открыто на группе - она и есть ответ на первый вопрос
    const group = ctxNode && ctxNode.group && ctxNode.group !== 'children'
      ? ctxNode.group : null;
    let pick;
    if (group) {
      const names = await api.particleModules(group);
      const fn = await ask({
        title: 'Какой модуль',
        text: 'Сверху - ходовые, ниже всё, что встречается в эффектах игры.',
        list: names.map((n) => ({ label: n, value: n })),
        ok: 'Добавить',
      });
      pick = fn ? { group, fn } : null;
    } else {
      pick = await askModule();
    }
    if (!pick) return;
    await applyStructure(
      await api.addParticleModule(pSystem, pick.group, pick.fn));
  },

  async delmodule() {
    const mod = currentModule();
    if (!mod) return;
    const yes = await ask({ title: 'Удалить модуль?', ok: 'Удалить' });
    if (yes) {
      await applyStructure(
        await api.removeParticleModule(pSystem, mod.group, mod.index));
    }
  },

  async delattr() {
    if (!ctxNode || !ctxNode.attr) return;
    await applyStructure(await api.removeParticleAttr(
      pSystem, ctxNode.group || null, ctxNode.index, ctxNode.attr));
  },

  async detach() {
    if (!ctxNode || ctxNode.index === null) return;
    await applyStructure(
      await api.removeParticleChild(pSystem, ctxNode.index));
  },

  async attr() {
    // Параметр добавляют В МОДУЛЬ: какой именно - тот, что раскрыт в дереве
    const mod = currentModule();
    if (!mod) {
      sayInfo('Раскройте модуль в экспертном режиме - параметр добавляется в него');
      return;
    }
    const missing = await api.particleMissingAttrs(pSystem, mod.group, mod.index);
    if (!missing.length) { sayInfo('Все известные параметры уже заданы'); return; }
    // Модуль из игры приходит со всеми своими полями, и «не хватает» ему
    // обычно только пяти общих на любой модуль (плавное включение и
    // выключение). Список из одних и тех же пяти строк у каждого модуля
    // выглядит поломкой - скажем, почему он такой
    const own = missing.some((a) => !/^operator (start|end|fade)/.test(a.name));
    const name = await ask({
      title: 'Какой параметр',
      text: own
        ? 'Значение подставится такое, как в эффектах игры.'
        : 'Свои параметры у этого модуля уже все заданы. Остались общие для любого модуля: плавное включение и выключение по времени жизни системы.',
      list: missing.map((a) => ({ label: a.name, value: a.name, hint: a.help })),
      ok: 'Добавить',
    });
    if (!name) return;
    const attr = missing.find((a) => a.name === name);
    await applyStructure(await api.addParticleAttr(
      pSystem, mod.group, mod.index, attr.name, attr.t, attr.v));
  },

  /** Копирует ровно то, на чём открыли меню: параметр, модуль или группу */
  async copyone() {
    const n = ctxNode || {};
    return PACTS.copy({ group: n.group || null, index: n.index, attr: n.attr });
  },

  async copy(scope = {}) {
    const res = await api.copyParticleParams(
      pSystem, scope.group ?? null, scope.index ?? null, scope.attr ?? null);
    if (res.error) { sayError(res.error); return; }
    const text = JSON.stringify({ tf2sgParticleParams: res.payload });
    // Подпись называет, ЧТО скопировано: параметр, модуль, группа или вся
    // система - одно «параметры скопированы» на всё читалось как ошибка
    const what = scope.attr ? `Скопирован параметр «${scope.attr}»`
      : scope.index !== null && scope.index !== undefined ? 'Скопирован модуль'
      : scope.group ? `Скопирована группа «${scope.group}»`
      : 'Скопирована вся система эффекта';
    try {
      await navigator.clipboard.writeText(text);
      say(what);
    } catch {
      // Доступ к буферу может быть закрыт настройками браузера - тогда
      // показываем набор, чтобы его можно было выделить и скопировать самому
      await ask({ title: 'Скопируйте набор параметров', value: text,
                  text: 'Буфер обмена недоступен - выделите и скопируйте.' });
    }
  },

  async paste() {
    let text = '';
    try { text = await navigator.clipboard.readText(); } catch { text = ''; }
    // Чтение буфера может быть запрещено - тогда просим вставить руками
    if (!text) {
      text = await ask({ title: 'Вставьте набор параметров', value: '',
                         text: 'JSON с ключом tf2sgParticleParams' });
      if (!text) return;
    }
    let payload = null;
    try {
      payload = JSON.parse(text).tf2sgParticleParams;
    } catch (e) { sayError(`В буфере не JSON: ${e.message}`); return; }
    if (!payload) { sayError('В JSON нет раздела tf2sgParticleParams'); return; }

    // Полный набор можно влить поверх или заменить систему целиком
    let mode = 'overwrite';
    if (payload.full) {
      mode = await ask({
        title: 'Как вставить',
        list: [
          { label: 'Поверх - совпадающие параметры заменить', value: 'overwrite' },
          { label: 'Без замены - дописать только недостающее', value: 'keep' },
          { label: 'Полная замена - снести модули системы', value: 'replace' },
        ],
        ok: 'Вставить',
      });
      if (!mode) return;
    }
    const res = await api.pasteParticleParams(pSystem, payload, mode);
    if (await applyStructure(res) && res.report?.length) {
      say(`Вставлено, но часть пропущена: ${res.report[0]}`);
    }
  },

  async duplicate() {
    const name = await ask({ title: 'Имя копии', value: pSystem + '_copy' });
    if (!name) return;
    await applyStructure(await api.duplicateParticleSystem(pSystem, name),
                         { reselect: name });
  },

  async rename() {
    const name = await ask({ title: 'Новое имя системы', value: pSystem });
    if (!name || name === pSystem) return;
    await applyStructure(await api.renameParticleSystem(pSystem, name),
                         { reselect: name });
  },

  /** Подцепить готовую систему файла. Окно, а не подменю: систем в файле
   *  бывают сотни, и в подменю такой список не поместится */
  async attach() {
    const child = await ask({
      title: 'Какую систему подцепить',
      // Система стоит в дереве под каждым родителем, а в списке нужна раз
      list: [...new Set(pcfTree.map((n) => n.key))].filter((key) => key !== pSystem)
                   .map((key) => ({ label: key, value: key })),
      ok: 'Подцепить',
    });
    if (child) await applyStructure(await api.addParticleChild(pSystem, child));
  },

  /** Отцепить дочернюю по её номеру у родителя */
  async unhook(index) {
    await applyStructure(await api.removeParticleChild(pSystem, Number(index)));
  },

  async layer() {
    const res = await api.addParticleLayer(pSystem);
    await applyStructure(res, { reselect: res.selected });
    if (!res.error) say('Слой добавлен - задайте ему параметры и текстуру');
  },

  /** Родные цвета текстур: у системы и детей снимаются модули тинта */
  async natural() {
    const yes = await ask({
      title: 'Показать родные цвета текстур?',
      text: 'У этой системы и её дочерних будут удалены модули цвета, '
          + 'а базовый цвет станет белым.',
      ok: 'Убрать подкраску',
    });
    if (!yes) return;
    const res = await api.useParticleTextureColors(pSystem);
    if (res.error) { sayError(res.error); return; }
    takeMaterials(res);
    await showParams(pSystem);
    say(res.removed ? `Удалено модулей цвета: ${res.removed}`
                    : 'Модулей цвета не было - текстуры уже в родных цветах');
  },

  async remove() {
    const yes = await ask({ title: 'Удалить систему?', text: pSystem,
                            ok: 'Удалить' });
    if (!yes) return;
    await applyStructure(await api.removeParticleSystem(pSystem));
  },

  /** Система как в игре: атрибуты, модули, дочерние */
  async revert() {
    const yes = await ask({
      title: 'Вернуть систему как в игре?',
      text: 'Все правки этой системы - параметры, модули, дочерние - будут '
          + 'заменены игровыми.',
      ok: 'Вернуть',
    });
    if (!yes) return;
    if (await applyStructure(await api.revertParticleSystem(pSystem))) {
      say('Система возвращена к игровой');
    }
  },

  /** Один параметр как в игре */
  async revertattr() {
    if (!ctxNode || !ctxNode.attr) return;
    await applyStructure(await api.revertParticleAttr(
      pSystem, ctxNode.group || null, ctxNode.index, ctxNode.attr));
  },
};

//: Копирование есть у всего, кроме детей: там ссылки, а не параметры. Первый
//: пункт зависит от узла - копируют либо то, на чём щёлкнули, либо всё
export function copyItems(label) {
  return [
    ...(label ? [{ label, value: 'copyone' }] : []),
    { label: 'Копировать все параметры системы', value: 'copy' },
    { label: 'Вставить параметры', value: 'paste' },
  ];
}

/** Подменю дочерних систем: новый слой, готовая система файла или отцепить
 *  одну из своих - сразу списком, без окна */
async function childrenItem(system) {
  const kids = await api.particleChildren(system);
  return {
    label: 'Дочерние системы',
    sub: [
      { label: 'Новый слой под свою картинку', value: 'layer' },
      { label: 'Подцепить существующую…', value: 'attach' },
      ...(kids.length ? [{ label: 'Отцепить',
        sub: kids.map((k) => ({ label: k.name, value: `unhook:${k.index}` })) }] : []),
    ],
  };
}

/** Пункт меню -> действие. У части действий есть аргумент: `unhook:2` */
async function runAction(chosen) {
  const [name, arg] = chosen.split(':');
  await PACTS[name](arg);
}

/**
 * Меню системы - то же, что было на дереве систем в приложении. `lead` -
 * свои пункты сверху ({label, value, run}): у строки списка эффектов это
 * «Перейти к файлу».
 */
export async function systemMenu(e, name, lead = []) {
  // Список дочерних запрашивается до показа, а меню браузера нужно погасить
  // сразу, пока событие ещё живо
  e.preventDefault();
  // Действия работают с выбранной системой, но выбор - только если пункт
  // выбран: закрытое меню оставляло выбранной систему под курсором, и правки
  // панели (она показывает прежнюю) уходили не в ту систему
  const prev = pSystem;
  setSystem(name);
  // «Вернуть как в игре» - только когда есть что возвращать. Недоступный
  // пункт меню не гасим, а не показываем - так во всём приложении
  const status = pcfDiff.get(name);
  // Удаление - последним: подальше от обычных действий, чтобы не попасть
  // мимо. Родные цвета текстуры живут в простом режиме рядом с цветом
  const chosen = await contextMenu(e, [
    ...lead, ...(lead.length ? [null] : []),
    await childrenItem(name),
    { label: 'Переименовать систему…', value: 'rename' },
    { label: 'Дублировать систему…', value: 'duplicate' },
    null,
    ...copyItems(null),
    null,
    ...(status === 'changed' ? [{ label: 'Вернуть как в игре', value: 'revert' }] : []),
    { label: 'Удалить систему', value: 'remove' },
  ]);
  const own = lead.find((item) => item.value === chosen);
  if (!chosen || own) setSystem(prev);
  if (own) await own.run();
  else if (chosen) {
    const was = applied;
    await runAction(chosen);
    // Копирование и отказ в окне имени панель не трогают: она на прежней
    if (applied === was && pSystem === name) setSystem(prev);
  }
}

/** Меню в дереве свойств. Что предложить - решает узел под курсором */
export async function expertMenu(e, node) {
  e.preventDefault();
  const { group, index, attr } = node;
  let items;
  if (group === 'children') {
    items = index === null
      ? (await childrenItem(pSystem)).sub
      : [{ label: 'Отцепить дочернюю', value: 'detach' }];
  } else if (index === null) {
    // Заголовок группы: сюда добавляют модуль, отсюда копируют её целиком
    const label = group ? `Копировать группу «${group}»` : null;
    items = [...copyItems(label), null,
             { label: 'Добавить модуль…', value: 'module' }];
  } else if (attr) {
    items = [...copyItems(`Копировать параметр «${attr}»`), null,
             { label: 'Добавить параметр…', value: 'attr' },
             { label: 'Удалить параметр (вернуть умолчание)', value: 'delattr' },
             ...(node.changed ? [{ label: 'Вернуть значение игры', value: 'revertattr' }] : [])];
  } else {
    // Сама система - не модуль: удалять её здесь нечем, а копия равна полной
    items = [...copyItems(group ? 'Копировать этот модуль' : null), null,
             { label: 'Добавить параметр…', value: 'attr' },
             ...(group ? [{ label: 'Удалить модуль', value: 'delmodule' }] : [])];
  }

  const chosen = await contextMenu(e, items);
  if (!chosen) return;
  // Узел под курсором и есть адрес: кнопке «Параметр +» иначе пришлось бы
  // угадывать, в какой модуль добавлять
  ctxNode = node;
  await runAction(chosen);
  ctxNode = null;
}

//: Узел, на котором открыли меню - адрес для действий над модулем
export let ctxNode = null;

/**
 * Сборка мода с эффектом
 *
 * Сначала проверка: типовые поломки (нет рендерера, нулевой максимум частиц)
 * видно только в игре, и находить их там - это заново собирать и перезапускать
 * TF2. Часть находок чинится сама.
 */
export async function buildParticles() {
  setStatus('Проверка эффекта…', true);
  const lint = await api.particleLint(pSystem);
  if (lint.error) { setStatus(lint.error, false); return; }

  const bad = lint.findings || [];
  if (bad.length) {
    const fixable = bad.filter((f) => f.fixable).length;
    const answer = await ask({
      title: 'Проверка перед сборкой',
      text: bad.slice(0, 5).map((f) => (f.system ? f.system + ': ' : '') + f.message)
               .join('\n') + (bad.length > 5 ? `\n…и ещё ${bad.length - 5}` : ''),
      list: [
        ...(fixable ? [{ label: `Исправить (${fixable}) и собрать`, value: 'fix' }] : []),
        { label: 'Собрать как есть', value: 'as_is' },
      ],
      ok: 'Дальше',
    });
    if (!answer) { setStatus('Готово', false); return; }
    if (answer === 'fix') {
      const fixed = await api.fixParticleLint(pSystem);
      await applyStructure(fixed);
    }
  }

  const name = await ask({ title: 'Имя файла мода',
                           value: (pSystem || 'particles') + '.vpk' });
  if (!name) { setStatus('Готово', false); return; }

  // Этапов у этой сборки нет: линия ждёт ответа и сразу идёт к финалу
  setBusy(true);
  dockFx.start('Сборка VPK…');
  // Отказ Python приходит исключением: без перехвата полоса так и осталась
  // бы «в сборке»
  const res = await askOverwrite((overwrite) => api.exportParticlesVpk(name, overwrite)
    .catch((e) => ({ error: e.message || String(e) })));
  setBusy(false);
  if (!res) { dockFx.finish(false, 'Готово', true); return; }
  if (res.error) { dockFx.finish(false, res.error); showResult(false); return; }

  // Обход sv_pure в казуале не грузит PCF больше оригинального: выросший
  // файл просто не заработает, и знать об этом надо до похода в игру
  const over = res.overflow;
  const kb = (over / 1024).toFixed(over < 10240 ? 1 : 0);
  const file = String(res.path || name).split(/[\\/]/).pop();
  dockFx.finish(true, over && over > 0
    ? `Собрано, но файл эффектов больше оригинала на ${kb} КБ: в казуале он не загрузится`
    // Свой файл игра грузит только по манифесту: он лёг в мод рядом
    : res.manifest ? `Мод собран · ${file} · с манифестом частиц`
    : `Мод собран · ${file}`);
  showResult(true, !(over > 0));
}
