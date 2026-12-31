"""Брелки на оружии: правка списка в работе и показ во вьювере

Брелки лежат в `preview.charms` словарями (charms.model.Charm). Каждая правка
пересобирает Rig в фоне и шлёт вьюверу событие `charms_scene`: тот же Rig
вшивает сборка, поэтому в кадре висит ровно то, что будет в игре

Материалы брелка - карточки альбома (side_cards): картинка, кисть, VMT и карты у
них правятся как у оружия
"""

from __future__ import annotations

import os
import threading
import uuid
from dataclasses import replace
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.domain.preview import side_cards
from src.domain.preview.side_cards import is_charm
from src.shared.constants import Team
from src.shared.logging_config import get_logger

logger = get_logger(__name__)

#: Сторона картинки одного цвета: по ней рисуют кистью
_SIDE = 256


class CharmsEditor:
    def __init__(self, host) -> None:
        self._host = host
        self._seq = 0
        self._rig = None                    # rig.Rig брелков в кадре
        self._obj = ''                      # его геометрия для кисти

    def charms(self) -> Dict[str, Any]:
        return {'charms': self._items()}

    def _items(self):
        """Брелки работы, приведённые к виду Charm: номер в списке панели
        обязан совпадать с номером брелка в Rig (tf2sg_charm<номер>)"""
        self._host.preview.charms[:] = [self._dress(c).to_dict() for c in self._all()]
        return [dict(c) for c in self._host.preview.charms]

    def _all(self) -> list:
        from src.services.charms.model import load_all

        return load_all(self._host.preview.charms)

    def _dress(self, charm):
        """Картинки, пришедшие с самим брелком (недавний или из старой работы), - на
        его карточки"""
        for name, path in charm.textures.items():
            for side in (Team.RED, Team.BLU):
                self._host.preview.textures.textures.setdefault(side, {}).setdefault(charm.pendant_card(name), path)
        return replace(charm, textures={})

    def shown(self) -> List[Dict[str, Any]]:
        """Брелки, которые идут в мод"""
        return [c for c in self._items() if c['visible']]

    def add(self, anchor: Sequence[float], fields: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """`fields` от другого брелка этой работы несут его номер: новый берёт и
        правки его карточек"""
        from src.services.charms import model

        like = model.from_dict({**(fields or {}), 'anchor': list(anchor or ())})
        if like is None:
            return {'error': 'Точка брелка не задана'}
        self._host.preview.charms.append({**like.to_dict(), 'id': ''})
        self._items()
        if like.id:
            # Недавний приходит со своими картинками подвески
            for theirs, ours in zip(like.cards[:1] if like.textures else like.cards, self._all()[-1].cards):
                side_cards.copy_edits(self._host.preview, theirs, ours)
        return self._changed(-1)

    def update(self, index: int, fields: Dict[str, Any]) -> Dict[str, Any]:
        from src.services.charms import model

        items = self._items()
        if not 0 <= index < len(items):
            return {'error': 'Такого брелка нет'}
        charm = model.from_dict({**items[index], **(fields or {}), 'id': items[index]['id']})
        if charm is None:
            return {'error': 'Точка брелка не задана'}
        self._host.preview.charms[index] = charm.to_dict()
        return self._changed(index)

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
            return {'scene': self._scene(body, key, model.load_all(items), paths)[0]}
        except Exception:  # noqa: BLE001 - отпустят ползунок, и брелок соберётся обычной правкой
            logger.exception("[брелки] живая правка не собрана")
            return {'scene': {}}

    def pictures(self) -> Dict[str, Dict[str, str]]:
        """{карточка брелка: {команда: своя картинка}}"""
        p = self._host.preview
        return side_cards.pictures(p, {c for side in p.textures.textures.values() for c in side if is_charm(c)})

    def view(self) -> Dict[str, Any]:
        """Карточки брелков для страницы: чьи они и свои картинки показанной команды"""
        team = self._host.preview.textures.active_team
        return {'charm_cards': dict(self._rig.labels) if self._rig else {},
                'charm_textures': {c: own[team] for c, own in self.pictures().items() if own.get(team)}}

    def leader(self) -> str:
        """Материал оружия, чей VMT берут брелки. У своей модели со своими
        материалами правка лежит под именем её первого"""
        from src.services.vmt_source_service import main_material

        p = self._host.preview
        return (self._host._card_key() if p.own_styles else '') or main_material(p.weapon_key)

    def vmt_text(self, card: str, follow: bool = False) -> Optional[str]:
        """VMT, с которым материал идёт в мод без своих правок. `follow` - вместе с
        правкой VMT оружия, от которого он сделан"""
        from src.services.charms import build, look

        rig, paths = self._rig, self._host.tf2_paths()
        if not rig or card not in rig.cards or 'error' in paths:
            return None
        texts = look.weapon_texts(getattr(self._host, '_mode', ''), self._host.preview.weapon_key, paths['root'],
                                  self.leader())
        folder = build.MATERIALS_ROOT.replace('\\', '/')
        return look.vmt(rig, card, texts[0 if follow else 1], f'{folder}/{card}',
                        bool(self.pictures().get(card, {}).get(Team.RED)))

    def parts_obj(self, card: str) -> str:
        """OBJ брелков для кисти, пусто - такого в кадре нет"""
        from src.services.charms import viewer

        rig = self._rig
        if not rig or card not in rig.cards:
            return ''
        if not self._obj:
            path = os.path.join(self._host._work_dir(), f'charms_{uuid.uuid4().hex}.obj')
            viewer.write_obj(rig, path)
            self._obj = path
        return self._obj

    def forget(self) -> None:
        """Предмет сменился: брелки прошлого из кадра долой"""
        self._seq += 1
        # Картинку могли положить уже после последней правки самого брелка
        for index in range(len(self._host.preview.charms)):
            self._remember(index)
        with self._host._lock:
            self._show(None)
        self._host._put('charms_scene', scene={}, charms=[])

    def _show(self, rig) -> bool:
        """ПОД ЗАМКОМ: материалы `rig` - карточками. True - альбом теперь другой"""
        p = self._host.preview

        def album() -> list:
            stock, labels = p.textures.decor_stock, self._rig.labels if self._rig else {}
            return [(c, labels.get(c), *(side.get(c) for side in stock.values())) for c in p.decor_cards if is_charm(c)]

        was, self._rig, self._obj = album(), rig, ''
        side_cards.restock(p, is_charm, rig.cards if rig else (), *(_stock(rig) if rig else ({}, {})))
        return was != album()

    def refresh(self) -> None:
        """Пересобирает Rig брелков в фоне и шлёт его вьюверу"""
        self._seq += 1
        seq = self._seq
        charms = self._items()
        body = self._body()
        key = self._host.preview.weapon_key
        paths = self._host.tf2_paths()
        if not charms or not body or not key or paths.get('error'):
            with self._host._lock:
                moved = self._show(None)
            self._host._put('charms_scene', scene={}, charms=charms)
            if moved:
                self._host._put('materials', materials={})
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
            scene, _rig = self._scene(body, key, [charm], paths)
            for name, path in charm.textures.items():
                scene['materials'].get(charm.pendant_card(name), {})['texture'] = path
            return {'scene': scene}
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
                          paths['root'], charm.paint)
        except pendants.PendantError as e:
            return str(e)
        return ''

    @staticmethod
    def _scene(body: str, key: str, charms, paths, checks: bool = False) -> Tuple[Dict[str, Any], Any]:
        from src.services import decompile_cache, smd_pose
        from src.services.charms import build, viewer

        pose_smd = smd_pose.find_pose_smd(decompile_cache.find_cached_qc_for_weapon(key))
        ready = build.prepare(body, charms, key, paths['root'], paths['misc_vpk'],
                              pose_smd, paths.get('textures_vpk', ''))
        return viewer.scene(ready, checks), ready.rig

    def _build(self, seq: int, body: str, key: str, charms, paths) -> None:
        from src.services.charms.model import load_all

        scene, rig = {}, None
        try:
            scene, rig = self._scene(body, key, load_all(charms), paths, checks=True)
        except Exception:  # noqa: BLE001 - без брелков кадр всё равно нужен
            logger.exception("[брелки] не собрать для превью")
        host = self._host
        with host._lock:
            if seq != self._seq:
                return
            moved, item = self._show(rig), host._item_turn
        host._put('charms_scene', scene=scene, charms=charms)
        if not moved:
            return
        # Под мазками лежит прежний цвет
        painted = [s for s in host.preview.part_bases if is_charm(s)]
        if painted:
            host.parts.recompose_slots(painted)
            host.works.autosave(item)
        host._put('materials', materials={})

    def _changed(self, index: Optional[int] = None) -> Dict[str, Any]:
        """`index` - брелок, который повесили или поправили"""
        self._items()
        side_cards.forget(self._host.preview, is_charm, tuple(start for c in self._all() for start in c.cards))
        if index is not None:
            self._remember(index)
        self._host._autosave()
        self.refresh()
        return self.charms()

    def _remember(self, index: int) -> None:
        """Вид брелка вместе с картинками - в недавние"""
        from src.services.charms import recent

        charm = self._all()[index]
        start = charm.cards[1]
        recent.remember({**charm.to_dict(), 'textures': {
            card[len(start):]: next(iter(own.values())) for card, own in self.pictures().items() if card.startswith(start)}})

    def _body(self) -> Optional[str]:
        """Меш, на котором висят брелки: своя модель или основная часть игровой"""
        p = self._host.preview
        if p.custom_vpk_mode:
            return None
        return (p.custom_smd_path or self._host.states.main_model()
                or self._host.states.main_part())


def _stock(rig) -> Tuple[Dict[str, str], Dict[str, str]]:
    """Игровые картинки карточек: красные и синие"""
    def picture(name: str) -> str:
        return rig.models[name].preview if name in rig.models else _colored(rig.materials[name][1])

    pairs = {card: (picture(card), picture(rig.blue.get(card, card))) for card in rig.cards}
    return {c: red for c, (red, _blue) in pairs.items() if red}, {c: blue for c, (_red, blue) in pairs.items() if blue}


def _colored(color: str) -> str:
    """Картинка одного цвета"""
    from PIL import Image

    from src.shared.paths import data_dir

    out = data_dir() / 'cache' / 'charms' / f'color_{color.lstrip("#").lower()}.png'
    if not out.is_file():
        out.parent.mkdir(parents=True, exist_ok=True)
        Image.new('RGB', (_SIDE, _SIDE), color).save(out)
    return str(out)
