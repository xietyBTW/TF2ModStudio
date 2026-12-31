"""Снимает с рук класса рукава и перчатки и ставит на их место голую руку

Что у класса голое и в игре, остаётся игровым: рука продолжает его тем же
материалом, а с руки в перчатке без пальцев снимается одна перчатка (peel). Где под
одеждой пусто, рука ставится своя (hand), со своим материалом и своей карточкой
"""

from __future__ import annotations

from collections import Counter
from dataclasses import replace
from typing import Collection, Dict, List, Mapping, NamedTuple, Optional, Sequence, Tuple, Union

import numpy as np

from src.data.viewmodel_anims import arms_mdl
from src.services.arm_bare import arm, hand, peel
from src.services.arm_bare.mesh import Mesh, loops, take, worn
from src.services.arm_wear import charts, garment, tuck
from src.services.arm_wear.arms import Alike, Body, Joint, Links, dense, main_bones, numbered, sparse
from src.services.arm_wear.fit import Piece
from src.services.arm_wear.model import GLOVE, SLEEVE
from src.services.arm_wear.surface import eased, islands, nearest, samples, unit
from src.services.arm_wear.twist import BEND, BENDS, ROLL, ROLLS

#: Что у класса снимается
OFFERS: Dict[str, Tuple[str, ...]] = {
    "scout": (GLOVE,), "soldier": (SLEEVE,), "pyro": (SLEEVE, GLOVE), "demoman": (SLEEVE,), "heavy": (GLOVE,),
    "engineer": (SLEEVE, GLOVE), "medic": (SLEEVE, GLOVE), "sniper": (SLEEVE, GLOVE), "spy": (SLEEVE, GLOVE)}
#: Насколько выражены мышцы предплечья, 1 - средняя рука
_MUSCLE = {"spy": 0.9, "medic": 0.55, "engineer": 0.9, "sniper": 0.9, "pyro": 0.9}
DONOR = "engineer_handL"
_ROBOT = "engineer_mech_hand"
#: У кого под перчаткой своя рука, голые пальцы и предплечье: снимается она одна
_PEELED = ("scout", "heavy", "sniper")
#: У кого кожу видно и в игре. По цвету этого не узнать: у пиромана за кожу сошли бы перчатки
_BARE = (*_PEELED, "soldier", "demoman", "engineer")
_WRISTS = (-0.2, 0.2)               # на этом размахе голое запястье гнётся: в игре под манжетой это один ряд
#: Откуда предплечье снайпера: у него оно одной деталью с перчаткой
_FOREARM = {"sniper": 0.3}
#: Кисть пиромана игра прячет ради Горячей руки, а предплечье от этого места остаётся
_APART = {"pyro": 0.3, "engineer": 0.3}
_STUMP = 0.4                        # отсюда рука видна из-под механической кисти
_CUT = 0.235                        # докуда вдоль предплечья берётся рука образца
#: Своя у инженера она вся, а у этих под перчаткой нужны только её форма и кожа
_DONATED = {"engineer": np.inf, **{name: 0.5 for name in _PEELED}}
_LONG = 0.6                         # голая рука, что кончается дальше, доходит до рукава сама
_PAPER = arm.Paper((0.0, -0.45), 0.75)
_PLAIN = arm.Patch((0.05, 0.015, 0.40, 0.32), 0.6)
_LIGHT = arm.Palm((0.715, 1.0), (0.141, 0.012), 0.25)
#: Кисти, голые и в игре, и чем продолжить их картинку
_NATIVE: Dict[str, Union[arm.Paper, arm.Patch]] = {"soldier_hands": _PLAIN, "demoman_hands": _PLAIN._replace(palm=_LIGHT),
                                                      DONOR: _PAPER}
#: То же для голых предплечий: их картинка у локтя кончается и отражается обратно
_PAST_ELBOW = {DONOR: arm.Paper((0.0, 0.45), 0.5), "sniper_handL_red": arm.Paper((0.0, -0.4), 0.5, (0.748, 0.25))}
#: Между какими местами кисть переходит в предплечье. У этих двоих это один ряд под
#: рукавом, и голое запястье ломалось бы ступенькой
_SOFT = {"demoman_hands": (-0.3, 0.35), "soldier_hands": (-0.3, 0.35)}
_WRIST, _INSET = -0.1, 0.012        # от какого места развёртка образца отодвинута от своего края и на сколько
_JOINTS = (0.12, 0.82, 1.18)        # до второго места набирается скрутка предплечья, дальше сгиб локтя
_BELOW = (0.09, 0.22)               # до первого места рука под часами гнётся с кистью, как и они сами
_END, _SHORT = 2.1, 1.1             # докуда рука: дальше плечо уже за камерой, а с локтем за кадром не нужно и оно
#: Докуда левая и правая, чтобы конец руки как можно реже попадал в кадр
_ENDS = {"soldier": (2.0, 2.4), "pyro": (1.8, 2.4), "demoman": (2.2, 2.4), "engineer": (1.7, 2.4), "medic": (2.0, 2.4),
         "sniper": (2.0, 2.2)}
