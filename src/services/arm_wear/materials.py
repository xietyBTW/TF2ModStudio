"""Материалы косметики в модели рук: свои копии игровых VMT, красные и синие

Копия нужна, чтобы вписать краску: банку игра надевает на предмет, а у модели
рук предмета нет. Текстуры остаются игровыми
"""

from __future__ import annotations

import io
import re
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Container, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np
from PIL import Image

from src.domain.preview.side_cards import WEAR_PREFIX
from src.services.arm_bare import skin as bare_skin
from src.services.arm_wear import ink
from src.services.arm_wear.garment import Garment, read
from src.services.arm_wear.model import BARE, Wear
from src.services.item_paint import Reader, painted
from src.shared.logging_config import get_logger
from src.shared.skin_rows import blue_row

if TYPE_CHECKING:
    from src.services.arm_wear.build import Worn

logger = get_logger(__name__)

#: Внутри папка класса: вещь для всех классов в двух модах красят по-разному
ROOT = "models\\tf2sg_arms"
_NAME_LENGTH = 40
#: Материал без VMT в игре: серая ткань вместо чёрно-фиолетовых клеток
_PLAIN = ('"VertexLitGeneric"\n{\n\t"$basetexture" "models/player/items/all_class/white"\n'
          '\t"$cloakPassEnabled" "1"\n\t"Proxies"\n\t{\n\t\t"invis"\n\t\t{\n\t\t}\n\t}\n}\n')


@dataclass
class Fabrics:
    """VMT по именам и строки скина: красная и синяя, столбцы общие"""
    vmts: Dict[str, str] = field(default_factory=dict)
    red: List[str] = field(default_factory=list)
    blue: List[str] = field(default_factory=list)

    @property
    def rows(self) -> List[List[str]]:
        return [self.red, self.blue] if self.red else []


def tag(model: str) -> str:
    """Начало имён материалов вещи. По самой модели, а не по месту в списке:
    под этими именами лежат правки карточек"""
    if model in BARE:
        return bare_skin.NAME
    return f"{WEAR_PREFIX}{zlib.crc32(model.lower().encode()):08x}_"


def names(model: str, used: Sequence[str]) -> Dict[str, str]:
    """{материал косметики: его имя в модели рук}"""
    return {mesh: f"{tag(model)}{column}_" + re.sub(r"\W+", "_", mesh.lower()).strip("_")[:_NAME_LENGTH]
            for column, mesh in enumerate(used)}


class Folder:
    """Папка мода на месте архива: у рук бывают свои текстура и VMT"""

    def __init__(self, root) -> None:
        self._root = Path(root)

    def __getitem__(self, path: str):
        file = self._root / path
        if not file.is_file():
            raise KeyError(path)
        return io.BytesIO(file.read_bytes())


class Look:
    """Материалы модели, как их рисует игра"""

    def __init__(self, reader, cdmaterials: Sequence[str], paths: Optional[Mapping[str, str]] = None) -> None:
        from src.services.material_resolver import MaterialResolver

        self._reader, self._cds = reader, list(cdmaterials)
        self._paths = paths or {}
        self._resolver = MaterialResolver(reader, "")
        self._ready: Dict[str, Optional[Image.Image]] = {}

    def vmt(self, material: str) -> str:
        found = self._find(material)
        raw = self._reader.read(found.vmt_path) if found.vmt_path else None
        return raw.decode("utf-8", "replace") if raw else ""

    def key(self, material: str) -> str:
        return self._find(material).basetexture or ""

    def image(self, material: str) -> Optional[Image.Image]:
        if material not in self._ready:
            self._ready[material] = self._load(material)
        return self._ready[material]

    def _load(self, material: str) -> Optional[Image.Image]:
        from src.services.vtf_preview_service import vtf_bytes_to_png_bytes

        base = self.key(material)
        png = vtf_bytes_to_png_bytes(self._reader.find_vtf_for_basetexture(base)) if base else None
        return Image.open(io.BytesIO(png)).convert("RGBA") if png else None

    def pixels(self, material: str) -> Optional[np.ndarray]:
        picture = self.image(material)
        return None if picture is None else np.asarray(picture, np.float32)

    def _find(self, material: str):
        return self._resolver.describe(self._paths.get(material, material), self._cds)


