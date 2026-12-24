"""
Узор блеска наружу и обратно: код или файл для обмена и гифка прохода

Код и файл `.tf2sheen` - одно и то же: метка формата и сжатый JSON в base64.
Картинки слоёв лежат внутри, поэтому узор открывается на чужом компьютере.
Присланному не верим: распаковка ограничена, картинки проверяет Pillow, а
пути к файлам из чужого узора отбрасываются
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import io
import json
import re
import tempfile
import zlib
from pathlib import Path

import numpy as np

from src.services import sheen_builder as sb

PREFIX = "TF2SHEEN1."
SUFFIX = ".tf2sheen"
#: Столько код весит самое большее до распаковки и после
MAX_CODE = 32 << 20
_MAX_JSON = 48 << 20
_MAX_PIXELS = 64_000_000
_IMAGE_KEY = re.compile(r"[0-9a-f]{16}\.(png|jpg|gif|bmp|webp|tga)")
_KINDS = {"PNG": "png", "JPEG": "jpg", "MPO": "jpg", "GIF": "gif", "BMP": "bmp", "WEBP": "webp", "TGA": "tga"}


def pack(spec: dict, name: str, length: float) -> str:
    """Узор одной строкой вместе с картинками слоёв"""
    spec = sb.clean_spec(spec)
    images = {}
    for layer in spec["layers"]:
        if layer["type"] != "image":
            continue
        path = sb.resolve_image(layer["image"])
        layer["image"] = ""
        if path:
            raw = path.read_bytes()
            kind = _image_kind(raw)
            if kind:
                key = f"{hashlib.sha1(raw).hexdigest()[:16]}.{kind}"
                images[key] = base64.b64encode(raw).decode()
                layer["image"] = key
    blob = json.dumps({"name": str(name)[:60], "length": float(length), "spec": spec, "images": images},
                      ensure_ascii=False, separators=(",", ":")).encode()
    code = PREFIX + base64.urlsafe_b64encode(zlib.compress(blob, 9)).decode()
    # Проверка та же, что у получателя: иначе файл сохранился бы, а не открылся
    if len(code) > MAX_CODE or len(blob) > _MAX_JSON:
        raise ValueError("картинки слоёв слишком тяжёлые для обмена")
    return code


def unpack(code: str) -> dict:
    """{'name', 'length', 'spec'} из чужого кода. Не узор - ValueError"""
    text = "".join(str(code or "").split())
    if not text.startswith(PREFIX) or len(text) > MAX_CODE:
        raise ValueError("это не код узора")
    try:
        opened = zlib.decompressobj()
        blob = opened.decompress(base64.urlsafe_b64decode(text[len(PREFIX):]), _MAX_JSON)
        if not opened.eof:
            raise ValueError("узор обрезан или слишком большой")
        data = json.loads(blob)
        length = min(8.0, max(1.0, float(data.get("length") or 2.5)))
        name, spec = str(data.get("name") or ""), sb.clean_spec(data.get("spec"))
    except (binascii.Error, zlib.error, UnicodeDecodeError, json.JSONDecodeError, RecursionError,
            AttributeError, TypeError) as exc:
        raise ValueError("код узора повреждён") from exc
    images = data.get("images")
    images = images if isinstance(images, dict) else {}
    for layer in spec["layers"]:
        if layer["type"] == "image":
            layer["image"] = _unpack_image(layer["image"], images)
    return {"name": re.sub(r"[\x00-\x1f]", " ", name).strip()[:60], "length": length, "spec": spec}


def _image_kind(raw: bytes) -> str:
    """Расширение картинки по содержимому, пусто - не картинка или огромная"""
    from PIL import Image

    try:
        with Image.open(io.BytesIO(raw)) as img:
            if img.width * img.height > _MAX_PIXELS:
                return ""
            img.load()
            return _KINDS.get(img.format or "", "")
    except Exception:                                      # noqa: BLE001 - чужой файл ломается как угодно
        return ""


def _unpack_image(key: str, images: dict) -> str:
    """Картинка слоя во временной папке, пусто - её нет или она не читается"""
    if not _IMAGE_KEY.fullmatch(key) or not isinstance(images.get(key), str):
        return ""
    try:
        raw = base64.b64decode(images[key], validate=True)
    except binascii.Error:
        return ""
    kind = _image_kind(raw)
    if not kind:
        return ""
    out = Path(tempfile.gettempdir()) / "tf2sg_sheen_in" / f"{hashlib.sha1(raw).hexdigest()[:16]}.{kind}"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(raw)
    return str(out)


def file_name(name: str, suffix: str) -> str:
    """Имя файла из имени узора: без знаков, которые Windows не примет"""
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(name or "")).strip(" .")[:60]
    if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)", safe):
        safe = "_" + safe
    return (safe or "sheen") + suffix


def free_path(folder: Path, name: str) -> Path:
    """Свободное имя в папке: прошлый экспорт не затирается"""
    path, n = folder / name, 2
    while path.exists():
        path = folder / f"{Path(name).stem} ({n}){Path(name).suffix}"
        n += 1
    return path


def save_gif(spec: dict, count: int, aspect: float, out: Path, width: int = 480) -> None:
    """Проход гифкой на тёмном металле, как на плитке конструктора"""
    from PIL import Image

    from src.services import sheen_palette

    palette = sheen_palette.classify(sb.clean_spec(spec))
    tint = np.float32(sheen_palette.tint(palette, 1))
    height = max(40, round(width / aspect))
    back = sheen_palette.linear(np.linspace((74, 79, 85), (44, 47, 51), height)[:, None] / 255)
    frames = []
    for mask in sb.iter_frames(spec, count, aspect, palette=palette):
        pic = np.asarray(Image.fromarray(mask[..., :3]).resize((width, height), Image.BILINEAR), np.float32)
        light = sheen_palette.linear(pic / 255)
        cover = (light[..., :1] * tint.max()).clip(0, 1)
        shown = sheen_palette.srgb(back * (1 - cover) + (light * tint).clip(0, 1) * cover)
        frames.append(Image.fromarray((shown * 255).clip(0, 255).astype(np.uint8)))
    out.parent.mkdir(parents=True, exist_ok=True)
    # Одна таблица цветов на все кадры: у своей на каждый кадр цвета дрожат
    strip = Image.new("RGB", (width, height * 8))
    for i in range(8):
        strip.paste(frames[(i + 1) * (len(frames) - 1) // 9], (0, i * height))
    table = strip.quantize(255)
    frames = [f.quantize(palette=table) for f in frames]
    frames[0].save(out, save_all=True, append_images=frames[1:], duration=1000 // sb.FPS, loop=0)
