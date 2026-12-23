"""
Предупреждения сборки

Сборка не срывается из-за мелочи, но человек должен узнать о ней до игры.
Мест, где мелочь не выходит, много, и контекст сборки есть не у всех: `warn`
отдаёт строку той сборке, что идёт в этом потоке, а вне сборки (превью) -
только в журнал
"""

from __future__ import annotations

from contextvars import ContextVar
from typing import Callable, Iterable, Optional

from src.shared.logging_config import get_logger

logger = get_logger(__name__)

_sink: ContextVar[Optional[Callable[[str], None]]] = ContextVar('build_notes', default=None)


def send_to(sink: Optional[Callable[[str], None]]) -> None:
    """Предупреждения этого потока получает `sink`. Снимать не нужно: у
    каждой сборки свой поток, а следующая ставит своего получателя"""
    _sink.set(sink)


def warn(message: str) -> None:
    sink = _sink.get()
    if sink:
        sink(message)
    else:
        logger.warning(message)


def with_notes(message: str, notes: Iterable[str], language: str) -> str:
    """Итог сборки с предупреждениями: строки «- …» после пустой строки,
    по ним их считает страница (build_editor)"""
    notes = list(dict.fromkeys(n for n in notes if n))
    if not notes:
        return message
    head = 'Внимание:' if language == 'ru' else 'Warnings:'
    return '\n'.join([message, '', head, *(f'- {n}' for n in notes)])
