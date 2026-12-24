/*
 * Конструктор узора блеска Killstreak
 *
 * Узор - слои (полоса, вспышка, искры, надпись, картинка), у каждого свой цвет
 * и свой отрезок времени внутри прохода. Кадры считает Python
 * (sheen_builder.py) - те же, что уйдут в мод
 *
 * Слева превью (sheen-player) и слои на шкале времени (sheen-timeline), справа
 * одна из панелей: слой, весь узор, варианты, готовые, свои. Состояние узора и
 * история - SheenPattern, команды с клавишами - sheen-actions. Здесь окно
 * только сводит их вместе
 *
 * Превью - плоская плитка в пропорциях показанного оружия: маска ложится на
 * оружие плоско, как трафарет сбоку, и растягивается на его габариты
 * (калибровка в игре)
 */

import * as api from './api.js';
import { t } from './i18n.js';
import { ask } from './ask.js';
import { chooseFile, isImage, paintTrack } from './util.js';
import { tagRow } from './effect-fields.js';
import { el, button } from './sheen-ui.js';
import { SheenPattern, pictureFields } from './sheen-pattern.js';
import { createPlayer } from './sheen-player.js';
import { createTimeline } from './sheen-timeline.js';
import { createProps, IMAGE_TYPES } from './sheen-props.js';
import { createFinish } from './sheen-finish.js';
import { createPresets, createLayerTypes } from './sheen-presets.js';
import { createVariants } from './sheen-variants.js';
import { createMine } from './sheen-mine.js';
import { createExchange, CODE, FILE } from './sheen-exchange.js';
import { createActions } from './sheen-actions.js';
import { builderCommands } from './sheen-commands.js';
import { keepDraft, putDraft, dropDraft, leftDraft } from './sheen-draft.js';

const dlg = document.getElementById('sheenb');

/** Поля нового узора: первый готовый под своим именем */
const freshFields = (schema, length) => ({
  id: '', name: t('Мой узор'), quality: 'medium', length: Number(length) || 2.5,
  layers: structuredClone(schema.presets[0].spec.layers) });

/** Поля сохранённого узора или {error} */
async function savedFields(patternId) {
  const res = await api.sheenPatternLoad(patternId).catch((err) => ({ error: err.message }));
  if (res.error) return res;
  return { id: res.id, name: res.name, length: res.length, layers: res.spec.layers,
           quality: res.spec.quality || 'medium', finish: res.spec.finish };
}

/**
 * Открывает конструктор. `patternId` - свой узор для правки (пусто - новый),
 * `length` - длина прохода нового узора, секунды (у своего - его сохранённая).
 * Цвет блеска здесь не задаётся: свой узор красят его слои, а цвет эффекта
 * для него белый (vmt_effects._sheen).
 * Отдаёт {id, length, gone}: сохранённый узор (id пуст - не сохраняли) и id
 * удалённых из списка. null - ничего не менялось
 */
