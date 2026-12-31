"""
Быстрый PNG для превью: сжатие полосами в несколько потоков

Pillow сжимает PNG одним потоком и перебирает фильтры строк: текстура 2048
стоит 150-220 мс, и уровень сжатия это почти не меняет. Здесь фильтр один
(Up, разность с верхней строкой, считается numpy), а поток deflate режется на
полосы, которые сжимаются одновременно: zlib отпускает GIL. Полосы стыкуются
полным сбросом (Z_FULL_FLUSH), так собирает поток и pigz

Файл выходит на четверть больше, чем у Pillow. Он временный и читается с
этой же машины
"""

from __future__ import annotations

import os
import struct
import zlib
from concurrent.futures import ThreadPoolExecutor
from typing import Sequence, Tuple

import numpy as np

_SIGNATURE = b"\x89PNG\r\n\x1a\n"
#: Заголовок потока zlib: deflate, окно 32 КБ, самый быстрый уровень
_ZLIB_HEADER = b"\x78\x01"
_FILTER_UP = 2
#: Тип цвета PNG по числу каналов: RGB и RGBA
_COLOR_TYPE = {3: 2, 4: 6}
_LEVEL = 1
#: Меньше этого полосы не окупают раздачу по потокам
_MIN_STRIPE = 256 * 1024

_WORKERS = max(1, min(8, os.cpu_count() or 1))
_pool = ThreadPoolExecutor(max_workers=_WORKERS, thread_name_prefix="png")


def save(image, target) -> None:
    """Картинка PIL в файл: путь или открытый на запись"""
    if image.mode != "RGB":
        image = image.convert("RGBA")
    png = _encode(image.tobytes(), *image.size, len(image.mode))
    if hasattr(target, "write"):
        target.write(png)
        return
    with open(target, "wb") as f:
        f.write(png)


def encode_rgba(rgba: bytes, width: int, height: int) -> bytes:
    """PNG из сырых RGBA-байтов (по 4 на пиксель, строками сверху вниз)"""
    return _encode(rgba, width, height, 4)


def _encode(pixels: bytes, width: int, height: int, channels: int) -> bytes:
    body = pixel_data(pixels, width, height, channels)
    header = struct.pack(">IIBBBBB", width, height, 8, _COLOR_TYPE[channels], 0, 0, 0)
    return b"".join((_SIGNATURE, _chunk(b"IHDR", header),
                     _chunk(b"IDAT", body), _chunk(b"IEND", b"")))


def pixel_data(pixels: bytes, width: int, height: int, channels: int = 4) -> bytes:
    """Сжатые пиксели: то, что лежит в IDAT, а у кадра APNG в fdAT"""
    if width <= 0 or height <= 0 or len(pixels) != width * height * channels:
        raise ValueError(f"pixels {len(pixels)} != {width}x{height}x{channels}")
    rows = np.frombuffer(pixels, np.uint8).reshape(height, width * channels)
    raw = np.empty((height, width * channels + 1), np.uint8)
    raw[:, 0] = _FILTER_UP
    raw[0, 1:] = rows[0]                 # над первой строкой - нули
    np.subtract(rows[1:], rows[:-1], out=raw[1:, 1:])
    data = memoryview(raw).cast("B")

    count = max(1, min(_WORKERS, len(data) // _MIN_STRIPE))
    step = -(-len(data) // count)
    stripes = [data[i:i + step] for i in range(0, len(data), step)]

    def squeeze(index: int) -> bytes:
        packer = zlib.compressobj(_LEVEL, zlib.DEFLATED, -zlib.MAX_WBITS)
        last = index == len(stripes) - 1
        return packer.compress(stripes[index]) + packer.flush(
            zlib.Z_FINISH if last else zlib.Z_FULL_FLUSH)

    packed = (list(_pool.map(squeeze, range(len(stripes)))) if len(stripes) > 1
              else [squeeze(0)])
    return b"".join((_ZLIB_HEADER, *packed, struct.pack(">I", zlib.adler32(data))))


class ApngWriter:
    """
    Пишет APNG кадр за кадром, не держа их в памяти

    Pillow пишет APNG только целиком и молча склеивает одинаковые кадры подряд.
    Частота у VTF одна на всю анимацию, и после такой склейки движение сбивается

    Первый кадр идёт в IDAT, остальные в fdAT, все целые и одного размера
    """

    def __init__(self, fp, size: Tuple[int, int], count: int, mode: str = "RGBA"):
        self._fp = fp
        self._size = size
        self._mode = mode
        self._seq = 0
        self._written = 0
        fp.write(_SIGNATURE)
        fp.write(_chunk(b"IHDR", struct.pack(">IIBBBBB", *size, 8, _COLOR_TYPE[len(mode)], 0, 0, 0)))
        fp.write(_chunk(b"acTL", struct.pack(">II", count, 0)))

    def _next_seq(self) -> bytes:
        self._seq += 1
        return struct.pack(">I", self._seq - 1)

    def add(self, frame, delay_ms: float) -> None:
        if frame.size != self._size:
            raise ValueError("кадр APNG не того размера")
        self._fp.write(_chunk(b"fcTL", self._next_seq() + struct.pack(
            ">IIIIHHBB", *self._size, 0, 0, max(1, min(65535, round(delay_ms))), 1000, 0, 0)))
        data = pixel_data(frame.convert(self._mode).tobytes(), *self._size, len(self._mode))
        if self._written:
            self._fp.write(_chunk(b"fdAT", self._next_seq() + data))
        else:
            self._fp.write(_chunk(b"IDAT", data))
        self._written += 1

    def close(self) -> None:
        self._fp.write(_chunk(b"IEND", b""))


def save_animation(frames: Sequence, path, delays: Sequence[float]) -> None:
    """Кадры PIL одного размера в APNG, каждый на своём месте"""
    with open(path, "wb") as fp:
        writer = ApngWriter(fp, frames[0].size, len(frames),
                            "RGB" if frames[0].mode == "RGB" else "RGBA")
        for frame, delay in zip(frames, delays):
            writer.add(frame, delay)
        writer.close()


def _chunk(kind: bytes, data: bytes) -> bytes:
    return b"".join((struct.pack(">I", len(data)), kind, data,
                     struct.pack(">I", zlib.crc32(data, zlib.crc32(kind)))))