def folders(qc_path: str) -> List[str]:
    """Папки материалов рук, какие они в игре. Сборка к этому времени уже перевела QC в
    папку обхода, а разбор QC убирает из путей только console"""
    from src.services.qc_skin_parser import parse_cdmaterials
    from src.shared.constants import SVPURE_BYPASS_PREFIXES, strip_bypass_console

    vgui = SVPURE_BYPASS_PREFIXES["vgui"].replace("\\", "/")
    return [strip_bypass_console(re.sub(f"^{vgui}(?=/)", "console", p, flags=re.IGNORECASE))
            for p in parse_cdmaterials(qc_path)]


def weave(used: Mapping[int, Worn], wears: Sequence[Wear], reader, split: Container[str] = ()) -> Fabrics:
    """Материалы одетых вещей: `used` - что вернул build.dress, `split` -
    кому нужен свой синий материал, даже если он такой же, как красный"""
    from src.services.material_resolver import MaterialResolver

    fabrics = Fabrics()
    resolver = MaterialResolver(reader, "")
    for number, worn in used.items():
        for skin in worn.skins:
            fabrics.red.append(skin.name)
            fabrics.blue.append(f"{skin.name}_blue")
        wear = wears[number]
        if wear.model in BARE:
            continue
        cloth = read(reader, wear.model)
        red, blue = cloth.row(wear.row), cloth.row(blue_row(cloth.skins, wear.row))
        paints = wear.paint or ("", "")
        for mesh, name in names(wear.model, worn.materials).items():
            sides = [painted(source_vmt(resolver, reader, cloth, look.get(mesh) or mesh), paint)
                     for look, paint in ((red, paints[0]), (blue, paints[1]))]
            fabrics.vmts[name] = sides[0]
            fabrics.red.append(name)
            fabrics.blue.append(name if sides[0] == sides[1] and name not in split else f"{name}_blue")
            fabrics.vmts[fabrics.blue[-1]] = sides[1]
    return fabrics


def paint(used: Mapping[int, Worn], wears: Sequence[Wear], reader, hands: Look, rows: Sequence[Sequence[str]],
          folder: str, own: Sequence[Mapping[str, str]] = (),
          flat: Optional[Dict[str, Tuple[str, Image.Image]]] = None) -> Dict[str, Tuple[str, Image.Image]]:
    """{материал кожи: (VMT, картинка)}. `rows` - строки скина рук, красная и синяя
    первыми, `own` - {материал рук: картинка человека} красной и синей команды, в `flat`
    кладётся голая кожа на развёртке игры: на ней лежит кожа вещей"""
    from src.services import vmt_tint
    from src.services.part_materials import without_uv_maps
    from src.services.vmt_spread import set_key

    teams = dict(zip(rows[0], rows[1])) if len(rows) > 1 else {}
    out: Dict[str, Tuple[str, Image.Image]] = {}
    flat = {} if flat is None else flat
    for number, worn in used.items():
        if not worn.skins:
            continue
        if wears[number].model in BARE:
            bare = worn.skins[0]
            for blue, name in enumerate((bare_skin.NAME, f"{bare_skin.NAME}_blue")):
                hand = teams.get(bare.hand, bare.hand) if blue else bare.hand
                own_picture = _own(hands, own[blue], bare.hand) if own else None
                own_picture = own_picture or (hands.image(hand) if hand else None)
                text, picture = bare.flat(reader, hands.vmt(hand) if hand else "",
                                          None if own_picture is None else np.asarray(own_picture, np.float32))
                text = set_key(text, "$basetexture", f'"{folder}/{name}"')
                flat[name] = text, _image(picture)
                # У команд кожа обычно одна, а рисуется она долго
                same = blue and flat[name][1] == flat[bare_skin.NAME][1]
                out[name] = text, out[bare_skin.NAME][1] if same else _image(
                    bare.picture(np.asarray(flat[name][1]), wears[number].look))
            continue
        cloth, row = read(reader, wears[number].model), wears[number].row
        look = Look(reader, cloth.cdmaterials, cloth.paths)
        paints = wears[number].paint or ("", "")
        for blue, suffix in ((False, ""), (True, "_blue")):
            meshes = cloth.row(blue_row(cloth.skins, row) if blue else row)
            for skin in worn.skins:
                # Тату поверх тату: рукой становится уже разрисованная
                under = flat.get(skin.hand + suffix) or out.get(skin.hand + suffix)
                hand = teams.get(skin.hand, skin.hand) if blue else skin.hand
                text, picture = under or (hands.vmt(hand), _own(hands, own[blue], skin.hand) if own else None)
                picture = picture or hands.image(hand)
                mesh = meshes.get(skin.mesh) or skin.mesh
                item, vmt = look.image(mesh), painted(look.vmt(mesh), paints[blue])
                if not text or picture is None or item is None:
                    logger.warning(f"[руки] кожа {skin.name}: нет картинки {hand} или {mesh}")
                    continue
                # Банку красит VMT вещи, а у кожи он от рук
                tint = None if skin.glove else vmt_tint.preview_tint(vmt)
                item = np.asarray(vmt_tint.tinted(item, tint) if tint else item, np.float32)
                name = skin.name + suffix
                out[name] = (set_key(vmt if skin.glove else without_uv_maps(text), "$basetexture",
                                     f'"{folder}/{name}"'), skin.picture(look.key(mesh), item, picture))
    return out