#: У кого рука гнётся в локте. У остальных плечо в анимациях стоит как попало: под
#: рукавом этого не видно, а голое оно торчало бы в кадр своим концом. Их рука прямая
_BENDS = ("spy",)
#: На сколько рука заходит в рукав. У пиромана и медика он сзади разрезан, и в разрез видно, где она кончилась
_INSIDE, _OPEN = 0.35, {"pyro": 1.2, "medic": 0.8}
_PATCH = 2                          # рядов кожи, что торчит у шпиона из перчатки
_COLLAR = (-0.16, -0.06)            # между этими местами перчатка переходит на форму руки
_UNDER = 0.04                       # на столько рука заходит под край перчатки, глубже она её прорывает
_OVER = 0.07                        # на столько край перчатки выше кожи
_DEEP = 0.8                         # глубже в перчатке рука бывает на столько толще неё
_PAST = 0.95                        # кусок руки, что весь дальше этого места, отрезан рукавом вещи
_LINED = -0.3                       # от этого места у перчатки нужна изнанка
#: Большой палец у них отводится дальше, чем у левой руки инженера, и складка у него
#: торчала бы шипом. То же и у его правой руки
_SPREAD, _PALM = ("pyro", "medic"), (-0.65, -0.55)
_BLEND = (-0.3, 0.1)                # между этими местами освещение родной кисти переходит в общее с рукой


class _Side(NamedTuple):
    """Одна рука. Треугольники рукава, кисти и голого предплечья за ней по мешам"""
    sleeve: List[np.ndarray]
    hand: List[np.ndarray]
    fore: List[np.ndarray]
    kind: str                       # материал кисти
    home: int                       # меш с пальцами
    at: hand.Rest
    axis: arm.Line


class Bared(NamedTuple):
    bodies: List[Body]
    skin: Optional[peel.Print]      # чем нарисована кожа, если перчатка снята с родной руки


def offered(tf2_class: str, models: Collection[str]) -> Collection[str]:
    """Что из отмеченного у класса и правда есть"""
    return [kind for kind in OFFERS.get(tf2_class, ()) if kind in models]


def naked(tf2_class: str, models: Collection[str]) -> bool:
    """Есть ли на руках голая кожа, если снято `models`"""
    return tf2_class in _BARE or bool(offered(tf2_class, models))


def build(tf2_class: str) -> arm.Build:
    """Форма руки, что вырастает у класса"""
    return (arm.SLIM if tf2_class in _BENDS else arm.FULL)._replace(strength=_MUSCLE.get(tf2_class, 1.0))


def undress(bodies: Sequence[Body], off: Collection[str], tf2_class: str, material: str, reader,
            joints: Mapping[int, Joint], strap: str = "", elbow: bool = True,
            pictures: Optional[charts.Pictures] = None) -> Bared:
    """`off` - что снять (offered), `material` - имя материала голой кожи, `joints` - кости
    скрутки и сгиба (twist), без них запястье и локоть сжимались бы, `strap` - на какой
    руке ремешок часов, `elbow` - бывает ли локоть в кадре, `pictures` - картинки рук"""
    out = [replace(b, joints={**b.joints, **joints}, alike=dict(b.alike)) for b in bodies]
    donor: Optional[Tuple[Mesh, hand.Rest]] = None
    printed = None
    for side in "lr":
        own = _side(out, side, tf2_class)
        if own is None:
            continue
        glove, sleeve = GLOVE in off and own.kind not in (*_NATIVE, _ROBOT), SLEEVE in off
        if not (glove or sleeve):
            continue
        shape = build(tf2_class)
        end = _ENDS.get(tf2_class, (_END, _END))["lr".index(side)] if elbow else _SHORT
        whole = sleeve or not any(s.any() for s in own.sleeve)
        bends = elbow and (tf2_class in _BENDS or not whole)
        if sleeve and not (glove and tf2_class == "engineer") and _reach(out, own) > _LONG and own.kind != _ROBOT:
            out, home, mine = _extended(out, own, shape, end)
            if not glove:
                _turned(out[home], mine, own, None, bends)
                continue
            own = _side(out, side, tf2_class)
        elif own.kind in _NATIVE:
            out = _continued(out, own, shape, end, bends)
            continue
        donor = donor or _donor(reader, _DONATED.get(tf2_class, _CUT))
        if tf2_class in _PEELED:
            # Развёртка у рук общая, и хватает картинки одной
            printed = _peeled(out[own.home], own, donor, material, pictures, bends) or printed
            continue
        if not whole:
            # Рваный рукав инженера открыт сбоку, и в игре рука в нём кончается там же
            end = -np.inf if tf2_class == "engineer" else _cuff(out, own) + _OPEN.get(tf2_class, _INSIDE)
        made = _own(own, donor, shape, end) if tf2_class == "engineer" else _bare(
            out[own.home], own, donor, shape, end, tf2_class in _SPREAD)
        if own.kind == _ROBOT:
            made = made.only(own.axis.place(made.position)[made.tri].max(1) > _STUMP)
        skin = _body(out[own.home], _rolled(made, own.axis, side, side == strap, bends),
                     DONOR if tf2_class == "engineer" else material)
        out = _put(out, own, skin, glove, sleeve, tf2_class)
    return Bared(out, printed)


