"""Брелки на оружии: правка списка в работе и показ во вьювере

Брелки лежат в `preview.charms` словарями (charms.model.Charm). Каждая правка
пересобирает Rig в фоне и шлёт вьюверу событие `charms_scene`: тот же Rig
вшивает сборка, поэтому в кадре висит ровно то, что будет в игре
"""

from __future__ import annotations

import threading
from typing import Any, Dict, Optional, Sequence

from src.shared.logging_config import get_logger

logger = get_logger(__name__)


class CharmsEditor:
    def __init__(self, host) -> None:
        self._host = host
        self._seq = 0

    def charms(self) -> Dict[str, Any]:
        return {'charms': self._items()}

    def _items(self):
        """Брелки работы, приведённые к виду Charm: номер в списке панели
        обязан совпадать с номером брелка в Rig (tf2sg_charm<номер>)"""
        from src.services.charms.model import load_all

        items = [c.to_dict() for c in load_all(self._host.preview.charms)]
        self._host.preview.charms[:] = items
        return [dict(c) for c in items]

    def add(self, anchor: Sequence[float], fields: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        from src.services.charms import model, recent

        charm = model.from_dict({**(fields or {}), 'anchor': list(anchor or ())})
        if charm is None:
            return {'error': 'Точка брелка не задана'}
        self._host.preview.charms.append(charm.to_dict())
        recent.remember(charm.to_dict())
        return self._changed()

    def update(self, index: int, fields: Dict[str, Any]) -> Dict[str, Any]:
        from src.services.charms import model, recent

        items = self._host.preview.charms
        if not 0 <= index < len(items):
            return {'error': 'Такого брелка нет'}
        charm = model.from_dict({**items[index], **(fields or {})})
        if charm is None:
            return {'error': 'Точка брелка не задана'}
        items[index] = charm.to_dict()
        if 'model' in (fields or {}):
            recent.remember(items[index])
        return self._changed()

    def remove(self, index: int) -> Dict[str, Any]:
        items = self._host.preview.charms
        if 0 <= index < len(items):
            items.pop(index)
        return self._changed()

    def preview(self, index: int, fields: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Сцена с ручкой в новом положении, пока ползунок ещё тянут. Ничего не
        записывает: правка и шаг отмены - когда его отпустят"""
        from src.services.charms import model

        items = self._items()
        body, key, paths = self._body(), self._host.preview.weapon_key, self._host.tf2_paths()
        if not 0 <= index < len(items) or not body or not key or paths.get('error'):
            return {'scene': {}}
        items[index] = {**items[index], **(fields or {})}
        try:
            return {'scene': self._scene(body, key, model.load_all(items), paths)}
        except Exception:  # noqa: BLE001 - отпустят ползунок, и брелок соберётся обычной правкой
            logger.exception("[брелки] живая правка не собрана")
            return {'scene': {}}

    def set_texture(self, index: int, material: str, path: str = '') -> Dict[str, Any]:
        """Своя картинка на материал подвески-модели, пусто - вернуть родную"""
        items = self._items()
        if not 0 <= index < len(items):
            return {'error': 'Такого брелка нет'}
        textures = dict(items[index]['textures'])
        textures.pop(material, None)
        if path:
            png = self._png(path)
            if not png:
                return {'error': 'Картинка не прочитана'}
            textures[material] = png
        return self.update(index, {'textures': textures})

    @staticmethod
    def _png(path: str) -> str:
        """Картинка в PNG рядом с загрузками страницы: TGA и VTF браузер не
        покажет. Работа копирует её к себе"""
        import hashlib
        import tempfile
        from pathlib import Path

        from PIL import Image

        from src.services.vtf_preview_service import vtf_bytes_to_png

        try:
            raw = Path(path).read_bytes()
        except OSError:
            return ''
        out = (Path(tempfile.gettempdir()) / 'tf2sg_uploads'
               / f'charm_{hashlib.sha1(raw).hexdigest()[:12]}.png')
        out.parent.mkdir(parents=True, exist_ok=True)
        if path.lower().endswith('.vtf'):
            return vtf_bytes_to_png(raw, str(out)) or ''
        try:
            with Image.open(path) as img:
                img.convert('RGBA').save(out)
        except (OSError, ValueError) as e:
            logger.warning(f"[брелки] картинка {path}: {e}")
            return ''
        return str(out)

    def forget(self) -> None:
        """Предмет сменился: брелки прошлого из кадра долой"""
        self._seq += 1
        self._host._put('charms_scene', scene={}, charms=[])

    def refresh(self) -> None:
        """Пересобирает Rig брелков в фоне и шлёт его вьюверу"""
        self._seq += 1
        seq = self._seq
        charms = self._items()
        body = self._body()
        key = self._host.preview.weapon_key
        paths = self._host.tf2_paths()
        if not charms or not body or not key or paths.get('error'):
            self._host._put('charms_scene', scene={}, charms=charms)
            return
        threading.Thread(target=self._build, args=(seq, body, key, charms, paths),
                         daemon=True, name='charms-scene').start()

    def ghost(self, fields: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Брелок с этими ручками в начале модели - призрак, который вьювер
        водит за курсором, пока выбирают точку"""
        from src.services.charms import model

        body, key, paths = self._body(), self._host.preview.weapon_key, self._host.tf2_paths()
        charm = model.from_dict({**(fields or {}), 'anchor': [0.0, 0.0, 0.0], 'visible': True})
        if not body or not key or paths.get('error') or charm is None:
            return {'scene': {}}
        error = self._pendant_error(charm, paths)
        if error:
            return {'scene': {}, 'error': error}
        try:
            return {'scene': self._scene(body, key, [charm], paths)}
        except Exception:  # noqa: BLE001 - без призрака точку всё равно можно поставить
            logger.exception("[брелки] призрак не собран")
            return {'scene': {}}

    @staticmethod
    def _pendant_error(charm, paths) -> str:
        """Почему модель подвески не читается - сказать сразу при выборе,
        а не молча повесить кубик"""
        from src.services.charms import pendants
        from src.shared.paths import data_dir

        if charm.pendant != 'model':
            return ''
        try:
            pendants.load(charm.model, charm.detail, paths['misc_vpk'],
                          paths.get('textures_vpk', ''), str(data_dir() / 'cache' / 'charms'),
                          paths['root'])
        except pendants.PendantError as e:
            return str(e)
        return ''

    @staticmethod
    def _scene(body: str, key: str, charms, paths, checks: bool = False) -> Dict[str, Any]:
        from src.services import decompile_cache, smd_pose
        from src.services.charms import build, viewer

        pose_smd = smd_pose.find_pose_smd(decompile_cache.find_cached_qc_for_weapon(key))
        return viewer.scene(build.prepare(body, charms, key, paths['root'], paths['misc_vpk'],
                                          pose_smd, paths.get('textures_vpk', '')), checks)

    def _build(self, seq: int, body: str, key: str, charms, paths) -> None:
        from src.services.charms.model import load_all

        try:
            scene = self._scene(body, key, load_all(charms), paths, checks=True)
        except Exception:  # noqa: BLE001 - без брелков кадр всё равно нужен
            logger.exception("[брелки] не собрать для превью")
            scene = {}
        if seq == self._seq:
            self._host._put('charms_scene', scene=scene, charms=charms)

    def _changed(self) -> Dict[str, Any]:
        self._host._autosave()
        self.refresh()
        return self.charms()

    def _body(self) -> Optional[str]:
        """Меш, на котором висят брелки: своя модель или основная часть игровой"""
        p = self._host.preview
        if p.custom_vpk_mode:
            return None
        return (p.custom_smd_path or self._host.states.main_model()
                or self._host.states.main_part())