def _image(picture: np.ndarray) -> Image.Image:
    return Image.fromarray(ink.pieces(lambda rows: rows.clip(0, 255).round().astype(np.uint8), picture, size=64), "RGBA")


def _own(hands: Look, own: Mapping[str, str], hand: str) -> Optional[Image.Image]:
    """Картинка человека на материале `hand`. У пулемётчика кисть и предплечье - два
    материала с одной картинкой, а карточка у них общая"""
    key = hands.key(hand)
    return _opened(own.get(hand) or next((png for name, png in own.items() if key and hands.key(name) == key), None))


def _opened(path: Optional[str]) -> Optional[Image.Image]:
    if not path:
        return None
    with Image.open(path) as picture:
        return picture.convert("RGBA")


def write(skins: Mapping[str, Tuple[str, Image.Image]], out: Path, folder: str, split: Container[str] = ()) -> Dict[str, str]:
    """Картинки кожи в папку мода, вернёт VMT. Одинаковым командам хватает
    одного VTF, если `split` не разводит их своими картинками"""
    from src.services.vmt_spread import set_key
    from src.services.vtf_writer import write_vtf

    vmts = {}
    for name, (text, picture) in skins.items():
        red = name.removesuffix("_blue")
        if red != name and red not in split and red in skins and skins[red][1].tobytes() == picture.tobytes():
            text = set_key(text, "$basetexture", f'"{folder}/{red}"')
        else:
            plain = picture.getextrema()[3][0] >= 250
            write_vtf(picture, out / f"{name}.vtf", "DXT1" if plain else "DXT5")
        vmts[name] = text
    return vmts


def source_vmt(resolver, reader, garment: Garment, material: str) -> str:
    found = resolver.describe(garment.paths.get(material, material), list(garment.cdmaterials))
    raw = reader.read(found.vmt_path) if found.vmt_path else None
    if not raw:
        logger.warning(f"[руки] у материала {material} нет VMT в игре")
        return _PLAIN
    return raw.decode("utf-8", "replace")


def looks(fabrics: Fabrics, skins: Mapping[str, Tuple[str, Image.Image]], reader,
          out_dir: str) -> Tuple[Dict[str, str], Dict[str, str], Dict[str, dict]]:
    """Для превью: ({материал: красная картинка}, {он же: синяя}, свойства)"""
    from src.services import fast_png, vmt_tint
    from src.services.material_resolver import MaterialResolver

    resolver = MaterialResolver(Reader(reader, {**fabrics.vmts, **{n: text for n, (text, _p) in skins.items()}}),
                                out_dir)
    shown = resolver.texture_map(list(fabrics.vmts), [])
    for name, (text, picture) in skins.items():
        red = name.removesuffix("_blue")
        # По другому пути превью решило бы, что команды у рук разные
        if red != name and red in skins and skins[red][1].tobytes() == picture.tobytes():
            shown[name] = shown[red]
            continue
        shown[name] = str(Path(out_dir) / f"{name}.png")
        tint = vmt_tint.preview_tint(text)
        fast_png.save(vmt_tint.tinted(picture, tint) if tint else picture, shown[name])
    red = {r: shown[r] for r in fabrics.red if r in shown}
    blue = {r: shown[b] for r, b in zip(fabrics.red, fabrics.blue) if b in shown}
    return red, blue, resolver.render_map(fabrics.red, [])
