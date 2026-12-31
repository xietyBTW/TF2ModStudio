"""
Своя модель вместо игровой: SMD или OBJ/GLB «из интернета», подгонка
импорта, её QC и восстановление из сохранённой работы

Показ модели идёт обычным путём сеанса (`controller`, `_on_model_ready`);
здесь - что за модель, как её превратить в SMD и что ждёт ответа человека
(«готова / только геометрия»). Пути и подгонка модели живут в состоянии
превью сеанса - их сохраняет работа

Доступ - `session().custom_model`; `api.py` зовёт его методы напрямую
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

from src.app import own_cards, shape_card
from src.domain.preview import style_build
from src.shared.constants import Team
from src.shared.logging_config import get_logger
from src.shared.skin_rows import find_name, game_blue

if TYPE_CHECKING:
    from src.app.session import AppSession

logger = get_logger(__name__)


def _same_file(a: Optional[str], b: Optional[str]) -> bool:
    """Тот же файл: путь или содержимое. Работа хранит копии картинок у
    себя (work_store), и после перезапуска путь на карточке уже другой"""
    import filecmp

    if not a or not b:
        return False
    if os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b)):
        return True
    return (os.path.isfile(a) and os.path.isfile(b)
            and filecmp.cmp(a, b, shallow=False))


def set_imported(t, mat: str, path: str) -> None:
    """Картинка из файла своей модели на базу карточки. Она по развёртке своей
    модели, игровая синяя легла бы на неё мусором - синяя у командной карточки
    «Как красная» (выбор на карточке тот же, что у любой)"""
    t.textures.setdefault(Team.RED, {})[mat] = path
    if t.is_team_material(mat) or t.force_team:
        t.textures.get(Team.BLU, {}).pop(mat, None)
        t.blu_like_red.add(mat)
    else:
        t.textures.setdefault(Team.BLU, {})[mat] = path


def place_displacing(p, material: str, path: str) -> None:
    """ПОД ЗАМКОМ: картинка из файла своей модели на карточку `material`.
    Что было на карточке до неё, вернёт restore_displaced: картинка нарисована
    под развёртку своей модели, на игровой она мусор. Помним самое первое"""
    t = p.textures
    if material not in p.custom_displaced:
        p.custom_displaced[material] = {
            **{team: t.textures.get(team, {}).get(material, '') for team in (Team.RED, Team.BLU)},
            'like': '' if material in t.blu_like_red else '1'}
    p.custom_displaced[material]['placed'] = path
    set_imported(t, material, path)


def restore_displaced(p) -> None:
    """ПОД ЗАМКОМ: возвращает карточкам то, что заняли картинки из файла
    своей модели. Карточку, на которую человек потом положил своё, не
    трогаем"""
    for material, was in p.custom_displaced.items():
        if was.get('like'):
            p.textures.blu_like_red.discard(material)   # «Как красная» ставили мы
        for team in (Team.RED, Team.BLU):
            slot = p.textures.textures.setdefault(team, {})
            if not _same_file(slot.get(material), was.get('placed')):
                continue
            if was.get(team):
                slot[material] = was[team]
            else:
                slot.pop(material, None)
    p.custom_displaced = {}


class CustomModelEditor:
    """Своя модель предмета и её QC"""

    def __init__(self, host: "AppSession") -> None:
        self._host = host
        #: Сконвертированная своя модель, ждущая ответа «готова / только
        #: геометрия». Держим, чтобы не конвертировать SMD второй раз
        self._pending_model: Optional[Dict[str, Any]] = None
        #: Разобранный импорт (источник, сетка, папка): подгонка пересобирает
        #: SMD из него, не читая OBJ/GLB заново
        self._imported_mesh: Optional[tuple] = None
        #: (треугольников было, стало) - если импорт пришлось упростить
        self._imported_simplified: Optional[tuple] = None

    def _carrier_for_preview(self):
        """Пушка, на которой висит текущий предмет. Пусто - ни на чём

        Праздничное оружие - навесная гирлянда: в кадре она не одна, и всё,
        что рисует предмет, обязано рисовать и носителя
        """
        from src.services import carrier_model

        paths = self._host.tf2_paths()
        key = self._host.preview.weapon_key
        if 'error' in paths or not key:
            return carrier_model.NONE
        return carrier_model.find(key, paths['misc_vpk'], paths['root'])

    def load_custom_model(self, path: str = '', keep: Optional[bool] = None,
                          lang: str = 'ru') -> Dict[str, Any]:
        """
        Подставляет свою геометрию вместо игровой

        Два шага, потому что от ответа зависит всё дальнейшее. «Готова» -
        модель со своими материалами: карточки берутся из её SMD, доступна
        правка QC. «Только геометрия» - на экране геометрия пользователя, а
        карточки и текстуры приезжают из игрового QC (там всё сводится к
        игровым текстурам)

        Рекомендацию считаем здесь: больше одного редактируемого материала -
        почти наверняка готовая модель
        """
        import os

        from src.domain.preview.material_cards import editable_material_cards
        from src.services import mesh_import_service

        pending = self._pending_model
        if keep is not None and pending and pending['src'] == (path or pending['src']):
            # Второй заход после ответа: SMD уже сконвертирован
            smd, obj, materials = pending['smd'], pending['obj'], pending['materials']
            source, fit = pending['source'], pending['fit']
        else:
            if not path or not os.path.isfile(path):
                return {'error': 'Файл модели не найден'}
            # Источник помним у любой модели: подгонка (масштаб, поворот,
            # сдвиг) пересобирает SMD из него. У OBJ/GLB SMD делаем сами
            source, fit = path, mesh_import_service.Fit()
            try:
                if not path.lower().endswith('.smd') and (ref := self._original_smd()):
                    fit = mesh_import_service.bring_to(
                        self._parse_import(path)[0].corners[:, :3],
                        mesh_import_service.smd_points(ref))
                smd = self.bake_imported_mesh(path, fit)
                shown = self.unfitted_mesh(path)
            except mesh_import_service.MeshImportError as exc:
                return {'error': str(exc)}
            obj, materials = self._custom_model_obj(shown, ghost=True)
            if obj is None:
                return {'error': 'SMD не сконвертировался'}
            if not materials:
                return {'error': 'В файле нет ни одного треугольника'}

        cards = [c.name for c in editable_material_cards(materials)]
        if keep is None:
            self._pending_model = {'src': path, 'smd': smd, 'obj': obj,
                                   'materials': materials, 'source': source,
                                   'fit': fit}
            return {'ask_keep': True, 'materials': cards,
                    'recommend_keep': len(cards) > 1}

        self._pending_model = None
        if not keep and self._host.states.main_part():
            return self._as_main_part(source or path, lang)
        with self._host._lock:
            p = self._host.preview
            # Главный материал ИГРОВОЙ модели - до сброса: карточки «только
            # геометрии» приедут теми же именами, но позже, а текстуру из
            # файла класть надо сейчас
            game_main = p.textures.stable_main()
            names = p.textures.material_names
            if not keep and (i := find_name(names, shape_card.material(self._host))) >= 0:
                game_main = names[i]
            # Своя геометрия - свои треугольники: части прежней модели на ней
            # ничего не значат
            own_cards.drop_stale(self._host, materials if keep else None)
            p.forget_parts_layout()
            p.custom_smd_path = smd
            p.custom_obj_path = obj
            p.custom_keep_materials = bool(keep)
            p.custom_qc_text = None
            p.custom_source_path = source
            p.custom_fit = fit.to_dict() if fit else None
            p.custom_mesh_materials = list(materials)
            own_row = {} if keep else style_build.own_row_kept(p)
            p.reset_skins()
            p.textures.skin_overrides.update(own_row)
            # Командные кадры и вариант остались от ИГРОВОЙ модели - на чужой
            # геометрии они показывали бы не то. Для «только геометрии» их
            # вернёт воркер карточек
            p.reset_team_frames()
            p.reset_misc()

        self._show_custom_model(obj, cards, lang)

        # Базовый цвет из MTL/glTF - сразу в слоты: «готовой» модели по её
        # материалам, «только геометрии» - первый найденный на главный
        # игровой материал (все её материалы схлопнутся в него)
        placed = self._place_imported_textures(
            source, cards if keep else [game_main] if game_main else [])

        self._host._autosave()
        logger.info(f"своя модель: {smd} keep={bool(keep)} материалов={len(cards)}")
        return {'started': True, 'keep': bool(keep), 'materials': cards,
                'obj': obj, 'fit': p.custom_fit, 'textures': placed,
                'simplified': (self._imported_simplified
                               if source else None)}

    def _to_main_part(self, smd: str, lang: str) -> None:
        """
        Работа прежней версии: своя модель оружия «только формой» лежала в
        custom_smd_path. Теперь это своя модель основной части - переносим
        готовый SMD туда (подгонка дальше считается от него) и показываем
        игровую модель с ним, как при выборе предмета. Части, размеченные на
        прежнем кадре, на новом не совпадут и не покажутся (part_materials.fits)
        """
        p = self._host.preview
        main = self._host.states.main_part()
        with self._host._lock:
            p.part_models[os.path.splitext(os.path.basename(main))[0].lower()] = smd
            p.custom_smd_path = p.custom_obj_path = p.custom_source_path = None
            p.custom_fit, p.custom_qc_text = None, None
            # custom_displaced остаётся: картинку из файла вернёт «Убрать свою модель»
            p.custom_mesh_materials = []
        logger.info(f"своя модель оружия из работы - модель основной части: {smd}")
        self._host._reload_item(lang)
        paths = self._host.tf2_paths()
        if 'error' not in paths and p.weapon_key:
            self._host.skins.detect(p.weapon_key, getattr(self._host, '_mode', ''),
                                    paths['misc_vpk'], lang=lang,
                                    start_skin=p.textures.active_skin or 0)
        self._host._autosave(step=False)

    def _as_main_part(self, path: str, lang: str) -> Dict[str, Any]:
        """
        «Только форма» у оружия - своя модель основной части той же дорожкой,
        что у состояний и снаряда (BodygroupsEditor, part_model_import): с
        переключателем состояний, видом от первого лица, подгонкой с призраком
        и без вопросов при сборке. Своя модель «со своими материалами» и
        шапки остаются здесь
        """
        p = self._host.preview
        dropped = bool(p.custom_smd_path)
        if dropped:
            # Прежняя своя модель уходит тем же шагом отмены, что и загрузка
            with self._host._lock:
                restore_displaced(p)
                own_cards.drop_stale(self._host)
                p.reset_custom_model()
                p.custom_qc_text = None
            self._pending_model = None
            self._imported_mesh = None
        res = self._host.states.load_main_model(path, lang)
        if 'error' in res:
            if dropped:                     # прежней модели уже нет и в кадре
                self._host._autosave()
                self._host._reload_item(lang)
            return res
        return {**res, 'started': True, 'keep': False,
                'textures': 1 if res.get('texture') else 0}

    def _show_custom_model(self, obj: str, cards: List[str], lang: str) -> None:
        """
        Ставит свою геометрию в кадр

        `obj` - её OBJ для вьювера, `cards` - материалы из SMD. У «готовой»
        модели они и есть карточки, у «только геометрии» карточки игровые, их
        привозит воркер без геометрии. Состояние (`custom_smd_path`, `keep`)
        к этому моменту уже выставлено - либо загрузкой, либо вернувшейся
        работой
        """
        p = self._host.preview
        red, blue = self._game_pictures(cards) if p.custom_keep_materials else ({}, {})
        with self._host._lock:
            p.custom_obj_path = obj
            if p.custom_keep_materials:
                p.textures.material_names = cards
                p.textures.vpk_red_tex_map, p.textures.vpk_blu_tex_map = red, blue
                p.textures.main_material = cards[0] if cards else None
            else:
                p.shape_card = shape_card.material(self._host)

        # Габариты считает та же дорожка, что и у игровой модели
        self._host.controller.stop()
        # Сцена в руках собрана под ПРОШЛУЮ геометрию: забыть её, иначе
        # следующий запрос вида от первого лица получит одни дорожки
        self._host.viewmodel.stop()
        self._host._on_model_ready(obj, '')
        # Подложку носителя `stop()` не отменяет: она про геометрию в кадре, а
        # та никуда не делась. Без возврата пушка под своей гирляндой серая
        with self._host._lock:
            self._host.controller.apply_scene_extra()

        paths = self._host.tf2_paths()
        mode = getattr(self._host, '_mode', '')
        if 'error' in paths or not mode or not p.weapon_key:
            return
        # Стили оригинала пригодятся и своей модели: по ним переопределяют
        # текстуры вариантов. Сброшены выше - ищем заново
        self._host.skins.detect(p.weapon_key, mode, paths['misc_vpk'], lang=lang)
        if not p.custom_keep_materials:
            self._host.controller.load_game_model(
                p.weapon_key, mode, paths['misc_vpk'], paths['textures_vpk'],
                lang=lang, geometry=False)

    def restore(self, lang: str = 'ru') -> bool:
        """
        Своя модель из вернувшейся работы - в кадр. False - ставить нечего

        Работа помнит SMD, а кадр после возврата показывал ИГРОВУЮ модель:
        текстура, нарисованная под свою геометрию, ложилась на чужую, и на
        экране было не то, что уйдёт в сборку. OBJ для вьювера живёт один
        запуск, поэтому собираем его заново из того же SMD
        """
        from src.domain.preview.material_cards import editable_material_cards
        from src.services import mesh_import_service

        p = self._host.preview
        smd = p.custom_smd_path
        if not smd or not os.path.isfile(smd) or self._host._vpk_mod_path:
            return False
        if not p.custom_keep_materials and self._host.states.main_part():
            self._to_main_part(smd, lang)
            return True
        # Подгонку импорта вьювер накладывает сам, а в SMD она уже запечена:
        # OBJ из него встал бы с подгонкой дважды (нож с масштабом 17 - во
        # весь кадр). Кадру - импорт без подгонки, SMD остаётся сборке
        shown = smd
        if p.custom_source_path and os.path.isfile(p.custom_source_path):
            try:
                shown = self.unfitted_mesh(p.custom_source_path)
            except mesh_import_service.MeshImportError as exc:
                logger.warning(f"импорт своей модели не перечитан: {exc}")
                return False
        # Призрак оригинала нужен подгонке, а она есть только у импорта
        obj, materials = self._custom_model_obj(shown, ghost=bool(p.custom_source_path))
        if obj is None:
            logger.warning(f"своя модель из работы не показана: {smd}")
            return False
        cards = [c.name for c in editable_material_cards(materials)]
        with self._host._lock:
            # Кадры команд и «Прочее» - от игровой геометрии, правки человека
            # (текстуры, «сделать командным») уже на месте, их не трогаем
            force = p.textures.force_team
            p.custom_mesh_materials = list(materials)
            p.reset_team_frames()
            p.reset_misc()
            p.textures.force_team = force
        self._show_custom_model(obj, cards, lang)
        return True

    def _place_imported_textures(self, source: Optional[str], cards: List[str]) -> int:
        """Кладёт текстуры импортированной модели на карточки, сколько легло

        `cards` - материалы «готовой» модели (свои имена) либо один главный
        игровой материал «только геометрии»: в него схлопнутся все её
        материалы, туда же идёт первая найденная картинка
        """
        cached = self._imported_mesh
        if not source or not cached or cached[0] != source or not cards:
            return 0
        textures = cached[1].textures if cached[1] is not None else {}
        if not textures:
            return 0
        by_card = [(m, textures[m]) for m in cards if m in textures]
        pairs = by_card or [(cards[0], next(iter(textures.values())))]
        p = self._host.preview
        with self._host._lock:
            for material, path in pairs:
                place_displacing(p, material, path)
        return len(pairs)

    def _custom_model_obj(self, smd: str, ghost: bool):
        """OBJ своей модели для превью: (путь, материалы модели) или (None, [])

        `ghost` - добавить полупрозрачный оригинал оружия ориентиром для
        подгонки: без него человек не знает, куда повернуть и насколько
        увеличить. Его материалы идут с приставкой `ghost:` - вьювер по ней
        рисует призрак, а карточек по ним нет
        """
        import os
        import tempfile

        from src.services import carrier_model
        from src.services.smd_to_obj_service import MeshPart, SmdToObjService

        obj_dir = tempfile.mkdtemp(prefix='tf2_smd_preview_')
        obj = os.path.join(obj_dir, 'model.obj')
        # Пушка-НОСИТЕЛЬ остаётся в кадре: у праздничного оружия своей
        # моделью заменяют гирлянду, а не пушку под ней. У обычного
        # оружия носителя нет, и список пуст - на них это не влияет
        carrier = self._carrier_for_preview()
        parts = [MeshPart(smd_path=smd, extra_smd_paths=tuple(carrier.smds))]
        if ghost:
            ref = self._original_smd()
            if ref:
                parts.append(MeshPart(smd_path=ref, material_prefix='ghost:'))
            else:
                logger.info('призрак оригинала не показан: модель ещё не разобрана')
        ok, materials = SmdToObjService.convert_parts(parts, obj)
        if not ok or not os.path.exists(obj):
            return None, []
        # Материалы носителя и призрака предмету не принадлежат: карточек по
        # ним нет и в сборку они не идут - иначе своя модель гирлянды тянула
        # бы за собой ещё и текстуру базового обреза
        own = carrier_model.materials(carrier)
        materials = [m for m in (materials or [])
                     if m not in own and not m.startswith('ghost:')]
        return obj, materials

    def _game_pictures(self, cards: List[str]) -> Tuple[Dict[str, str], Dict[str, str]]:
        """
        {карточка: игровая картинка} красных и синих для материалов с игровыми именами

        Без своей картинки сборка оставляет такому материалу игровой VMT
        (VpkModelPipeline.keep_untouched_materials): в игре на нём игровая
        текстура, её же и показываем
        """
        from src.services import decompile_cache, qc_skin_parser
        from src.services.game_vpk_reader import GameVpkReader
        from src.services.material_resolver import MaterialResolver
        from src.shared.file_utils import make_preview_dir

        qc = decompile_cache.find_cached_qc_for_weapon(self._host.preview.weapon_key or '')
        model = qc_skin_parser.load_model(os.path.dirname(qc)) if qc else None
        paths = self._host.tf2_paths()
        if not model or 'error' in paths:
            return {}, {}
        blue = {card: name for card in cards if (name := game_blue(model.team_map, card))}
        with GameVpkReader([paths['textures_vpk'], paths['misc_vpk']]) as reader:
            found = MaterialResolver(reader, make_preview_dir('tf2sg_own_')).texture_map(
                [*cards, *blue.values()], list(model.cdmaterials))
        return ({c: found[c] for c in cards if c in found},
                {c: found[name] for c, name in blue.items() if name in found})

    def _original_smd(self) -> str:
        """Меш игрового оригинала; пусто - модель ещё не разобрана"""
        from src.services import decompile_cache, smd_service

        key = self._host.preview.weapon_key or ''
        qc = decompile_cache.find_cached_qc_for_weapon(key) if key else None
        return (smd_service.find_reference_smd(os.path.dirname(qc), key) or '') if qc else ''

    def bake_imported_mesh(self, source: str, fit) -> str:
        """SMD с запечённой подгонкой: из OBJ/GLB - свой, из SMD - тот же с
        пересчитанными вершинами, лимиты studiomdl - ошибкой"""
        import os
        import tempfile

        from src.services import mesh_import_service

        # Разобранный меш держим: подгонка правится ползунком, и разбирать
        # 65k треугольников заново на каждый шаг - секунда впустую
        cached = self._imported_mesh
        if cached and cached[0] == source:
            _, mesh, out_dir = cached
        elif source.lower().endswith('.smd'):
            # Свой SMD: кости и веса остаются, двигаются только вершины.
            # Без подгонки файл идёт как есть - ничего не переписываем
            self._imported_simplified = None
            if fit == mesh_import_service.Fit():
                return source
            out_dir = tempfile.mkdtemp(prefix='tf2_mesh_import_')
            self._imported_mesh = (source, None, out_dir)
            mesh = None
        else:
            mesh, out_dir = self._parse_import(source)
        stem = os.path.splitext(os.path.basename(source))[0]
        out = os.path.join(out_dir, stem + '.smd')
        if mesh is None:
            return mesh_import_service.transform_smd(source, out, fit)
        return mesh_import_service.write_smd(mesh, out, fit)

    def _parse_import(self, source: str):
        """(меш, папка SMD) импорта OBJ/GLB - один разбор на источник"""
        import tempfile

        from src.services import part_model_import

        cached = self._imported_mesh
        if cached and cached[0] == source and cached[1] is not None:
            return cached[1], cached[2]
        # Разбор, лимиты и упрощение скульптов - общие со своими моделями
        # частей (part_model_import); человеку об упрощении скажет ответ
        mesh, self._imported_simplified = part_model_import.parse(source)
        # Одна папка на источник: SMD перезаписывается, а не плодится
        # по 15 МБ на каждый шаг ползунка
        out_dir = tempfile.mkdtemp(prefix='tf2_mesh_import_')
        self._imported_mesh = (source, mesh, out_dir)
        return mesh, out_dir

    def unfitted_mesh(self, source: str) -> str:
        """SMD импорта без подгонки - для кадра: вьювер накладывает её сам.
        Свой файл: SMD в папке импорта - с подгонкой, он уходит в сборку"""
        import tempfile

        from src.services import mesh_import_service

        if source.lower().endswith('.smd'):
            return source
        mesh, _ = self._parse_import(source)
        stem = os.path.splitext(os.path.basename(source))[0]
        return mesh_import_service.write_smd(
            mesh, os.path.join(tempfile.mkdtemp(prefix='tf2_mesh_view_'), stem + '.smd'))

    def set_custom_fit(self, fit: Optional[dict] = None) -> Dict[str, Any]:
        """Подгонка импортированной модели: пересобирает SMD с запечённым
        трансформом. Сцену превью не перегружает - вьювер крутит модель сам
        тем же трансформом; SMD нужен сборке и виду от первого лица"""
        from src.services import mesh_import_service

        p = self._host.preview
        if not p.custom_source_path:
            return {'error': 'Подгонка есть только у импортированной модели'}
        parsed = mesh_import_service.Fit.from_dict(fit)
        try:
            smd = self.bake_imported_mesh(p.custom_source_path, parsed)
        except mesh_import_service.MeshImportError as exc:
            return {'error': str(exc)}
        with self._host._lock:
            p.custom_smd_path = smd
            p.custom_fit = parsed.to_dict()
        self._host._autosave()
        return {'fit': p.custom_fit}

    def auto_fit(self) -> Dict[str, Any]:
        """
        Своя модель на место оригинала: размер, поворот и сдвиг считаются по
        точкам обеих моделей (auto_fit.fit_to), дальше - обычная подгонка, её
        можно поправить руками и отменить
        """
        from src.services import auto_fit, mesh_import_service

        p = self._host.preview
        source = p.custom_source_path
        if not source:
            return {'error': 'Подгонка есть только у импортированной модели'}
        ref = self._original_smd()
        if not ref:
            return {'error': 'Оригинал ещё не разобран - подгонять не к чему'}
        try:
            points = (mesh_import_service.smd_points(source)
                      if source.lower().endswith('.smd')
                      else self._parse_import(source)[0].corners[:, :3])
        except mesh_import_service.MeshImportError as exc:
            return {'error': str(exc)}
        fit = auto_fit.fit_to(points, mesh_import_service.smd_points(ref))
        logger.info(f"автоподгонка своей модели: {fit.to_dict()}")
        return self.set_custom_fit(fit.to_dict())

    def drop_custom_model(self, lang: str = 'ru') -> Dict[str, Any]:
        """Забывает свою модель и возвращает в кадр игровую

        Не только в состоянии: иначе в кадре и в альбоме оставались бы своя
        геометрия и её карточки до перезагрузки предмета. Игровую модель
        грузим той же дорожкой, что и выбор предмета - с её карточками и
        стилями, правки текстур при этом остаются
        """
        p = self._host.preview
        key, mode = p.weapon_key, getattr(self._host, '_mode', '')
        if not p.custom_smd_path and self._host.states.main_model():
            # «Только форма» у оружия - своя модель основной части
            res = self._host.states.drop_main_model(lang)
            return {**res, 'dropped': True} if 'error' not in res else res
        with self._host._lock:
            restore_displaced(p)
            own_row = {} if p.custom_keep_materials else style_build.own_row_kept(p)
            own_cards.drop_stale(self._host)
            p.begin_game_model()
            p.textures.skin_overrides.update(own_row)
            p.custom_qc_text = None
        self._pending_model = None
        self._imported_mesh = None
        self._host.viewmodel.stop()        # сцена в руках была со своей моделью
        paths = self._host.tf2_paths()
        if key and mode and 'error' not in paths:
            self._host.controller.load_game_model(
                key, mode, paths['misc_vpk'], paths['textures_vpk'], lang=lang)
            self._host.skins.detect(key, mode, paths['misc_vpk'], lang=lang)
        self._host._autosave()
        return {'dropped': True}

    def qc_text(self) -> Dict[str, Any]:
        """
        QC для правки: сохранённый пользователем либо исправленный авто-QC

        Правка QC имеет смысл только у «готовой» модели: у замены геометрии
        сборка собирает QC сама под игровые материалы
        """
        from src.services import decompile_cache
        from src.services.model_build_service import ModelBuildService

        p = self._host.preview
        if not p.custom_keep_materials:
            return {'error': 'QC правится только у своей готовой модели'}

        if p.custom_qc_text:
            # $texturegroup синхронизируем со стилями, правки человека при этом
            # не теряются
            return {'text': ModelBuildService.replace_texturegroup_in_text(
                p.custom_qc_text, ''), 'edited': True}

        qc_path = decompile_cache.find_cached_qc_for_weapon(p.weapon_key)
        text = ModelBuildService.make_corrected_qc(qc_path or '', p.weapon_key, '')
        if not text.strip():
            return {'error': 'QC ещё не извлечён из игры - дождитесь загрузки модели'}
        return {'text': text, 'edited': False}

    def save_qc(self, text: str = '') -> Dict[str, Any]:
        """Запоминает правку QC; пустой текст - вернуться к авто-QC"""
        with self._host._lock:
            self._host.preview.custom_qc_text = text.strip() or None
        self._host._autosave()
        return {'edited': bool(self._host.preview.custom_qc_text)}