def _put(bodies: Sequence[Body], own: _Side, skin: Body, glove: bool, sleeve: bool, tf2_class: str) -> List[Body]:
    """Голая рука вместо снятого. То, что осталось, садится на неё"""
    out = list(bodies)
    drop = [h & glove | s & sleeve | f for h, s, f in zip(own.hand, own.sleeve, own.fore)]
    if sleeve and tf2_class == "spy" and not glove:
        drop[own.home] |= _patch(out[own.home], own)
    cover = [(h | s) & ~d for h, s, d in zip(own.hand, own.sleeve, drop)]
    lining = None
    if sleeve and not glove and own.kind != _ROBOT:
        # Перчатка инженера просторная и из трёх деталей: подогнанная, она разошлась бы по швам
        if tf2_class != "engineer":
            _collar(out[own.home], cover[own.home], skin, own.axis)
        lining = _lining(out[own.home], cover[own.home], own.axis)
        skin = _outside(skin, take(out[own.home], cover[own.home]), own.axis)
        # Край уже по руке: глубже кожу топить незачем, она сужалась бы и рядом с ним
        skin.alike[int(skin.part[0])] = Alike(False, _DEEP)
    skin = _hidden(skin, out, cover)
    out = [_only(b, ~d) for b, d in zip(out, drop)]
    for more in (skin, lining):
        out[own.home] = _joined(out[own.home], more) if more else out[own.home]
    return out


def apart(bodies: Sequence[Body], keep: Sequence[np.ndarray], tf2_class: str,
          material: str) -> Tuple[List[Body], List[np.ndarray]]:
    """Предплечье отдельно от кисти, которую игра умеет прятать. До чистки под вещами
    рука цела: по кускам кожа у стыка кончалась бы раньше края рукава"""
    bodies, keep = list(bodies), list(keep)
    for i in range(1, len(bodies) if tf2_class in _APART else 0):
        body = bodies[i]
        far = np.isin(body.material, [DONOR, material])
        far[far] = _placed(body, np.flatnonzero(far)).max(1) > _APART[tf2_class]
        bodies[0] = _joined(bodies[0], _only(body, far))
        keep[0], keep[i] = np.concatenate([keep[0], keep[i][far]]), keep[i] & ~far
    return bodies, keep


def fine(bodies: Sequence[Body], tf2_class: str, pictures: charts.Pictures) -> List[Body]:
    """Одетые руки, на коже которых можно рисовать: форма у них прежняя"""
    out = [replace(b) for b in bodies]
    for body in out if tf2_class in _PEELED else ():
        peel.refine(body, _hands, lambda at: charts.Native([at], pictures).bare[0])
    return out


def _hands(body: Body) -> np.ndarray:
    return np.array(["hand" in name.lower() for name in body.material], bool)


def skin(bodies: Sequence[Body], off: Collection[str], tf2_class: str, material: str,
         pictures: charts.Pictures) -> List[np.ndarray]:
    """Где у рук голая кожа. Часть со своим материалом остаётся за человеком"""
    out = []
    gloved = tf2_class in _PEELED and GLOVE not in off
    native = charts.Native(bodies, pictures).bare if gloved else bodies
    for body, own in zip(bodies, native):
        names = np.array(body.material)
        bare = np.isin(names, [*_NATIVE, material])
        if tf2_class in _PEELED:
            rows = np.flatnonzero(_hands(body))
            bare[rows[~peel.cloth(body, rows, own)] if gloved and len(rows) else rows] = True
        out.append(bare & ~np.isin([body.given[t] for t in body.origin], list(body.bases)))
    return out


