"""Косметика на руках от первого лица: список в работе и показ

Вещи лежат в `preview.arm_wear` словарями (arm_wear.model.Wear). Другая модель
меняет меш рук, и кадр собирается заново; краска и строка скина - только
картинки, меши остаются
"""

from __future__ import annotations

import os
import threading
from typing import Any, Dict, List, Optional, Tuple

from src.domain.preview.side_cards import is_wear, restock
from src.shared.constants import Team
from src.shared.logging_config import get_logger

logger = get_logger(__name__)

#: Слоты, чьё стоковое оружие показывается в руках
_SLOTS = ('primary', 'secondary', 'melee')
#: Ракетница и миниган закрывают собой обе руки: одежды с ними не видно
_FIRST = {'soldier': 'secondary', 'heavy': 'secondary'}


def arms_class(mode: str) -> str:
    """Класс, чью модель рук правит режим, или ''. У механической руки
    инженера модель своя, и одежда на неё не садится"""
    from src.data import viewmodel_anims
    from src.data.player_hands import HAND_MODES

    hands = HAND_MODES.get(mode)
    cls = viewmodel_anims.class_from_mode(mode) if hands else ''
    if cls not in viewmodel_anims.CLASS_MODEL_STEM:
        return ''
    stem = os.path.splitext(os.path.basename(viewmodel_anims.arms_mdl(cls)))[0]
    return cls if hands['arm_model'] == stem else ''


