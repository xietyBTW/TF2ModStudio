"""
War Paint на показанном оружии: список скинов, раскладка узора по
материалам, предпросмотр и запекание в текстуры карточек

Своё состояние - только фоновая работа предпросмотра и кэши, карточки и
текстуры живут в состоянии превью сеанса, и запечённый War Paint дальше
правится как обычная своя текстура (`set_texture`, история правок)

Доступ - `session().paintkits`; `api.py` зовёт его методы напрямую
"""

from __future__ import annotations

import os
import threading
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

from src.services.paintkit_thumbs import RECENT_KEY
from src.shared.logging_config import get_logger

if TYPE_CHECKING:
    from src.app.session import AppSession

logger = get_logger(__name__)


class PaintkitEditor:
    """War Paint показанного оружия"""

    def __init__(self, host: "AppSession") -> None:
        self._host = host
        #: Фоновая сборка предпросмотра, новая отменяет прежнюю
        self._paintkit_job = None
        #: Какие материалы модели красятся War Paint: {модель: ...}
        self._paintable_by_model: Dict[str, Any] = {}
        self._paintkit_preview_lock = threading.Lock()
        #: Картинки ложатся на обе команды, показанной на это время становится
        #: вторая. Переключение команды человеком ждёт (session.set_team)
        self.laying = threading.Lock()

    def _kit_team(self, team: Optional[str] = None) -> str:
        """Команда словом War Paint ('red'/'blue'), по умолчанию - показанная:
        у раскраски свои командные текстуры (texture_red/texture_blue)"""
        from src.shared.constants import Team
        team = team or self._host.preview.textures.active_team
        return 'blue' if team == Team.BLU else 'red'

    def _own_paintkits(self, tf2_root: str, lang: str = 'ru') -> List[dict]:
        """
        War Paint игры для показанного оружия

        На своей геометрии их нет: рецепт Valve кладёт узор по маскам под
        развёртку СТОКОВОЙ модели, и на чужой развёртке он лёг бы мимо. Там
        работает универсальный режим - по частям самой модели
        """
        from src.data import paintkit_defs
        if self._host._custom_geometry():
            return []
        return paintkit_defs.for_model(tf2_root, self._host._shown_mdl(), lang)

    def paintkits(self, lang: str = 'ru') -> Dict[str, Any]:
        """
        War Paint для показанного оружия

        Есть свои в игре - отдаются они (``generic: False``). Нет (или модель
        своя) - все War Paint с шаблоном в универсальном режиме
        (``generic: True``): узор раскладывается по частям модели, см.
        paintkit_generic. Следом в обоих случаях - украшенное оружие
        коллекций с других пушек (``decorated``): в игре каждый такой скин
        есть только у своих, здесь он ложится по деталям
        """
        from src.data import paintkit_defs

        paths = self._host.tf2_paths()
        if 'error' in paths:
            return paths
        if not self._host._shown_weapon():
            return {'items': [], 'generic': False}
        own = self._own_paintkits(paths['root'], lang)
        kits = own or paintkit_defs.generic_kits(paths['root'], lang)
        ids = {k['id'] for k in kits}
        decorated = [k for k in paintkit_defs.decorated_kits(paths['root'], lang)
                     if k['id'] not in ids]
        return {'items': kits + decorated, 'generic': not own, 'recent': self._recent()}

    @staticmethod
    def _recent() -> List[int]:
        from src.config.app_config import AppConfig
        from src.services.paintkit_thumbs import recent
        return recent(AppConfig.get(RECENT_KEY))

    def paintkit_thumbs(self, kits: List[Tuple[int, int]]) -> Dict[str, Any]:
        """Миниатюры раскрасок списка: {id: png}; не собралась - ''"""
        from src.data import paintkit_defs
        from src.services.game_vpk_reader import GameVpkReader
        from src.services.paintkit_thumbs import thumb
        from src.services.paintkit_worker import make_loader

        paths = self._host.tf2_paths()
        if 'error' in paths:
            return paths
        defs = paintkit_defs.load(paths['root'])
        if defs is None:
            return {'thumbs': {}}
        out_dir = os.path.join(self._host._work_dir(), 'warpaint_thumbs')
        reader = GameVpkReader([paths['textures_vpk'], paths['misc_vpk']])
        got: Dict[str, str] = {}
        try:
            load = make_loader(reader, 128)
            for kit, item in kits:
                try:
                    got[str(kit)] = thumb(defs, kit, item, load, out_dir)
                except Exception as exc:                  # noqa: BLE001
                    logger.warning(f'[paintkit] миниатюра {kit}: {exc}')
                    got[str(kit)] = ''
        finally:
            reader.close()
        return {'thumbs': got}

    def _paintkit_offer(self, paths: Dict[str, str], item: int,
                        real: bool) -> Tuple[List[str], List[str], List[str]]:
        """
        (карточки, на которые War Paint может лечь, те из них, что красит
        игра, те, на которые узор ляжет по деталям). ``real`` - War Paint
        игры, а не универсальный режим: карточку игры рецепт красит и без
        своего меша, по деталям - нет

        Карточке без своего меша (вставки HUD, материал $texturegroup вне
        модели, огоньки гирлянды мода) узор по деталям не положить: у
        одноматериальной модели она нашла бы единственный меш, и War Paint
        лёг бы по чужой развёртке, у многоматериальной - не нашла бы ничего.
        Материал части идёт за своим исходным: развёртка у них общая, и
        картинка исходного ложится на него как есть
        """
        from src.domain.preview.texture_state import is_decor
        from src.services import mesh_parts_service

        t = self._host.preview.textures
        main = t.stable_main()
        game = self._game_cards(paths, item) if real else []
        model = mesh_parts_service.load(self._host._obj_path, self._host.preview.part_cuts,
                                        self._host.preview.part_regions)

        def own_mesh(card: str) -> bool:
            found = self._host.parts._mesh_of(model, card) if model else None
            return isinstance(found, tuple) and found[0].lower() == card.lower()

        cards: List[str] = []
        spread: List[str] = []
        for card in t.material_names:
            if not card or is_decor(card):
                continue
            # У главной меш найдётся всегда: без своего узор ляжет по самому
            # большому материалу модели (_paintkit_generic)
            mesh = card == main or own_mesh(card)
            if mesh or card in game:
                group = [card, *(p for p, src in t.part_cards.items() if src == card)]
                cards += group
                if mesh:
                    spread += group
        cards += [c for c in game if c not in cards]
        return cards, [c for c in cards if c in game or t.part_cards.get(c) in game], spread

    def _game_cards(self, paths: Dict[str, str], item: int) -> List[str]:
        """
        Карточки, на которые War Paint кладёт сама игра: материалы с прокси
        WeaponSkin у модели, куда игра его кладёт (items_game; у Детонатора
        это ещё и гильза). Модель и её VMT за сеанс не меняются - ответ
        запоминается
        """
        from src.data import paintkit_defs
        from src.services.game_vpk_reader import GameVpkReader
        from src.services.paintkit_worker import paintable_materials

        defs = paintkit_defs.load(paths['root'])
        mdl = ((paintkit_defs.item_model_path(paths['root'], defs, item) if defs else '')
               or self._host._shown_mdl())
        known = self._paintable_by_model
        if mdl not in known:
            reader = GameVpkReader([paths['textures_vpk'], paths['misc_vpk']])
            try:
                known[mdl] = paintable_materials(reader, mdl)
            finally:
                reader.close()
        return self._paintkit_targets(known[mdl], self._host.preview.textures.stable_main())

    def paintkit_materials(self, item: int = 0) -> Dict[str, Any]:
        """
        Материалы оружия для панели War Paint: [{card, game, parts}]

        ``game`` - War Paint на этот материал кладёт сама игра (у War Paint
        игры они отмечены по умолчанию, остальные - по желанию, узором по
        своим деталям). В универсальном режиме ``game`` нет ни у кого, и
        отмечены все. ``parts`` - у материала есть своя геометрия, и узор по
        деталям на него ляжет. Спрашивается при открытии панели: у
        многоматериальной модели материалы приходят позже самой модели
        """
        paths = self._host.tf2_paths()
        if 'error' in paths:
            return paths
        own = self._own_paintkits(paths['root'])
        # Куда War Paint кладёт игра - по модели этой пушки: у скина с другой
        # пушки ``item`` её, а не этой
        if own and not any(k['item'] == int(item) for k in own):
            item = own[0]['item']
        cards, game, spread = self._paintkit_offer(paths, item, bool(own))
        t = self._host.preview.textures
        main = t.stable_main()
        # source - чью раскладку берёт карточка: у материала части она общая
        # с исходным, развёртка у них одна
        return {'materials': [{'card': c, 'game': c in game, 'parts': c in spread,
                               'main': c == main, 'source': t.part_cards.get(c, c)}
                              for c in cards]}

    def _layout_key(self, kit: int, card: str = '') -> str:
        """Ключ раскладки War Paint в работе: у главной карточки - номер War
        Paint, как было до раскладок по материалам, у остальных - с карточкой"""
        main = self._host.preview.textures.stable_main()
        return str(int(kit)) if not card or card == main else f'{int(kit)}:{card}'

    def _layout_of(self, kit: int, card: str = '') -> Optional[Dict[str, int]]:
        return self._host.preview.paintkit_layouts.get(self._layout_key(kit, card))

    @staticmethod
    def _game_rep(game: List[str], main: str) -> str:
        """Карточка, по которой раскладывают War Paint игры: рецепт у всех
        его карточек один, детали - главной, если игра красит её"""
        return main if main in game else (game[0] if game else '')

    def _paintkit_generic(self, card: str, layout: int, assign,
                          team: Optional[str] = None) -> Any:
        """Универсальный режим для карточки: узор по её деталям - или ошибка

        Поверх игровой текстуры своей команды (`team`, по умолчанию
        показанной), а не поверх прошлой правки: иначе War Paint накладывался
        бы на War Paint
        """
        from src.services import mesh_parts_service

        t = self._host.preview.textures
        team = team or t.active_team
        # Не через _parts_model: тот отказывает при включённом переключателе
        # (разбитая бутылка), а узору хватает геометрии в кадре - воркер
        # разбирает ту же модель заново
        model = mesh_parts_service.load(self._host._obj_path, self._host.preview.part_cuts,
                                        self._host.preview.part_regions)
        found = (self._host.parts._mesh_of(model, card) if model
                 else {'error': 'Модель ещё не загружена'})
        if isinstance(found, dict) and card != t.stable_main():
            # Чужой узор не подставляем: у главной запасной ход - самый
            # большой материал модели, у второстепенной он лёг бы мимо
            return found
        return {'obj_path': self._host._obj_path, 'cuts': self._host.preview.part_cuts,
                'regions': self._host.preview.part_regions, 'card': card,
                'obj_material': found[0] if isinstance(found, tuple) else '',
                'base_png': t.game_base(card, team) or t.shown_at(card, 0, team) or '',
                'layout_seed': int(layout), 'assign': assign}

    def _paintkit_plans(self, kit: int, item: int, layout: int,
                        materials: Optional[List[str]] = None,
                        team: Optional[str] = None):
        """
        Что собрать: [(карточки, универсальный режим или None, forced, метка)]
        - или ошибка

        War Paint игры собирается рецептом Valve один раз и ложится на
        карточки, которые красит игра. Остальные материалы, как и все
        материалы оружия без War Paint в игре, получают узор по своим
        деталям - каждый отдельной сборкой: развёртка у каждого своя.
        Материал части получает картинку своего исходного. ``materials`` -
        что красить; None - что отмечено в панели по умолчанию
        (paintkit_materials). Раскладка человека относится к главной
        карточке: её детали он и раскладывал

        Метка - отпечаток всего, от чего зависит картинка, кроме аргументов в
        имени: оружие, карточки, его OBJ, разрезы частей, базовая текстура.
        Без неё у универсального режима (донор у всех пушек один) с тем же
        сидом всплывала бы картинка с развёрткой прошлой пушки или прошлых
        разрезов
        """
        import hashlib
        import json

        from src.data import paintkit_defs

        paths = self._host.tf2_paths()
        if 'error' in paths:
            return paths
        t = self._host.preview.textures
        main = t.stable_main()
        if not main or not self._host._shown_weapon():
            return {'error': 'Сначала выберите оружие'}
        own = next((k for k in self._own_paintkits(paths['root'])
                    if k['id'] == int(kit) and k['item'] == int(item)), None)
        cards, game, spread = self._paintkit_offer(paths, item, own is not None)
        wanted = set((game if own else cards) if materials is None else materials)
        # Рецепт под одну пушку по деталям других материалов не разложить
        by_parts = own is None or own.get('by_parts', False)
        chosen = [c for c in cards if c in wanted and (c in game or (by_parts and c in spread))]
        if not chosen:
            return {'error': 'Отметьте хотя бы один материал'}
        # «Не красить» рецепт не касается: эти детали возвращает _keep_apply
        from src.services.paintkit_keep import split
        assign, _kept = split(self._layout_of(kit, self._game_rep(game, main)))

        plans = []
        painted = [c for c in chosen if c in game]
        if painted:
            forced = None
            if assign:
                # Свой War Paint с раскладкой человека: группы Valve
                # выбираются заново переменными select
                from src.services.paintkit_layout import own_forced, own_groups
                defs = paintkit_defs.load(paths['root'])
                kit_obj, item_obj = (paintkit_defs.find_item(defs, kit, item)
                                     if defs else (None, None))
                layers, over = (paintkit_defs.template_layers(defs, kit_obj)
                                if kit_obj else ([], False))
                found = defs.variables(kit_obj, item_obj, 1) if layers and item_obj else None
                if found:
                    forced = own_forced(own_groups(found[1], layers, over), assign,
                                        layers, over) or None
            plans.append((painted, None, forced))
        by_source: Dict[str, List[str]] = {}
        for card in chosen:
            if card not in game:
                by_source.setdefault(t.part_cards.get(card, card), []).append(card)
        for source, members in by_source.items():
            generic = self._paintkit_generic(source, layout,
                                             split(self._layout_of(kit, source))[0], team)
            if 'error' in generic:
                return generic
            plans.append((members, generic, None))

        try:
            obj_mtime = os.path.getmtime(self._host._obj_path) if self._host._obj_path else 0
        except OSError:
            obj_mtime = 0
        out = []
        for cards_of, generic, forced in plans:
            stamp = json.dumps([self._host._shown_weapon(), cards_of, generic, forced, obj_mtime],
                               sort_keys=True, default=str)
            out.append((cards_of, generic, forced,
                        hashlib.sha1(stamp.encode('utf-8')).hexdigest()[:10]))
        return out

    def _paintkit_job_for(self, kit: int, item: int, wear: int, seed: int, size: int,
                          generic, forced, out: str, team: Optional[str] = None):
        """Воркер War Paint под текущее оружие и команду (по умолчанию показанную)"""
        from src.services.paintkit_worker import PaintkitWorker

        paths = self._host.tf2_paths()
        team = self._kit_team(team)
        return PaintkitWorker(paths['root'], paths['textures_vpk'], paths['misc_vpk'],
                              kit, item, wear, team, seed, out, size=size,
                              generic=generic, forced=forced)

    def preview_paintkit(self, kit: int, item: int, wear: int = 1, seed: int = 0,
                         layout: int = 0, materials: Optional[List[str]] = None
                         ) -> Dict[str, Any]:
        """
        Быстрый предпросмотр War Paint (512 px): страница кладёт его на модель
        временно, пока человек выбирает. В текстуры ничего не пишется.
        Ответ - {images: {карточка: png}}

        Синхронно: при кэше текстур это доли секунды на материал, а страница
        всё равно ждёт картинку, чтобы показать. Одновременно считается один
        """
        seed = int(seed) & ((1 << 64) - 1)
        team = self._host.preview.textures.active_team
        plans = self._paintkit_plans(kit, item, layout, materials)
        if isinstance(plans, dict):
            return plans
        keep = self._keep_plan(kit, item, layout)
        images = {}
        lock = self._paintkit_preview_lock
        with lock:
            for cards, generic, forced, tag in plans:
                out = os.path.join(self._host._work_dir(), f'warpaint_prev_{int(kit)}_{int(item)}'
                                   f'_w{int(wear)}_{seed}_{int(layout)}_{team}_{tag}.png')
                if not os.path.isfile(out):
                    ok, message = self._paintkit_job_for(kit, item, wear, seed, 512,
                                                         generic, forced, out).work()
                    if not ok:
                        return {'error': message}
                images.update((card, self._keep_apply(keep, card, out)) for card in cards)
        return {'images': images}

    def _keep_plan(self, kit: int, item: int, layout: int,
                   team: Optional[str] = None) -> Optional[dict]:
        """
        Детали «Не красить» у War Paint ``kit``: {карточка: {polys, under}}
        или None. У каждого раскладываемого материала свои детали, картинка
        возвращается ему и его материалам частей: развёртка у них общая.
        Прежняя - то, что лежит на карточке сейчас, до War Paint, у команды
        `team` (по умолчанию показанной)
        """
        from src.services import paintkit_keep, paintkit_layout
        from src.services.game_vpk_reader import GameVpkReader
        from src.services.paintkit_worker import LOOKS_MASK, make_loader

        t = self._host.preview.textures
        main = t.stable_main()
        prefix = f'{int(kit)}:'
        out: Dict[str, dict] = {}
        for key, assign in self._host.preview.paintkit_layouts.items():
            if key != str(int(kit)) and not key.startswith(prefix):
                continue
            _rest, kept = paintkit_keep.split(assign)
            if not kept:
                continue
            card = key[len(prefix):] if key.startswith(prefix) else main
            ctx = self._layout_context(kit, item, card)
            if 'error' in ctx:
                continue
            reader = GameVpkReader([ctx['paths']['textures_vpk'], ctx['paths']['misc_vpk']])
            try:
                found = paintkit_layout.layout_units(
                    ctx['defs'], ctx['kit'], ctx['item'], ctx['model'], ctx['obj_mat'],
                    ctx['own'], make_loader(reader, LOOKS_MASK), int(layout))
            finally:
                reader.close()
            polys = paintkit_keep.polygons(found['units'], kept) if 'error' not in found else []
            if not polys:
                continue
            for c in (ctx['card'], *(p for p, src in t.part_cards.items() if src == ctx['card'])):
                under = ((t.resolve_card(c) if team in (None, t.active_team)
                          else t.shown_at(c, 0, team)) or t.game_base(c, team))
                if under:
                    out[c] = {'polys': polys, 'under': under}
        return out or None

    def _keep_apply(self, keep: Optional[dict], card: str, png: str) -> str:
        """War Paint карточки с возвращёнными деталями «Не красить»"""
        if not keep or card not in keep:
            return png
        from src.services import paintkit_keep
        return paintkit_keep.apply(png, keep[card]['under'], keep[card]['polys'],
                                   self._host._work_dir())

    def apply_paintkit(self, kit: int, item: int, wear: int = 1, seed: int = 0,
                       size: int = 1024, layout: int = 0,
                       materials: Optional[List[str]] = None) -> Dict[str, Any]:
        """
        Собирает War Paint в текстуры и кладёт их на карточки (см.
        _paintkit_plans): War Paint игры - туда, куда его кладёт игра
        (материалы с прокси WeaponSkin), и по желанию на остальные материалы
        узором по их деталям. У оружия без War Paint в игре узор ложится на
        каждый отмеченный материал по его деталям (``layout`` перемешивает,
        какой узор на какой детали)

        Ложится сразу на обе команды, как в игре: у War Paint с командными
        узорами RED и BLU собираются каждый под свою, у остальных один узор
        на обе. Одна команда - только под вариантным стилем и у предмета без
        командных карточек. Дальше это обычные свои текстуры - их можно
        дорисовать и собрать в мод. Результат приходит событием ``paintkit_ready``
        """
        from src.services.paintkit_worker import PaintkitBatch

        job = self._paintkit_job
        if job is not None and job.isRunning():
            return {'error': 'War Paint уже накладывается'}
        t = self._host.preview.textures
        weapon_key = self._host._shown_weapon()
        active = t.active_team
        team = self._kit_team()
        seed = int(seed) & ((1 << 64) - 1)
        size = min(max(int(size), 256), 2048)
        plans = self._paintkit_plans(kit, item, layout, materials)
        if isinstance(plans, dict):
            return plans
        sides = self._sides(plans)
        builds = {active: plans}
        if len(sides) > 1 and self._team_kit(kit):
            other = sides[1]
            builds[other] = self._paintkit_plans(kit, item, layout, materials, other)
            if isinstance(builds[other], dict):
                return builds[other]
        from src.config.app_config import AppConfig
        from src.services.paintkit_thumbs import remember
        AppConfig.set(RECENT_KEY, remember(AppConfig.get(RECENT_KEY), kit))
        # Прежние текстуры - сейчас, пока War Paint их не заменил
        keeps = {side: self._keep_plan(kit, item, layout, side) for side in sides}
        vmts = self._kit_vmts(kit, item, plans)
        jobs, job_sides = [], []
        for side, side_plans in builds.items():
            word = self._kit_team(side)
            for cards, generic, forced, tag in side_plans:
                out = os.path.join(self._host._work_dir(), f'warpaint_{int(kit)}_{int(item)}'
                                   f'_w{int(wear)}_{word}_{seed}_{int(layout)}_{size}_{tag}.png')
                jobs.append((cards, self._paintkit_job_for(
                    kit, item, wear, seed, size, generic, forced, out, side)))
                job_sides.append(side)
        w = PaintkitBatch(jobs)
        w.progress.connect(lambda _pct, text: self._host._put('progress', text=text))

        def done(ok: bool, message: str) -> None:
            # Пока собиралось, человек мог уйти на другое оружие: чужой War
            # Paint на новую пушку не кладём
            same = self._host._shown_weapon() == weapon_key and self._kit_team() == team
            applied = 0
            kept: List[str] = []
            try:
                if ok and same:
                    by_side: Dict[str, List[Tuple[str, str]]] = {}
                    for (cards, png), side in zip(w.done, job_sides):
                        by_side.setdefault(side, []).extend((c, png) for c in cards)
                    # Узор без командных текстур у обеих команд один
                    for side in sides:
                        by_side.setdefault(side, by_side[active])
                    # Один War Paint - один шаг отмены, сколько бы карточек
                    # и команд он ни покрасил
                    self._host._edits_held = True
                    # Упади раскладка на середине - что-то уже легло, и откат ниже нужен
                    applied = 1
                    try:
                        ok, message, applied = self._lay(by_side, sides, keeps)
                        if ok:
                            # Глянец - добавка к картинке: не лёг он, картинка
                            # War Paint всё равно остаётся
                            try:
                                kept = self._apply_kit_vmts(vmts)
                            except Exception as exc:          # noqa: BLE001
                                logger.warning(f'[paintkit] материал War Paint: {exc}',
                                               exc_info=True)
                    finally:
                        self._host._edits_held = False
                    if ok:
                        self._host._autosave()
            except Exception as exc:                      # noqa: BLE001
                logger.error(f'[paintkit] {exc}', exc_info=True)
                ok, message = False, str(exc)
            if applied and not ok:
                # Не легло на одну карточку - снимаем и с остальных: War Paint
                # на половине оружия выглядел бы наложенным целиком. Шаг
                # отмены ещё не записан, и последний снимок - то, что было до
                try:
                    self._host.undo_edits(0)
                except Exception as exc:                  # noqa: BLE001
                    logger.error(f'[paintkit] откат: {exc}', exc_info=True)
            self._host._put('paintkit_ready', ok=bool(ok and same),
                      message='' if ok and same else (message or 'Оружие сменилось'),
                      missing=list(w.missing), kept_vmt=kept)

        w.finished.connect(done)
        self._paintkit_job = w
        w.start()
        return {'started': True, 'team': team}

    def _sides(self, plans) -> List[str]:
        """Команды, на которые ложится War Paint, показанная первой. Одна -
        под вариантным стилем (у него своя строка на обе) и когда все
        карточки общие для команд"""
        from src.shared.constants import Team

        t = self._host.preview.textures
        active = t.active_team
        cards = [c for cards, *_rest in plans for c in cards]
        if t.style_row or all(t.shared_by_teams(c) for c in cards):
            return [active]
        return [active, Team.BLU if active == Team.RED else Team.RED]

    def _team_kit(self, kit: int) -> bool:
        """У War Paint свои узоры RED и BLU (64 из 250)"""
        from src.data import paintkit_defs

        paths = self._host.tf2_paths()
        defs = paintkit_defs.load(paths['root']) if 'error' not in paths else None
        found = defs.kits.get(int(kit)) if defs else None
        return bool(found and found.has_team_textures)

    def _lay(self, by_side: Dict[str, List[Tuple[str, str]]], sides: List[str],
             keeps: Dict[str, Optional[dict]]) -> Tuple[bool, str, int]:
        """
        Кладёт готовые картинки на карточки команд: (успех, ошибка, сколько
        легло). Общая для команд карточка ложится один раз, с показанной
        командой - set_texture сам пишет её в обе

        set_texture кладёт в показанную команду, поэтому на время второй
        показанной становится она. Страница в это время ждёт paintkit_ready
        """
        with self.laying:
            return self._lay_sides(by_side, sides, keeps)

    def _lay_sides(self, by_side, sides, keeps) -> Tuple[bool, str, int]:
        t = self._host.preview.textures
        active = sides[0]
        applied = 0
        try:
            for side in sides:
                if side != active:
                    with self._host._lock:
                        t.active_team = side
                for card, png in by_side[side]:
                    if side != active and t.shared_by_teams(card):
                        continue
                    res = self._host.set_texture(
                        card, self._keep_apply(keeps.get(side), card, png)) or {}
                    if 'error' in res:
                        return False, res['error'], applied
                    applied += 1
        finally:
            if t.active_team != active:
                with self._host._lock:
                    t.active_team = active
        return True, '', applied

    def _kit_vmts(self, kit: int, item: int, plans) -> Dict[str, Optional[str]]:
        """
        Материал War Paint по карточкам: текст правки VMT, None - стоковый
        (см. services/paintkit_vmt). Свой материал игра надевает только туда,
        куда кладёт War Paint сама, - на узор по деталям его нет
        """
        from src.data import paintkit_defs
        from src.services import paintkit_vmt
        from src.services.vtf_preview_service import open_vpks

        out: Dict[str, Optional[str]] = {c: None for cards, *_ in plans for c in cards}
        paths = self._host.tf2_paths()
        defs = paintkit_defs.load(paths['root']) if 'error' not in paths else None
        override = paintkit_vmt.override_path(defs, kit, item)
        text = paintkit_vmt.read(open_vpks([paths['misc_vpk'], paths['textures_vpk']]),
                                 override) if override else None
        if not text:
            return out
        kit_obj = defs.kits.get(int(kit))
        name = paintkit_defs.kit_name(paths['root'], kit_obj, 'en') if kit_obj else str(kit)
        for cards, generic, _forced, _tag in plans:
            if generic is not None:
                continue
            for card in cards:
                state = self._host.materials.vmt_state(card, team=False)
                if state:
                    out[card] = paintkit_vmt.compose(text, state['game'], name)
        return out

    def _apply_kit_vmts(self, vmts: Dict[str, Optional[str]]) -> List[str]:
        """
        Кладёт материал War Paint правкой VMT карточек, а свой от прошлого War
        Paint снимает. Правку человека не трогает: возвращает карточки, где
        из-за неё материал War Paint не лёг
        """
        from src.services import paintkit_vmt

        materials = self._host.materials
        kept = []
        for card, text in vmts.items():
            state = materials.vmt_state(card, team=False)
            if state is None:
                continue
            mine = paintkit_vmt.is_war_paint(state['edit'])
            if state['edit'] and not mine:
                if text:
                    kept.append(card)
                continue
            if text:
                res = materials.save_vmt(card, text, state['game'], autosave=False, team=False)
                if 'error' in res:
                    logger.warning(f"[paintkit] материал War Paint на {card}: {res['error']}")
            elif mine:
                materials.reset_vmt(card, autosave=False, team=False)
        return kept

    def paintkit_layout(self, kit: int, item: int, layout: int = 0,
                        card: str = '') -> Dict[str, Any]:
        """
        Раскладка War Paint по деталям для углублённого режима: слои с
        плитками узоров, детали с их слоем и карта треугольников для вьювера.
        См. paintkit_layout.describe
        """
        from src.services import paintkit_layout
        from src.services.game_vpk_reader import GameVpkReader
        from src.services.paintkit_worker import LOOKS_MASK, make_loader

        ctx = self._layout_context(kit, item, card)
        if 'error' in ctx:
            return ctx
        paths = ctx['paths']
        reader = GameVpkReader([paths['textures_vpk'], paths['misc_vpk']])
        try:
            res = paintkit_layout.describe(
                ctx['defs'], ctx['kit'], ctx['item'], ctx['model'], ctx['obj_mat'], ctx['own'],
                make_loader(reader, LOOKS_MASK), make_loader(reader, 128),
                os.path.join(self._host._work_dir(), 'warpaint_layers'),
                self._layout_of(kit, ctx['name']), int(layout))
        finally:
            reader.close()
        if 'error' not in res:
            res['material'] = ctx['card']
            res['card'] = ctx['name']
        return res

    def _layout_context(self, kit: int, item: int, card: str = '') -> Dict[str, Any]:
        """Всё, из чего строятся детали раскладки War Paint материала ``card``
        (пусто - главного), - или ошибка"""
        from src.data import paintkit_defs

        paths = self._host.tf2_paths()
        if 'error' in paths:
            return paths
        material = card or self._host.preview.textures.stable_main()
        if not material or not self._host._shown_weapon():
            return {'error': 'Сначала выберите оружие'}
        defs = paintkit_defs.load(paths['root'])
        kit_obj, item_obj = paintkit_defs.find_item(defs, kit, item) if defs else (None, None)
        if not (kit_obj and item_obj):
            return {'error': 'Этот War Paint не ложится на это оружие'}
        found = self._host.parts._parts_model(material)
        if isinstance(found, dict):
            return found
        model, obj_mat, mesh_card = found
        # Группы Valve - только у карточек, которые красит рецепт игры, у
        # остальных узор раскладывается по их деталям
        own = (any(k['id'] == int(kit) and k['item'] == int(item)
                   for k in self._own_paintkits(paths['root']))
               and material in self._game_cards(paths, item))
        return {'paths': paths, 'defs': defs, 'kit': kit_obj, 'item': item_obj,
                'model': model, 'obj_mat': obj_mat, 'card': mesh_card, 'own': own,
                'name': material}

    def set_paintkit_layout(self, kit: int, assign: Optional[Dict[str, int]] = None,
                            card: str = '') -> Dict[str, Any]:
        """Раскладка человека для War Paint ``kit``: {деталь: слой}; пусто -
        автомат. Слой KEEP (-1) - «Не красить», см. paintkit_keep"""
        from src.services.paintkit_keep import KEEP

        clean = {}
        for k, v in (assign or {}).items():
            try:
                layer = int(v)
            except (TypeError, ValueError):
                continue
            if isinstance(k, str) and len(k) < 16 and (0 <= layer < 64 or layer == KEEP):
                clean[k] = layer
        key = self._layout_key(kit, card)
        if clean:
            self._host.preview.paintkit_layouts[key] = clean
        else:
            self._host.preview.paintkit_layouts.pop(key, None)
        # Раскладка - черновик до «Применить»: шагом отмены она не считается
        self._host._autosave(step=False)
        return {'ok': True}

    def _paintkit_targets(self, paintable: List[str], main: str) -> List[str]:
        """Карточки под War Paint: материалы WeaponSkin среди карточек, иначе главная

        Синие пары (c_detonator_blue) карточек не имеют - их заполняет команда
        BLU той же карточки, поэтому сравниваются только имена карточек
        """
        wanted = {m.lower() for m in paintable or []}
        cards = [c for c in (self._host.preview.textures.material_names or [])
                 if c and c.lower() in wanted]
        if main and main not in cards and (not wanted or main.lower() in wanted
                                           or not cards):
            cards.insert(0, main)
        return cards