def straighten(bodies: Sequence[Body], rows: Sequence[np.ndarray], off: Collection[str], tf2_class: str) -> None:
    """Разгибает голые руки, что не гнутся в анимациях. В покое локоть согнут, и с таким
    изломом конец руки чаще попадал бы в кадр. Делается это последним: вещи, развёртка и
    чистка под ними считаются по рукам в покое"""
    if SLEEVE not in off or tf2_class in _BENDS:
        return
    shape = build(tf2_class)
    for body, mine in zip(bodies, rows):
        side = sides(body)
        for s in np.unique(side[mine & (side != "")]):
            axis = arm.line(hand.rest(body.joints, s))._replace(bend=shape.bend)
            corner = np.flatnonzero(np.repeat(mine & (side == s), 3))
            corner = corner[axis.place(body.position[corner]) > 1 - shape.bend]
            position, body.normal[corner] = axis.straightened(body.position[corner], body.normal[corner])
            for c, where in zip(corner.tolist(), position):
                body.move(c, where, body.links[c])


def sides(body: Body) -> np.ndarray:
    """(T,) чьей руки треугольник: l, r или пусто"""
    return sides_of(body.links[::3], body.joints)


def sides_of(links: Sequence[Links], joints: Mapping[int, Joint]) -> np.ndarray:
    of = hand.sides(joints)
    return np.array([of[b] for b in main_bones(links)], "U1")


def stumps(body: Body, keep: np.ndarray, tf2_class: str, material: str) -> np.ndarray:
    """Концы голых рук, которые закрытый вещью локоть отрезал от кисти. Рукав вещи в нём
    гнётся, а прямая рука нет, и конец торчал бы сбоку от рукава"""
    out = np.zeros(len(body.material), bool)
    rows = np.flatnonzero(keep & np.isin(body.material, [*_NATIVE, *_PAST_ELBOW, material]))
    if not len(rows) or tf2_class in _BENDS:
        return out
    piece = islands(body.position.reshape(-1, 3, 3)[rows].reshape(-1, 3))[::3]
    start = np.full(piece.max() + 1, np.inf)
    np.minimum.at(start, piece, _placed(body, rows).min(1))
    out[rows] = start[piece] > _PAST
    return out


def _placed(body: Body, rows: np.ndarray) -> np.ndarray:
    """(T, 3) места углов треугольников `rows`, каждого вдоль своей руки"""
    side = sides(body)[rows]
    corner, out = body.position.reshape(-1, 3, 3)[rows], np.zeros((len(rows), 3))
    for s in np.unique(side[side != ""]):
        mine = side == s
        out[mine] = arm.line(hand.rest(body.joints, s)).place(corner[mine].reshape(-1, 3)).reshape(-1, 3)
    return out


def _side(bodies: Sequence[Body], side: str, tf2_class: str) -> Optional[_Side]:
    joints = bodies[0].joints
    if f"bip_hand_{side}" not in {j.name.lower() for j in joints.values()}:
        return None
    fingers = {b for b, j in joints.items() if j.name.lower().split("_")[1:2] and j.name.lower().split("_")[1] in hand.FINGERS}
    at = hand.rest(joints, side)
    axis = arm.line(at)
    sleeve, palm, fore, count = [], [], [], []
    for body in bodies:
        mine = (sides(body) == side) & ~body.prop()
        bent = np.array([bool(fingers.intersection(b for b, _w in own)) for own in body.links]).reshape(-1, 3).any(1)
        named = np.array(["hand" in name.lower() for name in body.material], bool)
        # Механическая кисть из десятков деталей, и пальцы держат не все
        robot = np.array([name.lower().startswith(_ROBOT) for name in body.material], bool)
        whole = named & np.isin(body.part, np.unique(body.part[bent & mine])) | robot
        reach = axis.place(body.position).reshape(-1, 3).max(1)
        # У шпиона из материала рук и рукав, у остальных это голое предплечье
        arm_only = named & ~whole & (tf2_class != "spy")
        far = reach > _FOREARM.get(tf2_class, np.inf)
        if robot.any():
            # Кожа под её ремнями своей картинки, и дальше всех к локтю тянется она
            far = body.part == body.part[np.argmax(np.where(robot, reach, -np.inf))]
        palm.append(mine & whole & ~far)
        fore.append(mine & (arm_only | whole & far))
        sleeve.append(mine & ~whole & ~arm_only)
        count.append(int((bent & mine).sum()))
    if not max(count):
        return None
    home = int(np.argmax(count))
    kind = Counter(bodies[home].material[t] for t in np.flatnonzero(palm[home])).most_common(1)[0][0]
    return _Side(sleeve, palm, fore, kind, home, at, axis)


