"""
Рельеф (Normal Map): каким карточкам и из какой картинки

Одно правило на превью и сборку. Раньше его было два: превью показывало рельеф
на первой карточке, а мод нёс его на материале, что покрывает модель, и у
праздничного оружия рельефными выходили лампочки
"""

from __future__ import annotations

import contextlib
import hashlib
import os
from typing import TYPE_CHECKING, Any, Dict, Iterator, List, Optional, Tuple

if TYPE_CHECKING:
    from src.app.session import AppSession

#: Картинки красной и синей стороны
Sides = Tuple[Optional[str], Optional[str]]

#: Больше в превью не разглядеть, а ползунок силы ждать нельзя
_PREVIEW_SIDE = 1024


class ReliefEditor:
    def __init__(self, host: "AppSession") -> None:
        self._host = host
        self._shown: List[str] = []             # картинки, что сейчас в превью
        self._stock: Dict[str, Any] = {}        # текст VMT -> родная нормаль

    def plan(self, common: Optional[Dict[str, Any]],
             extra: Optional[Dict[str, str]] = None) -> Dict[str, Sides]:
        """
        {карточка: (картинка красной, картинка синей)} для сборки, None -
        сторона остаётся без рельефа

        ``common`` - общие настройки, ``extra`` - картинки материалов без своей
        карточки (золото), у них и у строк стилей рельеф свой
        """
        from src.domain.preview import variant_card
        from src.shared.constants import Team

        t = self._host.preview.textures
        out: Dict[str, Sides] = {}
        for key, card, _options, stock in self._cards(common):
            red, blue = (t.game_base(card, team) if stock else self._own(card, 0, team)
                         for team in (Team.RED, Team.BLU))
            if red or blue:
                out[key] = (red, blue)
        if (common or {}).get('normal'):
            # Синее золото «сделать командным» едет игровой картинкой: рельеф
            # был бы только у синих
            games = {variant_card.game(t, team) for team in (Team.RED, Team.BLU)}
            for name, image in {**self._style_rows(), **(extra or {})}.items():
                if name not in out and image not in games and os.path.isfile(image or ''):
                    out[name] = (image, None)
        return out

    def _cards(self, common: Optional[Dict[str, Any]], screen: Optional[Dict[str, Any]] = None,
               editing: Optional[str] = None) -> Iterator[Tuple[str, str, Dict[str, Any], bool]]:
        """
        (ключ настроек, карточка, настройки, строить ли из игровой текстуры)
        у карточек, которым положен рельеф

        Его получают карточки со своей картинкой и те, кому его включили
        шестерёнкой. Своих картинок нет ни у одной - все: рельеф строят и по
        игровой текстуре. ``screen`` - настройки карточки ``editing``, которую
        правят прямо сейчас
        """
        from src.data.weapon_quirks import WEAPON_EXTRA_TEXTURES
        from src.domain.preview.side_cards import is_garland
        from src.domain.preview.texture_state import SINGLE_TEX_KEY

        p = self._host.preview
        t = p.textures
        now = None if editing is None else self._host._card_key(editing)
        # Экраны часов рисует интерфейс, света на них нет
        flat = {ex['name'] for ex in WEAPON_EXTRA_TEXTURES.get(p.weapon_key, ())}
        cards = [c for c in dict.fromkeys([*t.material_names, *p.misc_materials, *t.part_cards, *p.decor_cards])
                 if not (is_garland(c) or t.is_variant_material(c) or c in flat)]
        slots = [*t.textures.values(), *t.skin_overrides.values()]
        mine = {c for c in cards if any(os.path.isfile(slot.get(c) or '') for slot in slots)}
        for card in cards:
            key = '' if card == SINGLE_TEX_KEY else card
            own = (p.texture_overrides.get(key) or {}).get('options')
            options = (screen if key == now else common if own is None else own) or {}
            asked = key == now or own is not None
            # Мод из VPK строит рельеф только заменённым текстурам
            stock = card not in mine and (asked or not mine) and not p.custom_vpk_mode
            if options.get('normal') and (card in mine or stock) and self._lit(card):
                yield key, card, options, stock

    def _own(self, card: str, row: int, team: str) -> Optional[str]:
        """
        Своя картинка стороны, у «Как красная» - красная

        Сторона, оставленная игровой, рельефа не получает: рисунок другой
        команды выступал бы на ней
        """
        from src.shared.constants import Team

        t = self._host.preview.textures
        own = t.own_at(card, row, team)
        if not own and t.inherited(card, row, team):
            own = t.own_at(card, t.red_row(row), Team.RED)
        # Игровой стиль своей геометрии мимо развёртки: там картинка базы
        return own or (self._own(card, 0, team) if row and t.custom_geometry() else None)

    def _style_rows(self) -> Dict[str, str]:
        """{материал строки стиля: его своя картинка}"""
        t = self._host.preview.textures
        out = {}
        for name in {name for row in t.table.rows for name in row}:
            slot = t.build_slot(name)
            image = self._own(*slot) if slot and slot[1] else None
            if image:
                out[name] = image
        return out

    def _lit(self, card: str) -> bool:
        """Освещён ли материал: рельеф читает только VertexLitGeneric"""
        from src.services import vmt_parse

        text = self._host.materials.open_vmt(card).get('content')
        return text is None or vmt_parse.parse(text).shader.lower() == 'vertexlitgeneric'

    def preview(self, screen: Optional[Dict[str, Any]] = None,
                common: Optional[Dict[str, Any]] = None,
                editing: Optional[str] = None) -> Dict[str, Any]:
        """
        Карты нормалей для 3D-превью - те же, что соберутся в мод

        ``stock`` - есть ли хоть у одного материала родная нормаль игры: только
        тогда странице есть что предлагать галкой «Заменить родной рельеф»
        """
        common = screen if common is None else common
        from src.domain.preview.texture_state import SINGLE_TEX_KEY

        p = self._host.preview
        t = p.textures
        row, team = t.style_row, t.active_team
        maps, stocked = [], False
        for key, card, options, from_game in self._cards(common, screen, editing):
            src = self._own(card, row, team)
            if from_game and not row:
                src = t.game_base(card, team)
            if not (src and os.path.isfile(src)):
                continue
            stock = self._stock_normal(key)
            stocked = stocked or stock is not None
            png = self._png(src, options, stock)
            # Служебный ключ одноматериальной модели - «все меши предмета»
            maps += [{'png': png, 'material': '' if mesh == SINGLE_TEX_KEY else mesh}
                     for mesh in p.scene_names(card)]
        # Прошлые картинки не нужны: ползунок иначе оставлял по файлу в
        # 2-3 МБ на каждое положение
        fresh = [m['png'] for m in maps]
        for old in set(self._shown) - set(fresh):
            with contextlib.suppress(OSError):
                os.remove(old)
        self._shown = fresh
        return {'maps': maps, 'stock': stocked}

    def _png(self, src: str, options: Optional[Dict[str, Any]], stock) -> str:
        import numpy as np
        from PIL import Image

        from src.services import normal_map

        settings = normal_map.NormalSettings.from_options(options)
        stamp = repr((src, os.path.getmtime(src), settings, stock is not None))
        out = os.path.join(self._host._work_dir(), 'normal_prev_'
                           + hashlib.sha1(stamp.encode('utf-8')).hexdigest()[:12] + '.png')
        if not os.path.isfile(out):
            with Image.open(src) as img:
                img = img.convert('RGB')          # у гифки - первый кадр
                if max(img.size) > _PREVIEW_SIDE:
                    img.thumbnail((_PREVIEW_SIDE, _PREVIEW_SIDE), Image.LANCZOS)
                rgb = np.asarray(img)
            Image.fromarray(normal_map.make(rgb, settings, stock), 'RGBA').save(out)
        return out

    def _stock_normal(self, key: str):
        """Родная нормаль материала (RGBA) или None"""
        from src.services import normal_map

        host = self._host
        # У своей геометрии развёртка другая: родная нормаль легла бы мимо
        if host.preview.custom_smd_path or host._main_model():
            return None
        text = host.materials.open_vmt(key).get('content')
        paths = host.tf2_paths()
        if text is None or 'error' in paths:
            return None
        if text not in self._stock:
            if len(self._stock) > 15:             # больше карточек у предмета нет
                self._stock.clear()
            self._stock[text] = normal_map.stock_normal(
                text, [paths['textures_vpk'], paths['misc_vpk']])
        return self._stock[text]
