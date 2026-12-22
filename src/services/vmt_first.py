"""
Пустышка `$tf2sg_first` - первым параметром материала

Первый параметр материала прокси записать не могут (вики Valve, Material
proxies, Bugs), и крит с переменной эффекта на первом месте чёрный. Эффект
ставит пустышку сам, но позже над ней встают другие ключи: готовый эффект,
параметр из справочника, ручная правка. Поэтому место проверяется там, через
что проходят все: при сохранении правки и при упаковке мода
"""

from __future__ import annotations

import re
from pathlib import Path

from src.services import vmt_effects
from src.shared.logging_config import get_logger

logger = get_logger(__name__)

FIRST = vmt_effects._FIRST_KEY
_OURS = re.compile(r'^[ \t]*"?\$tf2sg_', re.IGNORECASE | re.MULTILINE)
_FIRST_LINE = re.compile(r'^[ \t]*"?' + re.escape(FIRST) + r'"?[ \t][^\n]*\n?',
                         re.IGNORECASE | re.MULTILINE)
#: Первый ключ за скобкой: пустые строки и комментарии не в счёт
_NEXT_KEY = re.compile(r'\{(?:\s|//[^\n]*\n)*"?([^\s"{}]+)"?')


def on_top(text: str) -> str:
    """Материал, где пустышка стоит первой. Без переменных наших эффектов она
    не нужна, и текст не меняется"""
    if not _OURS.search(text):
        return text
    brace = vmt_effects._first_brace(text)
    found = _NEXT_KEY.match(text, brace) if brace >= 0 else None
    if brace < 0 or (found and found.group(1).lower() == FIRST):
        return text
    nl = '\r\n' if '\r\n' in text else '\n'
    text = _FIRST_LINE.sub('', text)
    brace = vmt_effects._first_brace(text)
    return f'{text[:brace + 1]}{nl}\t"{FIRST}" "0"{text[brace + 1:]}'


def on_top_bytes(raw: bytes) -> bytes:
    """То же для файла. latin-1 держит байты как есть: кириллица в
    комментариях цела"""
    return on_top(raw.decode('latin-1')).encode('latin-1')


def in_mod(vpkroot: Path) -> None:
    """То же во всех VMT собираемого мода: ключи дописывает и сама сборка"""
    for vmt in (Path(vpkroot) / 'materials').rglob('*.vmt'):
        raw = vmt.read_bytes()
        fixed = on_top_bytes(raw)
        if fixed != raw:
            vmt.write_bytes(fixed)
            logger.info(f'[VMT] {vmt.name}: {FIRST} поставлен первым')