def _donor(reader, cut: float) -> Tuple[Mesh, hand.Rest]:
    """Левая рука инженера от пальцев до места `cut`"""
    model = garment.read(reader, arms_mdl("engineer"))
    found = worn(model, DONOR)
    # Та же кожа есть и на правой руке, под перчаткой
    found = found.only((found.position[found.tri][..., 0] > 0).all(1)).renamed(_plain)
    at = hand.Rest({b.name.lower(): b.world for b in model.bones}, "l")
    place = arm.line(at).place
    if cut > 1:
        return found, at
    found = found.only(place(found.position)[found.tri].max(1) < cut)
    return _inset(found, place(found.position) > _WRIST), at


def _inset(mesh: Mesh, near: np.ndarray) -> Mesh:
    """На краю развёртки у картинки граница света, и вдоль руки шла бы светлая линия"""
    point = np.unique(mesh.uv.reshape(-1, 2).round(5), axis=0, return_inverse=True)[1].reshape(-1, 3)
    after = np.roll(point, -1, 1)
    edge = np.minimum(point, after) * (point.max() + 1) + np.maximum(point, after)
    _keys, number, count = np.unique(edge, return_inverse=True, return_counts=True)
    rim = count[number].reshape(-1, 3) == 1
    way = np.roll(mesh.uv, -1, 1) - mesh.uv
    turned = np.sign(way[:, 0, 0] * way[:, 1, 1] - way[:, 0, 1] * way[:, 1, 0])[:, None, None]
    inside = unit(np.stack([-way[..., 1], way[..., 0]], -1).reshape(-1, 2)).reshape(-1, 3, 2) * turned
    push = np.zeros((point.max() + 1, 2))
    np.add.at(push, point[rim], inside[rim])
    np.add.at(push, after[rim], inside[rim])
    return replace(mesh, uv=mesh.uv + _INSET * unit(push)[point] * near[mesh.tri][..., None])


def _plain(bone: str) -> str:
    """Кости пясти есть не у всех, и они неподвижны, а скрутка у голой руки своя"""
    if "_meta_" in bone:
        return f"bip_hand{bone[-2:]}"
    return f"bip_lowerarm{bone[-2:]}" if bone.startswith(("forearm_twist_01", "bip_twist", "bip_wrist")) else bone


def _continued(bodies: Sequence[Body], own: _Side, shape: arm.Build, end: float, elbow: bool) -> List[Body]:
    """Руки без рукава, где голая кисть продолжена рукой. Кисть своя, со своими
    номерами: на ней могут быть и картинка человека, и его части"""
    body, paper = bodies[own.home], _NATIVE[own.kind]
    corner = np.repeat(own.hand[own.home], 3)
    body.uv[corner] = paper.eased(body.uv[corner])
    place = own.axis.place(body.position)
    short = np.repeat(place.reshape(-1, 3).max(1) < _CUT, 3)
    native = take(body, (corner & short)[::3])
    made = arm.grow(native.renamed(_plain), own.at, end, shape, paper)
    if own.kind in _SOFT:
        made = _softened(made, own.axis, own.at.side, _SOFT[own.kind])
    made = _rolled(made, own.axis, own.at.side, False, elbow)
    grown = _body(body, made.only(np.arange(len(made.tri)) >= len(native.tri)), own.kind)
    grown = _follows(body, grown, np.flatnonzero((corner & short)[::3]))
    rows = np.flatnonzero(corner & short & (place > _BLEND[0]))
    spot = nearest(body.position[rows], native.position, 1)[0][:, 0]
    share = np.interp(place[rows], _BLEND, (0.0, 1.0))[:, None]
    number = numbered(body.joints)
    links = sparse(made.weight[spot], [number[b] for b in made.bones])
    normal = unit(body.normal[rows] * (1 - share) + made.normal[spot] * share)
    for c, facing, where, own_links in zip(rows, normal, made.position[spot], links):
        body.normal[c] = facing
        body.move(int(c), where, own_links)
    past = (corner & ~short)[::3]
    out = [_only(b, ~s & ~past if b is body else ~s) for b, s in zip(bodies, own.sleeve)]
    out[own.home] = _joined(out[own.home], grown)
    return out


