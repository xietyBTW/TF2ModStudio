/*
 * Конструктор узора блеска Killstreak
 *
 * Узор - слои (полоса, вспышка, искры, дымка, картинка), у каждого свой
 * цвет и свой отрезок времени внутри прохода. Кадры считает Python
 * (sheen_builder.py) - те же, что уйдут в мод
 *
 * Слева превью (sheen-player) и слои на шкале времени (sheen-timeline),
 * справа настройки выбранного слоя (sheen-props), готовые узоры или выбор
 * нового слоя (sheen-presets). Состояние узора и история - SheenPattern
 *
 * Превью - плоская плитка в пропорциях показанного оружия: маска ложится на
 * оружие плоско, как трафарет сбоку, и растягивается на его габариты
 * (калибровка в игре)
 */

import * as api from './api.js';
import { t } from './i18n.js';
import { ask } from './ask.js';
import { chooseFile, paintTrack } from './util.js';
import { tagRow } from './effect-fields.js';
import { el, button } from './sheen-ui.js';
import { SheenPattern, pictureFields } from './sheen-pattern.js';
import { createPlayer } from './sheen-player.js';
import { createTimeline } from './sheen-timeline.js';
import { createProps, IMAGE_TYPES } from './sheen-props.js';
import { createPresets, createLayerTypes, loadThumbs } from './sheen-presets.js';

const dlg = document.getElementById('sheenb');

//: Текстовое поле в фокусе: там свои Ctrl+Z, пробел и Delete
const typing = (node) => node.tagName === 'INPUT' && /^(text|number|search)$/.test(node.type);

/** Узор для правки: сохранённый или новый из первого готового. null - не открылся */
async function openPattern(schema, patternId, length) {
  const fields = { id: '', name: t('Мой узор'), layers: structuredClone(schema.presets[0].spec.layers),
                   length: Number(length) || 2.5, quality: 'medium' };
  if (!patternId) return new SheenPattern(schema, fields);
  const res = await api.sheenPatternLoad(patternId).catch((err) => ({ error: err.message }));
  if (res.error) {
    await ask({ title: t('Узор не открылся'), text: res.error, ok: t('Закрыть'), cancel: false });
    return null;
  }
  return new SheenPattern(schema, { ...fields, id: res.id, name: res.name, layers: res.spec.layers,
                                    quality: res.spec.quality || 'medium', length: res.length });
}

/**
 * Открывает конструктор. `patternId` - свой узор для правки (пусто - новый),
 * `length` - длина прохода нового узора, секунды (у своего - его сохранённая).
 * Цвет блеска здесь не задаётся: свой узор красят его слои, а цвет эффекта
 * для него белый (vmt_effects._sheen).
 * Отдаёт {id, length} сохранённого узора, {deleted} или null.
 */
