"""Слои из готового рисунка: картинка или гифка и надпись"""

from __future__ import annotations

import functools
import math
from pathlib import Path
from typing import Optional

import numpy as np

from src.services.sheen_layers.base import Layer, register
from src.services.sheen_layers.fields import times
from src.services.sheen_layers.plane import band, paste
from src.shared.logging_config import get_logger

logger = get_logger(__name__)

#: Картинка слоя хранится не крупнее ~1 Мп: маска не бывает больше
#: 1024×256, и такой запас покрывает любую пропорцию картинки до 16:1
_SOURCE_PIXELS = 1 << 20

#: Место на оружии: рамка на превью правит эти же поля
_PLACE = [
    ("scale", "range", 1.0, 0.1, 2, 0.05, ("Размер", "Size")),
    # Ширина и высота по отдельности: их меняет рамка на превью
    ("wide", "free", 1.0, 0.02, 40, None, ("Пропорции", "Proportions")),
    ("tall", "free", 1.0, 0.02, 40, None, ("Пропорции", "Proportions")),
    ("pos_x", "range", 0.5, 0, 1, 0.01, ("Положение по длине", "Position along")),
    ("pos_y", "range", 0.5, 0, 1, 0.01, ("Положение по высоте", "Position up and down")),
    ("rot", "range", 0, -180, 180, 1, ("Поворот, °", "Rotation, °")),
    # Узор проходит оружие насквозь, и с другого бока он зеркальный
    ("side", "choice", "right", ("right", "left"), None, None, ("Читается", "Reads from")),
]
_SIDES = {"right": ("Справа", "The right"), "left": ("Слева, от первого лица", "The left, first person")}


def library_dir() -> Path:
    """work/sheen_patterns - рядом с работами (у dev-сервера своя папка)"""
    from src.services import work_store
    return (Path(work_store.WORK_DIR) / "sheen_patterns").resolve()


def resolve_image(value: str) -> Optional[Path]:
    """Файл картинки слоя, всегда абсолютным путём: в библиотеке узор
    хранит её как images/<файл>, страница присылает полный путь

    Абсолютным - обязательно: в приложении папка работ задана относительно
    (data_dir() = "."), и относительный путь, отданный странице, при
    следующем превью искался уже внутри библиотеки - картинка пропадала"""
    if not value:
        return None
    p = Path(value)
    if not p.is_absolute():
        inside = library_dir() / value
        p = inside if inside.is_file() else p
    p = p.resolve()
    return p if p.is_file() else None


@functools.lru_cache(maxsize=16)
def source(path: str, _mtime_ns: int, _size: int):
    """Картинка слоя RGBA, уже уменьшенная. Кэш по пути, времени и размеру
    файла: без него каждая правка узора заново декодировала все картинки
    (8000×8000 PNG - 2.5 с, восемь слоёв - больше 10 с на одно превью)"""
    from PIL import Image, ImageOps

    def fit(width: int, height: int) -> tuple:
        k = min(1.0, math.sqrt(_SOURCE_PIXELS / max(1, width * height)))
        return max(1, math.ceil(width * k)), max(1, math.ceil(height * k))

    with Image.open(path) as src:
        src.draft(src.mode, fit(src.width, src.height))   # JPEG декодируется сразу мельче
        img = ImageOps.exif_transpose(src).convert("RGBA")
    size = fit(img.width, img.height)
    return img if size == img.size else img.resize(size, Image.LANCZOS, reducing_gap=3.0)


def placed(layer: dict, src, h: int, w: int, aspect: float) -> tuple:
    """Рисунок слоя в маске: (покрытие h×w, цвет 3×h×w), всё 0…1 и цвет уже
    умножен на покрытие. «Целиком» - с пропорцией картинки на оружии,
    «растянуть» - на весь бок, потом размер, поворот (по часовой, как на
    плитке превью) и положение центра"""
    from PIL import Image

    if layer.get("side") == "left":
        src = src.transpose(Image.FLIP_LEFT_RIGHT)
    # Холст в пропорции оружия, потом он приводится к маске - на оружии
    # игра растянет её обратно в пропорцию
    cw, ch = max(1, int(round(h * aspect))), h
    if layer.get("fit") == "stretch":
        bw, bh = cw, ch
    else:
        k = min(cw / src.width, ch / src.height)
        bw, bh = src.width * k, src.height * k
    # Крупнее трёх боков оружия не бывает (sheen-resize.js): дальше только память
    zoom = float(layer.get("scale", 1.0))
    size = (max(1, int(min(bw * zoom * layer.get("wide", 1), cw * 3))),
            max(1, int(min(bh * zoom * layer.get("tall", 1), ch * 3))))
    pic = src.resize(size, Image.LANCZOS)
    # Поворот - на холсте в пропорции оружия: точки там квадратные на его
    # боку, и картинка не перекашивается
    rot = float(layer.get("rot", 0) or 0)
    if rot:
        pic = pic.rotate(-rot, Image.BICUBIC, expand=True)
    canvas = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    # floor, как у (cw - w) // 2: узоры старых работ по центру не сдвигаются
    canvas.paste(pic, (math.floor(float(layer.get("pos_x", 0.5)) * cw - pic.width / 2),
                       math.floor(float(layer.get("pos_y", 0.5)) * ch - pic.height / 2)))
    arr = np.asarray(canvas.resize((w, h), Image.LANCZOS), np.float32) / 255
    cover = np.ascontiguousarray(arr[..., 3])
    rgb = np.moveaxis(arr[..., :3], -1, 0) * cover          # (3, h, w), см. sheen_builder.iter_frames
    if layer.get("invert") == "yes":
        rgb = cover - rgb
    return cover, rgb