def _cuff(bodies: Sequence[Body], own: _Side) -> float:
    """Место, где начинается рукав"""
    return min(own.axis.place(b.position[np.repeat(s, 3)]).min() for b, s in zip(bodies, own.sleeve) if s.any())


def _reach(bodies: Sequence[Body], own: _Side) -> float:
    """Докуда рука класса голая и в игре"""
    bare = [np.repeat(f | h & (own.kind in _NATIVE), 3) for f, h in zip(own.fore, own.hand)]
    return max((own.axis.place(b.position[c]).max() for b, c in zip(bodies, bare) if c.any()), default=-np.inf)


def _extended(bodies: Sequence[Body], own: _Side, shape: arm.Build, end: float) -> Tuple[List[Body], int, np.ndarray]:
    """(руки без рукава, меш голой, её треугольники), где голое предплечье доходило до
    рукава само: оно остаётся как в игре, а рука растёт дальше от его края"""
    out = list(bodies)
    home = next((i for i, fore in enumerate(own.fore) if fore.any()), own.home)
    body = out[home]
    name = next((body.material[t] for t in np.flatnonzero(own.fore[home])), own.kind)
    mine = (own.fore[home] | own.hand[home]) & (np.array(body.material) == name)
    native = take(body, mine)
    made = arm.grow(native.renamed(_plain), own.at, end, shape, _PAST_ELBOW[name])
    grown = _follows(body, _body(body, made.only(np.arange(len(made.tri)) >= len(native.tri)), name), np.flatnonzero(mine))
    out[home] = _joined(body, grown)
    mine = np.concatenate([mine, np.ones(len(grown.material), bool)])
    body = out[home]
    rows = np.flatnonzero(np.repeat(mine, 3) & (own.axis.place(body.position) > _LONG))
    body.normal[rows] = made.normal[nearest(body.position[rows], made.position, 1)[0][:, 0]]
    for c in rows:
        body.move(int(c), body.position[c], body.links[c])
    gone = [np.pad(s, (0, len(b.material) - len(s))) for b, s in zip(out, own.sleeve)]
    return [_only(b, ~s) for b, s in zip(out, gone)], home, mine[~gone[home]]


def _peeled(body: Body, own: _Side, donor: Tuple[Mesh, hand.Rest], material: str,
            pictures: charts.Pictures, elbow: bool) -> peel.Print:
    """Рука без одной перчатки, см. peel"""
    def mine(at: Body) -> np.ndarray:
        named = np.array([name == material or "hand" in name.lower() for name in at.material], bool)
        return named & (sides(at) == own.at.side)

    printed = peel.peel(body, mine, lambda at: charts.Native([at], pictures).bare[0], own.axis,
                        lambda glove: _fitted(glove, own, donor), material)
    _turned(body, mine(body), own, _WRISTS, elbow)
    return printed


def _bare(body: Body, own: _Side, donor: Tuple[Mesh, hand.Rest], shape: arm.Build, end: float, spread: bool) -> Mesh:
    """Голая рука под форму класса до места `end`. `spread` - см. _SPREAD"""
    made = _fitted(take(body, own.hand[own.home]), own, donor)
    return arm.grow(_spread(made, own.axis) if spread else made, own.at, end, shape, _PAPER)


def _spread(mesh: Mesh, axis: arm.Line) -> Mesh:
    share = np.interp(axis.place(mesh.position), _PALM, (0.0, 1.0))[:, None]
    return replace(mesh, weight=mesh.weight + share * (peel.blurred(mesh.weight, mesh.position, mesh.tri) - mesh.weight))


def _fitted(glove: Mesh, own: _Side, donor: Tuple[Mesh, hand.Rest]) -> Mesh:
    pattern, at = donor
    if own.at.side == "r":
        pattern, at = pattern.mirrored(), at.mirrored()
    return hand.fit(pattern, at, own.at, glove)


def _own(own: _Side, donor: Tuple[Mesh, hand.Rest], shape: arm.Build, end: float) -> Mesh:
    """Рука инженера: левая голая и в игре, правая под перчаткой такая же"""
    made = _spread(donor[0].mirrored(), own.axis) if own.at.side == "r" else donor[0]
    made = _softened(made, own.axis, own.at.side, _WRISTS)
    if end < own.axis.place(made.position).max():
        return made
    return arm.grow(made, own.at, end, shape, _PAST_ELBOW[DONOR])