export async function openSheenBuilder({ patternId = '', length = 2.5 } = {}) {
  const schema = await api.sheenBuilderSchema();
  const pattern = await openPattern(schema, patternId, length);
  if (!pattern) return null;

  return new Promise((resolve) => {
    let alive = true;          // этот показ окна: после закрытия всё молчит

    /** Правка узора. `list` - перерисовать строки и настройки слоя */
    const changed = ({ list = false } = {}) => {
      if (list) renderLayers();
      pattern.commit();
      player.refresh();
    };
    const select = (i) => {
      pattern.selected = i;
      show('props');
      renderLayers();
    };
    const travel = (d) => {
      if (!pattern.travel(d)) return;
      show('props');
      renderAll();
      player.refresh();
    };

    const addLayer = (type, image) => {
      if (pattern.full) return;
      pattern.add(type, image);
      show('props');
      changed({ list: true });
    };
    const usePreset = (layers) => {
      pattern.usePreset(layers);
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

    const player = createPlayer(pattern, {
      onDropImage: addImage,
      onSheet: () => { showSize(); props.mark(); },
      onPlayhead: (pos) => timeline.showPlayhead(pos),
      onTransform: () => changed({ list: true }),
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

    const timeline = createTimeline(pattern, schema, dlg, {
      changed: () => { show('props'); changed({ list: true }); },
      select,
      refresh: () => player.refresh(),
      onSeek: (f) => player.seek(f),
      onAdd: () => toggle('types'),
      extra: [lengthBox],
    });
    const props = createProps(pattern, schema, {
      changed, syncColour: () => timeline.syncColour(), say: (text) => player.say(text),
    });
    const panels = {
      props: props.box,
      presets: createPresets(schema, usePreset, async () => withImage(
        await chooseFile(IMAGE_TYPES),
        (image) => usePreset([{ ...pattern.types.image.defaults, ...pictureFields(image) }]))),
      types: createLayerTypes(schema, async (type) => {
        if (type === 'image') addImage(await chooseFile(IMAGE_TYPES));
        else addLayer(type);
      }),
    };

    // Шапка
    const name = Object.assign(el('input', 'input sheenb__name'),
      { type: 'text', value: pattern.name, maxLength: 60, placeholder: t('Имя узора') });
    name.setAttribute('aria-label', t('Имя узора'));
    name.addEventListener('input', () => { pattern.name = name.value; });
    const undo = button('↶', 'textbtn sheenb__hist', t('Отменить (Ctrl+Z)'));
    const redo = button('↷', 'textbtn sheenb__hist', t('Вернуть (Ctrl+Y)'));
    undo.addEventListener('click', () => travel(-1));
    redo.addEventListener('click', () => travel(1));
    const syncHistory = () => { undo.disabled = !pattern.canUndo; redo.disabled = !pattern.canRedo; };
    pattern.onHistory = syncHistory;
    const presetsBtn = button(t('Готовые узоры'), 'tag');
    presetsBtn.addEventListener('click', () => toggle('presets'));
    const head = el('div', 'sheenb__top');
    head.append(name, undo, redo, presetsBtn);

    /** Что стоит справа: 'props', 'presets' или 'types'. Без слоёв
     *  настраивать нечего - остаётся выбор слоя */
    function show(id) {
      const at = id === 'props' && !pattern.layers.length ? 'types' : id;
      for (const [key, box] of Object.entries(panels)) box.hidden = key !== at;
      presetsBtn.classList.toggle('is-active', at === 'presets');
      presetsBtn.setAttribute('aria-pressed', at === 'presets');
      timeline.markAdding(at === 'types');
    }
    const toggle = (id) => {
      show(panels[id].hidden ? id : 'props');
      // В узком окне правая колонка стоит под списком слоёв
      if (!panels[id].hidden) panels[id].scrollIntoView({ block: 'nearest' });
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
      const mb = (frames * w * h) / 2 / (1024 * 1024);
      sizeOut.textContent = t(`${w}×${h} · ${mb < 1 ? mb.toFixed(2) : mb.toFixed(1)} МБ`);
    }
    const quality = tagRow([['low', t('Низкое')], ['medium', t('Среднее')], ['high', t('Высокое')]]
      .map(([value, label]) => ({ value, label })), () => pattern.quality,
    (v) => { pattern.quality = v; showSize(); changed(); });
    const qualityBox = el('div', 'sheenb__quality');
    qualityBox.title = t('Чётче узор - тяжелее мод. Справа - сколько маска займёт в моде.');
    qualityBox.append(el('span', 'sheenb__lbl', t('Качество')), ...quality.tags, sizeOut);

    const del = button(t('Удалить узор'), 'textbtn');
    const copy = button(t('Сохранить копией'), 'textbtn');
    del.hidden = copy.hidden = !pattern.id;
    const cancel = button(t('Отмена'), 'textbtn');
    const save = button(t('Сохранить узор'), 'btn--primary');
    const acts = el('div', 'ask__acts sheenb__acts');
    acts.append(qualityBox, del, copy, cancel, save);

    // Раскладка
    const left = el('div', 'sheenb__col');
    left.append(player.box, timeline.box);
    const right = el('div', 'sheenb__col sheenb__col--right');
    right.append(...Object.values(panels));
    const main = el('div', 'sheenb__main');
    main.append(left, right);
    const body = el('div', 'ask__body sheenb__body');
    // Фокус при открытии - окну, а не имени: иначе пробел писался бы в него
    body.tabIndex = -1;
    body.autofocus = true;
    body.append(head, main, acts);
    dlg.replaceChildren(body);

    // Клавиши. После щелчка мышью фокус остаётся на кнопке, и пробел жал бы
    // её снова: он достаётся кнопке, только когда до неё дошли клавишей Tab
    let byKeyboard = false;
    const onPointer = (e) => {
      byKeyboard = false;
      // Рамка и шкала фокус не берут: останься он в имени, Ctrl+Z правил бы имя
      if (typing(document.activeElement) && !typing(e.target)) body.focus();
    };
    const onKey = (e) => {
      if (e.key === 'Tab') byKeyboard = true;
      if (typing(e.target)) return;
      const mod = e.ctrlKey || e.metaKey;
      if (mod && e.code === 'KeyZ') {
        e.preventDefault();
        travel(e.shiftKey ? 1 : -1);
      } else if (mod && e.code === 'KeyY') {
        e.preventDefault();
        travel(1);
      } else if (e.code === 'Space' && !byKeyboard) {
        e.preventDefault();
        player.togglePlay();
      } else if (e.key === 'Delete' && e.target.closest('.sheenb__lane') && pattern.current) {
        e.preventDefault();
        pattern.remove(pattern.selected);
        show('props');
        changed({ list: true });
      }
    };
    dlg.addEventListener('pointerdown', onPointer, true);
    dlg.addEventListener('keydown', onKey);

    // Закрытие
    let saving = false;
    const finish = (value) => {
      if (!alive) return;
      alive = false;
      player.dispose();
      pattern.dispose();
      timeline.dispose();
      dlg.removeEventListener('pointerdown', onPointer, true);
      dlg.removeEventListener('keydown', onKey);
      dlg.close();
      resolve(value);
    };
    const leave = async () => {
      if (saving) return;
      if (pattern.dirty && !await ask({ title: t('Узор не сохранён'),
        text: t('Закрыть и потерять правки?'), ok: t('Закрыть') })) return;
      finish(null);
    };
    cancel.addEventListener('click', leave);
    // Esc - как «Отмена» (своим обработчиком: прошлые показы не копятся).
    // Нажатие ловим сами: второе подряд Chromium закрывает без события cancel
    dlg.oncancel = (e) => { e.preventDefault(); leave(); };
    dlg.onkeydown = (e) => { if (e.key === 'Escape') dlg.oncancel(e); };

    /** Запрос, на время которого окно не закрыть. Ошибка - строкой под превью */
    const locked = async (request) => {
      if (saving) return null;
      saving = true;
      save.disabled = copy.disabled = del.disabled = true;
      let res;
      try {
        res = await request();
      } catch (err) {
        res = { error: err.message };
      }
      saving = false;
      save.disabled = copy.disabled = del.disabled = false;
      if (res.error) { player.say(res.error); return null; }
      return res;
    };
    const doSave = async (asCopy) => {
      const label = asCopy ? t(`${pattern.name} (копия)`) : pattern.name;
      const res = await locked(() => api.sheenPatternSave(asCopy ? '' : pattern.id, label,
                                                          pattern.spec(), pattern.length));
      if (res) finish({ id: res.id, length: pattern.length });
    };
    save.addEventListener('click', () => doSave(false));
    copy.addEventListener('click', () => doSave(true));
    del.addEventListener('click', async () => {
      if (!await ask({ title: t('Удалить узор'), text: t(`«${pattern.name}» пропадёт из списка узоров.`),
        ok: t('Удалить') })) return;
      if (await locked(() => api.sheenPatternDelete(pattern.id))) {
        finish({ id: '', deleted: pattern.id, length: pattern.length });
      }
    });

    function renderLayers() {
      timeline.render();
      props.render();
    }
    function renderAll() {
      renderLayers();
      showLength();
      showSize();
      quality.mark();
      syncHistory();
    }

    renderAll();
    show(pattern.id ? 'props' : 'presets');
    loadThumbs(panels.presets, panels.types);
    dlg.showModal();
    player.refresh();
    player.start();
  });
}
