"""
Свои узоры блеска Killstreak: анимированная маска `$sheenmapmask`

Как это устроено в игре (source-sdk-2013: c_tf_player.cpp,
weapon_sheen_pass_ps2x.fxc):
  • прокси AnimatedWeaponSheen берёт число кадров у САМОЙ текстуры маски
    (GetNumAnimationFrames) и крутит их с tf_sheen_framerate = 25 кадров в
    секунду, паузу между проходами он сокращает с серией убийств (5 с без
    убийств, 0 с при пяти) - для своей маски всё это остаётся;
  • кадр 0 не рисуется (ShouldDrawMaterialSheen), поэтому он пустой;
  • маска умножает цвет блеска (RGB) и даёт прозрачность (красный канал),
    координата X - вдоль оружия: стоковая полоса идёт по X слева направо
    за 50 кадров шириной ~0.2, потом ~10 пустых кадров

Моды с GameBanana (Pulsing Killstreak Sheens, Sap Experimental) подменяют
общую маску effects/animatedsheen/animatedsheen0 у ВСЕГО оружия. Здесь маска
своя у материала: `$sheenmapmask "tf2sg/sheen/<узор>_<кадров>"`, а файл
по этому имени достраивает сборка (`materialize`) - хранить его не нужно,
он целиком задаётся именем
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np

from src.shared.logging_config import get_logger

logger = get_logger(__name__)

#: Готовые узоры старых работ. Эффект их не предлагает (готовые узоры -
#: шаблоны конструктора, sheen_builder.PRESETS), но на них ссылаются VMT
#: сделанных работ, поэтому маски по этим именам собираются
PATTERNS = ("double", "pulse", "pulse2", "stripes", "sparkle", "mist")

#: Старый узор -> шаблон конструктора, которым он заменён в форме эффекта
LEGACY_PRESETS = {"double": "double", "pulse": "pulse", "pulse2": "pulse",
                  "stripes": "running", "sparkle": "sparkle", "mist": "mist"}

PREFIX = "tf2sg/sheen/"
SIZE = 128
FPS = 25                       # tf_sheen_framerate игры
MIN_FRAMES, MAX_FRAMES = 26, 201
PEAK = 230                     # стоковая маска доходит до 216

#: Ровная кубмапа блеска вместо игровой cubemaps/cubemap_sheen001. Цвет
#: прохода = кубмапа x цвет x 10 x маска, а прозрачность - его яркость, у
#: игровой кубмапы почти всё тёмное (в среднем 30-60 из 255) с редкими
#: светлыми пятнами, поэтому от узора видны только куски. Серый 89 (sRGB)
#: = 0.1 линейно: x10 даёт ровно цвет блеска по всему узору
FLAT_CUBE = PREFIX + "flat"
FLAT_GREY = 89
#: Она же для смешанной записи (sheen_palette): в HDR игра читает маску без
#: sRGB, и запас непрозрачности там нужен другой
FLAT_CUBE_MIXED = PREFIX + "flatm"
STOCK_CUBE = "cubemaps/cubemap_sheen001"

#: Готовый узор: имя, «_r» - маска повёрнута (оружие длинное по Z), кадры
_NAME_RE = re.compile(r'^tf2sg/sheen/([a-z0-9]+?)(_r)?_(\d+)$')
#: `$sheenmapmask` с нашей маской: в кавычках или без, с пробелом или без,
#: с обратными слэшами, с папкой-обходом впереди (повторная упаковка)
_VMT_RE = re.compile(r'("?\$sheenmapmask"?\s*"?)((?:[\w.\\/-]*[\\/])?tf2sg[\\/]sheen[\\/]\w+?_\d+)'
                     r'(?:\.vtf)?', re.IGNORECASE)


#: `$sheenmap` с нашей ровной кубмапой (не `$sheenmapmask`)
_CUBE_RE = re.compile(r'("?\$sheenmap"?\s+"?)((?:[\w.\\/-]*[\\/])?tf2sg[\\/]sheen[\\/]flatm?)'
                      r'(?:\.vtf)?(?![\w])', re.IGNORECASE)


def is_flat_cube(name: str) -> bool:
    """`$sheenmap` - наша ровная кубмапа (в том числе уже в папке-обходе)"""
    return str(name or '').strip().lower().replace('\\', '/').endswith((FLAT_CUBE, FLAT_CUBE_MIXED))


def frames_for(seconds: float) -> int:
    """Кадров на проход заданной длины (+ пустой нулевой)"""
    return int(min(MAX_FRAMES, max(MIN_FRAMES, round(seconds * FPS) + 1)))


def texture_name(pattern: str, frames: int, rotate: bool = False) -> str:
    return f"{PREFIX}{pattern}{'_r' if rotate else ''}_{int(frames)}"


def along_height(pic):
    """
    Кадр узора для оружия, длинного по Z: длина - по вертикали маски

    Поворот, а не транспонирование: верх маски - верх оружия (наибольший Z),
    и начало узора там пускало блеск сверху вниз, а у остального оружия он
    идёт от рукояти. Картинки слоёв заодно не зеркалятся
    """
    return np.ascontiguousarray(np.transpose(pic, (1, 0, 2))[::-1])


def rotated(name: str) -> bool:
    """Маска повёрнута на 90°: оружие длинное по Z, маска лежит по X и Z
    (vmt_effects.sheen_mask_params, «stencil»), а рисуется длиной по X"""
    short = str(name or '').strip().lower().replace('\\', '/')
    m = _NAME_RE.match(short)
    if m and m.group(1) in PATTERNS:
        return bool(m.group(2))
    m = _CUSTOM_RE.match(short)
    return bool(m and m.group(3))


def parse(name: str) -> Optional[Tuple[str, int]]:
    """(узор, кадров) по имени текстуры или None - не наша / не та"""
    m = _NAME_RE.match(str(name or '').strip().lower().replace('\\', '/'))
    if not m or m.group(1) not in PATTERNS:
        return None
    frames = int(m.group(3))
    return (m.group(1), frames) if MIN_FRAMES <= frames <= MAX_FRAMES else None


#: Маска конструктора: id узора (свой u… или готовый p_…, c_…), (в моде) отпечаток
#: содержимого, пропорция, «r» - повёрнута, запись цвета (_GAMUT), «g» - без
#: цвета (красит цвет купленного блеска), кадры
_CUSTOM_RE = re.compile(
    r'^tf2sg/sheen/(u[0-9a-f]{8}|[pc]_[a-z0-9]+)(?:_h[0-9a-f]{8})?_a(\d+)(r?)([km]?)(g?)_(\d+)$')
#: Буква в имени маски: какой записью она сделана (sheen_palette)
_GAMUT = {"warm": "", "cold": "k", "mixed": "m"}


def custom_name(pattern_id: str, aspect: float, frames: int, rotate: bool = False,
                palette: str = "warm", game_tint: bool = False) -> str:
    """Имя своей маски из конструктора (_CUSTOM_RE)"""
    return (f"{PREFIX}{pattern_id}_a{int(round(max(0.5, min(12.0, aspect)) * 10))}"
            f"{'r' if rotate else ''}{'' if game_tint else _GAMUT[palette]}"
            f"{'g' if game_tint else ''}_{int(frames)}")


def game_tinted(name: str) -> bool:
    """Маска без цвета: блеск красит цвет, который игрок купил (оттенок
    ставит прокси игры AnimatedWeaponSheen, наш его не перебивает)"""
    m = _CUSTOM_RE.match(str(name or '').strip().lower().replace('\\', '/'))
    return bool(m and m.group(5))


def colourless(pic):
    """Кадр без цвета: форма узора во всех каналах. Шейдер красит маску
    оттенком по каналам, и цвет слоя смешался бы с цветом игрока"""
    pic[..., :3] = pic[..., :3].max(axis=-1, keepdims=True)
    return pic


def gamut_of(name: str) -> str:
    """Запись цвета маски конструктора (sheen_palette) по её имени"""
    m = _CUSTOM_RE.match(str(name or '').strip().lower().replace('\\', '/'))
    return next(p for p, letter in _GAMUT.items() if letter == (m.group(4) if m else ""))


def darkened(name: str) -> bool:
    """Маска чёрного блеска: узор только в красном канале"""
    return gamut_of(name) == "cold"


def parse_custom(name: str) -> Optional[Tuple[str, float, int]]:
    """(id узора, пропорция, кадров) или None"""
    m = _CUSTOM_RE.match(str(name or '').strip().lower().replace('\\', '/'))
    if not m:
        return None
    frames = int(m.group(6))
    if not MIN_FRAMES <= frames <= MAX_FRAMES:
        return None
    return m.group(1), int(m.group(2)) / 10.0, frames


def _envelope(t: float) -> float:
    """Плавно появиться и погаснуть, последние ~10 % прохода пусто, как у
    стоковой маски (пауза внутри прохода)"""
    t = min(1.0, max(0.0, t / 0.9))
    return min(1.0, t / 0.12) * min(1.0, (1 - t) / 0.2)


def _noise(size: int, cells: int, seed: int) -> np.ndarray:
    """Плавный бесшовный шум (value noise, косинусная интерполяция) 0…1"""
    rng = np.random.default_rng(seed)
    grid = rng.random((cells, cells))
    x = np.arange(size) * cells / size
    i0 = np.floor(x).astype(int) % cells
    i1 = (i0 + 1) % cells
    f = (1 - np.cos((x - np.floor(x)) * np.pi)) / 2
    rows = grid[i0] * (1 - f)[:, None] + grid[i1] * f[:, None]
    return rows[:, i0] * (1 - f)[None, :] + rows[:, i1] * f[None, :]


def _fbm(size: int, seed: int) -> np.ndarray:
    out = sum(_noise(size, c, seed + k) / (k + 1) for k, c in enumerate((4, 8, 16)))
    out -= out.min()
    return out / max(out.max(), 1e-6)


def _frame(pattern: str, t: float, u: np.ndarray, v: np.ndarray, extra) -> np.ndarray:
    """Яркость маски 0…1 в момент t (0…1 прохода)"""
    env = _envelope(t)
    if env <= 0:
        return np.zeros_like(u)
    wave = 0.03 * np.sin(v * 2 * np.pi * 1.5 + t * 6)
    if pattern == "double":
        head = -0.15 + 1.4 * t
        g1 = np.exp(-((u - head + wave) / 0.07) ** 2)
        g2 = np.exp(-((u - head + 0.32 + wave) / 0.06) ** 2)
        return np.maximum(g1, 0.75 * g2) * env
    if pattern in ("pulse", "pulse2"):
        k = 1 if pattern == "pulse" else 2
        tt = min(1.0, t / 0.9)
        beat = np.sin(np.pi * k * tt) ** 2
        # Не ровная заливка: лёгкий рисунок, иначе вспышка выглядит плоской
        return beat * (0.75 + 0.25 * extra) * np.ones_like(u)
    if pattern == "stripes":
        phase = u * 5.0 - t * 3.0 + wave * 4
        return (0.5 + 0.5 * np.cos(2 * np.pi * phase)) ** 8 * env
    if pattern == "sparkle":
        pos, birth = extra
        out = np.zeros_like(u)
        life = 0.18
        for (px, py), b in zip(pos, birth):
            k = (t - b) / life
            if 0 < k < 1:
                bright = np.sin(np.pi * k) ** 2
                d2 = (u - px) ** 2 + ((v - py) * 0.5) ** 2
                out = np.maximum(out, bright * np.exp(-d2 / 0.0005))
        return out * min(1.0, env * 3)
    if pattern == "mist":
        a, b = extra
        n = SIZE
        sx = int(t * n * 1.2) % n
        flow = np.roll(a, sx, axis=1) * np.roll(b, -sx // 2, axis=0)
        band = np.exp(-((u - (-0.2 + 1.4 * t)) / 0.35) ** 2)
        return np.clip((flow - 0.2) * 2.6, 0, 1) * band * env
    raise ValueError(f"unknown sheen pattern {pattern}")


def frames(pattern: str, count: int, size: int = SIZE) -> List[np.ndarray]:
    """Кадры маски RGBA uint8; кадр 0 пустой (игра его не рисует)"""
    if pattern not in PATTERNS:
        raise ValueError(f"unknown sheen pattern {pattern}")
    v, u = np.mgrid[0:size, 0:size] / float(size)
    rng = np.random.default_rng(7)
    extra = None
    if pattern in ("pulse", "pulse2"):
        extra = _fbm(size, 3)
    elif pattern == "sparkle":
        extra = (rng.random((120, 2)), rng.random(120) * 0.8)
    elif pattern == "mist":
        extra = (_fbm(size, 11), _fbm(size, 23))
    out = [np.zeros((size, size, 4), np.uint8)]
    for i in range(1, count):
        t = (i - 1) / max(1, count - 2)
        lum = np.clip(_frame(pattern, t, u, v, extra) * PEAK, 0, 255).astype(np.uint8)
        out.append(np.dstack([lum, lum, lum, np.full_like(lum, 255)]))
    out[0][..., 3] = 255
    return out


def write_vtf(pattern: str, count: int, out_path: Path) -> Path:
    """VTF маски: DXT1 без мипмапов, как маски модов (NOMIP | NOLOD)"""
    return _write(frames(pattern, count), out_path)


def _write(pics: List[np.ndarray], out_path: Path, raw: bool = False) -> Path:
    from src.services.vtflib_wrapper import VTFImageFormat, VTFImageFlags, VTFLib

    h, w = pics[0].shape[:2]
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    VTFLib.create_animated_vtf(
        [p.tobytes() for p in pics], w, h, VTFImageFormat.BGR888 if raw else VTFImageFormat.DXT1,
        VTFImageFlags.NOMIP | VTFImageFlags.NOLOD, str(out_path))
    return out_path


def _write_flat_cube(out: Path, mixed: bool) -> None:
    """Ровная кубмапа и её пара .hdr.vtf, как у всех кубмап Valve

    С HDR игра берёт вторую и читает её без sRGB: из первой вместо 0.1 вышло
    бы 0.35, и цвета узора выгорели бы. Формат с плавающей точкой, как у
    Valve: байты движок в HDR мог бы ещё и умножить"""
    from src.services import sheen_palette
    from src.services.vtflib_wrapper import VTFImageFormat, VTFLib

    out.parent.mkdir(parents=True, exist_ok=True)
    VTFLib.create_cubemap_vtf([bytes((FLAT_GREY, FLAT_GREY, FLAT_GREY, 255)) * 16] * 6, 4, str(out))
    green = 1.0
    if mixed:
        # Непрозрачность упирается в единицу на том же месте маски, что и без HDR
        edge = float(sheen_palette.srgb(np.float32(1 / sheen_palette.CARRY)))
        green = 1 / (sheen_palette.CARRY * edge)
    texel = np.float16([0.1, 0.1 * green, 0.1, 1]).tobytes()
    VTFLib.create_cubemap_vtf([texel * 16] * 6, 4, str(out.with_suffix(".hdr.vtf")),
                              VTFImageFormat.RGBA16161616F)


def _bypass_folder() -> str:
    """Папка-обход sv_pure из настроек (console или vgui/replay/thumbnails):
    в казуале из мода грузятся только файлы в ней - маска должна лежать там
    же, где сборка кладёт остальные файлы оружия"""
    try:
        from src.config.app_config import AppConfig
        from src.shared.constants import bypass_prefix
        return bypass_prefix(AppConfig.load_config().get('sv_pure_bypass', 'console'))
    except Exception:                                      # noqa: BLE001
        return "console"


#: Наш оттенок блеска и его яркость в VMT (vmt_effects._sheen)
_TINT_RE = re.compile(r'("?\$tf2sg_sheen"?\s+")\[[^\]]*\](")', re.IGNORECASE)
_BRIGHT_RE = re.compile(r'"?\$tf2sg_sheenbright"?\s+"?([\d.]+)', re.IGNORECASE)


def _retint(text: str, palette: str) -> str:
    """Оттенок своего узора - по его гамме на момент сборки"""
    from src.services import sheen_palette
    m = _BRIGHT_RE.search(text)
    bright = float(m.group(1)) if m else 1.0
    vec = " ".join(f"{c:g}" for c in sheen_palette.tint(palette, bright))
    return _TINT_RE.sub(lambda t: f"{t.group(1)}[{vec}]{t.group(2)}", text)


def palette_now(short: str) -> Optional[str]:
    """Гамма узора со своими цветами - по его цветам СЕЙЧАС: узор могли
    перекрасить после того, как эффект встал в VMT. None - красит не он"""
    from src.services import sheen_library, sheen_palette
    own = parse_custom(short)
    if not own or game_tinted(short) or not sheen_library.painted(own[0]):
        return None
    return sheen_palette.palette_of(own[0])


def named_now(short: str, palette: Optional[str], digest: str = "") -> str:
    """Имя маски конструктора под нынешнюю гамму узора"""
    pattern_id, aspect, count = parse_custom(short)
    return (f"{PREFIX}{pattern_id}{'_h' + digest if digest else ''}_a{int(round(aspect * 10))}"
            f"{'r' if rotated(short) else ''}{_GAMUT[palette or gamut_of(short)]}"
            f"{'g' if game_tinted(short) else ''}_{count}")


def pictures(short: str) -> List[np.ndarray]:
    """Кадры маски по её имени - ровно те, что лягут в мод"""
    own = parse_custom(short)
    if own:
        from src.services import sheen_builder, sheen_library
        pattern_id, aspect, count = own
        data = sheen_library.load(pattern_id, deleted=True)
        if data is None:
            raise RuntimeError(f"sheen pattern {pattern_id} not found in "
                               f"{sheen_builder.library_dir()}")
        if game_tinted(short):
            # Цвет даст игра: узор только формой
            pics = [colourless(p) for p in sheen_builder.render(data["spec"], count, aspect)]
        elif sheen_library.painted(pattern_id):
            pics = sheen_builder.render(data["spec"], count, aspect, palette=gamut_of(short))
        else:
            pics = sheen_builder.render(data["spec"], count, aspect)
            if darkened(short):
                # Чёрный готовый узор: форма в красном, цвета нет
                for pic in pics:
                    pic[..., 0] = pic[..., :3].max(axis=-1)
                    pic[..., 1:3] = 0
    else:
        pics = frames(*parse(short))
    return [along_height(p) for p in pics] if rotated(short) else pics


def materialize(vpkroot_dir: Path, folder: Optional[str] = None,
                namespace: str = "") -> int:
    """Маски узоров, на которые ссылаются VMT мода, - в мод, сколько создано

    Редактор пишет короткое имя `tf2sg/sheen/<узор>_<кадров>`; здесь ссылка
    в VMT мода переносится в папку-обход (`folder`, по умолчанию из
    настроек), и файл кладётся туда же. Не вышло - исключение: мод без маски
    в игре показал бы на оружии «шахматку»

    `namespace` - своя подпапка мода (`<обход>/<мод>/tf2sg/sheen/…`). Без неё
    два мода клали ровную кубмапу и одинаковые маски по одному пути:
    прелоадер видел конфликт, а при разном содержимом один мод ломал бы
    блеск другого
    """
    from src.services import sheen_builder

    root = Path(vpkroot_dir)
    materials = root / "materials"
    if not materials.is_dir():
        return 0
    folder = (_bypass_folder() if folder is None else folder).replace('\\', '/').strip('/').lower()
    # Коротко: путь в VPK упирается в MAX_PATH vpk.exe
    space = re.sub(r'[^a-z0-9_]+', '_', namespace.lower()).strip('_')[:32]
    folder = '/'.join(x for x in (folder, space) if x)
    wanted = set()
    for vmt in materials.rglob("*.vmt"):
        try:
            raw = vmt.read_bytes()
        except OSError:
            continue
        text = raw.decode("latin-1")             # байты как есть: кириллица в комментариях цела
        if "sheen" not in text.lower():
            continue

        gamut = []                              # гамма своего узора в этом VMT

        def ready(ref: str) -> bool:
            # Мод уже собран (объединение, пересборка чужого VPK): маска
            # лежит по ссылке, и узор в библиотеке для неё не нужен - его
            # могли удалить, или мод собран на другой копии приложения
            return (materials / (ref.replace('\\', '/') + ".vtf")).is_file()

        def move(m):
            if ready(m.group(2)):
                return m.group(0)
            ref = m.group(2).replace('\\', '/').lower()
            short = ref[ref.index('tf2sg/sheen/'):]
            own = parse_custom(short)
            if own:
                # В моде - с отпечатком содержимого: моды, собранные до и
                # после правки узора, не делят один путь
                from src.services import sheen_library
                digest = sheen_library.content_hash(own[0])
                if not digest:
                    raise RuntimeError(f"sheen pattern {own[0]} not found in "
                                       f"{sheen_builder.library_dir()}")
                palette = palette_now(short)
                if palette:
                    gamut.append(palette)
                short = named_now(short, palette, digest)
            elif not parse(short):
                return m.group(0)
            wanted.add(short)
            return m.group(1) + (f"{folder}/{short}" if folder else short)

        def cube(m):
            if ready(m.group(2)):
                return m.group(0)
            flat = FLAT_CUBE_MIXED if "mixed" in gamut else FLAT_CUBE
            wanted.add(flat)
            return m.group(1) + (f"{folder}/{flat}" if folder else flat)

        new = _CUBE_RE.sub(cube, _VMT_RE.sub(move, text))
        if gamut:
            new = _retint(new, gamut[-1])
        if new != text:
            vmt.write_bytes(new.encode("latin-1"))
    made = 0
    for short in sorted(wanted):
        target = materials / folder / (short + ".vtf") if folder else materials / (short + ".vtf")
        if target.exists():
            continue
        if is_flat_cube(short):
            _write_flat_cube(target, short == FLAT_CUBE_MIXED)
            made += 1
            continue
        pics = pictures(short)
        _write(pics, target, sheen_builder.mask_raw(len(pics), *pics[0].shape[:2], gamut_of(short)))
        logger.info(f"[sheen] маска узора {target.relative_to(root).as_posix()} ({len(pics)} кадров)")
        made += 1
    return made