class ArmWearEditor:
    def __init__(self, host) -> None:
        self._host = host
        self._seq = 0
        self._slots: Dict[str, str] = {}    # {класс: слот, выбранный человеком}
        self._own: Tuple[Dict[str, str], ...] = ({}, {})    # чьей кожей раскрашен кадр
        self._cloth = None                  # preview.Dressed показанных рук

    @property
    def tf2_class(self) -> str:
        return arms_class(getattr(self._host, '_mode', ''))

    @property
    def cards(self) -> Dict[str, str]:
        """{карточка вещи: её подпись}"""
        return dict(self._cloth.cards) if self._cloth and self.tf2_class else {}

    def vmt_text(self, card: str) -> Optional[str]:
        """VMT, с которым вещь идёт в мод, до правок человека"""
        return self._cloth.vmts.get(card) if self._cloth else None

    def pictures(self) -> Dict[str, Dict[str, str]]:
        """{карточка вещи: {команда: своя картинка}}"""
        t = self._host.preview.textures
        found = {card: {team: png for team in (Team.RED, Team.BLU) if (png := t.own_at(card, 0, team))}
                 for card in self.cards}
        return {card: own for card, own in found.items() if own}

    def show(self, cloth) -> None:
        """Карточки того, что надето. `cloth` - preview.Dressed или None"""
        with self._host._lock:
            self._set(cloth)

    def _set(self, cloth) -> None:
        if not self.tf2_class:
            return
        p = self._host.preview
        self._cloth = cloth
        p.decor_cards = list(self.cards)
        restock(p, cloth.red if cloth else {}, cloth.blue if cloth else {})

    def wears(self) -> Dict[str, Any]:
        """Список, приведённый к виду Wear: по номеру в нём правит панель"""
        from src.services.arm_wear.model import load_all

        self._host.preview.arm_wear[:] = [w.to_dict() for w in load_all(self._host.preview.arm_wear)]
        return {'items': [dict(w) for w in self._host.preview.arm_wear], 'tf2_class': self.tf2_class}

    def catalog(self, lang: str) -> Dict[str, Any]:
        """Косметика, которая закрывает руки класса, со стилями"""
        from src.services.arm_wear import catalog

        paths = self._host.tf2_paths()
        if 'error' in paths:
            return paths
        if not self.tf2_class:
            return {'items': [], 'tf2_class': ''}
        cls = self.tf2_class
        return {'items': catalog.items(cls, paths['root'], paths['misc_vpk'], lang), 'tf2_class': cls}

    def add(self, fields: Dict[str, Any], lang: str) -> Dict[str, Any]:
        return self._edit(lambda items: items.append(dict(fields)), lang)

    def update(self, index: int, fields: Dict[str, Any], lang: str) -> Dict[str, Any]:
        return self._edit(lambda items: items.__setitem__(index, {**items[index], **fields}), lang)

    def remove(self, index: int, lang: str) -> Dict[str, Any]:
        return self._edit(lambda items: items.pop(index), lang, forget=True)

    def _edit(self, change, lang: str, forget: bool = False) -> Dict[str, Any]:
        """`forget` - правки карточек уходят вместе со снятой вещью"""
        from src.services.arm_wear.materials import tag
        from src.services.arm_wear.model import from_dict

        host = self._host
        if not self.tf2_class:
            return {'error': 'Одежда надевается только на руки класса'}
        self.wears()
        with host._lock:
            was, items = self.shape(), [dict(w) for w in host.preview.arm_wear]
            try:
                change(items)
            except IndexError:
                return {'error': 'Такой вещи нет'}
            models = [w and w.model for w in map(from_dict, items)]
            if None in models:
                return {'error': 'У вещи не указана модель'}
            if not forget and len(set(models)) < len(models):
                return {'error': 'Эта вещь уже на руках'}
            host.preview.arm_wear = items
            if forget:
                host.preview.forget_wear_cards(tuple(map(tag, models)))
        out = self.wears()
        host._autosave()
        if self.shape() != was:
            return {**out, 'view': host._reload_item(lang)}
        self._repaint()
        return out

    def shape(self) -> List[str]:
        """Модели, из которых собран меш: другие - кадр заново"""
        from src.services.arm_wear.model import shown

        return [w.model for w in shown(self._host.preview.arm_wear)]

    def refresh(self, anew: bool = False) -> None:
        """Рисует кожу вещей заново, если человек сменил картинки рук. `anew` -
        кадр только что собран, и кожа в нём игровая"""
        from src.services.arm_wear.part import holds

        if anew:
            self._own = {}, {}
        if any(map(holds, self.shape())) and self._pictures() != self._own:
            self._repaint()

    def _pictures(self) -> Tuple[Dict[str, str], ...]:
        """{материал рук: картинка человека} у красных и синих"""
        t = self._host.preview.textures
        return tuple({mat: png for mat in t.material_names
                      if (png := t.own_at(mat, 0, team) or t.inherited(mat, 0, team))}
                     for team in (Team.RED, Team.BLU))

    def _repaint(self) -> None:
        self._seq += 1
        self._own = self._pictures()
        paths = self._host.tf2_paths()
        if self.shape() and 'error' not in paths:
            threading.Thread(target=self._recolor, args=(self._seq, self.tf2_class, paths, self._own),
                             daemon=True, name='arm-wear').start()

    def _recolor(self, seq: int, cls: str, paths: Dict[str, Any], own: Tuple[Dict[str, str], ...] = ()) -> None:
        """Другие картинки на ту же ткань: в кадре и в сцене с оружием"""
        from src.data import viewmodel_anims
        from src.services import model_decompile_service as mds
        from src.services.arm_wear import preview
        from src.services.game_vpk_reader import GameVpkReader
        from src.shared.file_utils import make_preview_dir

        host = self._host
        try:
            mdl = viewmodel_anims.arms_mdl(cls)
            arms = mds.ensure_decompiled(f'__arms_{cls}', paths['misc_vpk'], [mdl])
            if arms is None:
                return
            with GameVpkReader([paths['textures_vpk'], paths['misc_vpk']]) as reader:
                cloth = preview.dressed(arms.directory, os.path.splitext(os.path.basename(mdl))[0], cls,
                                        host.preview.arm_wear, reader, make_preview_dir('tf2sg_wear_look_'), own)
        except Exception:  # noqa: BLE001 - старые цвета в кадре лучше пустого кадра
            logger.exception('[руки] ткань не перекрашена')
            return
        with host._lock:
            if cloth is None or seq != self._seq or cls != self.tf2_class:
                return
            host.controller.replace_scene_extra(cloth.red, cloth.blue)
            self._set(cloth)
        # Под мазками частей лежит прежняя картинка вещи
        painted = [s for s in host.preview.part_bases if is_wear(s)]
        if painted:
            host.parts.recompose_slots(painted)
            host.works.autosave()
        host._put('materials', materials={})

    def load_first_person(self, action: str, lang: str, full: bool, paths: Dict[str, Any],
                          slot: str = '') -> Dict[str, Any]:
        """Руки класса от первого лица: в них стоковое оружие слота"""
        host, mode = self._host, getattr(self._host, '_mode', '')
        weapons = self._weapons(paths['root'])
        if not weapons:
            return {'error': 'Вид от первого лица есть только у оружия'}
        cls = self.tf2_class
        if slot in weapons:
            self._slots[cls] = slot
        wanted = self._slots.get(cls), _FIRST.get(cls), next(iter(weapons))
        slot = next(s for s in wanted if s in weapons)
        key = weapons[slot]
        states = {'arm_wear': [dict(w) for w in host.preview.arm_wear], 'hands_only': True}
        answer = {'started': True, 'action': action, 'slot': slot, 'slots': list(weapons)}
        if not full and host.viewmodel.shows(key, mode, '', states):
            host.viewmodel.load_clip(key, mode, paths['misc_vpk'], paths['textures_vpk'],
                                     paths['root'], action=action, lang=lang)
            return {**answer, 'clip_only': True}
        host.viewmodel.load(key, mode, paths['misc_vpk'], paths['textures_vpk'], paths['root'],
                            action=action, lang=lang, states=states)
        return answer

    def _weapons(self, root: str) -> Dict[str, str]:
        """{слот: ключ стокового оружия}. Кулаки хэви - без модели, их нет"""
        from src.data import stock_loadout

        found = {w.slot: os.path.splitext(os.path.basename(w.model))[0]
                 for w in stock_loadout.loadout(self.tf2_class, root) if w.model}
        return {slot: found[slot] for slot in _SLOTS if slot in found}
