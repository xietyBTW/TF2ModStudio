"""
Конструктор узора блеска Killstreak: узор из слоёв -> кадры маски

Как маска ложится на оружие (калибровка в игре, Scattergun):
плоская проекция сбоку, насквозь модели. X маски - вдоль оружия, Y - сверху
вниз, вся маска растянута на габариты модели. Поэтому слои считаются в
«пространстве оружия»: x от 0 до A (A = длина / высота), y от 0 до 1 - тогда
искры на оружии круглые, а наклон полос такой, как в превью. Квадратная
маска потом сжимается по X в A раз, а игра растягивает её обратно

Время узора - доля прохода t от 0 до 1; сколько это секунд, решает число
кадров (длина прохода в эффекте), кадры крутит прокси игры со скоростью 25 в
секунду. Кадр 0 игра не рисует - он пустой

Свои узоры живут в work/sheen_patterns/<id>.json (картинки слоёв - рядом,
в images/). В VMT стоит `tf2sg/sheen/<id>_a<A·10>_<кадров>`, файл маски
по этому имени строит сборка (sheen_patterns.materialize): правка узора
доходит до всех оружий с ним при следующей сборке

Виды слоёв и их поля - в пакете sheen_layers, здесь узор целиком: проверка,
сложение слоёв, листы превью. Готовые узоры - sheen_presets
"""

from __future__ import annotations

import hashlib
import json
import math
import secrets
from pathlib import Path
from typing import Callable, Iterable, Iterator, List, Optional

import numpy as np

from src.services import fast_png
from src.services.sheen_layers import KINDS, clean_layer, defaults as new_layer
from src.services.sheen_layers.classic import PEAK
from src.services.sheen_layers.fields import DEFAULT_STOPS, clean_finish  # noqa: F401 - часть интерфейса узора
from src.services.sheen_layers.modify import PatternFinish
from src.services.sheen_layers.picture import library_dir, resolve_image  # noqa: F401 - часть интерфейса узора
from src.services.sheen_layers.plane import Plane
from src.services.sheen_presets import GAME_PRESET, PRESETS  # noqa: F401 - часть интерфейса узора

FPS = 25                      # tf_sheen_framerate игры
#: Качество - высота маски, ширина по пропорции оружия (mask_shape)
QUALITY = {"low": 64, "medium": 128, "high": 256}
MAX_LAYERS = 16
DEFAULT_ASPECT = 3.0          # пропорция большинства стволов


def clean_spec(spec) -> dict:
    """Узор из присланного: известные типы, поля в пределах, не больше
    MAX_LAYERS слоёв. Мусор не роняет сборку - берутся умолчания"""
    spec = spec if isinstance(spec, dict) else {}
    raw = spec.get("layers")
    layers = [layer for layer in map(clean_layer, raw if isinstance(raw, list) else []) if layer]
    out = {"layers": layers[:MAX_LAYERS],
           "quality": spec.get("quality") if spec.get("quality") in QUALITY else "medium"}
    finish = clean_finish(spec.get("finish"))
    return {**out, "finish": finish} if finish else out


def mask_shape(aspect: float, quality: str = "medium") -> tuple:
    """(высота, ширина) маски. Высота - от качества, ширина - степень двойки
    по пропорции оружия: игра растягивает маску на бок оружия, и квадратная
    маска 128×128 давала на стволе 3:1 всего ~43 точки на высоту по длине"""
    h = QUALITY.get(quality, QUALITY["medium"])
    w = 2 ** int(round(math.log2(max(4.0, h * max(0.5, aspect)))))
    return h, int(min(1024, max(16, w)))


def _Layer(spec: dict, h: int, w: int, aspect: float, seconds: float = 2.4):  # noqa: N802
    """Слой, готовый к отрисовке (sheen_layers.base.Layer)"""
    return KINDS[spec["type"]](spec, h, w, aspect, seconds)


class Cancelled(Exception):
    """Расчёт кадров прерван: узор уже поменялся, результат не нужен"""


