"""Одевает модель рук класса: меши косметики в SMD, материалы в мод

Правит SMD на месте, поэтому превью даёт сюда копию разборки, а сборка - свою
рабочую папку. Что в кадре, то и в моде
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Callable, Dict, List, Mapping, NamedTuple, Optional, Sequence, Set, Tuple

import numpy as np

from src.services import build_notes, qc_skin_parser
from src.services.arm_wear import arms, cards, fit, garment, materials, tuck, twist
from src.services.arm_wear.model import shown
from src.services.arm_wear.numbers import Native
from src.services.arm_wear.part import holds, part
from src.services.arm_wear.skin import Skin
from src.services.arm_wear.surface import from_axis, nearest
from src.shared.logging_config import get_logger

logger = get_logger(__name__)

_MAX_MATERIALS = 32         # MAXSTUDIOSKINS
_LINED = 6.0                # от запястья: дальше изнанка вылезает пятном у края кадра


class Worn(NamedTuple):
    """Что осталось от вещи на руках"""
    materials: List[str]            # материалы её ткани
    skins: Sequence[Skin] = ()

    def cards(self, model: str) -> List[str]:
        """Имена её материалов в модели рук"""
        return [*(s.name for s in self.skins), *materials.names(model, self.materials).values()]


class Dressed(NamedTuple):
    used: Dict[int, Worn]           # по номеру модели, без тех, что рук не касаются
    native: Dict[str, Native]       # {имя SMD: что в нём осталось от рук}
    seen: Set[str]                  # материалы, у которых есть хоть один треугольник


def dress(qc_path: str, weapon_key: str, tf2_class: str, models: Sequence[str],
          reader, part_bases: Optional[Mapping[str, str]] = None) -> Dressed:
    """Вшивает модели косметики в SMD рук. `part_bases` - см. arms.read"""
    paths = _bodies(qc_path, weapon_key) if models else []
    if not paths:
        return Dressed({}, {}, set())
    bodies = [arms.read(p, part_bases) for p in paths]
    # До правки меша: от него зависел бы порядок треугольников, а с ним и части вещи
    clouds = [np.unique(b.position, axis=0) for b in bodies]
    seat = fit.Skin(_player(tf2_class, reader), bodies)
    pieces, names, used = [], [], {}
    hands = materials.Look(reader, qc_skin_parser.parse_cdmaterials(qc_path))
    printed: Dict[str, str] = {}            # {материал с рисунком: родной материал рук}
    for number, model in enumerate(models):
        try:
            cloth = garment.read(reader, model)
        except garment.GarmentError as e:
            build_notes.warn(f"Вещь {Path(model).stem} на руки не вшита: {e}")
            continue
        piece = seat.seat(cloth)
        if piece is None:
            build_notes.warn(f"Вещь {Path(model).stem} на руки не вшита: рук она не касается")
            continue
        for body in bodies:
            tuck.refine(body, piece)
        piece, skins = part_skin(model, cloth, piece, bodies, hands, printed, reader)
        fabric = [cloth.materials[m] for m in np.unique(piece.material) if m < len(cloth.materials)]
        used[number] = Worn(fabric, skins)
        table = materials.names(model, fabric)
        own = {len(cloth.materials) + i: s.name for i, s in enumerate(skins)}
        pieces.append(piece)
        names.append([*(table.get(m, "") for m in cloth.materials), *own.values()])
    if not pieces:
        return Dressed({}, {}, set())
    turn = twist.Twist(twist.helpers(tf2_class, reader), seat.joints)
    for body in bodies:
        turn.refine(body)
    keep = [np.ones(len(b.material), bool) for b in bodies]
    extra: List[List[str]] = [[] for _ in bodies]
    # Сначала чистка под каждой вещью, потом ткань: вещи друг друга не прячут,
    # как и в игре
    for piece, table in zip(pieces, names):
        if not len(piece.material):
            continue
        for i, body in enumerate(bodies):
            keep[i] &= tuck.tuck(body, piece)
        piece = turn.wear(lined(piece, seat.joints))
        for owner, block in zip(_owners(piece, clouds), _blocks(piece, table)):
            extra[owner].append(block)
    for body, left, blocks in zip(bodies, keep, extra):
        turn.join(body)
        arms.write(body, left, blocks)
    twist.describe(turn.bones, qc_path, paths[0])
    seen = {body.material[t] for body, left in zip(bodies, keep) for t in np.flatnonzero(left)}
    seen.update(table[m] for piece, table in zip(pieces, names) for m in np.unique(piece.material))
    logger.info(f"[руки] {tf2_class}: вещей {len(pieces)}, треугольников {sum(map(len, extra))}, "
                f"скрыто под ними {sum(int((~k).sum()) for k in keep)}")
    return Dressed(used, {
        Path(b.path).name.lower(): Native(b.given, b.origin[left].tolist(), [b.material[t] for t in np.flatnonzero(left)])
        for b, left in zip(bodies, keep)}, seen)


def part_skin(model: str, cloth: garment.Garment, piece: fit.Piece, bodies: Sequence[arms.Body],
              hands: materials.Look, printed: Dict[str, str], reader) -> Tuple[fit.Piece, List[Skin]]:
    """Кожа вещи отдельно от ткани (см. part). `printed` пополняется"""
    if not holds(model):
        return piece, []
    look = materials.Look(reader, cloth.cdmaterials, cloth.paths)
    piece, skins = part(cloth, piece, bodies, f"{materials.tag(model)}skin", look.pixels,
                        lambda name: hands.pixels(printed.get(name, name)))
    printed.update({s.name: printed.get(s.hand, s.hand) for s in skins})
    return piece, skins


def bake(ctx, r, qc_path: str, weapon_key: str, tf2_class: str, *, misc_vpk: str, textures_vpk: str,
         bypass_prefix: str, part_bases: Mapping[str, str]) -> Optional[Callable[[], None]]:
    """Вещи запроса `r` в QC рук перед компиляцией. Вернёт, чем дописать кожу и
    правки карточек, когда свои текстуры рук уже лежат в моде"""
    from src.services import decor_bake
    from src.services.game_vpk_reader import GameVpkReader
    from src.services.model_build_service import ModelBuildService

    wears = shown(r.arm_wear)
    apart = cards.split(r.arm_cards or {})
    with GameVpkReader([misc_vpk, textures_vpk]) as reader:
        used = dress(qc_path, weapon_key, tf2_class, [w.model for w in wears], reader, part_bases).used
        fabrics = materials.weave(used, wears, reader, apart)
    if not fabrics.red:
        return None
    cd_dir = ModelBuildService.apply_cdmaterials_prefix(f"{materials.ROOT}\\{tf2_class}", bypass_prefix)
    decor_bake.add_to_qc(qc_path, cd_dir, fabrics.rows)
    rows = ModelBuildService._parse_texturegroup_rows(qc_path)
    total = len({name.lower() for row in rows for name in row})
    if total > _MAX_MATERIALS:
        raise ValueError(f"С вещами у рук {total} материалов, а игра принимает "
                         f"{_MAX_MATERIALS}. Уберите одну из вещей")
    out = Path(ctx.vpkroot_dir).joinpath("materials", *cd_dir.replace("\\", "/").strip("/").split("/"))
    out.mkdir(parents=True, exist_ok=True)
    folder = cd_dir.replace("\\", "/").strip("/")
    pairs = list(zip(fabrics.red, fabrics.blue))

    def put(vmts: Mapping[str, str]) -> None:
        for red, blue in pairs:
            for name in {red, blue} & vmts.keys():
                (out / f"{name}.vmt").write_text(cards.edited(red, vmts[name], vmts[red]), encoding="utf-8")

    put(fabrics.vmts)

    def finish() -> None:
        if any(worn.skins for worn in used.values()):
            rows = ModelBuildService._parse_texturegroup_rows(qc_path)
            with GameVpkReader([misc_vpk, textures_vpk]) as game:
                mod = GameVpkReader.over([materials.Folder(ctx.vpkroot_dir), *game.paks])
                hands = materials.Look(mod, qc_skin_parser.parse_cdmaterials(qc_path))
                put(materials.write(materials.paint(used, wears, game, hands, rows, folder), out, folder, apart))
        cards.finish(r, pairs, cards.Place(out, folder, Path(ctx.vpkroot_dir), misc_vpk, textures_vpk))
    return finish


def _bodies(qc_path: str, weapon_key: str) -> List[str]:
    """Меши рук, основной первым: у пиро и инженера правая кисть лежит отдельно"""
    from src.services.model_build_service import ModelBuildService

    main = ModelBuildService.extract_main_body_smd(qc_path, weapon_key)
    if not main:
        return []
    return [main, *(p for p in ModelBuildService.extract_all_mesh_smds(qc_path)
                    if Path(p).name.lower() != Path(main).name.lower())]


def _player(tf2_class: str, reader) -> garment.Garment:
    from src.data.viewmodel_anims import CLASS_MODEL_STEM

    return garment.read(reader, f"models/player/{CLASS_MODEL_STEM[tf2_class]}.mdl")


def lined(piece: fit.Piece, joints) -> fit.Piece:
    """С изнанкой у запястий. Игра её не рисует, на теле этого не видно, а от
    первого лица сквозь раструб манжеты просвечивал фон"""
    wrists = np.array([j.world[:3, 3] for j in joints.values() if j.name.lower() in ("bip_hand_l", "bip_hand_r")])
    if not len(wrists):
        return piece
    middle = piece.position.reshape(-1, 3, 3).mean(1)
    _near, gap = nearest(middle, wrists, 1)
    # Оборот подкладки самой вещи смотрит наружу и проступал пятнами
    owner = np.array([max(own, key=lambda p: p[1])[0] for own in piece.links[::3]])
    outer = (piece.normal.reshape(-1, 3, 3).sum(1) * from_axis(middle, owner, joints)).sum(1) > 0
    tri = np.flatnonzero((gap[:, 0] < _LINED) & outer)
    corner = (3 * tri[:, None] + [0, 2, 1]).ravel()
    return replace(piece, position=np.concatenate([piece.position, piece.position[corner]]),
                   normal=np.concatenate([piece.normal, -piece.normal[corner]]),
                   uv=np.concatenate([piece.uv, piece.uv[corner]]),
                   links=[*piece.links, *(piece.links[c] for c in corner)],
                   material=np.concatenate([piece.material, piece.material[tri]]))


def _owners(piece: fit.Piece, clouds: Sequence[np.ndarray]) -> np.ndarray:
    """В какой меш идёт каждый треугольник. Кисть, которую игра прячет вместе с
    бодигруппой, уносит с собой и перчатку"""
    count = len(piece.material)
    if len(clouds) == 1:
        return np.zeros(count, int)
    body = np.repeat(np.arange(len(clouds)), list(map(len, clouds)))
    corner, back = np.unique(piece.position, axis=0, return_inverse=True)
    near, _gap = nearest(corner, np.concatenate(clouds), 1)
    corners = body[near[:, 0]][back].reshape(-1, 3)
    return np.where((corners == corners[:, :1]).all(1), corners[:, 0], 0)


def _blocks(piece: fit.Piece, names: Sequence[str]):
    """Треугольники ткани строками SMD"""
    for t, material in enumerate(piece.material):
        yield "\n".join([names[material], *(
            arms.row(piece.position[c], piece.normal[c], piece.uv[c], piece.links[c])
            for c in range(3 * t, 3 * t + 3))])
