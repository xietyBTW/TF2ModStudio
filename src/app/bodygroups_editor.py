"""
Состояния модели (`$bodygroup`) и своя модель каждого состояния

Игра сама переключает геометрию предмета: Далокош целый и надкушенный,
бутылка целая и разбитая, набалдашник кабера до и после взрыва. Своя модель
состояния лежит в `preview.part_models` под именем его SMD, как своя модель
снаряда: превью подменяет SMD в копии разборки (with_part_models), сборка -
в разборке мода (_apply_model_replacement), без вопроса посреди сборки.
Скелет и материалы - игрового состояния, треугольники - свои

Доступ - `session().states`
"""

from __future__ import annotations

import os
import tempfile
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from src.app.custom_model_editor import place_displacing, restore_displaced
from src.shared.logging_config import get_logger

if TYPE_CHECKING:
    from src.app.session import AppSession

logger = get_logger(__name__)

#: «Группа» основной части оружия вне $bodygroup: у большинства оружия групп
#: нет вовсе, и своя модель всего оружия («Только форма») - её своя модель
MAIN = ''


class BodygroupsEditor:
    def __init__(self, host: 'AppSession') -> None:
        self._host = host

    def _qc(self) -> Optional[str]:
        from src.services import decompile_cache
        key = self._host.preview.weapon_key
        return decompile_cache.find_cached_qc_for_weapon(key) if key else None

    def groups(self) -> List[Dict[str, Any]]:
        """
        Переключаемые состояния показанной модели: [{name, variants, chosen}]

        `$bodygroup` с двумя и более вариантами - переключатель, который игра
        дёргает сама (бутылка после крита разбивается, у кабера отлетает
        набалдашник). Превью показывает один вариант, и посмотреть остальные
        иначе нельзя. Только у оружия и шапок: у тел классов групп десятки, и
        основной меш там выбирается своими правилами. `own` - у каких
        вариантов своя модель (только у оружия: сборка шапок их не берёт).
        Шапки сюда попадают только показом
        """
        from src.app.session import _variant_label
        from src.data.item_kinds import kind_of
        from src.services import smd_service
        from src.services.model_build_service import ModelBuildService

        h = self._host
        key = h.preview.weapon_key
        kind = kind_of(getattr(h, '_mode', ''))
        if (not key or not (kind.is_weapon or kind.is_hat)
                or h.preview.custom_smd_path or h.preview.custom_vpk_mode):
            return []
        qc = self._qc()
        if not qc:
            return []
        own = {part.lower() for part in h.preview.part_models}
        # Основной меш превью показывает всегда, даже когда он сам лежит в
        # бодигруппе после «пусто» (бассейн пиро): его кнопка должна гореть
        main = os.path.basename(smd_service.find_reference_smd(
            os.path.dirname(qc), key) or '').lower()
        out = []
        for name, variants in ModelBuildService.extract_bodygroups(qc):
            if len(variants) < 2:
                continue
            # Снаряд в оружии (граната, ракета, стрела): в кадре он виден,
            # пока его не скрыли, - его правят, своя модель меняет его
            shown = ModelBuildService.projectile_variant(name, variants)
            if shown is None:
                # Игра по умолчанию рисует нулевой вариант (Далокош - целый,
                # хотя reference у него надкушенный), а основной меш - только
                # когда нулевой «пусто». Так же считает воркер
                # (smd_locator.swap_reference_for_choice)
                shown_main = 0 if variants[0] else next(
                    (i for i, v in enumerate(variants)
                     if v and os.path.basename(v).lower() == main), 0)
            part = (_base(variants[shown]) if shown is not None else '')
            out.append({
                'name': name,
                'chosen': int(h._bodygroups.get(
                    name, shown if shown is not None else shown_main)),
                'variants': ([('виден' if v else 'скрыт') for v in variants]
                             if shown is not None
                             else [_variant_label(v, key) for v in variants]),
                'default': shown if shown is not None else shown_main,
                'projectile': shown is not None,
                'custom': bool(part and part in own),
                # null у пустого варианта: ему модель не поставить
                'own': ([(_base(v) in own) if v else None for v in variants]
                        if shown is None and kind.is_weapon else None),
            })
        return out

    def main_part(self) -> Optional[str]:
        """SMD основной части оружия - тот, что сборка заменяет своей моделью
        (`_replace_own_main_state`), или None (не оружие, нет разбора, мод)"""
        from src.data.item_kinds import kind_of
        from src.services import smd_service
        from src.services.model_build_service import ModelBuildService

        h = self._host
        key = h.preview.weapon_key
        if (not key or not kind_of(getattr(h, '_mode', '')).is_weapon
                or h.preview.custom_vpk_mode):
            return None
        qc = self._qc()
        main = qc and (ModelBuildService.extract_main_body_smd(qc, key)
                       or smd_service.find_reference_smd(os.path.dirname(qc), key))
        return main if main and os.path.isfile(main) else None

    def main_state(self):
        """(группа, вариант) основной части: у Далокоша это целая плитка в
        группе `bites`, у оружия без групп - (MAIN, 0)"""
        from src.services.model_build_service import ModelBuildService

        main, qc = self.main_part(), self._qc()
        name = os.path.basename(main or '').lower()
        for group, variants in (ModelBuildService.extract_bodygroups(qc) if qc and main else ()):
            for i, v in enumerate(variants):
                if v and os.path.basename(v).lower() == name and len(variants) > 1:
                    return group, i
        return MAIN, 0

    def main_model(self) -> Optional[str]:
        """Своя модель основной части («Само оружие» в режиме «Только
        форма») или None"""
        main = self.main_part()
        return self._host.preview.part_models.get(_base(main)) if main else None

    def load_main_model(self, path: str, lang: str = 'ru') -> Dict[str, Any]:
        """«Само оружие → Только форма»: своя модель основной части той же
        дорожкой, что у состояний (part_models, part_model_import)"""
        group, variant = self.main_state()
        return self.load_state_model(group, variant, path, lang)

    def drop_main_model(self, lang: str = 'ru') -> Dict[str, Any]:
        group, variant = self.main_state()
        return self.drop_state_model(group, variant, lang)

    def _state(self, group: str, variant: int):
        """(SMD варианта, группа из groups()) или (None, None) - такого нет.
        Группа MAIN - основная часть оружия вне $bodygroup"""
        from src.services.model_build_service import ModelBuildService

        if group == MAIN:
            main = self.main_part()
            if not main or self.main_state()[0] != MAIN:
                return None, None
            own = _base(main) in {k.lower() for k in self._host.preview.part_models}
            return main, {'name': MAIN, 'default': 0, 'chosen': 0, 'own': [own],
                          'variants': [''], 'projectile': False}
        g = next((g for g in self.groups() if g['name'] == group), None)
        qc = self._qc()
        if not g or g['own'] is None or not qc:
            return None, None
        for name, variants in ModelBuildService.extract_bodygroups(qc):
            if name == group and 0 <= variant < len(variants) and variants[variant]:
                return variants[variant], g
        return None, None

    def load_state_model(self, group: str, variant: int, path: str,
                         lang: str = 'ru') -> Dict[str, Any]:
        """
        Своя модель состояния `variant` группы `group`

        Модель встаёт на кости игрового состояния. SMD - как выставлен в
        редакторе, на материале состояния: текстура общая с другими
        состояниями (у Далокоша целая и надкушенная рисуются одним
        `c_chocolate`). OBJ/GLB - по габаритам игрового состояния, и развёртка
        у него своя, поэтому ему свой материал, как своему снаряду: карточка
        с картинкой из файла (без неё серая), VMT игрового без карт по его
        развёртке. Сборка делает его отдельным материалом со своими VMT и VTF и
        столбцом в $texturegroup (part_materials). Материал заводится, когда
        приедет модель: номера треугольников состояния знает только новый OBJ.
        Своя модель состояния по умолчанию меняет то, что разбито на части, -
        части забываются
        """
        from src.services import mesh_import_service, part_model_import
        from src.services.smd_service import shape_material

        h = self._host
        part, g = self._state(group, int(variant))
        if not part or not os.path.isfile(part):
            return {'error': 'У этого предмета нет такого состояния'}
        if not path or not os.path.isfile(path):
            return {'error': 'Файл модели не найден'}
        imported = not path.lower().endswith('.smd')
        try:
            # Своя папка на загрузку: шаг отмены держит путь прежней модели.
            # OBJ/GLB сажается в габариты игрового состояния
            done_import = part_model_import.import_part(
                path, tempfile.mkdtemp(prefix='state_', dir=h._work_dir()),
                target=part if imported else None)
        except mesh_import_service.MeshImportError as exc:
            return {'error': str(exc)}
        smd, texture, simplified = done_import.smd, done_import.texture, done_import.simplified
        # Картинка из файла - на главную карточку, только если её материал
        # больше никто в группе не рисует (своя модель всего оружия). Иначе
        # свой материал и основному: игровые состояния остаются игровыми
        main = (imported and int(variant) == g['default']
                and not self._shares_material(group, int(variant), part))
        own = imported and not main
        base = _base(part)
        with h._lock:
            self._forget_parts_if_main(g, int(variant))
            self._drop_materials(base)
            h.preview.part_models[base] = smd
            self._show(g, int(variant))
            if int(variant) == g['default']:
                restore_displaced(h.preview)     # картинка прежней модели не по этой развёртке
            if main:
                # Перезагрузка карточки не пересобирает, а у формы на всё
                # оружие материал один: остались бы карточки игровой модели
                card = self._card({shape_material(part).lower()}) if texture else None
                h.preview.reset_misc()
            if main and card is not None:
                place_displacing(h.preview, card, texture)
            if own:
                h._after_model.append(
                    lambda: self._own_material(group, int(variant), base, smd, texture, lang))
        h._autosave()
        logger.info(f"своя модель состояния {group}[{variant}]: {smd}")
        done = {'own_material': own, 'texture': bool(imported and texture),
                'simplified': simplified,
                'fit': self.fit_of(base) if imported else None}
        return {**h._reload_item(lang), **{k: v for k, v in done.items() if v}}

    def fit_of(self, base: str) -> Optional[Dict[str, Any]]:
        """Подгонка своей модели состояния `base` (единица - как встала при
        загрузке) или None - своей модели нет"""
        from src.services import part_model_import
        smd = self._host.preview.part_models.get(base)
        return part_model_import.info(smd).get('fit') if smd else None

    def shown_fit(self) -> Optional[Dict[str, Any]]:
        """
        Подгонка показанного состояния со своей моделью: {group, variant, fit,
        gizmo} или None. `gizmo` - в кадре только это состояние: вьювер
        подгоняет его так же, как свою модель всего оружия (гизмо, G/R/S,
        призрак игрового состояния). Иначе - числами
        """
        h = self._host
        # Подгонка есть только у своих моделей. Без них QC не ищем: этот вызов
        # стоит перед стартом воркера превью, и с холодного диска поиск держал
        # первую модель десятки секунд
        if h.preview.custom_smd_path or not h.preview.part_models:
            return None
        groups = self.groups()
        for g in groups:
            own = g.get('own') or []
            if 0 <= g['chosen'] < len(own) and own[g['chosen']]:
                part, _ = self._state(g['name'], g['chosen'])
                fit = self.fit_of(_base(part)) if part else None
                if fit is not None:
                    return {'group': g['name'], 'variant': g['chosen'], 'fit': fit,
                            'gizmo': self._alone(g['name'], groups),
                            'base': _base(part), 'game': part}
        # Основная часть вне групп («Само оружие»): в кадре всегда
        main, _ = self._state(MAIN, 0)
        fit = self.fit_of(_base(main)) if main else None
        if fit is not None:
            return {'group': MAIN, 'variant': 0, 'fit': fit,
                    'gizmo': self._alone(MAIN, groups), 'base': _base(main), 'game': main}
        return None

    def _alone(self, group: str, groups: List[Dict[str, Any]]) -> bool:
        """В кадре только состояние группы `group`: основной меш - её вариант,
        а у остальных групп показаны пустые. Тогда вся модель в кадре - оно,
        и гизмо крутит её целиком, как свою модель оружия"""
        from src.services import smd_service
        from src.services.model_build_service import ModelBuildService

        qc = self._qc()
        if not qc:
            return False
        main = os.path.basename(smd_service.find_reference_smd(
            os.path.dirname(qc), self._host.preview.weapon_key) or '').lower()
        own_main = os.path.basename(self.main_part() or '').lower()
        chosen = {g['name']: g['chosen'] for g in groups}
        for name, variants in ModelBuildService.extract_bodygroups(qc):
            names = [os.path.basename(v).lower() if v else '' for v in variants]
            if name == group:
                if main not in names:
                    return False
                continue
            if group == MAIN and names == [own_main]:
                continue                 # группа из одной основной части - она же
            pick = chosen.get(name, 0)
            if len(variants) > 1 and 0 <= pick < len(variants) and variants[pick]:
                return False
            if len(variants) == 1 and variants[0]:
                return False
        return True

    def view_overrides(self):
        """(свои модели для кадра, призрак) для превью предмета: у показанного
        состояния с гизмо - его основа без подгонки (подгонку крутит вьювер)
        и игровое состояние призраком"""
        from src.services import part_model_import

        models = dict(self._host.preview.part_models)
        shown = self.shown_fit()
        if not shown or not shown['gizmo']:
            return models, None
        smd = models.get(shown['base'])
        models[shown['base']] = part_model_import.info(smd).get('base') or smd
        return models, shown['game']

    def set_state_fit(self, group: str, variant: int, fit: Optional[dict],
                      lang: str = 'ru', reload: bool = True) -> Dict[str, Any]:
        """
        Подгонка своей модели состояния: масштаб, поворот и сдвиг в осях SMD
        оружия от того, как она встала при загрузке, - те же числа, что у
        своей модели всего оружия. Запекается в SMD (part_model_import.refit:
        кости, материалы и порядок треугольников те же - свой материал
        состояния остаётся на месте). С гизмо кадр не пересобирается: вьювер
        уже показывает её подгонку сам (`reload` - нет)
        """
        from src.services import part_model_import

        h = self._host
        part, _ = self._state(group, int(variant))
        base = _base(part) if part else ''
        current = h.preview.part_models.get(base)
        if not current or not os.path.isfile(current):
            return {'error': 'У этого состояния нет своей модели'}
        out, applied = part_model_import.refit(
            current, fit, tempfile.mkdtemp(prefix='state_', dir=h._work_dir()))
        with h._lock:
            # Пока запекалось, модель могли убрать или отменить: не возвращать её
            if h.preview.part_models.get(base) != current:
                return {'error': 'У этого состояния нет своей модели'}
            h.preview.part_models[base] = out
        h._autosave()
        return {**(h._reload_item(lang) if reload else h.view_state()), 'fit': applied}

    def auto_fit_state(self, group: str, variant: int, lang: str = 'ru') -> Dict[str, Any]:
        """Своя модель состояния - на место игрового (part_model_import.auto_fit)"""
        from src.services import part_model_import

        part, _ = self._state(group, int(variant))
        smd = self._host.preview.part_models.get(_base(part)) if part else None
        if not smd:
            return {'error': 'У этого состояния нет своей модели'}
        fit = part_model_import.auto_fit(smd, part)
        shown = self.shown_fit()
        gizmo = bool(shown and shown['base'] == _base(part) and shown['gizmo'])
        return self.set_state_fit(group, variant, fit, lang, reload=not gizmo)

    def _card(self, materials: set) -> Optional[str]:
        """ПОД ЗАМКОМ. Карточка материала состояния (у одноматериальной модели
        - служебный ключ) или None - такой карточки нет"""
        from src.domain.preview.texture_state import SINGLE_TEX_KEY

        names = self._host.preview.textures.material_names
        # Пусто - форма на всё оружие сбросила карточки (load_state_model)
        if not names or names == [SINGLE_TEX_KEY]:
            return SINGLE_TEX_KEY
        return next((n for n in names if n.lower() in materials), None)

    def _shares_material(self, group: str, variant: int, part: str) -> bool:
        """Рисует ли другое состояние группы те же материалы (у Далокоша
        целая и надкушенная - один `c_chocolate`)"""
        from src.services.model_build_service import ModelBuildService

        qc = self._qc()
        mats = _materials(part)
        for name, variants in (ModelBuildService.extract_bodygroups(qc) if qc else ()):
            if name == group:
                return any(v and i != variant and os.path.isfile(v) and _materials(v) & mats
                           for i, v in enumerate(variants))
        return False

    def drop_state_model(self, group: str, variant: int, lang: str = 'ru') -> Dict[str, Any]:
        """Возвращает состоянию игровую модель (и его свой материал - в никуда)"""
        h = self._host
        part, g = self._state(group, int(variant))
        base = _base(part) if part else ''
        names = [k for k in h.preview.part_models if k.lower() == base]
        if not names:
            return h.view_state()
        with h._lock:
            self._forget_parts_if_main(g, int(variant))
            self._drop_materials(base)
            if int(variant) == g['default']:
                restore_displaced(h.preview)     # картинка из файла была на главной
            for k in names:
                h.preview.part_models.pop(k)
            self._show(g, int(variant))
        h._autosave()
        return h._reload_item(lang)

    def _own_material(self, group: str, variant: int, base: str, smd: str,
                      texture: Optional[str], lang: str) -> None:
        """Приехал OBJ со своим состоянием из OBJ/GLB: свой материал ему на
        его треугольники (тем же шагом отмены, что и загрузка)"""
        h = self._host
        if h.preview.part_models.get(base) != smd:
            return                  # модель уже другая (отмена, новая загрузка)
        g = next((g for g in self.groups() if g['name'] == group), None)
        if not g or g['chosen'] != variant or not self._arrived(base, smd):
            # Состояние переключили, пока ехала модель, или приехал кадр по
            # прежнему запросу: треугольников своей модели в нём нет.
            # Материал - когда её покажут
            h._after_model.append(
                lambda: self._own_material(group, variant, base, smd, texture, lang))
            return
        name = h.parts.own_material(texture, self._spans(base), extra={'state': base})
        if not name:
            return
        h._strip_uv_maps(name, lang)
        with h._lock:
            if len(h.history):
                h.history.refresh(h.history.pos, h._edit_snapshot())
        h._autosave(step=False)

    def _arrived(self, base: str, smd: str) -> bool:
        """В кадре своя модель `smd` состояния `base`: в копии разборки рядом с
        OBJ деталь с тем же числом треугольников. Байты не сравнить - в кадре
        она сшита со скелетом игровой"""
        from src.services import part_materials as pm

        obj = self._host._obj_path or ''
        src = next((s for s in pm.sources_of_obj(obj) if _base(s) == base), None) if obj else None
        if not src:
            return False
        try:
            with open(os.path.join(os.path.dirname(obj), 'model', src),
                      encoding='utf-8', errors='replace') as f:
                shown = sum(pm.material_counts(f.read()).values())
            with open(smd, encoding='utf-8', errors='replace') as f:
                own = sum(pm.material_counts(f.read()).values())
        except OSError:
            return False
        return shown == own

    def _spans(self, base: str):
        """{меш: (первый, конец)} - треугольники SMD `base` в OBJ кадра. OBJ
        пишет материал подряд по файлам `# Sources:`, а файлы лежат в копии
        разборки рядом с ним (with_part_models: своя модель там уже стоит)"""
        from src.services import part_materials as pm

        obj = self._host._obj_path
        folder = os.path.join(os.path.dirname(obj), 'model')

        def spans(model) -> Dict[str, tuple]:
            meshes = {m.lower(): m for m in model.uv}
            before: Dict[str, int] = {}
            out: Dict[str, tuple] = {}
            for src in pm.sources_of_obj(obj):
                try:
                    with open(os.path.join(folder, src), encoding='utf-8', errors='replace') as f:
                        counts = pm.material_counts(f.read())
                except OSError:
                    return {}
                for mat, n in counts.items():
                    key = mat.lower()
                    if _base(src) == base and key in meshes and n:
                        out[meshes[key]] = (before.get(key, 0), before.get(key, 0) + n)
                    before[key] = before.get(key, 0) + n
            return out
        return spans

    def _drop_materials(self, base: str) -> None:
        """ПОД ЗАМКОМ. Свой материал состояния `base` уходит вместе с его
        моделью: он был по её треугольникам"""
        p = self._host.preview
        names = [e['name'] for entries in p.part_materials.values()
                 for e in entries if e.get('state') == base]
        if not names:
            return
        p.drop_part_cards(names)
        for mesh in list(p.part_materials):
            p.part_materials[mesh] = [e for e in p.part_materials[mesh]
                                      if e.get('state') != base]
            if not p.part_materials[mesh]:
                del p.part_materials[mesh]
        p.sync_part_cards()

    def fp_args(self) -> Dict[str, Any]:
        """Состояния для вида от первого лица: свои модели, выбранное
        состояние и материалы частей - в SMD их переносит тот же
        part_materials.apply_to_model, что и сборка. Все, а не только
        состояний: своя модель снаряда из OBJ иначе легла бы в руке на
        текстуру оружия своей развёрткой"""
        p = self._host.preview
        specs = [{'name': e['name'], 'base': mesh, 'tris': list(e['tris']),
                  'total': e.get('total'), 'late': e.get('late'),
                  'sources': list(e.get('sources') or []),
                  **({'state': e['state']} if e.get('state') else {}),
                  **({'existing': True} if e.get('existing') else {})}
                 for mesh, entries in p.part_materials.items()
                 for e in entries if e.get('tris')]
        return {'part_models': dict(p.part_models),
                'bodygroups': dict(self._host._bodygroups), 'state_specs': specs}

    def album(self, cards: List[str]) -> List[str]:
        """Карточки альбома без тех, чьих материалов нет в кадре
        (part_materials.hidden_cards). Одна карточка остаётся всегда"""
        from src.services import part_materials as pm

        hidden = pm.hidden_cards(self._host.preview.part_materials,
                                 pm.sources_of_obj(self._host._obj_path or ''))
        return [c for c in cards if c not in hidden] or cards

    def card_labels(self) -> Dict[str, str]:
        """{карточка своего материала состояния: подпись состояния}"""
        from src.services.model_build_service import ModelBuildService

        qc = self._qc()
        groups = {g['name']: g for g in self.groups()}
        by_base = {}
        for name, variants in (ModelBuildService.extract_bodygroups(qc) if qc else ()):
            for i, v in enumerate(variants):
                if v and name in groups:
                    by_base[_base(v)] = groups[name]['variants'][i]
        return {e['name']: by_base[e['state']]
                for entries in self._host.preview.part_materials.values()
                for e in entries if e.get('state') in by_base}

    def _forget_parts_if_main(self, g: Dict[str, Any], variant: int) -> None:
        """ПОД ЗАМКОМ. Части размечены по основному состоянию (в других их
        не режут): меняется его геометрия - номера треугольников чужие.
        Свои материалы состояний остаются - они по своим SMD"""
        # ponytail: забываются все части, даже если вариант - не основной меш
        # (набалдашник кабера). Точнее - сдвигать только части его материала
        if variant != g['default']:
            return
        p = self._host.preview
        # Свои снаряды уходят вместе с частями, как у своей модели оружия: их
        # материал части стёрт, а без него снаряд из OBJ лёг бы на текстуру
        # оружия своей развёрткой
        keep = {k: v for k, v in p.part_models.items()
                if k.lower() not in self._projectile_bases()}
        states = {mesh: [e for e in entries if e.get('state')]
                  for mesh, entries in p.part_materials.items()}
        stash = _stash_cards(p, {e['name'] for es in states.values() for e in es})
        p.forget_parts_layout()
        p.part_models = keep
        p.part_materials = {m: es for m, es in states.items() if es}
        _unstash_cards(p, stash)
        p.sync_part_cards()

    def _projectile_bases(self) -> set:
        from src.services.model_build_service import ModelBuildService

        qc = self._qc()
        out = set()
        for name, variants in (ModelBuildService.extract_bodygroups(qc) if qc else ()):
            shown = ModelBuildService.projectile_variant(name, variants)
            if shown is not None and variants[shown]:
                out.add(_base(variants[shown]))
        return out

    def _show(self, g: Dict[str, Any], variant: int) -> None:
        """ПОД ЗАМКОМ. Состояние, чью модель сменили, - сразу в кадр"""
        if variant != g['default']:
            self._host._bodygroups[g['name']] = variant
        else:
            self._host._bodygroups.pop(g['name'], None)