def iter_frames(spec: dict, count: int, aspect: float = DEFAULT_ASPECT,
                quality: Optional[str] = None,
                cancelled: Optional[Callable[[], bool]] = None,
                palette: str = "warm") -> Iterator[np.ndarray]:
    """Кадры маски RGBA uint8 (h×w по `mask_shape`) по одному: кадр 0
    пустой. `quality` - вместо качества узора (превью шаблонов считается
    мельче). `cancelled()` спрашивается перед каждым кадром - True
    прерывает расчёт исключением Cancelled

    Слои накладываются снизу списка вверх, как в редакторах картинок (`_blend`)

    `palette` - запись цвета (sheen_palette): в холодной красный канал несёт
    форму слоёв, а не цвет - иначе чёрный слой исчез бы из маски"""
    from src.services import sheen_palette

    spec = clean_spec(spec)
    aspect = min(12.0, max(0.5, float(aspect or DEFAULT_ASPECT)))
    h, w = mask_shape(aspect, quality or spec["quality"])
    layers = [_Layer(l, h, w, aspect, max(1, count - 2) / FPS) for l in reversed(spec["layers"]) if l["on"]]
    finish = PatternFinish(spec["finish"], Plane(h, w, aspect)) if "finish" in spec else None
    blank = np.zeros((h, w, 4), np.uint8)
    blank[..., 3] = 255
    yield blank
    # Каналом вперёд (3, h, w): у (h, w, 3) внутренний цикл numpy шёл бы
    # по трём числам, и каждая операция кадра была втрое-вчетверо дольше
    acc = np.empty((3, h, w), np.float32)
    cov = np.empty((h, w), np.float32)          # форма слоёв без цвета
    for i in range(1, count):
        if cancelled is not None and cancelled():
            raise Cancelled()
        t = (i - 1) / max(1, count - 2)
        if finish:
            t = finish.time(t)
        acc.fill(0)
        cov.fill(0)
        for layer in layers:
            a, b = layer.s["start"], layer.s["end"]
            if a <= t <= b:
                s = (t - a) / max(b - a, 1e-6)
                _blend(layer.s["blend"], acc, cov, layer.frame(s), layer, s)
            elif layer.s["blend"] == "mask":        # маска вне своего времени закрывает всё
                acc.fill(0)
                cov.fill(0)
        if palette == sheen_palette.COLD:
            acc[0] = cov
        if finish:
            for channel in acc:
                finish(channel)
        if palette == sheen_palette.MIXED:
            if finish:
                finish(cov)
            acc[:] = sheen_palette.mixed_mask(acc * (PEAK / 255), cov * (PEAK / 255)) * 255
        else:
            acc *= PEAK
        np.clip(acc, 0, 255, out=acc)
        frame = np.empty((h, w, 4), np.uint8)
        frame[..., 3] = 255
        frame[..., :3] = acc.transpose(1, 2, 0)
        yield frame


def _blend(mode: str, acc: np.ndarray, cov: np.ndarray, lum: np.ndarray, layer, s: float) -> None:
    """Слой яркости `lum` поверх собранного на месте: «светлее» - по каждому
    каналу ярчайший, «сложить» - сумма, «поверх» - закрывает нижние, «маска» -
    всё, что под слоем, видно только сквозь него, «вырезать» - наоборот"""
    if mode in ("mask", "cut"):
        keep = lum if mode == "mask" else 1 - lum
        acc *= keep
        cov *= keep
        return
    light = lum * layer.colour(s, lum)
    if layer.s.get("fill") == "image":
        lum = light.max(axis=0)                 # чёрное на картинке не светится и не темнит
    if mode == "add":
        acc += light
        cov += lum
    elif mode == "over":
        gone = 1 - lum
        acc *= gone
        acc += light
        cov *= gone
        cov += lum
    elif mode == "screen":
        acc += light * (1 - np.minimum(acc, 1))
        cov += lum * (1 - np.minimum(cov, 1))
    elif mode == "diff":
        np.abs(acc - light, out=acc)
        np.abs(cov - lum, out=cov)
    else:
        np.maximum(acc, light, out=acc)
        np.maximum(cov, lum, out=cov)


def render(spec: dict, count: int, aspect: float = DEFAULT_ASPECT,
           quality: Optional[str] = None, palette: str = "warm") -> List[np.ndarray]:
    """Все кадры маски списком (`iter_frames`) - для записи VTF"""
    return list(iter_frames(spec, count, aspect, quality, palette=palette))


#: До стольких байт маска смешанной записи лежит в моде без сжатия: её запас
#: непрозрачности усиливает и ступени DXT1, на мягких краях они видны
RAW_LIMIT = 24 << 20


def mask_raw(count: int, h: int, w: int, palette: str) -> bool:
    """Пишется ли маска без сжатия"""
    return palette == "mixed" and count * h * w * 3 <= RAW_LIMIT


def mod_bytes(count: int, aspect: float, quality: str, palette: str = "warm") -> int:
    """Сколько маска весит в моде: в DXT1 полбайта на точку, без сжатия три"""
    h, w = mask_shape(aspect, quality)
    size = count * h * w
    return size * 3 if mask_raw(count, h, w, palette) else size // 2


