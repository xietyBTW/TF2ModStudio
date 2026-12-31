"""Косметика на руках от первого лица: список в работе и показ

Вещи лежат в `preview.arm_wear` словарями (arm_wear.model.Wear). Другая модель
меняет меш рук, и кадр собирается заново; краска и строка скина - только
картинки, меши остаются
"""

from __future__ import annotations

import base64
import os
import threading
from typing import Any, Dict, List, Optional, Tuple

from src.domain.preview import side_cards
from src.domain.preview.side_cards import is_wear, restock
from src.shared.constants import Team
from src.shared.logging_config import get_logger

logger = get_logger(__name__)

#: Слоты, чьё стоковое оружие показывается в руках
_SLOTS = ('primary', 'secondary', 'melee')
#: Руки, у которых своя модель: их смотрят отдельно. {класс: (слот, ключ)}
_APART = {'spy': ('watch', 'c_spy_watch'), 'engineer': ('robot', 'c_engineer_gunslinger')}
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
        self._painting = threading.Lock()
        self._done = 0                      # какой по счёту `_seq` дорисован
        self._late = False                  # картинка кожи отстала от правок, см. paint_skin
        self._framed: List[str] = []        # класс и модели рук в кадре, см. _frame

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
        return side_cards.pictures(self._host.preview, self.cards)

    def show(self, cloth) -> None:
        """Карточки того, что надето. `cloth` - preview.Dressed или None"""
        with self._host._lock:
            self._framed = self._frame()
            self._set(cloth)

    def _set(self, cloth) -> None:
        if not self.tf2_class:
            return
        self._cloth = cloth
        restock(self._host.preview, is_wear, self.cards, cloth.red if cloth else {}, cloth.blue if cloth else {})

    def wears(self) -> Dict[str, Any]:
        """Список, приведённый к виду Wear: по номеру в нём правит панель"""
        from src.services.arm_bare.looks.classes import LOOKS
        from src.services.arm_bare.strip import OFFERS, naked
        from src.services.arm_wear.model import load_all

        self._host.preview.arm_wear[:] = [w.to_dict() for w in load_all(self._host.preview.arm_wear)]
        cls = self.tf2_class
        return {'items': [dict(w) for w in self._host.preview.arm_wear], 'tf2_class': cls,
                'bare': list(OFFERS.get(cls, ())), 'naked': naked(cls, self.shape()),
                'look': LOOKS[cls].name if cls in LOOKS else ''}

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

    def sketches(self) -> Dict[str, Any]:
        """Эскизы наколок для панели, свои первыми"""
        from src.services.arm_bare.looks import own, sketches
        from src.services.arm_wear.skin_art import MOST

        items = [{'id': key, 'name': name, 'kind': 'own', 'period': 0, 'hidden': hidden} for key, name, hidden in own.entries()]
        items += [{'id': key, 'name': s.name, 'kind': s.kind, 'period': s.period, 'hidden': False} for key, s in sketches.SKETCHES.items()]
        return {'most': MOST, 'items': [
            {**item, 'image': 'data:image/png;base64,' + base64.b64encode(sketches.thumb(item['id'])).decode('ascii')}
            for item in items]}

    def add_sketch(self, path: str) -> Dict[str, Any]:
        """Картинка человека - в эскизы, `added` - её номер"""
        from src.services import picture_check
        from src.services.arm_bare.looks import own

        if (trouble := picture_check.trouble(path)):
            return {'error': trouble}
        try:
            added = own.add(path)
        except own.Empty as exc:
            return {'error': str(exc)}
        return {**self.sketches(), 'added': added}

    def hide_sketch(self, key: str) -> Dict[str, Any]:
        """Из списка. С руки такая наколка не пропадает"""
        from src.services.arm_bare.looks import own

        own.hide(key)
        return self.sketches()

    def skin_kit(self, seed: int, have: str) -> Dict[str, Any]:
        """Из чего страница складывает кожу сама, см. skin_kit.kit. `covered` - поверх кожи
        картинка человека, и показывать надо её"""
        from src.services.arm_bare.skin import NAME
        from src.services.arm_wear import skin_kit

        coat = self._cloth.coat if self._cloth else None
        if coat is None:
            return {'error': 'Рука ещё не готова'}
        return {**skin_kit.kit(coat, seed, have), 'covered': NAME in self.pictures()}

    def skin_layer(self, name: str, shuffle: int) -> str:
        from src.services.arm_wear import skin_kit

        coat = self._cloth.coat if self._cloth else None
        return skin_kit.layer(coat, name, shuffle) if coat else ''

    def skin_pens(self) -> Dict[str, Any]:
        """Чем рисует кисть, см. skin_kit.pens"""
        from src.services.arm_wear import skin_kit

        coat = self._cloth.coat if self._cloth else None
        return skin_kit.pens(coat) if coat else {}

    def ready_skin(self, lang: str) -> Dict[str, Any]:
        """Свои руки в кадре до первого мазка: кистью ведут прямо по ним"""
        self._hold_skin()
        return {**self.wears(), **({'view': self._rebuild(lang)} if self._frame() != self._framed else {})}

    def _hold_skin(self) -> None:
        from src.services.arm_wear.model import SKIN

        self._host.preview.arm_extra = [{'model': SKIN}]

    def skin_sprite(self, sketch: str) -> str:
        from src.services.arm_wear import skin_kit

        coat = self._cloth.coat if self._cloth else None
        return skin_kit.sprite(sketch, coat) if coat else ''

    def skin_room(self) -> Dict[str, Any]:
        """Где на руках видно голую кожу (arm_bare.room), пусто - нигде. Пока на ней ничего
        нет, руки в кадре игровые, и свои для неё готовятся здесь: их же попросит и кадр"""
        from src.services.arm_wear import preview, skin_kit
        from src.services.arm_wear.model import SKIN
        from src.services.game_vpk_reader import GameVpkReader
        from src.shared.file_utils import make_preview_dir

        coat = self._cloth.coat if self._cloth else None
        if coat is not None:
            return dict(coat.sheet.room)
        cls, paths = self.tf2_class, self._host.tf2_paths()
        arms = self._stock(cls, paths) if cls and 'error' not in paths else None
        if arms is None:
            return {}
        wears, archives = [*self._host.preview.arm_wear, {'model': SKIN}], [paths['textures_vpk'], paths['misc_vpk']]

        def warm() -> None:
            # Чистая кожа рисуется секунды, а место наколки нужно уже сейчас
            with GameVpkReader(archives) as reader:
                cloth = preview.dressed(*arms, cls, wears, reader, make_preview_dir('tf2sg_wear_look_'))
            if cloth and cloth.coat:
                skin_kit.kit(cloth.coat, -1)

        with GameVpkReader(archives) as reader:
            found = preview.room(*arms, cls, wears, reader)
        if found:
            threading.Thread(target=warm, daemon=True, name='arm-wear').start()
        return found

    def paint_skin(self, lang: str = 'ru') -> Dict[str, Any]:
        """Дорисовывает картинку кожи, если её правили без этого. `painting` - рисуется,
        `view` - на коже ничего не осталось, и в кадр едут игровые руки"""
        held, self._host.preview.arm_extra = self._host.preview.arm_extra, []
        frame = self._frame()
        # Пока меню закрывалось, могли открыть руки другого класса
        if (held or self._late) and frame != self._framed and frame[:1] == self._framed[:1]:
            return {'painting': False, 'view': self._rebuild(lang)}
        if self._late:
            self.repaint()
        return {'painting': self._done != self._seq}

    def add(self, fields: Dict[str, Any], lang: str, late: bool = False) -> Dict[str, Any]:
        return self._edit(lambda items: items.append(dict(fields)), lang, late=late)

    def update(self, index: int, fields: Dict[str, Any], lang: str, late: bool = False) -> Dict[str, Any]:
        """`late` - кожу страница показывает сама, картинку попросит потом (paint_skin)"""
        return self._edit(lambda items: items[index].update(fields), lang, late=late)

    def remove(self, index: int, lang: str) -> Dict[str, Any]:
        return self._edit(lambda items: items.pop(index), lang, forget=True)

    def _edit(self, change, lang: str, forget: bool = False, late: bool = False) -> Dict[str, Any]:
        """`forget` - правки карточек уходят вместе со снятой вещью"""
        from src.services.arm_wear.materials import tag
        from src.services.arm_wear.model import SKIN, from_dict

        host = self._host
        if not self.tf2_class:
            return {'error': 'Одежда надевается только на руки класса'}
        self.wears()
        with host._lock:
            items = [dict(w) for w in host.preview.arm_wear]
            try:
                change(items)
            except IndexError:
                return {'error': 'Такой вещи нет'}
            wears = list(map(from_dict, items))
            if None in wears:
                return {'error': 'У вещи не указана модель'}
            if not forget and len({w.model for w in wears}) < len(wears):
                return {'error': 'Эта вещь уже на руках'}
            # Рукам, на которых ничего не нарисовано, лучше остаться игровыми
            wears = [w for w in wears if w.model != SKIN or w.drawn or side_cards.edited(host.preview, tag(SKIN))]
            models = [w.model for w in wears]
            host.preview.arm_wear = [w.to_dict() for w in wears]
            if forget:
                side_cards.forget(host.preview, is_wear, tuple(map(tag, models)))
        out = self.wears()
        host._autosave()
        # Стёрли последнее, а меню открыто: свои руки в кадре ещё пригодятся
        if late:
            self._hold_skin()
        if self._frame() != self._framed:
            return {**out, 'view': self._rebuild(lang)}
        if late:
            self._late = True
        else:
            self.repaint()
        return out

    def _rebuild(self, lang: str) -> Dict[str, Any]:
        self._framed, self._late = self._frame(), False
        return self._host._reload_item(lang)

    def _frame(self) -> List[str]:
        return [self.tf2_class, *self.shape()]

    def shape(self) -> List[str]:
        """Модели, из которых собран меш: другие - кадр заново"""
        from src.services.arm_wear.model import shown

        return [w.model for w in shown(self._host.preview.arm_shown)]

    def worn(self) -> List[Dict[str, Any]]:
        """Что меняет модель рук: наколкам под одеждой лечь не на что"""
        from src.services.arm_bare.strip import naked
        from src.services.arm_wear.model import SKIN

        bare = naked(self.tf2_class, self.shape())
        return [w for w in self._host.preview.arm_wear if w.get('visible', True) and (bare or w.get('model') != SKIN)]

    def refresh(self, anew: bool = False) -> None:
        """Рисует кожу вещей заново, если человек сменил картинки рук. `anew` -
        кадр только что собран, и кожа в нём игровая"""
        from src.services.arm_wear.model import BARE
        from src.services.arm_wear.part import holds

        if anew:
            self._own = {}, {}
        if any(model in BARE or holds(model) for model in self.shape()) and self._pictures() != self._own:
            self.repaint()

    def _pictures(self) -> Tuple[Dict[str, str], ...]:
        """{материал рук: картинка человека} у красных и синих"""
        t = self._host.preview.textures
        return tuple({mat: png for mat in t.material_names
                      if (png := t.own_at(mat, 0, team) or t.inherited(mat, 0, team))}
                     for team in (Team.RED, Team.BLU))

    def repaint(self) -> None:
        self._seq += 1
        self._late = False
        self._own = self._pictures()
        paths = self._host.tf2_paths()
        if self.shape() and 'error' not in paths:
            threading.Thread(target=self._recolor, args=(self._seq, self.tf2_class, paths, self._own),
                             daemon=True, name='arm-wear').start()
        else:
            self._done = self._seq

    def _recolor(self, seq: int, cls: str, paths: Dict[str, Any], own: Tuple[Dict[str, str], ...] = ()) -> None:
        """Другие картинки на ту же ткань: в кадре и в сцене с оружием"""
        from src.services.arm_bare.skin import NAME
        from src.services.arm_wear import preview
        from src.services.game_vpk_reader import GameVpkReader
        from src.shared.file_utils import make_preview_dir

        host = self._host
        try:
            arms = self._stock(cls, paths)
            if arms is None:
                return
            with self._painting, GameVpkReader([paths['textures_vpk'], paths['misc_vpk']]) as reader:
                if seq != self._seq:
                    return      # пока ждали, выбрали другое
                cloth = preview.dressed(*arms, cls, host.preview.arm_shown, reader, make_preview_dir('tf2sg_wear_look_'), own)
        except Exception:  # noqa: BLE001 - старые цвета в кадре лучше пустого кадра
            logger.exception('[руки] ткань не перекрашена')
            self._done = seq
            return
        with host._lock:
            if cloth is None or seq != self._seq or cls != self.tf2_class:
                return
            host.controller.replace_scene_extra(cloth.red, cloth.blue)
            self._set(cloth)
            self._done, item = seq, host._item_turn
        # Под мазками частей лежит прежняя картинка вещи
        painted = [s for s in host.preview.part_bases if is_wear(s)]
        if painted:
            host.parts.recompose_slots(painted)
            host.works.autosave(item)
        host._put('materials', materials={}, skin=[side[NAME] for side in (cloth.red, cloth.blue) if NAME in side])

    @staticmethod
    def _stock(cls: str, paths: Dict[str, Any]) -> Optional[Tuple[str, str]]:
        """(разборка игровых рук класса, имя их модели)"""
        from src.data import viewmodel_anims
        from src.services import model_decompile_service as mds

        mdl = viewmodel_anims.arms_mdl(cls)
        arms = mds.ensure_decompiled(f'__arms_{cls}', paths['misc_vpk'], [mdl])
        return (arms.directory, os.path.splitext(os.path.basename(mdl))[0]) if arms else None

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
        states = {'arm_wear': [dict(w) for w in host.preview.arm_shown], 'hands_only': True}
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
        weapons = {slot: found[slot] for slot in _SLOTS if slot in found}
        if weapons and self.tf2_class in _APART:
            slot, key = _APART[self.tf2_class]
            weapons[slot] = key
        return weapons
