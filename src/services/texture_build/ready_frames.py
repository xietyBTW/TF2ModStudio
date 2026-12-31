"""
Готовый многокадровый VTF в моде: материал обязан его крутить

У гифки частоту знает сборщик картинки, а готовый VTF копируется как есть, и
без прокси игра показывала бы один первый кадр. Проход один, в конце сборки:
стадий, которые кладут картинку человека, больше десятка
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable, Optional, Tuple

from src.services import vmt_parse
from src.services.vmt_service import VMTService
from src.shared.logging_config import get_logger

logger = get_logger(__name__)

#: Кадров в секунду: в самом VTF скорости нет, столько же берёт превью
FPS = 15

#: Кадр уже кто-то выбирает: прокси материала или число в нём самом
_DRIVEN = re.compile(r'(?i)(?:framenumvar|resultvar)"?\s+"?\$frame\b|\$frame"?\s+"?[1-9]')


def header(vtf: Path) -> Tuple[int, int, int]:
    """(ширина, высота, сколько кадров) по заголовку VTF. Нули - это не VTF"""
    try:
        with open(vtf, 'rb') as f:
            head = f.read(26)
    except OSError:
        return 0, 0, 0
    if head[:4] != b'VTF\0':
        return 0, 0, 0
    width, height, count = (int.from_bytes(head[at:at + 2], 'little') for at in (16, 18, 24))
    return width, height, count


def frames(vtf: Path) -> int:
    return header(vtf)[2]


def animate(materials_root: Path, only: Optional[Iterable[Path]] = None) -> None:
    """`only` - трогать материалы лишь этих VTF: остальное у мода из VPK сделал
    его автор"""
    allowed = None if only is None else {Path(p).resolve() for p in only}
    for vmt in sorted(materials_root.rglob('*.vmt')):
        text = vmt.read_text(encoding='utf-8', errors='replace')
        base = vmt_parse.parse(text).path('basetexture')
        if not base or _DRIVEN.search(text):
            continue
        vtf = materials_root / f'{base}.vtf'
        if (allowed is None or vtf.resolve() in allowed) and frames(vtf) > 1:
            VMTService.enable_animated_basetexture(str(vmt), FPS)
            logger.info(f'Готовый VTF {vtf.name} многокадровый: {vmt.name} крутит его')