def write_sheet(frames: Iterable[np.ndarray], count: int, out_png: Path) -> dict:
    """Кадры одной картинкой-сеткой: {'image', 'frames', 'cols', 'cell_w',
    'cell_h'}. Кадры пишутся в лист сразу, списком не копятся: на высоком
    качестве и 8 с прохода это 200 МБ лишней памяти"""
    from PIL import Image

    sheet, h, w, cols = None, 0, 0, 1
    for i, frame in enumerate(frames):
        if sheet is None:
            h, w = frame.shape[:2]
            cols = max(1, 4096 // w)
            sheet = np.zeros((-(-count // cols) * h, min(cols, count) * w, 3), np.uint8)
        r, c = divmod(i, cols)
        sheet[r * h:(r + 1) * h, c * w:(c + 1) * w] = frame[..., :3]
    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    # Через временный файл: недописанный лист не должен попасть в кэш превью
    part = out_png.with_name(f"{out_png.stem}.{secrets.token_hex(4)}.part")
    fast_png.save(Image.fromarray(sheet), part)
    part.replace(out_png)
    return {"image": str(out_png), "frames": count, "cols": cols, "cell_w": w, "cell_h": h}


def _sheet_layout(count: int, aspect: float, quality: str, palette: str) -> dict:
    """Раскладка листа кадров: ширина листа до 4096 точек"""
    h, w = mask_shape(min(12.0, max(0.5, float(aspect or DEFAULT_ASPECT))), quality)
    return {"frames": count, "cols": max(1, 4096 // w), "cell_w": w, "cell_h": h,
            "bytes": mod_bytes(count, aspect, quality, palette)}


def preview_sheet(spec: dict, count: int, aspect: float, out_png: Path,
                  cancelled: Optional[Callable[[], bool]] = None,
                  palette: str = "warm") -> dict:
    """Кадры одной картинкой-сеткой для превью страницы - те же, что уйдут
    в мод, в том же качестве"""
    write_sheet(iter_frames(spec, count, aspect, cancelled=cancelled, palette=palette), count, out_png)
    return {"image": str(out_png), **_sheet_layout(count, aspect, clean_spec(spec)["quality"], palette)}


#: Сколько последних листов превью держать: Ctrl+Z в конструкторе
#: возвращает к ним без расчёта
PREVIEW_KEEP = 10
#: Версия отрисовки в ключе кэша превью: папка во временных файлах
#: переживает обновление приложения. Менять при правке математики кадров
RENDER_VERSION = 7


def preview(spec: dict, count: int, aspect: float, folder: Path,
            cancelled: Optional[Callable[[], bool]] = None,
            gamut_spec: Optional[dict] = None) -> dict:
    """Лист кадров для страницы (`preview_sheet`) с кэшем в `folder`: тот же
    узор с теми же файлами картинок - тот же лист, без расчёта. Лист - сама
    маска, страница показывает её так, как смешает игра, по `tint`
    (sheen_palette), `moving` - где картинка живая, `sizes` - размеры
    надписей для рамки на плитке. Запись цвета решает весь узор
    (`gamut_spec`), даже когда в превью один слой «соло»"""
    import os
    from src.services import sheen_film, sheen_palette
    from src.services.sheen_layers.picture import text_size

    spec = clean_spec(spec)
    whole = clean_spec(gamut_spec) if gamut_spec else spec
    palette = sheen_palette.classify(whole)
    facts = {"tint": sheen_palette.tint(palette, 1),
             "moving": [layer["type"] == "image" and sheen_film.is_film(
                 resolve_image(layer["image"])) for layer in whole["layers"]],
             "sizes": [text_size(layer) if layer["type"] == "text" else None for layer in whole["layers"]]}
    files = []
    for layer in spec["layers"]:
        path = resolve_image(layer.get("image", "")) if layer["type"] == "image" else None
        if path:
            st = path.stat()
            files.append([str(path), st.st_mtime_ns, st.st_size])
    key = hashlib.sha1(json.dumps([RENDER_VERSION, spec, count, aspect, files, palette, facts],
                                  sort_keys=True)
                       .encode()).hexdigest()[:16]
    folder = Path(folder)
    out = folder / f"{key}.png"
    if out.is_file():
        try:
            os.utime(out)                       # свежий - не уйдёт при чистке
            return {"image": str(out), **_sheet_layout(count, aspect, spec["quality"], palette),
                    **facts}
        except OSError:                         # соседний запрос как раз удалил
            pass
    res = {**preview_sheet(spec, count, aspect, out, cancelled, palette), **facts}
    # Чистят и параллельные запросы: файл может пропасть между glob и stat
    def age(p: Path) -> float:
        try:
            return p.stat().st_mtime
        except OSError:
            return 0.0
    for old in sorted(folder.glob("*.png"), key=age, reverse=True)[PREVIEW_KEEP:]:
        old.unlink(missing_ok=True)
    return res


def thumbnail(spec: dict, aspect: float, out: Path) -> str:
    """Карточка узора: самый яркий кадр прохода, а в .webp - весь проход"""
    from PIL import Image

    frames = iter_frames(spec, 31, aspect, "low")
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.suffix == ".webp":
        first, *rest = (Image.fromarray(f[..., :3].copy()) for f in frames)
        first.save(out, save_all=True, append_images=rest, duration=80, loop=0, quality=70, method=0)
    else:
        best = max(frames, key=lambda f: int(f[..., :3].sum()))
        Image.fromarray(best[..., :3]).save(out)
    return str(out)