def _turned(body: Body, mine: np.ndarray, own: _Side, wrist: Optional[Tuple[float, float]], elbow: bool) -> None:
    """Родная рука на костях скрутки: в игре запястье закрыто манжетой, а голое сжималось бы"""
    mesh = take(body, mine).renamed(_plain)
    if wrist:
        mesh = _softened(mesh, own.axis, own.at.side, wrist)
    mesh = _rolled(mesh, own.axis, own.at.side, False, elbow)
    rows = np.flatnonzero(np.repeat(mine, 3))
    spot = nearest(body.position[rows], mesh.position, 1)[0][:, 0]
    number = numbered(body.joints)
    links = sparse(mesh.weight, [number[b] for b in mesh.bones])
    for c, v in zip(rows, spot):
        body.move(int(c), body.position[c], links[v])


def _follows(body: Body, grown: Body, rows: np.ndarray) -> Body:
    """Новая кожа принадлежит той же части руки, у края которой растёт"""
    middle = [b.position.reshape(-1, 3, 3).mean(1) for b in (grown, body)]
    near = rows[nearest(middle[0], middle[1][rows], 1)[0][:, 0]]
    return replace(grown, origin=body.origin[near], part=body.part[near])


def _softened(mesh: Mesh, axis: arm.Line, side: str, span: Tuple[float, float]) -> Mesh:
    """Сгиб запястья, растянутый на `span`"""
    wrist = [mesh.bones.index(f"bip_{name}_{side}") for name in ("hand", "lowerarm")]
    place = axis.place(mesh.position)
    share = eased(np.interp(place, span, (0.0, 1.0)))
    weight, near = mesh.weight.copy(), place > span[0]
    weight[np.ix_(near, wrist)] = (weight[:, wrist].sum(1)[:, None] * np.stack([1 - share, share], 1))[near]
    return replace(mesh, weight=weight)


def _rolled(mesh: Mesh, axis: arm.Line, side: str, strap: bool, elbow: bool) -> Mesh:
    """Что держалось за предплечье, идёт по костям вдоль руки: у кисти кожа повёрнута
    с ней вместе, к локтю скрутка сходит на нет, а в нём кожа гнётся по долям. Если локоть
    за кадром, гнуться ему незачем: у края было бы видно одно начало сгиба"""
    lower = f"bip_lowerarm_{side}"
    chain = [f"bip_upperarm_{side}", *(f"{BEND}{side}{i}" for i in range(1, BENDS + 1)), lower,
             *(f"{ROLL}{side}{i}" for i in range(1, ROLLS + 1))]
    names = tuple(dict.fromkeys([*mesh.bones, *chain]))
    place = axis.place(mesh.position)
    level = np.interp(place, _JOINTS, (BENDS + 1 + ROLLS, BENDS + 1, 0 if elbow else BENDS + 1))
    share = (1 - np.abs(level[:, None] - np.arange(len(chain)))).clip(0)
    weight = np.pad(mesh.weight, ((0, 0), (0, len(names) - len(mesh.bones))))
    held = mesh.weight[:, mesh.bones.index(lower)]
    still = held * np.interp(place, _BELOW, (0.0, 1.0)) if strap else held
    weight[:, names.index(lower)] = 0
    weight[:, [names.index(n) for n in chain]] += share * still[:, None]
    weight[:, names.index(f"bip_hand_{side}")] += held - still
    return replace(mesh, bones=names, weight=weight)


def _patch(body: Body, own: _Side) -> np.ndarray:
    """Ряды треугольников у среза кисти. Перчатка с подкладкой кончается не
    срезом, а сгибом, и у неё трогать нечего"""
    rows = np.flatnonzero(own.hand[own.home])
    mesh = take(body, own.hand[own.home])
    rim = loops(mesh.tri)[0]
    out = np.zeros(len(body.material), bool)
    place = own.axis.place(mesh.position)
    if place[rim].max() < place.max() - 0.05:
        return out
    near = np.isin(np.arange(len(place)), rim)
    for _ in range(_PATCH):
        found = near[mesh.tri].any(1)
        near[mesh.tri[found]] = True
    out[rows[found]] = True
    return out


def _outside(skin: Body, glove: Mesh, axis: arm.Line) -> Body:
    """Рука от края перчатки. Край неровный, на запястье вырез, и ряд кожи под ним
    подтягивается к нему: целым рядом она то не доставала бы до края, то торчала"""
    rim = glove.position[loops(glove.tri)[0]]
    edge = np.interp(axis.around(skin.position), axis.around(rim), axis.place(rim), period=2 * np.pi) - _UNDER
    short = edge - axis.place(skin.position)
    keep = (short < 0).reshape(-1, 3).any(1)
    for corner in np.flatnonzero((short > 0) & np.repeat(keep, 3)):
        skin.move(int(corner), skin.position[corner] + short[corner] * (axis.elbow - axis.wrist), skin.links[corner])
    return _only(skin, keep)


