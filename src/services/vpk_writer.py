"""
Запись VPK без vpk.exe: тот же формат, что у него (версия 2, один файл)

Файл читается дважды: контрольная сумма всего архива считается от начала, а
каталог в начале известен только после данных
"""

from __future__ import annotations

import hashlib
import struct
import zlib
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Tuple

_SIGNATURE = 0x55AA1234
_HEADER = struct.Struct("<7I")
#: crc, длина начала, номер архива, смещение, длина, конец записи
_ENTRY = struct.Struct("<IHHIIH")
#: Данные лежат в самом файле, а не в соседнем _000.vpk
_EMBEDDED = 0x7FFF
_MD5 = 16
#: Смещение в записи каталога - 32 бита
MAX_DATA = 0xFFFFFFFF


class TooBig(ValueError):
    """Данные не помещаются в один архив"""


def write(target: Path, files: Iterable[Tuple[str, Callable[[], bytes]]]) -> int:
    """Пишет архив из пар (путь, как прочитать содержимое). Ответ - сколько
    файлов записано. Пути не должны повторяться"""
    files = list(files)
    groups = _grouped([path for path, _read in files])
    entries: Dict[str, bytes] = {path: bytes(_ENTRY.size) for path, _read in files}
    start = _HEADER.size + len(_tree(groups, entries))
    with open(target, "w+b") as out:
        out.seek(start)
        at = 0
        for path, read in files:
            data = read()
            if at + len(data) > MAX_DATA:
                raise TooBig(path)
            entries[path] = _ENTRY.pack(zlib.crc32(data), 0, _EMBEDDED, at, len(data), 0xFFFF)
            out.write(data)
            at += len(data)
        tree = _tree(groups, entries)
        out.seek(0)
        out.write(_HEADER.pack(_SIGNATURE, 2, len(tree), at, 0, 3 * _MD5, 0))
        out.write(tree)
        out.seek(0, 2)
        out.write(hashlib.md5(tree).digest() + hashlib.md5(b"").digest())
        out.seek(0)
        whole = hashlib.file_digest(out, "md5").digest()
        out.seek(0, 2)
        out.write(whole)
    return len(files)


def _grouped(paths: List[str]) -> Dict[bytes, Dict[bytes, List[Tuple[bytes, str]]]]:
    """{расширение: {папка: [(имя, путь)]}}. Пустое в формате пишется пробелом"""
    out: Dict[bytes, Dict[bytes, List[Tuple[bytes, str]]]] = {}
    for path in paths:
        folder, _, file = path.rpartition("/")
        name, _, ext = file.rpartition(".")
        if not name:
            name, ext = file, ""
        key = [(part or " ").encode("utf-8") for part in (ext, folder, name)]
        out.setdefault(key[0], {}).setdefault(key[1], []).append((key[2], path))
    return out


def _tree(groups: Dict[bytes, Dict[bytes, List[Tuple[bytes, str]]]],
          entries: Dict[str, bytes]) -> bytes:
    out: List[bytes] = []
    for ext, folders in groups.items():
        out += (ext, b"\0")
        for folder, names in folders.items():
            out += (folder, b"\0")
            for name, path in names:
                out += (name, b"\0", entries[path])
            out.append(b"\0")
        out.append(b"\0")
    out.append(b"\0")
    return b"".join(out)