def _base(smd: str) -> str:
    return os.path.splitext(os.path.basename(smd))[0].lower()


def _materials(smd: str) -> set:
    """Материалы SMD в нижнем регистре"""
    from src.services import part_materials as pm
    try:
        with open(smd, encoding='utf-8', errors='replace') as f:
            return {m.lower() for m in pm.material_counts(f.read())}
    except OSError:
        return set()


def _stash_cards(p, names: set) -> Dict[str, Any]:
    """Всё, что лежит на карточках `names` (картинки по командам и стилям,
    карты, настройки): сброс частей снял бы это вместе с ними"""
    return {
        'textures': {team: {n: s[n] for n in names if n in s}
                     for team, s in p.textures.textures.items()},
        'styles': {row: {n: s[n] for n in names if n in s}
                   for row, s in p.textures.skin_overrides.items()},
        'maps': {n: p.texture_maps[n] for n in names if n in p.texture_maps},
        'overrides': {n: p.texture_overrides[n] for n in names if n in p.texture_overrides},
    }


def _unstash_cards(p, stash: Dict[str, Any]) -> None:
    for team, slots in stash['textures'].items():
        p.textures.textures.setdefault(team, {}).update(slots)
    for row, slots in stash['styles'].items():
        p.textures.skin_overrides.setdefault(row, {}).update(slots)
    p.texture_maps.update(stash['maps'])
    p.texture_overrides.update(stash['overrides'])