export async function openSheenBuilder({ patternId = '', length = 2.5 } = {}) {
  const schema = await api.sheenBuilderSchema();
  const fields = patternId ? await savedFields(patternId) : freshFields(schema, length);
  if (fields.error) {
    await ask({ title: t('Узор не открылся'), text: fields.error, ok: t('Закрыть'), cancel: false });
    return null;
  }
  const pattern = new SheenPattern(schema, fields);
  const draft = leftDraft(schema);

  return new Promise((resolve) => {
    let alive = true;          // этот показ окна: после закрытия всё молчит
    let kept = null;           // сохранено без закрытия окна
    const gone = [];

    /** Правка узора. `list` - перерисовать строки и настройки слоя: это
     *  законченное действие, а не ползунок, и шаг отмены у него свой */
    const changed = ({ list = false } = {}) => {
      player.leaveCompare();
      if (list) renderLayers();
      if (list) pattern.flush(); else pattern.commit();
      player.refresh();
    };
    /** Новые слои вместо прежних. `live` - ползунок ещё тянут */
    const edit = (layers, { live = false } = {}) => {
      pattern.setLayers(layers);
      player.leaveCompare();
      timeline.render();
      props.render();
      if (!live) panels.finish.render();
      if (live) pattern.commit(); else pattern.flush();
      player.refresh();
    };
    const select = (i) => {
      pattern.selected = i;
      show('props');
      renderLayers();
    };
    const travel = (d) => {
      if (!pattern.travel(d)) return;
      player.leaveCompare();
      if (tab === 'types') show('props');
      renderAll();
      player.refresh();
    };

    const addLayer = (type, image) => {
      if (pattern.full) return;
      pattern.add(type, image);
      show('props');
      player.lookFrom(pattern.current.side);
      changed({ list: true });
    };
    const useSpec = (spec) => {
      pattern.usePreset(spec);
      changed({ list: true });
    };
    const pasteLayers = (layers) => {
      if (!pattern.paste(layers)) return;
      show('props');
      changed({ list: true });
    };
    // Слой появляется уже с картинкой: пустого не видно
    const withImage = async (file, use) => {
      if (!file) return;
      let image;
      try {
        image = await api.upload(file);
      } catch (err) { player.say(err.message); return; }
      if (alive) use(image);
    };
    const addImage = (file) => withImage(file, (image) => addLayer('image', image));

    /** Другой узор в этом же окне. `saved` - он уже есть в списке. Отдаёт,
     *  открылся ли он */
    async function openOther(next, saved) {
      if (next.error) { player.say(next.error); return false; }
      if (pattern.dirty && !await ask({ title: t('Узор не сохранён'),
        text: t('Открыть другой и потерять правки?'), ok: t('Открыть') })) return false;
      if (!alive) return false;
      pattern.open(next, saved);
      player.leaveCompare();
      show('props');
      renderAll();
      faceIt();
      player.refresh();
      return true;
    }

    // Надпись и картинка читаются с одной стороны: с неё узор и показываем
    const faceIt = () => player.lookFrom(pattern.layers.find((l) => l.side)?.side);

    const player = createPlayer(pattern, {
      onDropImage: addImage,
      onSheet: () => { showSize(); props.mark(); },
      onPlayhead: (pos) => timeline.showPlayhead(pos),
      onTransform: () => changed({ list: true }),
      onSide: (left) => dlg.classList.toggle('is-left', left),
    });

    // Длина прохода - в шапке слоёв: она растягивает их шкалу
    const lengthOut = el('span', 'mono sheenb__val');
    const lengthIn = Object.assign(el('input', 'slider'), { type: 'range', min: 1, max: 8, step: 0.5 });
    lengthIn.setAttribute('aria-label', t('Длина прохода'));
    const showLength = () => {
      lengthIn.value = pattern.length;
      paintTrack(lengthIn);
      lengthOut.textContent = t(`${pattern.length.toFixed(1)} с`);
      timeline.renderRuler();
    };
    lengthIn.addEventListener('input', () => {
      pattern.length = Number(lengthIn.value);
      showLength();
      showSize();
      changed();
    });
    lengthIn.addEventListener('change', () => props.render());   // секунды в «С и до»
    const lengthBox = el('label', 'sheenb__length');
    lengthBox.append(el('span', 'sheenb__lbl', t('Длина прохода')), lengthIn, lengthOut);

    const commands = builderCommands(pattern, {
      changed, player, travel, pasteLayers, save: () => doSave({ stay: true }),
      add: () => toggle('types'), help: () => toggle('keys'), random: () => {
        show('variants');
        useSpec(panels.variants.random());
      },
      rename: () => { show('props'); props.rename(); },
      refreshLayers: () => { renderLayers(); player.refresh(); },
    });
    const body = el('div', 'ask__body sheenb__body');
    const actions = createActions(commands, dlg, body);

    const timeline = createTimeline(pattern, schema, {
      changed: () => { show('props'); changed({ list: true }); },
      select,
      refresh: () => player.refresh(),
      onSeek: (f) => player.seek(f),
      onLoop: (range) => { player.loop = range; },
      onAdd: () => toggle('types'),
      playhead: () => player.at,
      layerMenu: (i) => {
        if (pattern.selected !== i) select(i);
        return actions.menu('layer');
      },
      extra: [lengthBox],
    });
    const props = createProps(pattern, schema, {
      changed, syncColour: () => timeline.syncColour(), say: (text) => player.say(text),
      onSide: (side) => player.lookFrom(side),
    });
    const mine = createMine(pattern, {
      open: async (id) => openOther(await savedFields(id), true),
      addLayers: async (id) => {
        const got = await savedFields(id);
        if (got.error) player.say(got.error);
        else if (alive) pasteLayers(got.layers);
      },
      onDelete: (id) => {
        gone.push(id);
        if (kept?.id === id) kept = null;
        if (pattern.id === id) { pattern.detach(); syncActs(); }
      },
      say: (text) => player.say(text),
    });
    const fixed = (box) => ({ box, render() {} });
    const panels = {
      props,
      finish: createFinish(pattern, schema, { edit, changed }),
      variants: createVariants(pattern, schema, useSpec),
      presets: fixed(createPresets(schema, useSpec, async () => withImage(
        await chooseFile(IMAGE_TYPES),
        (image) => useSpec({ layers: [{ ...pattern.types.image.defaults, ...pictureFields(image) }] })))),
      mine,
      types: fixed(createLayerTypes(schema, async (type) => {
        if (type === 'image') addImage(await chooseFile(IMAGE_TYPES));
        else addLayer(type);
      })),
      keys: fixed(actions.sheet([['view', t('Просмотр')], ['layer', t('Слой')], ['pattern', t('Узор')]])),
    };
    const exchange = createExchange(pattern, {
      adopt: ({ name: title, length: seconds, spec }) => openOther(
        { id: '', name: title || t('Мой узор'), length: seconds, ...spec }, false),
      say: (text, warn) => player.say(text, warn),
    });

    // Шапка
    const name = Object.assign(el('input', 'input sheenb__name'),
      { type: 'text', maxLength: 60, placeholder: t('Имя узора') });
    name.setAttribute('aria-label', t('Имя узора'));
    name.addEventListener('input', () => { pattern.name = name.value; });
    const undo = button('↶', 'textbtn sheenb__hist', t('Отменить (Ctrl+Z)'));
    const redo = button('↷', 'textbtn sheenb__hist', t('Вернуть (Ctrl+Y)'));
    undo.addEventListener('click', () => travel(-1));
    redo.addEventListener('click', () => travel(1));
    const share = button(t('Поделиться'), 'tag', t('Код, файл или гифка узора'));
    share.addEventListener('click', (e) => exchange.menu(e));
    const keys = button('?', 'tag', t('Клавиши (F1)'));
    keys.setAttribute('aria-label', t('Клавиши'));
    keys.addEventListener('click', () => toggle('keys'));
    const head = el('div', 'sheenb__top');
    head.append(name, undo, redo, share, keys);

    // Правая колонка: вкладки и панель под ними
    let tab = 'props';
    const tabs = tagRow([['props', t('Слой')], ['finish', t('Весь узор')], ['variants', t('Варианты')],
      ['presets', t('Готовые')], ['mine', t('Мои узоры')]].map(([value, label]) => ({ value, label })),
    () => tab, (id) => show(id));
    const tabBar = el('div', 'sheenb__tabs');
    tabBar.append(...tabs.tags);

    /** Что стоит справа. Без слоёв настраивать нечего - остаётся выбор слоя */
    function show(id) {
      const next = id === 'props' && !pattern.layers.length ? 'types' : id;
      const other = next !== tab;
      tab = next;
      for (const [key, panel] of Object.entries(panels)) panel.box.hidden = key !== tab;
      tabs.mark();
      timeline.markAdding(tab === 'types');
      keys.classList.toggle('is-active', tab === 'keys');
      if (other) panels[tab].render();
      if (other) right.scrollTop = 0;
    }
    const toggle = (id) => {
      show(tab === id ? 'props' : id);
      // В узком окне правая колонка стоит под списком слоёв
      if (tab === id) right.scrollIntoView({ block: 'nearest' });
    };

    // Низ: качество, вес маски и сохранение
    const sizeOut = el('span', 'mono sheenb__val');
    // Размер и вес маски - формулой, как sheen_builder.mask_shape и
    // sheen_patterns.frames_for: сразу при нажатии, без ожидания кадров
    function showSize() {
      const h = schema.quality[pattern.quality] || 128;
      const aspect = player.sheet?.aspect || schema.default_aspect;
      const w = Math.min(1024, Math.max(16, 2 ** Math.round(Math.log2(Math.max(4, h * aspect)))));
      const fr = schema.frames;
      const frames = Math.min(fr.max, Math.max(fr.min, Math.round(pattern.length * fr.fps) + 1));
      const dots = frames * w * h;
      // Смешанная запись цвета лежит в моде без сжатия (sheen_builder.mask_raw)
      const raw = Math.max(...(player.sheet?.tint || [1])) > 1 && dots * 3 <= schema.raw_limit;
      const mb = (raw ? dots * 3 : dots / 2) / (1024 * 1024);
      sizeOut.textContent = t(`${w}×${h} · ${mb < 1 ? mb.toFixed(2) : mb.toFixed(1)} МБ`);
    }
    const quality = tagRow([['low', t('Низкое')], ['medium', t('Среднее')], ['high', t('Высокое')]]
      .map(([value, label]) => ({ value, label })), () => pattern.quality,
    (v) => { pattern.quality = v; showSize(); changed(); });
    const qualityBox = el('div', 'sheenb__quality');
    qualityBox.title = t('Чётче узор - тяжелее мод. Справа - сколько маска займёт в моде.');
    qualityBox.append(el('span', 'sheenb__lbl', t('Качество')), ...quality.tags, sizeOut);

    const copy = button(t('Сохранить копией'), 'textbtn');
    const cancel = button(t('Отмена'), 'textbtn');
    const save = button(t('Сохранить узор'), 'btn--primary');
    const acts = el('div', 'ask__acts sheenb__acts');
    acts.append(qualityBox, copy, cancel, save);

    // Черновик прошлого показа окна
    const left = el('div', 'sheenb__col');
    const asked = draft && draftBar(draft);
    if (asked) left.append(asked);
    left.append(player.box, timeline.box);
    const right = el('div', 'sheenb__col sheenb__col--right');
    right.append(tabBar, ...Object.values(panels).map((p) => p.box));
    const main = el('div', 'sheenb__main');
    main.append(left, right);
    // Фокус при открытии - окну, а не имени: иначе пробел писался бы в него
    body.tabIndex = -1;
    body.autofocus = true;
    body.append(head, main, acts);
    dlg.replaceChildren(body);

    function draftBar(was) {
      const bar = el('div', 'sheenb__draft');
      const take = button(t('Вернуть'), 'textbtn textbtn--sm');
      const drop = button(t('Убрать'), 'textbtn textbtn--sm');
      take.addEventListener('click', async () => {
        if (await openOther(was, false)) bar.remove();
      });
      drop.addEventListener('click', () => { bar.remove(); dropDraft(); });
      bar.append(el('span', '', t(`Остался несохранённый узор «${was.name}».`)), take, drop);
      return bar;
    }

    // Из буфера: картинка - слоем, код - узором, иначе слои, взятые Ctrl+C
    const onPaste = (e) => {
      if (/^(text|number|search)$/.test(e.target.type || '')) return;
      const image = [...(e.clipboardData?.files || [])].find(isImage);
      const text = (e.clipboardData?.getData('text') || '').trim();
      e.preventDefault();
      if (image) addImage(image);
      else if (text.startsWith(CODE)) exchange.take({ code: text });
      else commands.find((c) => c.id === 'paste').run();
    };
    dlg.addEventListener('paste', onPaste);
    // Файл узора бросают в любое место окна, картинки ловит само превью
    dlg.ondragover = (e) => { if ([...(e.dataTransfer?.types || [])].includes('Files')) e.preventDefault(); };
    dlg.ondrop = (e) => {
      const file = [...(e.dataTransfer?.files || [])].find((f) => f.name.toLowerCase().endsWith(FILE));
      if (e.dataTransfer?.files.length) e.preventDefault();
      if (file) exchange.openFile(file);
    };

    // Закрытие
    let saving = false;
    const finish = () => {
      if (!alive) return;
      alive = false;
      // Про прошлый черновик так и не решили: спросим в следующий раз
      if (asked?.isConnected) putDraft(draft); else dropDraft();
      player.dispose();
      pattern.dispose();
      actions.dispose();
      dlg.removeEventListener('paste', onPaste);
      dlg.classList.remove('is-left');
      dlg.close();
      resolve(kept || gone.length ? { id: '', ...kept, gone } : null);
    };
    const leave = async () => {
      if (saving) return;
      if (pattern.dirty && !await ask({ title: t('Узор не сохранён'),
        text: t('Закрыть и потерять правки?'), ok: t('Закрыть') })) return;
      finish();
    };
    cancel.addEventListener('click', leave);
    // Esc - как «Отмена» (своим обработчиком: прошлые показы не копятся).
    // Нажатие ловим сами: второе подряд Chromium закрывает без события cancel
    dlg.oncancel = (e) => { e.preventDefault(); leave(); };
    dlg.onkeydown = (e) => { if (e.key === 'Escape') dlg.oncancel(e); };

    /** Сохраняет узор. `stay` - окно остаётся открытым, `asCopy` - новым узором */
    async function doSave({ stay = false, asCopy = false } = {}) {
      if (saving) return;
      saving = true;
      save.disabled = copy.disabled = true;
      const title = asCopy ? t(`${pattern.name} (копия)`) : pattern.name;
      // На время запроса правки уходят в узор, а не в сохранённое
      const shot = pattern.shot();
      const res = await api.sheenPatternSave(asCopy ? '' : pattern.id, title, pattern.spec(), pattern.length)
        .catch((err) => ({ error: err.message }));
      saving = false;
      save.disabled = copy.disabled = false;
      if (res.error) { player.say(res.error); return; }
      if (!alive) return;
      kept = { id: res.id, length: pattern.length };
      if (!stay) { finish(); return; }
      pattern.markSaved(res.id, shot);
      dropDraft();
      syncActs();
      player.say(t('Узор сохранён.'), false);
    }
    save.addEventListener('click', () => doSave());
    copy.addEventListener('click', () => doSave({ asCopy: true }));

    function syncActs() { copy.hidden = !pattern.id; }
    pattern.onHistory = () => {
      undo.disabled = !pattern.canUndo;
      redo.disabled = !pattern.canRedo;
      if (name.value !== pattern.name) name.value = pattern.name;
      if (pattern.dirty) keepDraft(pattern);
    };

    function renderLayers() {
      timeline.render();
      props.render();
      if (tab === 'finish') panels.finish.render();
    }
    function renderAll() {
      renderLayers();
      showLength();
      showSize();
      quality.mark();
      syncActs();
      pattern.onHistory();
    }

    renderAll();
    faceIt();
    tab = '';
    show(pattern.id ? 'props' : 'presets');
    dlg.showModal();
    player.refresh();
    player.start();
  });
}
