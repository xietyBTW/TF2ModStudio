"""
Блеск Killstreak на 3D-модели: какие меши, какой маской и чем красить

Что нарисует игра, считает sheen_look по тексту VMT карточки, кадры маски -
те же, что уйдут в мод (sheen_patterns.pictures), рисует js/viewer_sheen.js

Доступ - `session().sheen3d`
"""

from __future__ import annotations

import base64
import hashlib
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, Iterator, List, Optional, Tuple

import numpy as np

from src.shared.logging_config import get_logger

if TYPE_CHECKING:
    from src.app.session import AppSession

logger = get_logger(__name__)

#: Листы масок в папке: столько последних хранится
_KEEP = 24


def _packed(uv: np.ndarray) -> str:
    """float32 в base64: так места вершин уходят во вьювер"""
    return base64.b64encode(uv.astype('<f4').tobytes()).decode()


class SheenView:
    def __init__(self, host: "AppSession") -> None:
        self._host = host

    def scene(self, bought: str = '') -> Dict[str, Any]:
        """
        Блеск показанного оружия: {'looks': [...], 'stock': умеет ли оружие
        носить купленный блеск}. `bought` - id купленного (GAME_SHEENS), пусто -
        виден только свой блеск из VMT
        """
        from src.services import sheen_look

        bounds = self._bounds()
        if not bounds:
            return {'looks': [], 'stock': False}
        colour = self._bought(bought)
        t = self._host.preview.textures
        looks, stock = [], False
        for card, meshes in self._cards():
            text = self._host.materials.open_vmt(card).get('content') or ''
            stock = stock or 'animatedweaponsheen' in text.lower()
            try:
                look = sheen_look.look_of(text, bounds, colour, australium=t.australium_active,
                                          packed=self._in_mod)
                drawn = look and self._drawn(look, meshes)
            except Exception as exc:                       # noqa: BLE001 - VMT правят руками
                logger.warning(f'[sheen] блеск {card} не показан: {exc}', exc_info=True)
                continue
            if drawn:
                looks.append(drawn)
        return {'looks': looks, 'stock': stock}

    def stage(self) -> Dict[str, Any]:
        """
        Место плитки конструктора на показанном оружии: {'uv', 'level', 'gain',
        'side' - оружие сбоку картинкой}, кадры страница подставляет сама. Без
        оружия - пусто

        У оружия, длинного по Z, маска в моде повёрнута
        (sheen_patterns.along_height), а плитка нет: место здесь - по плитке
        """
        from src.services import sheen_look

        bounds = self._bounds()
        meshes = [m for _card, names in self._cards() for m in names] if bounds else []
        if not meshes:
            return {}
        stencil = bounds['stencil']
        places = {name: self._tile(uv, stencil) for name, uv in self._places(meshes, stencil).items()}
        return {'uv': {name: _packed(uv) for name, uv in places.items()}, 'side': self._side(places, stencil),
                'level': sheen_look.FLAT_LEVEL, 'gain': sheen_look.ENV_SCALE}

    @staticmethod
    def _tile(uv: np.ndarray, stencil: Dict[str, Any]) -> np.ndarray:
        """Место в маске мода - местом на плитке (обратно sheen_patterns.along_height)"""
        return np.stack([1 - uv[:, 1], uv[:, 0]], axis=1) if stencil['rotate'] else uv

    def _side(self, places: Dict[str, np.ndarray], stencil: Dict[str, Any]) -> str:
        """Оружие сбоку под плиткой, пусто - не нарисовалось"""
        from src.services import sheen_look, sheen_shape

        shape = self._points()
        high = stencil['scale_y'] / stencil['scale_x'] if stencil['rotate'] else 1.0
        solid = [np.column_stack([uv, sheen_look.depth(shape[name], stencil) * high])
                 for name, uv in places.items()]
        if not solid:
            return ''
        key = hashlib.sha1(b''.join(s.astype('<f4').tobytes() for s in solid)).hexdigest()[:16]
        out = Path(tempfile.gettempdir()) / 'tf2sg_sheen_3d' / 'side' / f'{key}.png'
        try:
            return str(out) if out.is_file() else sheen_shape.side_view(solid, stencil['aspect'], out)
        except (OSError, ValueError) as exc:
            logger.warning(f'[sheen] оружие сбоку не нарисовано: {exc}')
            return ''

    def _bounds(self) -> Optional[dict]:
        try:
            return self._host.sheen.sheen_mask_params()
        except Exception as exc:                           # noqa: BLE001 - чужой MDL
            logger.warning(f'[sheen] размеры модели не прочитаны: {exc}')
            return None

    def _cards(self) -> Iterator[Tuple[str, List[str]]]:
        """(карточка, её меши в сцене) без гирлянды и одежды на руках"""
        from src.domain.preview.side_cards import is_garland, is_wear
        from src.domain.preview.texture_state import SINGLE_TEX_KEY

        p, t = self._host.preview, self._host.preview.textures
        shape = set(self._points())
        # Золото висит на главном меше вместо главной карточки
        for card in dict.fromkeys([*t.material_names, *t.part_cards]):
            if is_garland(card) or is_wear(card) or t.is_variant_material(card):
                continue
            meshes = p.scene_names(card)
            # Служебный ключ одноматериальной модели - «все меши предмета»
            if SINGLE_TEX_KEY in meshes:
                meshes = sorted(shape)
            yield card, meshes

    def _bought(self, name: str) -> Optional[tuple]:
        from src.services.sheen_presets import GAME_SHEENS
        from src.shared.constants import Team

        for key, _label, red, blue in GAME_SHEENS:
            if key == name:
                blu = self._host.preview.textures.active_team == Team.BLU
                hexc = (blue if blu else '') or red
                return tuple(int(hexc[i:i + 2], 16) / 255 for i in (1, 3, 5))
        return None

    def _drawn(self, look: Dict[str, Any], meshes: List[str]) -> Optional[Dict[str, Any]]:
        """Блеск с файлами: лист кадров, грани кубмапы и место маски на мешах"""
        from src.services import cubemap_strip, sheen_look

        sheet = self._sheet(look['mask'], look['drawn'])
        uv = {name: _packed(at) for name, at in self._places(meshes, look['layout']).items()}
        if not sheet or not uv:
            return None
        cube = cubemap_strip.strip(look['cube'], self._vpks()) if look['cube'] else ''
        return {**{k: look[k] for k in ('gain', 'tint', 'rainbow', 'pause', 'own')},
                'meshes': meshes, 'sheet': sheet, 'cube': cube, 'level': sheen_look.FLAT_LEVEL, 'uv': uv}

    def _places(self, meshes: List[str], layout: Dict[str, Any]) -> Dict[str, np.ndarray]:
        """{меш: место его вершин в маске}. Куски частей вьювер режет сам, у
        них номера исходного меша"""
        from src.services import sheen_look

        shape = self._points()
        wanted = {name: name for name in meshes if name in shape}
        for base, entries in self._host.preview.part_materials.items():
            if base in shape and any(e['name'] in meshes for e in entries):
                wanted[base] = base
        return {name: sheen_look.mask_uv(shape[name], layout) for name in wanted}

    def _points(self) -> Dict[str, Any]:
        """{меш: его исходные точки} без призрака оригинала: в игре его нет"""
        from src.domain.preview.obj_bounds import GHOST_PREFIX
        from src.services import sheen_shape

        p = self._host.preview
        shape = sheen_shape.points(self._host._obj_path or '',
                                   p.custom_fit if p.custom_source_path else None)
        return {name: pos for name, pos in shape.items() if not name.startswith(GHOST_PREFIX)}

    def _vpks(self) -> List[str]:
        paths = self._host.tf2_paths()
        return [] if 'error' in paths else [paths['textures_vpk'], paths['misc_vpk']]

    def _mod(self) -> str:
        return (self._host._vpk_mod_path or '') if self._host.preview.custom_vpk_mode else ''

    def _in_mod(self, texture: str) -> bool:
        from src.services.game_vpk_reader import GameVpkReader

        mod = self._mod()
        if not mod:
            return False
        with GameVpkReader([mod]) as reader:
            return bool(reader.find_vtf_for_basetexture(texture))

    def _sheet(self, mask: str, drawn: bool) -> Optional[Dict[str, Any]]:
        """Лист кадров маски: узор приложения рисуется (`drawn`), прочее - из
        мода или игры. Готовые листы живут во временной папке"""
        import json

        from src.services import sheen_builder, sheen_game_mask, sheen_library, sheen_patterns

        own = drawn and sheen_patterns.parse_custom(mask)
        mod = self._mod()
        stamp = [sheen_builder.RENDER_VERSION, mask, mod, Path(mod).stat().st_mtime if mod else 0,
                 sheen_library.content_hash(own[0]) if own else '']
        key = hashlib.sha1(json.dumps(stamp).encode()).hexdigest()[:16]
        folder = Path(tempfile.gettempdir()) / 'tf2sg_sheen_3d'
        note, png = folder / f'{key}.json', folder / f'{key}.png'
        if note.is_file() and png.is_file():
            return {**json.loads(note.read_text('utf-8')), 'image': str(png)}
        if drawn:
            frames = sheen_patterns.pictures(mask)
        else:
            data = self._texture(mask, mod)
            frames = sheen_game_mask.frames(data) if data else []
        if len(frames) < 2:
            return None
        sheet = sheen_builder.write_sheet(frames, len(frames), png)
        note.write_text(json.dumps(sheet), 'utf-8')
        for old in sorted(folder.glob('*.png'), key=lambda f: f.stat().st_mtime, reverse=True)[_KEEP:]:
            old.unlink(missing_ok=True)
            old.with_suffix('.json').unlink(missing_ok=True)
        return sheet

    def _texture(self, name: str, mod: str) -> Optional[bytes]:
        from src.services.game_vpk_reader import GameVpkReader

        with GameVpkReader([mod, *self._vpks()] if mod else self._vpks()) as reader:
            return reader.find_vtf_for_basetexture(name)