class _Revealed(Layer):
    """Рисунок, который проявляется полосой, вспышкой или стоит всё время"""

    pic: Optional[np.ndarray] = None

    def envelope(self, s: float, phase: float) -> float:
        # Полоса и вспышка входят и выходят сами
        return super().envelope(s, phase) if self.s["mode"] not in ("reveal", "flash") else float(self.s["power"])

    def draw(self, s: float) -> np.ndarray:
        if self.pic is None:
            return self.blank()
        mode = self.s["mode"]
        if mode == "flash":
            return self.pic * np.float32(np.sin(np.pi * s) ** 2)
        if mode == "reveal":
            q, front = self.moving(s)
            return self.pic * band(q, front, self.s["width"], 1.0)
        return self.pic


@register
class Picture(_Revealed):
    kind = "image"
    label = ("Картинка", "Picture")
    section = "shapes"
    fields = [
        ("image", "image", "", None, None, None, ("Картинка", "Picture")),
        ("mode", "choice", "reveal", ("reveal", "flash", "still"), None, None,
         ("Как появляется", "How it shows")),
        ("play", "choice", "own", ("own", "span"), None, None, ("Скорость гифки", "GIF speed")),
        ("angle", "angle", 0, 0, 359, 1, ("Направление", "Direction")),
        ("width", "range", 0.6, 0.05, 3, 0.05, ("Ширина проявления", "Reveal width")),
        ("fit", "choice", "fit", ("fit", "stretch"), None, None, ("Размещение", "Placement")),
        *_PLACE,
        ("invert", "choice", "no", ("no", "yes"), None, None, ("Негатив", "Invert")),
    ]
    main = ("image", "mode", "play", "angle", "width", "scale", "side", "wide")
    ideas = [
        (("Крупнее", "Bigger"), {"scale": times(1.6)}),
        (("Мельче", "Smaller"), {"scale": times(0.6)}),
        (("Полосой", "With a stripe"), {"mode": "reveal"}),
        (("Вспышкой", "As a flash"), {"mode": "flash"}),
        (("Всё время", "All the time"), {"mode": "still"}),
        (("Рядами", "In rows"), {"tile_x": 3, "tile_y": 2}),
    ]
    labels = _SIDES
    fresh = {"side": "left"}

    def prepare(self) -> None:
        self.film = self.shown = None               # гифка и её кадр, что сейчас в pic
        try:
            self._open()
        except Exception as exc:                       # noqa: BLE001
            logger.warning(f"[sheen] картинка слоя не читается: {exc}")

    def _open(self) -> None:
        from src.services import sheen_film

        path = resolve_image(self.s.get("image", ""))
        if not path:
            return
        st = path.stat()
        key = str(path), st.st_mtime_ns, st.st_size
        self.film = sheen_film.load(*key)
        self._show(self.film.frames[0] if self.film else source(*key))

    def _show(self, src) -> None:
        """Картинка или кадр гифки - в яркость и цвет слоя"""
        if src is self.shown:
            return
        self.shown = src
        cover, rgb = placed(self.s, src, self.h, self.w, self.aspect)
        if self.s.get("fill") == "image":
            # Яркость - покрытие, цвет - сама картинка (без покрытия)
            self.pic = cover
            self.own_rgb = np.divide(rgb, cover, out=np.zeros_like(rgb), where=cover > 1e-4)
        else:
            self.pic = 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]   # как Pillow «L»

    def draw(self, s: float) -> np.ndarray:
        if self.film:
            length = self.film.ends[-1]
            self._show(self.film.at(s * length * 0.9999 if self.s["play"] == "span" else s * self.seconds))
        return super().draw(s)


#: Шрифты надписи: файлы Windows по порядку, «tf2» берётся из папки игры
FONTS = {
    "tf2": ("tf2build.ttf", "impact.ttf"), "bold": ("arialbd.ttf", "DejaVuSans-Bold.ttf"),
    "poster": ("impact.ttf", "arialbd.ttf"), "mono": ("consolab.ttf", "consola.ttf", "DejaVuSansMono.ttf"),
}


