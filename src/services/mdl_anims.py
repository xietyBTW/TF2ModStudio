"""
Анимации прямо из MDL, без Crowbar

Сценам нужна одна-две последовательности модели анимаций класса, а Crowbar
выписывает их все: до 160 МБ текста и десять секунд ожидания. Здесь папка
распаковки собирается той же формы, но SMD в ней появляются по одному, когда
их спросят (`AnimSequence.exists`)

В папке лежат QC только с $sequence, копия MDL и уже спрошенные SMD. Для
сборки мода она не годится: геометрии, $definebone и смешанных
последовательностей в ней нет. У ходьбы и бега нет смещения вперёд, которое
игра хранит отдельно от кадров: персонаж шагает на месте

Чего модуль не читает (внешний .ani, другая версия MDL), то он называет
`Unsupported`, и модель распаковывает Crowbar
"""

from __future__ import annotations

import os
import struct
import threading
from functools import lru_cache
from typing import Dict, List, NamedTuple, Optional, Tuple

import numpy as np

from src.shared.logging_config import get_logger

logger = get_logger(__name__)

#: Копия модели в папке. Своё расширение, чтобы её не приняли за игровую
SOURCE_EXT = ".anims"

_VERSIONS = (44, 45, 46, 47, 48, 49)
_BONE, _ANIM, _SEQUENCE, _EVENT = 216, 100, 212, 80
_LOOPING, _DELTA = 0x1, 0x4
#: Флаги дорожки кости (mstudioanim_t)
_RAW_POS, _RAW_ROT, _ANIM_POS, _ANIM_ROT, _DELTA_BONE, _RAW_ROT2 = 1, 2, 4, 8, 16, 32
#: Событие названо строкой, а не номером
_NAMED_EVENT = 1 << 10


class Unsupported(ValueError):
    """Модель устроена не так, как умеет модуль"""


class _Bone(NamedTuple):
    name: str
    parent: int
    pos: np.ndarray
    rot: np.ndarray
    pos_scale: np.ndarray
    rot_scale: np.ndarray


