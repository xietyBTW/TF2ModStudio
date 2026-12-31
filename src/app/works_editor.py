"""Работа над предметом: вернуть, сохранить, забыть, отложить прежнюю

Предмет из каталога открывается игровым, даже когда у него есть работа на
диске. `mine` помнит, продолжает ли человек её: первая правка поверх чужой
сеансу работы откладывает её, а не затирает (`work_store.set_aside`)
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

from src.app import hat_class, shape_card
from src.data.item_kinds import kind_of
from src.domain.preview.vmt_edits import VmtEdits
from src.services import work_keeper, work_store
from src.shared.logging_config import get_logger

logger = get_logger(__name__)


class WorksEditor:
    def __init__(self, host) -> None:
        self._host = host
        #: Записанное на диске - продолжение того, что сейчас на экране
        self.mine = False

    def opened(self) -> None:
        """Предмет открыт. Правок на нём нет - значит, и работу не продолжают"""
        host = self._host
        if not (host.preview.has_user_edits() or host._style_snapshots()):
            self.mine = False

    def autosave(self, item: Optional[int] = None) -> None:
        """`item` - предмет (`_item_turn`), чью правку пишет фон: пока он работал,
        могли открыть другой, и пустая запись стёрла бы его работу"""
        if not work_keeper.is_enabled():
            return
        host = self._host
        # Ключ и правки берутся вместе: предмет, сменённый между ними, писал
        # бы в работу прежнего правки нового
        with host._lock:
            if item is not None and item != host._item_turn:
                return
            self._mend()
            key = host._work_key()
            kept_old = not self.mine and bool(key) and work_store.holds_edits(key)
            saved = work_keeper.save(host.preview, key, host._style_snapshots(),
                                     host._item_id(), mine=self.mine)
            if saved is not None:
                self.mine = saved
        if saved is None:
            host._put('work_unsaved')
        elif saved and kept_old:
            host._put('work_aside')

    def _mend(self) -> list:
        """ПОД ЗАМКОМ: исходник картинки или модели переложили, пока предмет
        открыт, - сеанс переходит на копию из папки работы. Ответ - файлы,
        которых нет и там"""
        host, p = self._host, self._host.preview
        edits, lost = work_store.mended(p.user_edits(), host._work_key())
        if edits:
            obj, smd = p.custom_obj_path, p.custom_smd_path
            p.forget_user_edits()
            p.apply_user_edits(edits)
            if smd:
                p.custom_obj_path = obj
            host.history.refresh(host.history.pos, host._edit_snapshot())
        return lost

    def missing_files(self) -> list:
        """Имена файлов, без которых мод вышел бы с игровой текстурой.
        Переложенный исходник заменяет копия из папки работы"""
        with self._host._lock:
            return sorted({os.path.basename(path) for path in self._mend()})

    def load(self, asked: bool = False) -> bool:
        """Возвращает сохранённые правки предмета"""
        host = self._host
        with host._lock:
            key = host._work_key()
            restored = work_keeper.restore(host.preview, key, asked)
            if kind_of(getattr(host, '_mode', '')).styles_are_models:
                restored = self._load_hat_styles(key, asked, restored) or restored
            self.mine = self.mine or restored
            if restored and (host.preview.part_models or host.preview.shape_only):
                host._after_model.append(lambda: shape_card.adopt_old_work(host))
        return restored

    def _load_hat_styles(self, key: str, asked: bool, restored: bool) -> bool:
        """
        Возвращает снимки стилей шапки из работы

        Правки работы принадлежат стилю, на котором её оставили. Открыли шапку
        на другом - они становятся его снимком, а показанному достаётся свой,
        если был: иначе текстура стиля «без усов» легла бы на модель с усами
        """
        host = self._host
        snaps = work_keeper.styles(key, asked)
        saved = work_store.item_of(key)
        left = int(saved.get('style') or 0)
        vmt = host.preview.vmt          # правки VMT - на всю шапку, не на стиль
        if restored and left != host._hat_style:
            models = (dict(saved.get('per_class') or {})
                      or ({'': saved['model']} if saved.get('model') else {}))
            snaps[left] = {'models': models, 'image_path': None,
                           'edits': VmtEdits.without(host.preview.user_edits())}
            host.preview.forget_user_edits()
        mine = snaps.pop(host._hat_style, None)
        if mine:
            host.preview.apply_user_edits(mine.get('edits'))
        host.preview.vmt = vmt.merged(host.preview.vmt)
        host._hat_styles = snaps
        return bool(mine or snaps)

    def forget(self, lang: str = 'ru') -> Dict[str, Any]:
        """Сбрасывает правки предмета - и в сеансе, и на диске"""
        host = self._host
        with host._lock:
            had_custom = bool(host.preview.custom_smd_path)
            had_parts = bool(host.preview.part_models or host.preview.arm_wear)
            was_decor = host.decor.shapes()
            work_keeper.forget(host.preview, host._work_key())
            # Стили шапки - тот же предмет: оставить их правки значило бы
            # собрать в мод то, что человек только что попросил забыть
            host._hat_styles = {}
        # Своя модель - тоже правка: состояние её забыло, а в кадре она
        # оставалась до перезагрузки предмета
        if had_custom:
            host.custom_model.drop_custom_model(lang)
        elif had_parts:
            host._reload_item(lang)        # свои модели состояний и основной части
        host.decor.reshow(was_decor, lang)
        host.charms.refresh()
        # Вернуть забытое нельзя, а прежний снимок в истории съедал первую же
        # такую правку: шага у неё не было
        host._edits_reset()
        return host.view_state()

    def keep(self) -> Dict[str, Any]:
        """Сохраняет работу над предметом в библиотеку - по просьбе человека"""
        host = self._host
        with host._lock:
            ok = work_keeper.keep(host.preview, host._work_key(), host._style_snapshots(),
                                  host._item_id(), mine=self.mine)
            self.mine = self.mine or ok
        if not ok:
            return {'error': 'Сохранять нечего: правок нет'}
        return self.state()

    def restore(self, lang: str = 'ru') -> Dict[str, Any]:
        """Возвращает отложенную работу над открытым предметом"""
        host = self._host
        # Замок берёт сам `load` - он же зовётся при открытии предмета
        was_decor = host.decor.shapes()
        if not self.load(asked=True):
            return {'error': 'Сохранённых правок у этого предмета нет'}
        # Шаг назад от возвращённого - пустой предмет, и он стёр бы работу
        with host._lock:
            other_class = hat_class.to_edits_model(host)
        host._edits_reset()
        # В работе была своя модель - в кадре должна стоять она, а не игровая
        if not host.custom_model.restore(lang) and (
                host.preview.part_models or host.preview.arm_wear or other_class):
            host._reload_item(lang)        # свои модели состояний и основной части
        host.decor.reshow(was_decor, lang)
        host.charms.refresh()
        return host.view_state()

    def swap(self) -> Dict[str, Any]:
        """Меняет правки на экране с отложенными. Ответ - ключ работы: страница
        открывает её заново, как из библиотеки, со своей моделью и стилями"""
        host = self._host
        with host._lock:
            key = host._work_key()
            # Мимо выключателя автосохранения: иначе показанное пропало бы
            if not work_keeper.swap(host.preview, key, host._style_snapshots(), host._item_id()):
                return {'error': 'Сохранённых правок у этого предмета нет'}
            host.preview.forget_user_edits()
            host._hat_styles = {}
            self.mine = False
        return {'key': key}

    def forget_drafts(self, keys: Optional[List[str]] = None) -> Dict[str, Any]:
        """
        Удаляет черновики автосохранения. Сохранённые работы не трогает

        ``keys`` - что именно удалять; None означает «все черновики», а пустой
        список - ничего: «снял все отметки» не должно означать «удали всё».
        Ключ, за которым лежит СОХРАНЁННАЯ работа, отбрасывается: страница
        присылает список, а удалить чужое по опечатке в нём нельзя

        Черновик открытого сейчас предмета сбрасывается ещё и в сеансе -
        иначе автосохранение перепишет его на следующей же правке
        """
        drafts = [d['key'] for d in work_store.list_drafts()]
        wanted = set(drafts) if keys is None else set(keys)
        current = self._host._work_key()
        removed, reset = 0, False
        for key in drafts:
            if key not in wanted:
                continue
            if key == current:
                self.forget()
                reset = True
                removed += 1
            elif work_store.forget(key):
                removed += 1
        logger.info(f"черновиков удалено: {removed}")
        # `reset` - знак странице перечитать вид: правки открытого предмета
        # ушли вместе с его черновиком
        return {'removed': removed, 'reset': reset}

    def state(self) -> Dict[str, Any]:
        """Есть ли сейчас правки, лежит ли что-то на диске и как оно попало"""
        host = self._host
        key = host._work_key()
        return {'key': key, 'has_edits': host.preview.has_user_edits(),
                'autosave': work_keeper.is_enabled(),
                # Черновик автосохранения тоже «есть на диске»: его можно и
                # вернуть, и забыть - просто в библиотеке его не показывают
                'has_saved': bool(key) and work_store.holds_edits(key),
                'has_aside': self.mine and work_store.has_aside(key),
                'kept': work_store.is_kept(key)}
