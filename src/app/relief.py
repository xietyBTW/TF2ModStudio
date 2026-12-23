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
from typing import TYPE_CHECKING, Any, Dict, List, Optional

if TYPE_CHECKING:
    from src.app.session import AppSession

#: Больше в превью не разглядеть, а ползунок силы ждать нельзя
_PREVIEW_SIDE = 1024


class ReliefEditor:
    def __init__(self, host: "AppSession") -> None:
        self._host = host
        self._shown: List[str] = []             # картинки, что сейчас в превью
        self._stock: Dict[str, Any] = {}        # текст VMT -> родная нормаль

    def plan(self, common: Optional[Dict[str, Any]], screen: Optional[Dict[str, Any]] = None,
             editing: Optional[str] = None) -> Dict[str, str]:
        """
        {карточка: картинка, из которой строить}

        Рельеф получают карточки со своей картинкой и те, кому его включили
        шестерёнкой. Своих картинок нет ни у одной - все: рельеф строят и по
        игровой текстуре. ``common`` - общие настройки сборки, ``screen`` -
        настройки карточки ``editing``, которую правят прямо сейчас
        """
        from src.data.weapon_quirks import WEAPON_EXTRA_TEXTURES
        from src.domain.preview.texture_state import SINGLE_TEX_KEY, is_decor
        from src.shared.constants import Team

        p = self._host.preview
        t = p.textures
        now = None if editing is None else self._host._card_key(editing)
        # Экраны часов рисует интерфейс, света на них нет
        flat = {ex['name'] for ex in WEAPON_EXTRA_TEXTURES.get(p.weapon_key, ())}
        found, painted = [], False
        for card in dict.fromkeys([*t.material_names, *p.misc_materials, *t.part_cards]):
            if is_decor(card) or t.is_variant_material(card) or card in flat:
                continue
            key = '' if card == SINGLE_TEX_KEY else card
            red, blue = (t.textures.get(team, {}).get(card) for team in (Team.RED, Team.BLU))
            mine = any(path and os.path.isfile(path) for path in (red, blue))
            painted = painted or mine
            own = (p.texture_overrides.get(key) or {}).get('options')
            options = screen if key == now else common if own is None else own
            if (options or {}).get('normal'):
                found.append((key, card, red, mine, key == now or own is not None))
        out = {}
        for key, card, red, mine, asked in found:
            # Мод из VPK строит рельеф только заменённым текстурам
            if not (mine or not p.custom_vpk_mode and (asked or not painted)):
                continue
            # Из красной: синяя в сборке получает ту же нормаль
            src = red if red and os.path.isfile(red) else t.game_base(card, Team.RED)
            if src and os.path.isfile(src) and self._lit(card):
                out[key] = src
        return out

    def for_build(self, common: Optional[Dict[str, Any]], extra: Dict[str, str]) -> Dict[str, str]:
        """План сборки: к карточкам - материалы без своей карточки (золото,
        строки стилей). У них своя картинка, а настройки только общие"""
        from src.shared.team_names import is_blue

        out = self.plan(common)
        if (common or {}).get('normal'):
            p = self._host.preview
            cards = {c.lower() for c in (*p.textures.material_names, *p.misc_materials,
                                         *p.textures.part_cards)}
            out.update({name: image for name, image in extra.items()
                        if name.lower() not in cards and not is_blue(name)
                        and os.path.isfile(image or '')})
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
        now = None if editing is None else self._host._card_key(editing)
        maps, stocked = [], False
        for key, src in self.plan(common, screen, editing).items():
            own = (self._host.preview.texture_overrides.get(key) or {}).get('options')
            options = screen if key == now else common if own is None else own
            stock = self._stock_normal(key)
            stocked = stocked or stock is not None
            # Меш назван по материалу OBJ (у одноматериальной модели карточка -
            # служебный ключ): по этому имени вьювер и кладёт нормаль, не
            # задевая руки и тело в сценах
            card = key or self._host.preview.textures.stable_main() or ''
            found = self._host.parts._parts_model(card)
            maps.append({'png': self._png(src, options, stock),
                         'material': found[1] if isinstance(found, tuple) else card})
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