def _font(name: str, size: int):
    from PIL import ImageFont

    from src.config.app_config import AppConfig

    root = (AppConfig.load_config().get("tf2_game_folder") or "").strip()
    for file in FONTS[name]:
        tries = [str(Path(root) / "tf" / "resource" / file)] if root and file.startswith("tf2") else []
        for path in (*tries, file):
            try:
                return ImageFont.truetype(path, size)
            except (OSError, ValueError):
                continue
    return ImageFont.load_default(size)


@functools.lru_cache(maxsize=16)
def lettering(text: str, font: str):
    """Надпись белым на прозрачном, обрезана по буквам. None - рисовать нечего"""
    from PIL import Image, ImageDraw

    face = _font(font, 160)
    left, top, right, bottom = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), text, font=face)
    if right - left < 1 or bottom - top < 1:
        return None
    mask = Image.new("L", (min(8192, int(right - left) + 8), int(bottom - top) + 8))
    ImageDraw.Draw(mask).text((4 - left, 4 - top), text, font=face, fill=255)
    img = Image.new("RGBA", mask.size, (255, 255, 255, 0))
    img.putalpha(mask)
    return img


def text_size(layer: dict) -> Optional[list]:
    """Размер надписи до вписывания, None - места на плитке у неё нет:
    пустая или бежит по всей длине"""
    if layer["mode"] == "run" or not layer["text"].strip():
        return None
    img = lettering(layer["text"], layer["font"])
    return list(img.size) if img else None


@register
class Text(_Revealed):
    kind = "text"
    label = ("Надпись", "Text")
    section = "shapes"
    fields = [
        ("text", "text", "TF2", None, None, None, ("Надпись", "Text")),
        ("font", "choice", "tf2", tuple(FONTS), None, None, ("Шрифт", "Font")),
        ("mode", "choice", "run", ("run", "type", "reveal", "flash", "still"), None, None,
         ("Как появляется", "How it shows")),
        ("angle", "angle", 0, 0, 359, 1, ("Направление", "Direction")),
        ("width", "range", 0.8, 0.05, 3, 0.05, ("Ширина проявления", "Reveal width")),
        *_PLACE,
    ]
    main = ("text", "font", "mode", "angle", "width", "scale", "side", "wide")
    ideas = [
        (("Крупнее", "Bigger"), {"scale": times(1.6)}),
        (("Мельче", "Smaller"), {"scale": times(0.6)}),
        (("Бегущей строкой", "Ticker"), {"mode": "run"}),
        (("По буквам", "Letter by letter"), {"mode": "type"}),
        (("Вспышкой", "As a flash"), {"mode": "flash"}),
        (("Строками", "In lines"), {"tile_y": 3}),
    ]
    labels = {**_SIDES, "tf2": ("Из игры", "Game font"), "bold": ("Жирный", "Bold"), "poster": ("Плакатный", "Poster"),
              "mono": ("Печатный", "Typewriter"), "run": ("Бегущей строкой", "Running line"),
              "type": ("По буквам", "Letter by letter")}
    defaults = {"scale": 0.8, "side": "left"}

    def prepare(self) -> None:
        img = lettering(self.s["text"], self.s["font"]) if self.s["text"].strip() else None
        self.strip = None
        if img is None:
            return
        if self.s["mode"] != "run":
            self.pic = placed(self.s, img, self.h, self.w, self.aspect)[0]
            return
        # Бегущая строка высотой с оружие при любой длине: «целиком» ужала бы её
        high = float(self.s["scale"]) * float(self.s["tall"])
        self.long = min(60.0, img.width / img.height * float(self.s["scale"]) * float(self.s["wide"]))
        size = max(1, round(self.long * self.plane.px_x)), max(1, round(high * self.plane.px_y))
        self.strip = np.asarray(img.getchannel("A").resize(size), np.float32) / 255
        self.way = -1
        if self.s["side"] == "left":
            self.strip, self.way = self.strip[:, ::-1], 1

    def draw(self, s: float) -> np.ndarray:
        if self.strip is not None:
            out = self.blank()
            path = self.aspect / 2 + self.long / 2 + 0.05
            at = self.aspect / 2 + self.way * (2 * s - 1) * path
            paste(out, self.strip, round(at * self.plane.px_x), round(float(self.s["pos_y"]) * self.h), 1.0)
            return out
        if self.pic is not None and self.s["mode"] == "type":
            # Буквы открываются по порядку чтения, вся надпись остаётся на виду
            q = self.x / np.float32(self.aspect)
            q = 1 - q if self.s["side"] == "left" else q
            return self.pic * np.clip((min(1.0, s * 1.5) * 1.1 - q) * 40, 0, 1)
        return super().draw(s)
