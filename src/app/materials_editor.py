"""
Материал карточки: карты (самосвечение, отражение, нормаль, lightwarp,
phongwarp), настройки текстуры и правка VMT вручную

Своего состояния нет: карты и настройки живут в состоянии превью сеанса
(`preview.texture_maps` и др.), сюда - только как их показать, проверить
и записать. Какой материал правит карточка - `_card_key` сеанса

Доступ - `session().materials`; `api.py` зовёт его методы напрямую
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from src.data.item_kinds import kind_of
from src.domain.preview import style_build
from src.domain.preview.side_cards import is_charm, is_wear
from src.services import picture_check
from src.shared.logging_config import get_logger

if TYPE_CHECKING:
    from src.app.session import AppSession

logger = get_logger(__name__)

#: Имя файла перекраски в золото: по нему видно, что на карточке австралия
#: лежит прошлый результат, а не картинка человека
_GILD_PREFIX = 'tf2sg_gold_'


def _on_watch_screen(weapon_key: str, card: str) -> bool:
    """Вставку циферблата рисует интерфейс игры: ни VMT, ни карт у неё нет"""
    from src.data.weapon_quirks import WEAPON_EXTRA_TEXTURES
    return any(ex['name'] == card for ex in WEAPON_EXTRA_TEXTURES.get(weapon_key, ()))


class MaterialsEditor:
    """Карты материала и VMT карточки"""

    def __init__(self, host: "AppSession") -> None:
        self._host = host

    def texture_maps(self, material: str = '') -> Dict[str, Any]:
        """Карты материала для показа в диалоге

        У мода из VPK это и карты из VMT самого мода (``{"mod": True,
        "preview": …}``) - они отмечены, а не пусты. Сохранённая запись
        важнее: снятая (``off``) не показывается, оставленная - с превью мода
        """
        key = self._host._card_key(material)
        if _on_watch_screen(self._host.preview.weapon_key, key):
            return {'error': 'У картинки на экране часов нет материала, карты к ней не подключить'}
        mod = self._host.preview.mod_maps.get(key) or {}
        out = {map_id: dict(entry) for map_id, entry in mod.items()}
        for map_id, entry in (self._host.preview.texture_maps.get(key) or {}).items():
            if entry.get('off'):
                out.pop(map_id, None)
            elif entry.get('mod') and map_id in mod:
                out[map_id] = {**mod[map_id], **entry}
            else:
                out[map_id] = dict(entry)
        return out

    def set_texture_maps(self, material: str = '',
                         maps: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """
        Записывает карты материала. Пустой набор снимает их совсем

        Присланное проверяется (``normalize_maps``): запись уходит в генератор
        VTF и в VMT, и мусорный ключ там превращается в сломанный материал.
        Полоска из конструктора (``generate``) рисуется здесь же в PNG - дальше
        она обычная картинка карты, и сборка о конструкторе не знает

        Карта мода, которой в присланном нет, сохраняется отметкой ``off``:
        сборка уберёт её из VMT. Без отметки «снял» не отличить от «не
        трогал» - и после перезапуска карта мода вернулась бы
        """
        from src.data.material_maps import MATERIAL_MAPS, normalize_maps

        if not getattr(self._host, '_mode', ''):
            return {'error': 'Сначала выберите предмет'}

        key = self._host._card_key(material)
        maps = {map_id: dict(entry) for map_id, entry in (maps or {}).items()
                if isinstance(entry, dict)}
        for map_id, entry in maps.items():
            name = (MATERIAL_MAPS.get(map_id) or {}).get('generator')
            if name and isinstance(entry.get('generate'), dict):
                entry['image'] = self._generated_png(name, entry['generate'])
        for map_id in self._host.preview.mod_maps.get(key) or {}:
            maps.setdefault(map_id, {'off': True})
        clean = normalize_maps(maps)
        known = {entry.get('image') for entry in self._host.preview.texture_maps.get(key, {}).values()}
        for entry in clean.values():
            image = entry.get('image')
            if image and image not in known and (trouble := picture_check.trouble(image)):
                return {'error': trouble}
        with self._host._lock:
            if clean:
                self._host.preview.texture_maps[key] = clean
            else:
                self._host.preview.texture_maps.pop(key, None)
        self._host._autosave()
        return {'material': key, 'maps': clean}

    def _generated_png(self, name: str, params: Dict[str, Any]) -> str:
        """PNG карты из конструктора (lightwarp, phongwarp) - рядом с
        загрузками страницы (работа копирует его к себе, как любую картинку
        карты). Дальше это обычная картинка, сборка о конструкторе не знает"""
        import hashlib
        import json
        import tempfile
        from pathlib import Path

        from src.data.material_maps import generator

        module = generator(name)
        params = module.clean_params(params)
        digest = hashlib.sha1(json.dumps(params, sort_keys=True).encode()).hexdigest()[:12]
        out = Path(tempfile.gettempdir()) / 'tf2sg_uploads' / f'{name}_{digest}.png'
        out.parent.mkdir(parents=True, exist_ok=True)
        return module.write_png(params, str(out), self._game_root())

    @staticmethod
    def _game_root() -> str:
        """Папка игры из настроек - без проверок tf2_paths: превью полоски
        дёргается на каждое движение ползунка, а основа нужна только для
        чтения VPK (нет игры - основа x/2)"""
        from src.config.app_config import AppConfig
        return (AppConfig.load_config().get('tf2_game_folder') or '').strip()

    def lightwarp_ramp(self, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Полоска конструктора для живого превью: 256 цветов [r, g, b] и
        она же точками"""
        from src.services import lightwarp

        params = lightwarp.clean_params(params or {})
        strip = lightwarp.ramp(params, self._game_root())
        # Точки той же полоски - для «Сделать точками»: любую основу со всеми
        # настройками можно дальше править руками
        return {'params': params, 'ramp': strip.tolist(), 'stops': lightwarp.to_stops(strip)}

    def map_preview(self, material: str = '', map_id: str = 'selfillum',
                    spec: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """
        Картинки для превью карты материала: текстура материала, её альфа и
        сама карта - та же, что построит сборка (derive_effect_map /
        process_image / карта мода). Смешивает их страница по формуле шейдера

        `map`: самосвечение, отражение, маска обводки - L; Phong-карта - RGBA
        (R - размер блика); detail - RGBA в своём размере (она тайлится).
        `mask`: у Phong-карты «Авто» - где блестит (сборка кладёт её в альфу
        нормали). `env`: у отражения - шесть граней кубмапы строкой

        Не больше 256 px: превью, а не сборка. Имена по содержимому - браузер
        не покажет старую картинку из кэша
        """
        import hashlib
        import tempfile
        from pathlib import Path

        from PIL import Image

        from src.domain.preview.texture_state import SINGLE_TEX_KEY
        from src.services.texture_service import TextureService, resize_straight

        key = self._host._card_key(material)
        tex = self._host.preview.textures.resolve_base(key or SINGLE_TEX_KEY)
        if not tex or not os.path.isfile(tex):
            # Без текстуры шар отражения и обводки всё равно показываем
            tex = None
            if map_id == 'selfillum':
                return {'error': 'У материала нет текстуры для превью'}
        spec = dict(spec or {})
        out = Path(tempfile.gettempdir()) / 'tf2sg_mapview'
        out.mkdir(parents=True, exist_ok=True)
        stamp = hashlib.sha1(repr((key, tex, tex and os.path.getmtime(tex), map_id, sorted(
            (k, str(v)) for k, v in spec.items()))).encode()).hexdigest()[:12]

        result = {'texture': '', 'alpha': '', 'map': '', 'mask': ''}
        size = None
        if tex:
            with Image.open(tex) as img:
                rgba = img.convert('RGBA')
            k = 256 / max(256, *rgba.size)
            size = tuple(max(1, round(side * k)) for side in rgba.size)
            rgba = resize_straight(rgba, size, Image.LANCZOS)
            texture = out / f'tex_{stamp}.png'
            alpha = out / f'alpha_{stamp}.png'
            rgba.convert('RGB').save(texture)
            rgba.getchannel('A').save(alpha)
            result.update(texture=str(texture), alpha=str(alpha))

        kind = {'selfillum': 'selfillum', 'phongexp': 'phong'}.get(map_id, 'envmapmask')
        colour = map_id in ('phongexp', 'detail')
        thr = str(spec.get('threshold', '')).strip()
        thr = int(thr) if thr.isdigit() else None
        made = out / f'map_{stamp}.png'
        # Имя по входным данным, но не по содержимому карты мода или файла:
        # прошлый файл с тем же именем мог остаться от другого материала
        made.unlink(missing_ok=True)
        source = None
        if spec.get('derive') and tex:
            if map_id != 'detail':
                TextureService.derive_effect_map(str(texture), str(made), kind, size,
                                                 threshold=None if colour else thr)
            if map_id == 'phongexp':
                # Где блестит: сборка кладёт маску в альфу нормали
                # (VpkTextureBuilder: «Авто-блеск»), по яркости и порогу
                mask = out / f'mask_{stamp}.png'
                TextureService.derive_effect_map(str(texture), str(mask), 'envmapmask',
                                                 size, threshold=thr)
                result['mask'] = str(mask)
        elif spec.get('image') and os.path.isfile(spec['image']):
            source = spec['image']
        elif spec.get('mod'):
            source = ((self._host.preview.mod_maps.get(key) or {}).get(map_id) or {}).get('preview')
        if source and not picture_check.trouble(source):
            with Image.open(source) as img:
                pic = img.convert('RGBA' if colour else 'L')
            if map_id == 'detail' or not size:
                pic.thumbnail((256, 256), Image.LANCZOS)   # detail: своя развёртка × $detailscale
            else:
                pic = pic.resize(size, Image.LANCZOS)
            pic.save(made)
        if made.exists():
            with Image.open(made) as img:
                pic = img.convert('RGBA' if colour else 'L')
            if colour:
                # Альфа отдельно: браузер обнуляет цвет там, где альфа 0, а у
                # Phong-карты альфа - маска обводки, у detail она нужна режиму 2
                if map_id == 'detail':
                    alpha_map = out / f'map_alpha_{stamp}.png'
                    pic.getchannel('A').save(alpha_map)
                    result['map_alpha'] = str(alpha_map)
                pic = pic.convert('RGB')
            pic.save(made)
            result['map'] = str(made)
        if map_id == 'envmapmask':
            result.update(self._cubemap_strip(material, spec.get('cubemap') or 'keep'))
        return result

    def _cubemap_strip(self, material: str, choice: str) -> Dict[str, Any]:
        """Окружение отражения для превью (cubemap_strip). `env_cubemap` - окружение карты, его
        в файлах нет: показываем студийный cubemap_specular001 (`stand_in`)"""
        from src.data.material_maps import CUBEMAPS
        from src.services import cubemap_strip, vmt_parse

        name = CUBEMAPS.get(choice)
        if choice == 'keep':
            vmt = self.open_vmt(material)
            name = vmt_parse.parse(vmt.get('content') or '').path('$envmap') or ''
        stand_in = not name or name == 'env_cubemap'     # path() уже с прямыми слэшами
        paths = self._host.tf2_paths()
        env = '' if 'error' in paths else cubemap_strip.strip(
            CUBEMAPS['specular'] if stand_in else name, [paths['textures_vpk'], paths['misc_vpk']])
        return {'env': env, 'stand_in': stand_in}

    @staticmethod
    def phongwarp_preview(params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Градиент блика для живого превью - уменьшенный (64×64)"""
        from src.services import phongwarp

        params = phongwarp.clean_params(params or {})
        return {'params': params, 'image': phongwarp.preview(params)}

    def add_to_style(self, materials: List[str]) -> Dict[str, Any]:
        """Добавляет материалы в активный стиль одним шагом отмены"""
        with self._host._lock:
            ok = [self._host.preview.add_to_style(m) for m in materials or []]
        if not ok or not all(ok):
            return {'error': 'В стиль можно добавить только материал модели'}
        self._host._autosave()
        return self._host.view_state()

    def drop_from_style(self, material: str = '') -> Dict[str, Any]:
        """Убирает материал из стиля - он вернётся к базовой текстуре"""
        with self._host._lock:
            self._host.preview.drop_from_style(material)
        self._host._autosave()
        return self._host.view_state()

    def set_blu_choice(self, material: str = '', choice: str = 'game') -> Dict[str, Any]:
        """Синяя командной карточки: 'game' - игровая, 'red' - как красная"""
        if choice not in ('game', 'red'):
            return {'error': 'Неизвестный выбор синей текстуры'}
        with self._host._lock:
            self._host.preview.textures.set_blu_choice(material, choice)
        self._host._autosave()
        return self._host.view_state()

    # Карточка австралия: откуда картинка и золото из обычной

    def variant_view(self) -> Optional[Dict[str, Any]]:
        """Выбор на карточке австралия, пока он включён: что на ней сейчас
        ('own' - своя картинка), из чего можно выбрать и можно ли сделать
        золото из обычной (нужно игровое золото - из него палитра)"""
        from src.domain.preview import variant_card

        p = self._host.preview
        t = p.textures
        gold = t.australium_mat_name
        if not (gold and t.australium_active):
            return None
        # У мода сборка берёт только свои картинки карточек: «как обычная»
        # ей передать нечем
        options = ['game'] if p.custom_vpk_mode else variant_card.options(t)
        return {'card': gold, 'now': variant_card.choice(t), 'options': options,
                'can_gild': self._gild_source() is not None}

    def _gild_source(self) -> Optional[tuple]:
        """(карточка золота, что золотить, игровое золото) или None

        Своя картинка на самой карточке австралия - её и золотим. Иначе
        обычную, но только свою: обычная Valve и её золото - одна картинка
        в двух красках, и перекраска нетронутой давала то же игровое
        золото, только хуже. Своя модель - всегда своё: игровое золото на
        её развёртку не ложится. Прошлый результат перекраски не в счёт:
        после правки обычной золото пересчитывается из неё"""
        from src.domain.preview import variant_card

        t = self._host.preview.textures
        team = t.active_team
        gold, palette = t.australium_mat_name, t.variant_game(team)
        if not (gold and palette):
            return None
        on_card = variant_card.shown(t, team)
        if (variant_card.choice(t, team) == 'own' and on_card
                and not os.path.basename(on_card).startswith(_GILD_PREFIX)):
            return gold, on_card, palette
        main = t.stable_main() or t.storage_main_key()
        regular = t.shown_at(main, 0, team)
        # Текстура мода - работа его автора, её золотить есть смысл
        if not regular or (regular == t.game_base(main, team)
                           and not self._host._custom_geometry()
                           and not self._host.preview.custom_vpk_mode):
            return None
        return gold, regular, palette

    def set_variant_choice(self, choice: str = 'game') -> Dict[str, Any]:
        """Карточка австралия: 'game' - игровое золото, 'base' - как обычная,
        'red' - у синего золота как красное"""
        from src.domain.preview import variant_card

        with self._host._lock:
            ok = variant_card.set_choice(self._host.preview.textures, choice)
        if not ok:
            return {'error': 'Неизвестный выбор текстуры австралия'}
        self._host._autosave()
        return self._host.view_state()

    def gild_from_base(self) -> Dict[str, Any]:
        """Своя картинка в золото этого оружия -> своя картинка австралия

        Что золотить, решает _gild_source: картинка на карточке австралия или
        обычная, как она видна у показанной команды. Палитра - игровое золото
        той же команды. VMT остаётся игровым VMT золота: блеск и кубмапу даёт он"""
        from src.services.gold_recolor import recolor
        from src.shared.file_utils import get_temp_file_path

        t = self._host.preview.textures
        with self._host._lock:
            source = self._gild_source()
            # Маска блеска игры ложится только на её развёртку
            custom = self._host._custom_geometry() or self._host.preview.custom_vpk_own_model
        if source is None:
            return {'error': 'Обычная текстура игровая - её золото уже есть в игре'}
        gold, base, palette = source
        try:
            out = recolor(base, palette, str(get_temp_file_path(prefix=_GILD_PREFIX, suffix='.png')),
                          keep_gold_alpha=not custom)
        except (OSError, ValueError) as exc:
            logger.warning(f"золото из обычной: {exc}")
            return {'error': 'Не удалось перекрасить текстуру'}
        with self._host._lock:
            t.set_texture(gold, out)
        self._host._autosave()
        return self._host.view_state()

    def texture_settings(self, material: str = '') -> Dict[str, Any]:
        """Свои настройки материала или пусто, если он собирается как все"""
        key = self._host._card_key(material)
        return {'material': key,
                'settings': dict(self._host.preview.texture_overrides.get(key, {}))}

    def set_texture_settings(self, material: str = '',
                             settings: Optional[Dict[str, Any]] = None
                             ) -> Dict[str, Any]:
        """
        Задаёт материалу свои настройки сборки, пустые - возврат к глобальным

        Страница присылает полный набор (разрешение, формат, флаги, опции):
        частичная запись потребовала бы знать здесь, что именно на ней сейчас
        показано, а показанное - уже отражение этого состояния
        """
        from src.data.texture_overrides import override_badge

        if not getattr(self._host, '_mode', ''):
            return {'error': 'Сначала выберите предмет'}

        key = self._host._card_key(material)
        clean = {k: v for k, v in (settings or {}).items()
                 if k in ('size', 'format', 'flags', 'options') and v is not None}
        with self._host._lock:
            if clean:
                self._host.preview.texture_overrides[key] = clean
            else:
                self._host.preview.texture_overrides.pop(key, None)
        self._host._autosave()
        return {'material': key, 'settings': clean,
                'badge': override_badge(clean)}

    def texture_badges(self) -> Dict[str, str]:
        """{материал: подпись} - у каких карточек свои настройки сборки"""
        from src.data.texture_overrides import override_badge
        return {mat: override_badge(ov)
                for mat, ov in self._host.preview.texture_overrides.items() if ov}

    def vmt_target(self, material: str = '', team: bool = True) -> Any:
        """(ключ правки, ключ модели, имя материала) либо словарь с ошибкой.
        `team` - на синей команде ключ синего материала (редактор); без него
        всегда красный (War Paint, копия правки к материалу части)"""
        from src.data.weapons import SPECIAL_MODES
        from src.services import vmt_source_service

        mode = getattr(self._host, '_mode', '')
        if not mode:
            return {'error': 'Сначала выберите предмет'}
        if kind_of(mode).is_mod:
            # Мод из VPK: правится VMT самого мода (путь в архиве вместо
            # ключа оружия), правка - под ключом этого мода
            vmts = self._host.preview.mod_vmts
            card = self._host._card_key(material)
            side = self._team_key(card) if team else card
            card = side if side in vmts else card
            if not (vmts.get(card) and self._host._vpk_mod_path):
                return {'error': 'У этой текстуры в моде нет VMT'}
            return vmts[card], self._stored(card)
        if mode in SPECIAL_MODES:
            return {'error': 'Для этого режима редактор VMT недоступен'}

        target = vmt_source_service.resolve_target(
            mode, hat_mdl=self._host.preview.weapon_key)
        if target is None:
            return {'error': 'Для этого режима редактор VMT недоступен'}

        weapon_key, _display = target
        # Ключ хранения правки - имя материала, по нему её ищет сборка. На синей
        # команде - синий материал, как у картинки на карточке
        self.name_vmt_edits(weapon_key)
        card = self._host._card_key(material) or vmt_source_service.main_material(weapon_key)
        if _on_watch_screen(weapon_key, card):
            return {'error': 'У картинки на экране часов нет материала, её VMT не правится'}
        # У строки скина шапки свой материал, а карточка названа базовым
        red = style_build.shown_material(self._host.preview, mode, card) or card or weapon_key
        return weapon_key, (self._team_key(red) if team else red)

    def name_vmt_edits(self, weapon_key: str = '') -> None:
        """Правки единственной карточки раньше лежали под именем модели, и
        сборка их не находила. У праздничного оружия так зовётся и второй
        материал, и его правка - его"""
        from src.services import vmt_source_service

        vmt = self._host.preview.vmt
        cards = {m.lower() for m in self._host.preview.textures.material_names or ()}
        for key in [k for k in vmt.texts if k.endswith('.mdl') or k == weapon_key and k.lower() not in cards]:
            name = vmt_source_service.main_material(key)
            if name and name != key:
                for store in (vmt.texts, vmt.origs):
                    if key in store:
                        store.setdefault(name, store.pop(key))

    def _team_key(self, red: str) -> str:
        """Материал правки на показанной команде: на синей у командного - его
        синее имя (`c_chocolate_blue`), у общего на обе команды - он сам"""
        from src.shared.constants import Team

        t = self._host.preview.textures
        if t.active_team != Team.BLU or t.style_row:
            return red
        blue = next((b for r, b in self._team_pairs() if r.lower() == red.lower()), '')
        return blue or red

    def _leader(self, key: str) -> Optional[str]:
        """Материал, чью правку VMT `key` берёт, пока нет своей: красный у синего,
        главный оружия у брелка"""
        return self._host.charms.leader() if is_charm(key) else self._red_of(key)

    def _red_of(self, key: str) -> Optional[str]:
        """Красный материал синего `key` или None - `key` не синий"""
        return next((self._stored(r) for r, b in self._team_pairs()
                     if self._stored(b).lower() == key.lower()), None)

    def _stored(self, card: str) -> str:
        """Ключ, под которым лежит правка карточки: у мода из VPK свой"""
        from src.services.edited_vmt_service import EditedVMTService

        if not kind_of(getattr(self._host, '_mode', '')).is_mod:
            return card
        return EditedVMTService.mod_key(self._host._vpk_mod_path or '', card)

    def _added_gold(self, vmt_rel: str) -> Optional[dict]:
        """Сторона австралия с этим VMT, если в самом моде его нет: сборка
        допишет игровой (src/services/mod_variant.py)"""
        info = self._host.preview.custom_vpk_variant or {}
        return next((s for s in (info, info.get('blue') or {})
                     if s.get('vmt') == vmt_rel and not s.get('own_vmt')), None)

    def _team_pairs(self) -> List[tuple]:
        """(красный, синий) командных материалов: из карты имён модели, а у
        одноматериальной (её карта пуста) - из командной строки таблицы скинов"""
        t = self._host.preview.textures
        pairs = [*t.blu_name_map.items(), (t.australium_mat_name, t.australium_blu_mat)]
        tab = t.table
        team = next((r for r in range(1, len(tab)) if tab.is_team_row(r)), 0)
        if team:
            pairs += [(tab.name_at(0, c), tab.name_at(team, c)) for c in range(len(tab.rows[0]))]
        pairs += self._made_blue()
        return [(r, b) for r, b in pairs if r and b and r.lower() != b.lower()]

    def _made_blue(self) -> List[tuple]:
        """(красный, синий) карточек под «сделать командным»: синий материал
        синтезирует сборка (material_plan), и правка у него своя"""
        from src.domain.preview.texture_state import SINGLE_TEX_KEY
        from src.services import vmt_source_service

        t = self._host.preview.textures
        if not t.force_team:
            return []
        reds = [vmt_source_service.main_material(self._host.preview.weapon_key)
                if m == SINGLE_TEX_KEY else m
                for m in t.material_names
                if m not in t.part_cards and t.blue_card(m, 0) and not t.is_team_material(m)]
        return [(r, f'{r}_blue') for r in reds if r]

    def drop_made_blue(self) -> None:
        """Команду убирают - вместе с картинками синей уходят и её правки VMT"""
        for _red, blue in self._made_blue():
            for store in (self._host.preview.vmt.texts, self._host.preview.vmt.origs):
                store.pop(blue, None)

    def adopt_legacy_vmt(self) -> None:
        """Старые общие правки VMT (лежали по имени материала и всплывали у
        любого предмета) - в работу этого предмета, один раз. Зовётся там,
        где правку видно, - в редакторе VMT. Молча в сборку они не идут"""
        from src.services.edited_vmt_service import EditedVMTService

        cards = [''] + list(self._host.preview.textures.material_names or [])
        keys = [t[1] for t in map(self.vmt_target, cards) if isinstance(t, tuple)]
        # Старый файл убираем, только если работа запишется на диск: без
        # автосохранения правка жила бы одной памятью и пропала бы со сменой
        # предмета
        keep_files = not self._host._autosave_on()
        with self._host._lock:
            moved = EditedVMTService.adopt_legacy(keys, remove=not keep_files)
            # Переезд - не правка человека: своего шага отмены у него нет,
            # он входит в текущий (иначе Ctrl+Z молча снимал бы правку)
            if moved and len(self._host.history):
                self._host.history.refresh(self._host.history.pos,
                                           self._host._edit_snapshot())
        if moved:
            self._host._autosave(step=False)

    def _vmt_label(self, edit_key: str, material: str) -> str:
        """Имя материала для страницы - она шлёт его обратно при сохранении.
        У мода из VPK ключ хранения свой (EditedVMTService.mod_key), и
        вернувшись, он не находил карточку: «нет VMT»"""
        if kind_of(getattr(self._host, '_mode', '')).is_mod:
            return next((c for c in self._host.preview.mod_vmts
                         if self._stored(c) == edit_key), None) or self._host._card_key(material)
        return edit_key

    def open_vmt(self, material: str = '', lang: str = 'ru') -> Dict[str, Any]:
        """
        Отдаёт текст VMT для правки: сохранённую версию либо игровой оригинал

        Оригинал возвращается всегда отдельным полем - по нему работает
        «вернуть как в игре», и без него сброс вернул бы саму правку
        """
        from src.services.edited_vmt_service import EditedVMTService

        target = self.vmt_target(material)
        if isinstance(target, dict):
            return target
        weapon_key, edit_key = target
        mode = getattr(self._host, '_mode', '')
        from_mod = kind_of(mode).is_mod and not self._added_gold(weapon_key)
        self.adopt_legacy_vmt()

        paths = self._host.tf2_paths()
        tf2_root = '' if 'error' in paths else paths['root']

        original = None
        content = EditedVMTService.get_text(edit_key)
        if content is not None:
            original = EditedVMTService.read_original_backup(edit_key)
            if original is None and tf2_root:
                original = self._vmt_original(mode, weapon_key, tf2_root, edit_key, lang)
            return {'material': self._vmt_label(edit_key, material), 'content': content,
                    'original': original if original is not None else content,
                    'edited': True, 'mod': from_mod}

        if not tf2_root:
            return paths
        original = self._vmt_original(mode, weapon_key, tf2_root, edit_key, lang)
        if original is None:
            return {'error': f'Оригинальный VMT для «{edit_key}» не найден'}
        like = self._like_red(edit_key, mode, weapon_key, tf2_root, original, lang)
        return {'material': self._vmt_label(edit_key, material),
                'content': like or original, 'original': original, 'edited': False,
                'mod': from_mod,
                **({'like': 'weapon' if is_charm(edit_key) else 'red'} if like else {})}

    def _like_red(self, key: str, mode: str, weapon_key: str, tf2_root: str,
                  game: str, lang: str) -> Optional[str]:
        """Синий без своей правки берёт правку красного: её разница с игровым
        красным поверх игрового синего - тот же текст, что запишет сборка
        (texture_build/team_look), брелок - правку оружия. None - брать нечего"""
        from src.services.edited_vmt_service import EditedVMTService
        from src.services.part_materials import overlay_vmt

        red = self._leader(key)
        mine = red and EditedVMTService.get_text(red)
        if not mine:
            return None
        if is_charm(key):
            return self._host.charms.vmt_text(key, follow=True)
        red_game = (EditedVMTService.read_original_backup(red)
                    or self._vmt_original(mode, weapon_key, tf2_root, red, lang))
        return overlay_vmt(game, red_game, mine) if red_game else None

    def vmt_state(self, material: str = '', team: bool = True) -> Optional[Dict[str, Any]]:
        """{'edit': текст правки или None, 'game': игровой VMT} материала
        карточки - без побочных действий open_vmt. None - VMT у неё нет"""
        from src.services.edited_vmt_service import EditedVMTService

        target = self.vmt_target(material, team)
        if isinstance(target, dict):
            return None
        weapon_key, edit_key = target
        paths = self._host.tf2_paths()
        if 'error' in paths:
            return None
        game = (EditedVMTService.read_original_backup(edit_key)
                or self._vmt_original(getattr(self._host, '_mode', ''), weapon_key,
                                      paths['root'], edit_key, 'ru'))
        return {'edit': EditedVMTService.get_text(edit_key), 'game': game} if game else None

    def vmt_edited(self, materials: List[str]) -> List[str]:
        """Карточки, у которых в сборку уйдёт свой VMT: своя правка или, у синей
        без неё, правка красной"""
        from src.services.edited_vmt_service import EditedVMTService

        out = []
        for material in materials:
            target = self.vmt_target(material)
            if isinstance(target, dict):
                continue
            key = target[1]
            if EditedVMTService.get_text(key) or EditedVMTService.get_text(self._leader(key) or ''):
                out.append(material)
        return out

    def _vmt_original(self, mode: str, weapon_key: str, tf2_root: str,
                      edit_key: str, lang: str) -> Optional[str]:
        """
        С чего начинается правка VMT материала

        У части, ставшей своим материалом, в игре VMT нет: она начинается с
        игрового VMT исходного. Правку исходного, какой та была при создании,
        материал части получил копией (PartsEditor._fork_vmt), поздние правки
        исходного его не касаются (src/services/part_materials.py)
        """
        from src.services import vmt_source_service

        if kind_of(mode).is_mod:
            return self._mod_vmt_text(next(
                (rel for card, rel in self._host.preview.mod_vmts.items()
                 if self._stored(card).lower() == edit_key.lower()), weapon_key))
        if is_wear(edit_key):
            return self._host.arms.vmt_text(edit_key)
        if is_charm(edit_key):
            return self._host.charms.vmt_text(edit_key)
        edit_key = next((r for r, b in self._made_blue() if b.lower() == edit_key.lower()), edit_key)
        base = self._host.preview.textures.part_cards.get(edit_key)
        if base is not None:
            edit_key = self._host._card_key(base) or weapon_key
        if not tf2_root:
            return None
        return vmt_source_service.original_content(
            mode, weapon_key, tf2_root, edit_key, lang,
            own_model=self._host.preview.own_styles)

    def _mod_vmt_text(self, vmt_rel: str) -> Optional[str]:
        """VMT из архива показанного мода - оригинал для его редактора"""
        import vpk as vpklib
        gold = self._added_gold(vmt_rel)
        if gold:
            return (gold.get('game_vmt') or '').replace('\r\n', '\n') or None
        try:
            # Как у файлов игры, читаемых текстом: поле редактора CRLF не
            # держит, и материал числился бы изменённым сразу
            data = vpklib.open(self._host._vpk_mod_path)[vmt_rel].read()
            data = data.replace(b'\r\n', b'\n')
        except Exception as exc:                             # noqa: BLE001
            logger.warning(f'VMT мода не прочитан ({vmt_rel}): {exc}')
            return None
        try:
            return data.decode('utf-8')
        except UnicodeDecodeError:
            return data.decode('cp1251', errors='replace')

    def save_vmt(self, material: str = '', content: str = '', original: str = '',
                 lang: str = 'ru', autosave: bool = True, team: bool = True) -> Dict[str, Any]:
        """Сохраняет правку VMT в работу предмета. Сломанный синтаксис не
        сохраняется. `autosave` - сразу шагом работы (у правки во все
        материалы шаг один, на всю правку)"""
        from src.services import vmt_source_service
        from src.services.edited_vmt_service import EditedVMTService

        target = self.vmt_target(material, team)
        if isinstance(target, dict):
            return target
        _weapon_key, edit_key = target
        # Всё снято - правки нет. Синему со своей правкой красного такой текст
        # нужен: без него он снова взял бы правку красной
        if (original and content.replace('\r\n', '\n') == original.replace('\r\n', '\n')
                and not EditedVMTService.get_text(self._leader(edit_key) or '')):
            return {**self.reset_vmt(material, autosave, team), 'content': original}

        with self._host._lock:
            ok, error, saved = vmt_source_service.save_edit(
                edit_key, content, original or None, lang)
        if not ok:
            return {'error': error}
        if autosave:
            self._host._autosave()
        return {'material': self._vmt_label(edit_key, material), 'content': saved, 'edited': True}

    def save_vmt_all(self, material: str, content: str, before: str, original: str,
                     materials: List[str], bounds: Optional[dict] = None,
                     lang: str = 'ru') -> Dict[str, Any]:
        """Правка без шестерёнки: в этот материал и во все остальные

        Остальным уходит не текст, а разбор правки `before` -> `content`:
        эффекты собираются в каждом заново, ключи - без путей текстур
        (src/services/vmt_spread.py)
        """
        from src.services import vmt_spread
        from src.services.edited_vmt_service import EditedVMTService

        main = self.save_vmt(material, content, original, lang, autosave=False)
        if 'error' in main:
            return main
        plan = vmt_spread.plan(before, content, original, bounds)
        updated, skipped = [], []
        here = self.vmt_target(material)
        for other in dict.fromkeys(materials):
            target = self.vmt_target(other)
            if plan.empty or isinstance(target, dict) or target == here:
                continue
            # Брелок без своей правки берёт её у оружия сам
            if is_charm(other) and not EditedVMTService.get_text(other):
                continue
            cur = self.open_vmt(other, lang)
            if 'error' in cur:
                skipped.append({'material': other, 'reason': cur['error']})
                continue
            text, problems = vmt_spread.apply_plan(plan, cur['content'], cur['original'], bounds)
            if problems:
                skipped.append({'material': cur['material'], 'reason': '; '.join(problems)})
            if text == cur['content']:
                continue
            res = self.save_vmt(other, text, cur['original'], lang, autosave=False)
            if 'error' in res:
                skipped.append({'material': cur['material'], 'reason': res['error']})
            else:
                updated.append(res['material'])
        self._host._autosave()
        main['spread'] = {'updated': updated, 'skipped': skipped, 'notes': plan.notes}
        return main

    def reset_vmt_all(self, materials: List[str]) -> Dict[str, Any]:
        """«Как в игре» без шестерёнки: правки снимаются у всех материалов"""
        done = [self.reset_vmt(m, autosave=False) for m in dict.fromkeys(materials)]
        self._host._autosave()
        return {'reset': [d['material'] for d in done if 'error' not in d]}

    def reset_vmt(self, material: str = '', autosave: bool = True,
                  team: bool = True) -> Dict[str, Any]:
        """Снимает правку: материал вернётся к игровому оригиналу"""
        from src.services.edited_vmt_service import EditedVMTService

        target = self.vmt_target(material, team)
        if isinstance(target, dict):
            return target
        _weapon_key, edit_key = target
        with self._host._lock:
            EditedVMTService.delete_edited_vmt(edit_key)
        if autosave:
            self._host._autosave()
        return {'material': self._vmt_label(edit_key, material), 'edited': False}