class MdlAnims:
    """Таблицы модели анимаций. Кадры считаются по запросу"""

    def __init__(self, data: bytes):
        self._data = data
        try:
            self._read_tables()
        except (struct.error, ValueError, IndexError) as exc:
            raise Unsupported(str(exc)) from exc

    def _int(self, offset: int) -> int:
        return struct.unpack_from("<i", self._data, offset)[0]

    def _text(self, offset: int) -> str:
        return self._data[offset:self._data.index(b"\0", offset)].decode("latin-1")

    def _read_tables(self) -> None:
        if self._data[:4] != b"IDST" or self._int(4) not in _VERSIONS:
            raise Unsupported("not an MDL of a known version")
        count, start = self._int(156), self._int(160)
        self.bones: List[_Bone] = []
        for at in range(start, start + count * _BONE, _BONE):
            f = np.array(struct.unpack_from("<17f", self._data, at + 32), np.float64)
            self.bones.append(_Bone(self._text(at + self._int(at)), self._int(at + 4),
                                    f[0:3], f[7:10], f[10:13], f[13:16]))
        count, start = self._int(180), self._int(184)
        #: {имя анимации в нижнем регистре: смещение записи}
        self.anims: Dict[str, int] = {}
        self._anim_at = [start + i * _ANIM for i in range(count)]
        for at in self._anim_at:
            if any(block for block, _where in self._sections(at)):
                raise Unsupported("animations are in an external .ani")
            self.anims.setdefault(self._anim_name(at).lower(), at)
        if not (self.bones and self.anims):
            raise Unsupported("no animations")

    def _anim_name(self, at: int) -> str:
        return self._text(at + self._int(at + 4)).lstrip("@")

    def _sections(self, at: int) -> List[Tuple[int, int]]:
        """[(номер блока .ani, смещение)] - длинная анимация порезана на куски"""
        size, frames = self._int(at + 84), self._int(at + 16)
        if not size:
            return [struct.unpack_from("<2i", self._data, at + 52)]
        return [struct.unpack_from("<2i", self._data, at + self._int(at + 80) + i * 8)
                for i in range((frames + size - 1) // size)]

    # Каталог

    def qc(self, anims_dir: str) -> str:
        """$sequence в той записи, которую читает `weapon_anim_catalog`"""
        out = []
        count, start = self._int(188), self._int(192)
        for at in range(start, start + count * _SEQUENCE, _SEQUENCE):
            index = struct.unpack_from("<h", self._data, at + self._int(at + 60))[0]
            anim = self._anim_at[index]
            # Своё SMD есть у последовательности из одной анимации: такую
            # studiomdl называет с @. Остальные собраны из именованных $animation
            if self._int(at + 56) != 1 or self._data[anim + self._int(anim + 4)] != ord("@"):
                continue
            lines = [f'$sequence "{self._text(at + self._int(at + 4))}" {{',
                     f'\t"{anims_dir}\\{self._anim_name(anim)}.smd"']
            activity = self._text(at + self._int(at + 8))
            if activity:
                lines.append(f'\tactivity "{activity}" {self._int(at + 20)}')
            lines += self._events(at, self._int(anim + 16))
            if self._int(at + 12) & _LOOPING:
                lines.append("\tloop")
            lines.append(f"\tfps {struct.unpack_from('<f', self._data, anim + 8)[0]:g}")
            out.append("\n".join([*lines, "}", ""]))
        return "\n".join(out)

    def _events(self, sequence: int, frames: int) -> List[str]:
        out = []
        start = sequence + self._int(sequence + 28)
        for at in range(start, start + self._int(sequence + 24) * _EVENT, _EVENT):
            if self._int(at + 8) & _NAMED_EVENT:
                cycle = struct.unpack_from("<f", self._data, at)[0]
                out.append(f"\t{{ event {self._text(at + self._int(at + 76))} "
                           f'{round(cycle * (frames - 1))} "" }}')
        return out

    # Кадры

    def frames(self, name: str) -> Optional[np.ndarray]:
        """(кадр, кость, 6): смещение и углы относительно родителя"""
        at = self.anims.get(name.lower())
        if at is None:
            return None
        count, size = self._int(at + 16), self._int(at + 84)
        delta = bool(self._int(at + 12) & _DELTA)
        rest = np.array([[0.0] * 6 if delta else [*b.pos, *b.rot] for b in self.bones])
        out = np.repeat(rest[None], count, axis=0)
        sections = self._sections(at)
        for i in range(0, count, size or count):
            self._fill(out[i:i + (size or count)], at + sections[i // size if size else 0][1])
        # Корень Crowbar доворачивает на -90 градусов вокруг Z, и сцены
        # рассчитаны на такую запись
        for bone in (i for i, b in enumerate(self.bones) if b.parent < 0):
            x = out[:, bone, 0].copy()
            out[:, bone, 0], out[:, bone, 1] = out[:, bone, 1], -x
            out[:, bone, 5] -= np.pi / 2
        return out

    def _fill(self, out: np.ndarray, at: int) -> None:
        data = self._data
        while True:
            bone, flags, step = struct.unpack_from("<BBh", data, at)
            if bone == 255:
                return
            info, here = self.bones[bone], at + 4
            base = 0.0 if flags & _DELTA_BONE else 1.0
            if flags & _RAW_ROT:
                out[:, bone, 3:] = _euler(_quat48(data, here))
                here += 6
            if flags & _RAW_ROT2:
                out[:, bone, 3:] = _euler(_quat64(data, here))
                here += 8
            if flags & _RAW_POS:
                out[:, bone, :3] = np.frombuffer(data, "<f2", 3, here)
            if flags & _ANIM_ROT:
                self._tracks(out[:, bone, 3:], here, info.rot * base, info.rot_scale)
                here += 6
            if flags & _ANIM_POS:
                self._tracks(out[:, bone, :3], here, info.pos * base, info.pos_scale)
            if not step:
                return
            at += step

    def _tracks(self, out: np.ndarray, at: int, base: np.ndarray, scale: np.ndarray) -> None:
        for axis, offset in enumerate(struct.unpack_from("<3h", self._data, at)):
            out[:, axis] = base[axis]
            if offset:
                out[:, axis] += self._values(at + offset, len(out)) * scale[axis]

    def _values(self, at: int, count: int) -> np.ndarray:
        """Дорожка: пробеги (сколько записано, сколько кадров), за концом
        записанного держится последнее значение"""
        out = np.empty(count)
        done = 0
        while done < count:
            valid, total = self._data[at], self._data[at + 1]
            if not (valid and total):
                raise ValueError("broken animation track")
            values = np.frombuffer(self._data, "<i2", valid, at + 2)
            take = min(total, count - done)
            out[done:done + take] = values[np.minimum(np.arange(take), valid - 1)]
            done += total
            at += 2 + valid * 2
        return out

    # SMD

    def smd(self, name: str) -> Optional[str]:
        """Анимация текстом SMD, как её пишет Crowbar"""
        frames = self.frames(name)
        if frames is None:
            return None
        lines = ["version 1", "nodes"]
        lines += [f'  {i} "{b.name}" {b.parent}' for i, b in enumerate(self.bones)]
        lines += ["end", "skeleton"]
        row = "\n".join(f"    {i} %.6f %.6f %.6f %.6f %.6f %.6f"
                        for i in range(len(self.bones)))
        for number, frame in enumerate(frames):
            lines += [f"  time {number}", row % tuple(frame.ravel().tolist())]
        return "\n".join([*lines, "end", ""])


def _quat48(data: bytes, at: int) -> tuple:
    x, y, z = struct.unpack_from("<3H", data, at)
    return _with_w((x - 32768) / 32768, (y - 32768) / 32768,
                   ((z & 0x7FFF) - 16384) / 16384, z >> 15)


def _quat64(data: bytes, at: int) -> tuple:
    bits = struct.unpack_from("<Q", data, at)[0]
    x, y, z = (((bits >> shift & 0x1FFFFF) - 1048576) / 1048576.5 for shift in (0, 21, 42))
    return _with_w(x, y, z, bits >> 63)


def _with_w(x: float, y: float, z: float, negative: int) -> tuple:
    w = max(0.0, 1.0 - x * x - y * y - z * z) ** 0.5
    return x, y, z, -w if negative else w


def _euler(q: tuple) -> tuple:
    x, y, z, w = q
    return (np.arctan2(2 * (y * z + w * x), 1 - 2 * (x * x + y * y)),
            np.arcsin(np.clip(2 * (w * y - x * z), -1.0, 1.0)),
            np.arctan2(2 * (x * y + w * z), 1 - 2 * (y * y + z * z)))


# Папка распаковки

def write_folder(mdl: bytes, stem: str, directory: str) -> None:
    """QC и копия модели. `Unsupported` - читать должен Crowbar"""
    text = MdlAnims(mdl).qc(f"{stem}_anims")
    with open(os.path.join(directory, stem + SOURCE_EXT), "wb") as f:
        f.write(mdl)
    with open(os.path.join(directory, stem + ".qc"), "w", encoding="utf-8") as f:
        f.write(text)


@lru_cache(maxsize=4)
def _opened(path: str, _mtime: float) -> MdlAnims:
    with open(path, "rb") as f:
        return MdlAnims(f.read())


def ensure_smd(smd_path: str) -> bool:
    """SMD последовательности лежит на диске: был там или записан сейчас"""
    if os.path.isfile(smd_path):
        return True
    folder, file = os.path.split(smd_path)
    source = folder.removesuffix("_anims") + SOURCE_EXT
    if not os.path.isfile(source):
        return False
    try:
        text = _opened(source, os.path.getmtime(source)).smd(os.path.splitext(file)[0])
        if text is None:
            return False
        os.makedirs(folder, exist_ok=True)
        # Ту же последовательность может писать соседняя сцена
        draft = f"{smd_path}.{threading.get_ident()}.tmp"
        with open(draft, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(draft, smd_path)
        return True
    except (OSError, ValueError, struct.error, IndexError) as exc:
        logger.warning(f"[anims] не прочитать {file}: {exc}")
        return os.path.isfile(smd_path)
