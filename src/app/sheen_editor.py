"""
Блеск Killstreak на показанном оружии: где на модели лежит маска и превью
конструктора узора (src/services/sheen_builder.py) в пропорции оружия

От сеанса нужны показанное оружие, его модель, мод из VPK и пути к игре

Доступ - `session().sheen`; `api.py` зовёт его методы напрямую
"""

from __future__ import annotations

import hashlib
import itertools
import json
import os
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from src.shared.logging_config import get_logger

if TYPE_CHECKING:
    from src.app.session import AppSession

logger = get_logger(__name__)

#: Больше картинок одним вызовом страница не просит
_MAX_THUMBS = 24


class SheenEditor:
    """Маска блеска показанного оружия и превью своих узоров"""

    def __init__(self, host: "AppSession") -> None:
        self._host = host
        #: Номера превью конструктора и последний выданный: старый расчёт по
        #: нему видит, что узор уже другой, и бросает работу. next() у count
        #: атомарен, а `+= 1` из двух потоков сервера мог выдать один номер
        self._preview_numbers = itertools.count(1)
        self._preview_seq = 0
        self._game: Optional[Dict[str, Any]] = None

    def sheen_mask_params(self) -> Optional[Dict[str, Any]]:
        """Положение полосы блеска для показанного оружия - из заголовка его
        MDL в игре (vmt_effects.sheen_mask_params). None - не оружие или нет
        игры. Своя геометрия: берётся стоковая модель, полоса может лечь
        чуть иначе"""
        from src.services import vmt_effects
        from src.services.game_vpk_reader import GameVpkReader

        if not self._host._shown_weapon():
            return None
        # Мод из VPK со своей моделью: полоса - по ней. У куная из мода
        # модель на 2.5 единицы длиннее стоковой, и низ выпадал из маски
        p = self._host.preview
        if p.custom_vpk_mode and p.custom_vpk_own_model and self._host._vpk_mod_path:
            data = self._mod_mdl(self._host._shown_weapon())
            if data:
                return vmt_effects.sheen_mask_params(data)
        paths = self._host.tf2_paths()
        if 'error' in paths:
            return None
        from src.services.paintkit_worker import _find_mdl

        reader = GameVpkReader([paths['misc_vpk']])
        try:
            # Не у всех оружий модель лежит в c_models/<ключ>/: тогда по имени
            data = _find_mdl(reader, self._host._shown_mdl())
        finally:
            reader.close()
        return vmt_effects.sheen_mask_params(data) if data else None

    def _mod_mdl(self, weapon_key: str) -> Optional[bytes]:
        """MDL оружия из архива показанного мода (имя = ключ оружия;
        гирлянда того же мода - отдельный файл и сюда не попадает)"""
        import vpk as vpklib
        try:
            pak = vpklib.open(self._host._vpk_mod_path)
            for name in pak:
                if (name.lower().endswith('.mdl')
                        and os.path.basename(name)[:-4].lower() == weapon_key.lower()):
                    return pak[name].read()
        except Exception as exc:                             # noqa: BLE001
            logger.warning(f'MDL мода не прочитан: {exc}')
        return None

    def _sheen_aspect(self) -> tuple:
        """(пропорция показанного оружия, оружие ли это) - как в имени маски"""
        from src.services import sheen_builder
        try:
            bounds = self.sheen_mask_params()
        except Exception:                                  # noqa: BLE001
            bounds = None
        aspect = (bounds['stencil']['aspect'] if bounds and bounds.get('stencil')
                  else sheen_builder.DEFAULT_ASPECT)
        return round(min(12.0, max(0.5, aspect)), 1), bool(bounds)

    def sheen_preset_thumbs(self) -> Dict[str, Any]:
        from src.services import sheen_presets

        thumbs = {key: self._thumb(p['spec']) for key, p in sheen_presets.PRESETS.items()}
        game = self._game_sheet()
        if game:
            thumbs['game'] = game['thumb']
        return {'thumbs': thumbs}

    def sheen_spec_thumbs(self, specs: List[Dict[str, Any]], moving: bool = False) -> Dict[str, Any]:
        """Картинки присланных узоров по порядку, пусто - не нарисовалась"""
        out = []
        for spec in specs[:_MAX_THUMBS]:
            try:
                out.append(self._thumb(spec, moving=moving))
            except Exception as exc:                       # noqa: BLE001 - картинку слоя могли удалить
                logger.warning(f'[sheen] вариант не нарисован: {exc}')
                out.append('')
        return {'thumbs': out}

    def _thumb(self, spec: Dict[str, Any], stamp: str = '', moving: bool = False) -> str:
        """Карточка узора из временной папки. Имя - по содержимому, поэтому
        правка узора или отрисовки старую картинку не покажет

        Пропорция одна на всех: плитка у любого оружия того же размера, и
        картинка под длинный ствол в ней сплющилась бы"""
        from src.services import sheen_builder

        # Черновое качество: плитка меньше маски
        clean = {**sheen_builder.clean_spec(spec), 'quality': 'low'}
        # Надпись «слева» на плоской картинке читалась бы задом наперёд
        clean['layers'] = [{**x, 'side': 'right'} if 'side' in x else x for x in clean['layers']]
        raw = json.dumps([sheen_builder.RENDER_VERSION, clean, stamp], sort_keys=True)
        out = (Path(tempfile.gettempdir()) / 'tf2sg_sheen_thumbs'
               / f"{hashlib.sha1(raw.encode()).hexdigest()[:16]}{'.webp' if moving else '.png'}")
        return str(out) if out.exists() else sheen_builder.thumbnail(clean, sheen_builder.DEFAULT_ASPECT, out)

    def sheen_pattern_export(self, spec: Dict[str, Any], name: str, length: float,
                             kind: str) -> Dict[str, Any]:
        """Узор в папку экспорта файлом для обмена или гифкой: {'path'}"""
        from src.services import sheen_patterns, sheen_share
        from src.shared.paths import export_dir

        suffix = '.gif' if kind == 'gif' else sheen_share.SUFFIX
        out = sheen_share.free_path(export_dir(), sheen_share.file_name(name, suffix))
        try:
            out.parent.mkdir(parents=True, exist_ok=True)
            if kind == 'gif':
                aspect, _weapon = self._sheen_aspect()
                sheen_share.save_gif(spec, sheen_patterns.frames_for(float(length or 2.5)), aspect, out)
            else:
                out.write_text(sheen_share.pack(spec, name, length), 'ascii')
        except (OSError, ValueError) as exc:
            return {'error': f'Узор не сохранился: {exc}'}
        return {'path': str(out)}

    def weapon_colours(self) -> Dict[str, Any]:
        """Главные цвета текстуры показанного оружия, частые первыми"""
        from PIL import Image

        shown = [p for p in self._host.preview.visible_textures().values() if p and os.path.isfile(p)]
        if not shown:
            return {'colours': []}
        with Image.open(shown[0]) as img:
            small = img.convert('RGB').resize((64, 64), Image.BILINEAR)
        table = small.quantize(8, Image.Quantize.MEDIANCUT)
        palette = table.getpalette()
        ranked = sorted(table.getcolors(), reverse=True)
        return {'colours': ['#%02x%02x%02x' % tuple(palette[i * 3:i * 3 + 3]) for _n, i in ranked]}

    def _game_sheet(self) -> Optional[Dict[str, Any]]:
        """Кадры игрового узора из VPK игры, None - игры нет"""
        from src.services import sheen_game_mask
        from src.services.game_vpk_reader import GameVpkReader

        if self._game and os.path.isfile(self._game['image']) and os.path.isfile(self._game['thumb']):
            return self._game
        paths = self._host.tf2_paths()
        if 'error' in paths:
            return None
        with GameVpkReader([paths['textures_vpk'], paths['misc_vpk']]) as reader:
            found = reader.find_texture(sheen_game_mask.TEXTURE)
        self._game = found and sheen_game_mask.sheet(
            found.data, Path(tempfile.gettempdir()) / 'tf2sg_sheen_game')
        return self._game

    def sheen_pattern_thumbs(self) -> Dict[str, Any]:
        """Картинки узоров для формы эффекта: {значение «Узора»: png}"""
        from src.services import sheen_library

        ready = self.sheen_preset_thumbs()
        thumbs = {k if k == 'game' else sheen_library.preset_id(k): v
                  for k, v in ready['thumbs'].items()}
        for p in sheen_library.list_patterns():
            data = sheen_library.load(p['id'])
            if data:
                # Картинки слоёв в самом узоре - только имена файлов
                thumbs[p['id']] = self._thumb(data['spec'], sheen_library.content_hash(p['id']))
        return {'thumbs': thumbs}

    def sheen_effect_preview(self, pattern: str, length: float) -> Dict[str, Any]:
        """Кадры узора, выбранного в форме эффекта: игрового, готового или своего"""
        from src.services import sheen_library

        if sheen_library.is_pattern(pattern):
            data = sheen_library.load(pattern)
            if data is None:
                return {'error': 'Узор не найден'}
            own = bool(sheen_library.ID_RE.match(pattern))
            return self.sheen_pattern_preview(data['spec'], data['length'] if own else length)
        # Номер новый и здесь: ещё идущий расчёт прошлого узора уже не нужен
        self._preview_seq = next(self._preview_numbers)
        game = self._game_sheet()
        if not game:
            return {'error': 'Кадры игрового блеска не прочитались'}
        aspect, weapon = self._sheen_aspect()
        return {**game, 'tint': [1, 1, 1], 'aspect': aspect, 'weapon': weapon}

    def sheen_pattern_preview(self, spec: Dict[str, Any], length: float,
                              full: Optional[Dict[str, Any]] = None, aspect: float = 0) -> Dict[str, Any]:
        """Кадры узора из конструктора картинкой-сеткой - в пропорции
        показанного оружия (как ляжет в игре), иначе обычного ствола.
        `aspect` - примерить на оружие другой пропорции

        Новый вызов прерывает предыдущий ({'cancelled': True}): страница
        шлёт правку, не дожидаясь прошлого расчёта, и тяжёлый узор (высокое
        качество, 8 с прохода) не держит её секундами на устаревших кадрах"""
        from src.services import sheen_builder, sheen_game_mask, sheen_patterns

        if (any(x.get('type') == 'game' for x in (spec or {}).get('layers') or [])
                and sheen_game_mask.film() is None):
            return {'error': 'Кадры игрового блеска не прочитались'}
        aspect, weapon = ((min(12.0, max(0.5, float(aspect))), True) if aspect
                          else self._sheen_aspect())      # как в имени маски
        mine = self._preview_seq = next(self._preview_numbers)
        # Черновики идут на каждое движение ползунка: в общей папке они
        # вытеснили бы кадры в качестве узора, и отмена считала бы их заново
        folder = Path(tempfile.gettempdir()) / 'tf2sg_sheen'
        if (spec or {}).get('quality') == 'low':
            folder = folder / 'draft'
        try:
            res = sheen_builder.preview(
                spec, sheen_patterns.frames_for(float(length or 2.5)), aspect, folder,
                cancelled=lambda: self._preview_seq != mine, gamut_spec=full)
        except sheen_builder.Cancelled:
            return {'cancelled': True}
        return {**res, 'aspect': aspect, 'weapon': weapon}
