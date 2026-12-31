"""Одевает модель рук класса: меши косметики в SMD, материалы в мод

Правит SMD на месте, поэтому превью даёт сюда копию разборки, а сборка - свою
рабочую папку. Что в кадре, то и в моде
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Callable, Collection, Dict, List, Mapping, NamedTuple, Optional, Sequence, Set, Tuple, Union

import numpy as np

from src.data.viewmodel_anims import ARMS_PROP_MATERIALS, animations_mdl
from src.services import baked_cards, build_notes
from src.services.arm_bare import skin as bare_skin
from src.services.arm_bare import room, sheet, strip
from src.services.arm_wear import arms, fit, garment, materials, pose, strap, tuck, twist
from src.services.arm_wear.charts import Pictures
from src.services.arm_wear.model import BARE, shown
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
    skins: Sequence[Union[Skin, bare_skin.Bare]] = ()

    def cards(self, model: str) -> List[str]:
        """Имена её материалов в модели рук"""
        return [*(s.name for s in self.skins), *materials.names(model, self.materials).values()]


class View(NamedTuple):
    """Модель, в которой игра показывает руки класса"""
    moves: str                      # откуда анимации
    held: Collection[str] = ARMS_PROP_MATERIALS     # см. arms.Body
    watch: str = ""                 # на какой руке часы
    strap: str = ""                 # на какой они на ремешке, а не в ладони


class Dressed(NamedTuple):
    used: Dict[int, Worn]           # по номеру модели, без тех, что рук не касаются
    native: Dict[str, Native]       # {имя SMD: что в нём осталось от рук}
    seen: Set[str]                  # материалы, у которых есть хоть один треугольник


def dress(qc_path: str, weapon_key: str, tf2_class: str, models: Sequence[str],
          reader, part_bases: Optional[Mapping[str, str]] = None, view: Optional[View] = None,
          known: Optional[Mapping[int, Worn]] = None) -> Dressed:
    """Вшивает модели косметики в SMD рук. `part_bases` - см. arms.read, `known` -
    что вышло у модели рук: материалы у остальных моделей класса те же"""
    paths = _bodies(qc_path, weapon_key) if models else []
    if not paths:
        return Dressed({}, {}, set())
    view = view or View(animations_mdl(tf2_class))
    bodies = [arms.read(p, part_bases, view.held) for p in paths]
    # До правки меша: от него зависел бы порядок треугольников, а с ним и части вещи
    clouds = [np.unique(b.position, axis=0) for b in bodies]
    off = strip.offered(tf2_class, models)
    # Голой коже нужны свои картинка и материал
    mark = next((i for i, m in enumerate(models) if m in BARE), None) if strip.naked(tf2_class, models) else None
    # Вещь садится на руки, какие они в игре: без рукава она лежит там же
    seat = None
    if set(models) - set(BARE):
        bodies, seat = arms.kept(("seat", tf2_class, view), bodies,
                                 lambda own: (own, fit.Skin(_player(tf2_class, reader), own, view.watch)))
    turn = twist.Twist(twist.helpers(view.moves, reader, bool(off)), bodies[0].joints)
    pieces, names, used = [], [], {}
    hands = materials.Look(reader, materials.folders(qc_path))
    bare = bare_skin.Bare(tf2_class)
    if mark is not None:
        # Первой: на голой коже лежит кожа вещей
        used[mark] = Worn([])

    def undress(own: List[arms.Body]) -> strip.Bared:
        if not off:
            return strip.Bared(strip.fine(own, tf2_class, hands.pixels), None)
        elbow = not view.watch or pose.elbow_seen(view.moves, view.watch, reader)
        return strip.undress(own, off, tf2_class, bare_skin.NAME, reader, turn.bare, view.strap, elbow, hands.pixels)

    if mark is not None:
        bodies, printed = arms.kept(("bare", tf2_class, view, *off), bodies, undress)
        bare = bare_skin.Bare(tf2_class, printed)
    printed: Dict[str, str] = {}            # {материал с рисунком: родной материал рук}

    def skin(name: str) -> Optional[np.ndarray]:
        """Картинка материала рук. Голой кожи среди игровых нет, она рисуется"""
        name = printed.get(name, name)
        return bare.flat(reader, own=hands.pixels(bare.hand))[1] if name == bare_skin.NAME else hands.pixels(name)

    for number, model in enumerate(models):
        if model in BARE:
            continue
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
        piece, skins = part_skin(model, cloth, piece, bodies, skin, printed, reader)
        fabric = [cloth.materials[m] for m in np.unique(piece.material) if m < len(cloth.materials)]
        if known and number in known:
            fabric = known[number].materials + [m for m in fabric if m not in known[number].materials]
        used[number] = Worn(fabric, skins)
        table = materials.names(model, fabric)
        own = {len(cloth.materials) + i: s.name for i, s in enumerate(skins)}
        pieces.append(piece)
        names.append([*(table.get(m, "") for m in cloth.materials), *own.values()])
    if not pieces and mark is None:
        return Dressed({}, {}, set())
    for body in bodies if pieces else ():
        turn.refine(body)
    keep = [np.ones(len(b.material), bool) for b in bodies]
    extra: List[List[str]] = [[] for _ in bodies]
    dressed = []
    # Сначала чистка под каждой вещью, потом ткань: вещи друг друга не прячут,
    # как и в игре
    for piece, table in zip(pieces, names):
        if not len(piece.material):
            continue
        for i, body in enumerate(bodies):
            keep[i] &= tuck.tuck(body, piece, bare_skin.NAME)
        dressed.append((turn.wear(lined(piece, bodies[0].joints)), table))
    if off and dressed:
        keep = [k & ~strip.stumps(b, k, tf2_class, bare_skin.NAME) for b, k in zip(bodies, keep)]
    for body in bodies:
        turn.join(body)
    if view.watch:
        belt = strap.Strap(bodies[0], view.moves, reader, turn.bones, view.watch)
        strap.screens(qc_path, bodies[0].joints, belt.lift(bodies, [piece for piece, _table in dressed]))
    for piece, table in dressed:
        for owner, block in zip(_owners(piece, clouds), _blocks(piece, table)):
            extra[owner].append(block)
    if off:
        bodies, keep = strip.apart(bodies, keep, tf2_class, bare_skin.NAME)
    if mark is not None:
        # Последней: до этого кожа рук и кожа вещей узнаются по картинкам игры
        rows = strip.skin(bodies, off, tf2_class, bare_skin.NAME, skin)
        native = {b.material[t] for b, own in zip(bodies, rows) for t in np.flatnonzero(own)} - {bare_skin.NAME}
        laid = sheet.lay(bodies, rows, tf2_class, bare_skin.NAME, strip.build(tf2_class))
        if laid:
            laid.room = room.room(bodies, rows, keep, [piece for piece, _table in dressed], strip.build(tf2_class))
        bare = bare._replace(native=min(native, default=""), sheet=laid)
        used[mark] = Worn([], [bare] if laid else [])
        strip.straighten(bodies, rows, off, tf2_class)
    for body, path, left, blocks in zip(bodies, paths, keep, extra):
        arms.write(body, path, left, blocks)
    twist.describe(turn.bones, qc_path, paths[0])
    seen = {body.material[t] for body, left in zip(bodies, keep) for t in np.flatnonzero(left)}
    seen.update(table[m] for piece, table in zip(pieces, names) for m in np.unique(piece.material))
    logger.info(f"[руки] {tf2_class}: вещей {len(pieces)}, снято {len(off)}, треугольников {sum(map(len, extra))}, "
                f"скрыто под ними {sum(int((~k).sum()) for k in keep)}")
    return Dressed(used, {
        b.path.lower(): Native(b.given, b.origin[left].tolist(), [b.material[t] for t in np.flatnonzero(left)])
        for b, left in zip(bodies, keep)}, seen)


def part_skin(model: str, cloth: garment.Garment, piece: fit.Piece, bodies: Sequence[arms.Body],
              hand: Pictures, printed: Dict[str, str], reader) -> Tuple[fit.Piece, List[Skin]]:
    """Кожа вещи отдельно от ткани (см. part). `printed` пополняется"""
    if not holds(model):
        return piece, []
    look = materials.Look(reader, cloth.cdmaterials, cloth.paths)
    piece, skins = part(cloth, piece, bodies, f"{materials.tag(model)}skin", look.pixels, hand)
    printed.update({s.name: printed.get(s.hand, s.hand) for s in skins})
    return piece, skins


def bake(ctx, r, qc_path: str, weapon_key: str, tf2_class: str, *, tools, textures_vpk: str,
         bypass_prefix: str, part_bases: Mapping[str, str]) -> Optional[Callable[[], None]]:
    """Вещи запроса `r` в QC рук перед компиляцией. Вернёт, чем дописать кожу и
    правки карточек, когда свои текстуры рук уже лежат в моде"""
    from src.services import decor_bake
    from src.services.arm_wear import companions
    from src.services.game_vpk_reader import GameVpkReader
    from src.services.model_build_service import ModelBuildService

    misc_vpk = tools.tf2_misc_vpk
    wears = shown(r.arm_wear)
    models = [w.model for w in wears]
    apart = baked_cards.split(r.side_cards or {})
    with GameVpkReader([misc_vpk, textures_vpk]) as reader:
        used = dress(qc_path, weapon_key, tf2_class, models, reader, part_bases).used
        fabrics = materials.weave(used, wears, reader, apart)
    if not used:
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
        baked_cards.write(out, pairs, vmts, r.side_cards or {})

    put(fabrics.vmts)

    def dressed(qc: str, key: str, view: View) -> bool:
        with GameVpkReader([misc_vpk, textures_vpk]) as game:
            own = dress(qc, key, tf2_class, models, game, view=view, known=used).used
            if own:
                decor_bake.add_to_qc(qc, cd_dir, materials.weave(own, wears, game, apart).rows)
        return bool(own)

    def finish() -> None:
        with GameVpkReader([misc_vpk, textures_vpk]) as game:
            companions.build(ctx, tf2_class, game, tools, dressed)
        if any(worn.skins for worn in used.values()):
            rows = ModelBuildService._parse_texturegroup_rows(qc_path)
            with GameVpkReader([misc_vpk, textures_vpk]) as game:
                mod = GameVpkReader.over([materials.Folder(ctx.vpkroot_dir), *game.paks])
                put(materials.write(materials.paint(used, wears, game, _hands(mod, qc_path, bypass_prefix), rows, folder),
                                    out, folder, apart))
        baked_cards.finish(r, pairs, baked_cards.Place(out, folder, Path(ctx.vpkroot_dir), misc_vpk, textures_vpk))
    return finish


def _hands(mod, qc_path: str, bypass_prefix: str) -> materials.Look:
    """Материалы рук в моде. Под родным путём у служебных лежит игровой VMT, а модель
    читает их по пути мода"""
    from src.services.model_build_service import ModelBuildService

    cds = materials.folders(qc_path)
    return materials.Look(mod, [*(ModelBuildService.apply_cdmaterials_prefix(cd, bypass_prefix) for cd in cds), *cds])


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
    owner = arms.main_bones(piece.links[::3])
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
    rows = arms.lines(piece, np.arange(len(piece.links)))
    for t, material in enumerate(piece.material):
        yield "\n".join([names[material], *rows[3 * t:3 * t + 3]])