def _collar(body: Body, mine: np.ndarray, skin: Body, axis: arm.Line) -> None:
    """Край перчатки садится на руку и гнётся с ней вместе. В игре он сжат под
    рукавом, а рука нормальной толщины торчала бы сквозь него"""
    rows = np.flatnonzero(np.repeat(mine, 3))
    share = np.interp(axis.place(body.position[rows]), _COLLAR, (0.0, 1.0))
    rows, share = rows[share > 0], share[share > 0]
    order = list(body.joints)
    point, facing, weight = samples(*(a.reshape(-1, 3, a.shape[1]) for a in (skin.position, skin.normal, dense(skin.links, order))))
    near = nearest(body.position[rows], point, 1)[0][:, 0]
    out = unit(facing[near])
    low = _OVER - ((body.position[rows] - point[near]) * out).sum(1)
    place = body.position[rows] + out * (low.clip(0.0) * share)[:, None]
    links = sparse(dense([body.links[c] for c in rows], order) * (1 - share)[:, None] + weight[near] * share[:, None], order)
    for corner, where, own in zip(rows, place, links):
        body.move(int(corner), where, own)


def _lining(body: Body, mine: np.ndarray, axis: arm.Line) -> Body:
    """Изнанка раструба: рукав закрывал край перчатки, а без него сквозь неё
    виден был бы фон. Где подкладка есть своя, её оборот смотрел бы наружу"""
    middle = body.position.reshape(-1, 3, 3).mean(1)
    place = axis.place(middle)
    outer = ((middle - axis.frame(place)[0]) * body.normal.reshape(-1, 3, 3).sum(1)).sum(1) > 0
    inner = _only(body, mine & outer & (place > _LINED))
    turn = np.arange(len(inner.position)).reshape(-1, 3)[:, [0, 2, 1]].reshape(-1)
    position, normal, uv, links = inner.position[turn], -inner.normal[turn], inner.uv[turn], [inner.links[c] for c in turn]
    return replace(inner, position=position, normal=normal, uv=uv, links=links,
                   rows=[""] * len(links))


def _body(like: Body, mesh: Mesh, material: str) -> Body:
    """Меш голой руки в виде Body на костях модели рук"""
    number = numbered(like.joints)
    known = [i for i, n in enumerate(mesh.bones) if n in number]
    corner = mesh.tri.reshape(-1)
    links = sparse(mesh.weight[:, known], [number[mesh.bones[i]] for i in known])
    position, normal, uv = mesh.position[corner], mesh.normal[corner], mesh.uv.reshape(-1, 2)
    links = [links[v] for v in corner]
    count = len(mesh.tri)
    return replace(like, material=[material] * count, position=position, normal=normal, uv=uv, links=links,
                   rows=[""] * len(links),
                   part=np.full(count, like.part.max(initial=0) + 1), origin=np.zeros(count, int), alike={})


def _hidden(skin: Body, bodies: Sequence[Body], cover: Sequence[np.ndarray]) -> Body:
    """Рука без того, что глубоко в оставшейся перчатке или рукаве"""
    corner = [np.repeat(c, 3) for c in cover]
    if not any(c.any() for c in cover):
        return skin
    order = list(skin.joints)
    piece = Piece(*(np.concatenate([getattr(b, name)[c] for b, c in zip(bodies, corner)])
                    for name in ("position", "normal", "uv")),
                  [own for b, c in zip(bodies, corner) for own, stays in zip(b.links, c) if stays],
                  np.zeros(sum(int(c.sum()) for c in cover), int), [])
    tuck.refine(skin, piece)
    return _only(skin, tuck.tuck(skin, piece))


def _only(body: Body, keep: np.ndarray) -> Body:
    corner = np.repeat(keep, 3)
    return replace(body, material=[m for m, k in zip(body.material, keep) if k],
                   rows=[r for r, k in zip(body.rows, corner) if k],
                   links=[own for own, k in zip(body.links, corner) if k],
                   position=body.position[corner], normal=body.normal[corner], uv=body.uv[corner],
                   part=body.part[keep], origin=body.origin[keep])


def _joined(body: Body, more: Body) -> Body:
    return replace(body, material=body.material + more.material, rows=body.rows + more.rows,
                   links=body.links + more.links,
                   **{name: np.concatenate([getattr(body, name), getattr(more, name)])
                      for name in ("position", "normal", "uv", "part", "origin")})
