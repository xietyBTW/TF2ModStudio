"""Чистка руки под косметикой: что закрыто, убирается, а у кромки уходит под ткань

Игра такого не делает: на теле косметика чуть толще персонажа. Но меш рук
подробнее тела и местами выходит за ткань
"""

from __future__ import annotations

from dataclasses import replace
from typing import List, Mapping, Sequence, Tuple

import numpy as np

from src.services.arm_wear.arms import Body, Joint, Links, dense, sparse
from src.services.arm_wear.fit import Piece
from src.services.arm_wear.surface import BELL, Hits, along, around, below, from_axis, islands, nearest, sections, skinned, unit
from src.services.arm_wear.twist import ROLL
from src.services.arm_wear.watch import SLIDES

_OUTSIDE = 3.0              # ткань дальше от руки её не закрывает: это рукав мантии
_INSIDE = 1.0               # рука выступает из ткани не глубже
_UPPER_INSIDE = 5.0         # за локтем рука бывает и вдвое толще вещи, у пулемётчика особенно
_ELBOW = 3.0                # сам сустав тоже толстый
_MARGIN = 0.1               # на столько рука уходит под ткань
#: Рядом с краем ткани рука остаётся: в манжету видно запястье
_EDGE = 1.2
_PEEK = 2.0                 # чем выше висит ткань, тем дальше под неё видно
_AROUND = 3.0               # до ткани с другой стороны запястья
_TAPER = 0.4
_BEND = 1.2                 # радианы: так кисть солдата скручена при осмотре лопаты
_DEEPEST = 1.5
_DENT = 1.2                 # вокруг утопленной точки рука тонет плавно
_TOUCH = 0.5                # точки ближе друг к другу тонут вместе
_THIN = 0.6                 # но не глубже этой доли до оси: рядом бывает и палец
_FADE = 2.5                 # на таком расстоянии от ткани рука уже своей толщины
_SPECK = 0.8                # открытое пятно кожи меньше этого - не палец, а щёлка в перчатке
#: Манжета, что вся ближе этого к руке, сидит плотно: кисть под ней гнётся с ней вместе
_TIGHT = 1.0
_SLIT = 1.5                 # щель короче - ткань легла неровно, а не зазор между ремнями
_SCRAP = 0.5                # полоска родного рукава уже этого - крошки у кромки, а не манжета
_TORN = 2.0                 # за локтем и прореха шире: из-за неё там оставался лоскут родного рукава
_PRESSES = 4
_JOINT = 3.0
_HAIR = 0.2
_INNER = np.array([(i, j, 4 - i - j) for i in range(5) for j in range(5 - i)]) / 4.0
#: Треугольники руки крупные: кромка ткани на них рвалась зубцами
_FINE = 0.8


def refine(body: Body, piece: Piece) -> None:
    """Мельчит руку рядом с тканью, чтобы `tuck` шёл точно по её кромке"""
    tri = piece.position.reshape(-1, 3, 3)
    near = np.unique(np.concatenate([piece.position, tri.mean(1), tri.mean(1) + (tri[:, 0] - tri[:, 1]) / 3])
                     .round(2), axis=0)

    def wanted(start: np.ndarray, end: np.ndarray) -> np.ndarray:
        out = np.linalg.norm(end - start, axis=1) > _FINE
        rows = np.flatnonzero(out)
        if len(rows):
            _near, gap = nearest((start[rows] + end[rows]) / 2, near, 1)
            out[rows] = gap[:, 0] < _UPPER_INSIDE
        return out

    body.refine(wanted)


def tuck(body: Body, piece: Piece, bare: str = "") -> np.ndarray:
    """Прячет руку под ткань. Возвращает треугольники, которые остались видны. `bare` -
    материал голой кожи"""
    piece = _open(piece)
    owner = np.array([max(own, key=lambda p: p[1])[0] for own in body.links])
    _points, first, back = np.unique(np.column_stack([body.position, body.normal, owner]).round(4),
                                     axis=0, return_index=True, return_inverse=True)
    back = back.reshape(-1)
    point = body.position[first]
    cloth = piece.position.reshape(-1, 3, 3), piece.normal.reshape(-1, 3, 3)
    # У манжеты есть кромка и изнанка: их нормаль смотрит мимо ткани, поэтому
    # ткань ищется и по лучу от оси кости
    away = from_axis(point, owner[first], body.joints)
    upper = _near_shoulder(point, owner[first], body.joints)
    for side, limb in piece.limbs.items():
        # Прямая рука идёт мимо кости плеча, и луч цеплял изнанку рукава напротив
        away[upper == side] = limb.across(point[upper == side])
    ways = [body.normal[first], unit(away)]
    tri = back.reshape(-1, 3)
    # Голая рука выступает из вещи дальше родной: вещь шили по рукаву и перчатке
    skin = np.isin(owner[first], [b for b, j in body.joints.items() if j.name.startswith(ROLL)])
    skin[tri[[name == bare for name in body.material]]] = True
    sleeve = _sleeve(len(point), tri, body.material, bare)
    # У самой оси искать нельзя: там изнанка вещи с другой стороны руки
    reach = np.where((upper != "") | skin,
                     (_THIN * np.linalg.norm(away, axis=1)).clip(_INSIDE, _UPPER_INSIDE), _INSIDE)
    above, way = _over(point, ways, cloth, reach)
    for part, how in body.alike.items():
        # Рукав закрывает то, что надето на него, а рубашку в нём - то, что под ним.
        # Глубже ткань и на персонаже внутри: манжеты нижней кромкой утоплены в рукав
        rows, worn = np.unique(tri[body.part == part]), np.flatnonzero(piece.under == how.inner)
        hit, way[rows] = _over(point[rows], [w[rows] for w in ways], [c[worn] for c in cloth], np.full(len(rows), how.spare))
        hit = hit._replace(triangle=worn[hit.triangle] if len(worn) else hit.triangle)
        for whole, own in zip(above, hit):
            whole[rows] = own
    depth = above.height
    covered = np.isfinite(depth)
    order = list(body.joints)
    own = dense([body.links[c] for c in first], order)
    cloth_links = _under_cloth(own, covered, above, dense(piece.links, order))
    together = _together(own, cloth_links, body.joints)
    opening = _opening(point, depth)
    together = np.maximum(together, np.clip(_TIGHT + 0.5 - depth, 0.0, 1.0))
    slides = np.array([body.joints[b].name.lower() == SLIDES for b in order])
    together *= _alike(cloth_links, own, slides)
    # Перчатка, в которую уходит рукав, остаётся как есть
    over = body.prop() | np.isin(body.part, [part for path, part in piece.over if path == body.path])
    bare, rough = np.ones((2, len(point)), bool)
    bare[tri[over]] = False
    # Рукав, что уже как у персонажа, лежит под вещью сам: глубже он сужался перед манжетой
    rough[tri[np.isin(body.part, list(body.alike))]] = False
    # Кисть под свободной манжетой, что держится за предплечье, гнётся сама по себе
    covered &= (together > 0.5) & bare
    if not covered.any():
        return np.ones(len(body.material), bool)
    inside = _inside(point, tri, sleeve, above, ways, cloth, reach, upper != "")
    deep = inside > _EDGE + _PEEK * opening
    # У стыка кожа вещи лежит прямо на родной: видна была бы то одна, то другая
    still = _joined(piece, point) & ~sleeve
    deep = np.where(still, inside > _HAIR, deep)
    loose = np.flatnonzero(deep & np.isfinite(depth) & ~covered)
    if len(loose):
        # На самом суставе доли участков смешаны, там рука под тканью не нужна
        deep[loose] = nearest(point[loose], point[covered], 1)[1][:, 0] < _EDGE
    # Чем дальше от кромки, тем глубже: запас на то, что рука и ткань гнутся
    # не совсем одинаково
    wanted = np.where(rough, _MARGIN + _TAPER * np.minimum(inside, _EDGE), _MARGIN / 2)
    sink = np.zeros_like(point)
    low = np.flatnonzero(covered & (depth < wanted))
    sink[low] = np.array(ways)[way[low], low] * (depth[low] - wanted[low])[:, None]
    share = _share(point, covered) * bare
    links = sparse(_with_cloth(point, share, covered, own, cloth_links, together, slides), order)
    under = np.flatnonzero(covered & ~deep)
    way = np.array(ways)[way[under], under]
    out = _comes_out(point[under] + sink[under], [links[i] for i in under],
                     Hits(*(a[under] for a in above)), piece, body.joints)
    sink[under] -= way * (out * together[under])[:, None]
    size = np.linalg.norm(sink[under], axis=1)
    more = (_even(size, point[under]).clip(0.0, _THIN * np.linalg.norm(away[under], axis=1)) - size).clip(0.0)
    # К оси, а не по нормали: у раструба перчатки соседние нормали смотрят в разные стороны
    sink[under] -= unit(away[under]) * (more * rough[under] * (2.0 * opening[under] - _TIGHT).clip(0.0, 1.0))[:, None]
    _spread(sink, point, covered, share * rough)
    _smooth(sink, point, np.flatnonzero((share > 0.0) & ~deep & rough))
    keep = over | ~deep[tri].all(1)
    sink[still] = 0.0
    _press(sink, point, tri[keep & covered[tri].all(1) & ~still[tri].any(1)], away, cloth)
    links = [body.links[c] if own_ else moved for c, own_, moved in zip(first, still, links)]
    for corner in np.flatnonzero((share[back] > 0) & np.repeat(keep, 3)):
        body.move(corner, body.position[corner] + sink[back[corner]], links[back[corner]])
    return keep


def _joined(piece: Piece, point: np.ndarray) -> np.ndarray:
    """Где кожа вещи сошла на родную: там рука остаётся на месте, иначе на стыке ступенька"""
    if piece.joined is None:
        return np.zeros(len(point), bool)
    return nearest(point, piece.joined, 1)[1][:, 0] < _JOINT


def _open(piece: Piece) -> Piece:
    """Вещь без донышек: на персонаже рукав идёт сквозь них, а здесь рука под ними
    сужалась"""
    tri = piece.position.reshape(-1, 3, 3)
    plug = np.zeros(len(tri), bool)
    for limb in piece.limbs.values():
        plug |= limb.plugs(tri)
    if not plug.any():
        return piece
    corner = np.flatnonzero(np.repeat(~plug, 3))
    return replace(piece, position=piece.position[corner], normal=piece.normal[corner],
                   links=[piece.links[c] for c in corner], under=piece.under[~plug])


def _near_shoulder(point: np.ndarray, owner: np.ndarray, joints: Mapping[int, Joint]) -> np.ndarray:
    """На какой руке точка от локтя до плеча, "" у остальных: до соседних пальцев и
    манжет оттуда далеко"""
    out = np.full(len(point), "", "U1")
    by_name = {j.name.lower(): b for b, j in joints.items()}
    section = sections(joints)
    for side in "lr":
        elbow, hand = (by_name.get(f"bip_{part}_{side}") for part in ("lowerarm", "hand"))
        if elbow is None or hand is None:
            continue
        start = joints[elbow].world[:3, 3]
        mine = np.array([section.get(int(b)) == f"arm_{side}" for b in owner])
        out[mine & ((point - start) @ unit((joints[hand].world[:3, 3] - start)[None])[0] < _ELBOW)] = side
    return out


def _sleeve(count: int, tri: np.ndarray, material: Sequence[str], bare: str) -> np.ndarray:
    """Точки родного рукава: у него свой материал, без "hand" в имени"""
    out = np.zeros(count, bool)
    out[tri[["hand" not in name.lower() and name != bare for name in material]]] = True
    return out


def _inside(point: np.ndarray, tri: np.ndarray, sleeve: np.ndarray, above: Hits,
            ways: Sequence[np.ndarray], cloth, reach: np.ndarray, upper: np.ndarray) -> np.ndarray:
    """Сколько от точки под тканью до открытой руки, у открытой 0"""
    covered = np.isfinite(above.height)
    scrap = _scraps(point, tri[sleeve[tri].all(1)], covered, np.where(upper, _TORN, _SCRAP))
    hidden = covered | scrap | _specks(point, tri, covered)
    hole, edge = _gaps(point, tri[hidden[tri].all(1)], above.triangle, ways, cloth, reach)
    out = np.where(hidden, np.inf, 0.0)
    # Рукав держит у кромки только открытый рукав, а не близкая кожа: иначе
    # под чужой манжетой остаётся его кусок и прорывает её на сгибе. Щели в
    # клочках - та же неровная кромка
    if scrap.any():
        hole, edge = hole[~sleeve[edge]], edge[~sleeve[edge]]
    for group in (sleeve, ~sleeve):
        under, open_ = hidden & group, np.concatenate([point[~hidden & group], hole[group[edge]]])
        if under.any() and len(open_):
            out[under] = nearest(point[under], open_, 1)[1][:, 0]
    return out


def _opening(point: np.ndarray, depth: np.ndarray) -> np.ndarray:
    """Как высоко ткань висит вокруг руки. Широкая манжета тоже где-то лежит на
    запястье, но на согнутой кисти отходит и там"""
    out = np.zeros(len(point))
    known = np.flatnonzero(np.isfinite(depth))
    if len(known):
        for part, close, gap in around(point[known], _AROUND):
            out[known[part]] = np.where(gap < _AROUND ** 2, depth[known[close]], 0.0).max(1)
    return out


def _over(point: np.ndarray, ways: Sequence[np.ndarray], cloth, reach: np.ndarray) -> Tuple[Hits, np.ndarray]:
    """Ткань над точками и по какому из направлений она нашлась"""
    hits = [along(point, way, *cloth, reach, _OUTSIDE) for way in ways]
    way = np.argmin([hit.height for hit in hits], axis=0)
    return Hits(*(np.where(way.reshape(-1, *[1] * (a.ndim - 1)), b, a) for a, b in zip(*hits))), way


def _gaps(point: np.ndarray, tri: np.ndarray, under: np.ndarray, ways,
          cloth, reach: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Щели в ткани уже треугольника руки: концы ребра закрыты, а середина нет.
    Без них между ремнями браслета рука пропадала. Точки и вершины рядом"""
    edge = np.unique(np.sort(np.concatenate([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]]), axis=1), axis=0)
    edge = edge[under[edge[:, 0]] != under[edge[:, 1]]]      # под одним куском щели нет
    if not len(edge):
        return np.zeros((0, 3)), np.zeros(0, int)
    middle = point[edge].mean(1)
    found, _way = _over(middle, [unit(way[edge].sum(1)) for way in ways], cloth, reach[edge[:, 0]])
    open_ = np.flatnonzero(np.isinf(found.height))
    long = np.zeros(len(open_), bool)
    if len(open_):
        for part, _close, gap in around(middle[open_], _AROUND):
            long[part] = ((gap > _SLIT ** 2) & (gap < _AROUND ** 2)).any(1)
    return middle[open_[long]], edge[open_[long], 0]


def _scraps(point: np.ndarray, sleeve: np.ndarray, covered: np.ndarray, narrow: np.ndarray) -> np.ndarray:
    """Точки клочков родного рукава: манжета вещи чуть короче, и полоска его
    края торчит из-под неё. У кожи полоска бывает и по делу, под браслетом"""
    out = np.zeros(len(point), bool)
    bare = sleeve[~covered[sleeve].all(1)]
    if len(bare):
        at = bare.reshape(-1)
        gap = np.zeros(len(at))
        gap[~covered[at]] = nearest(point[at[~covered[at]]], point[covered], 1)[1][:, 0]
        owner = islands(point[at])
        wide = np.zeros(owner.max() + 1)
        np.maximum.at(wide, owner, gap)
        out[at[wide[owner] < narrow[at]]] = True
    return out & ~covered


def _specks(point: np.ndarray, tri: np.ndarray, covered: np.ndarray) -> np.ndarray:
    """Точки пятнышек, где перчатка чуть разошлась: на согнутом пальце из них
    торчала кожа"""
    out = np.zeros(len(point), bool)
    bare = tri[~covered[tri].all(1)].reshape(-1)
    if len(bare):
        owner = islands(point[bare])
        open_ = ~covered[bare]
        low, high = np.full((owner.max() + 1, 3), np.inf), np.full((owner.max() + 1, 3), -np.inf)
        np.minimum.at(low, owner[open_], point[bare[open_]])
        np.maximum.at(high, owner[open_], point[bare[open_]])
        out[bare[np.linalg.norm(high - low, axis=1)[owner] < _SPECK]] = True
    return out & ~covered


def _comes_out(point: np.ndarray, links: Sequence[Links], above: Hits, piece: Piece,
               joints: Mapping[int, Joint]) -> np.ndarray:
    """На сколько ещё утопить руку, чтобы и на согнутой кисти она была под
    тканью: треугольники ткани крупные, и гнётся она не так плавно"""
    out = np.zeros(len(point))
    index = {b: i for i, b in enumerate(joints)}
    corner = 3 * above.triangle[:, None] + np.arange(3)
    used, at = np.unique(corner, return_inverse=True)
    at = at.reshape(corner.shape)
    cloth = piece.position[used], piece.normal[used], *_table([piece.links[c] for c in used], index)
    mine = point, np.zeros_like(point), *_table(links, index)
    for pose in _bends(joints, index):
        seat, normal = skinned(pose, *cloth)
        surface = np.einsum("nk,nkc->nc", above.where, seat[at])
        facing = unit(np.einsum("nk,nkc->nc", above.where, normal[at]))
        height = ((surface - skinned(pose, *mine)[0]) * facing).sum(1)
        out = np.maximum(out, _MARGIN - height)
    return np.minimum(out, _DEEPEST)


def _table(links: Sequence[Links], index: Mapping[int, int]) -> Tuple[np.ndarray, np.ndarray]:
    """Веса таблицей: номера костей и доли"""
    bone = np.zeros((len(links), max(map(len, links), default=1)), int)
    weight = np.zeros(bone.shape)
    for i, own in enumerate(links):
        for k, (b, w) in enumerate(own):
            bone[i, k], weight[i, k] = index[b], w
    return bone, weight


def _bends(joints: Mapping[int, Joint], index: Mapping[int, int]) -> List[np.ndarray]:
    """Кисти согнуты в запястье и скручены вдоль руки: матрица на каждую кость"""
    out = [np.tile(np.eye(4), (len(joints), 1, 1)) for _ in range(6)]
    by_name = {j.name.lower(): b for b, j in joints.items()}
    for side in "lr":
        hand, arm = (by_name.get(f"bip_{part}_{side}") for part in ("hand", "lowerarm"))
        if hand is None or arm is None:
            continue
        centre = joints[hand].world[:3, 3]
        along_arm = unit((centre - joints[arm].world[:3, 3])[None])[0]
        across = unit(np.cross(along_arm, np.eye(3)[np.argmin(np.abs(along_arm))])[None])[0]
        moving = [index[b] for b in below(joints, [f"bip_hand_{side}"])]
        axes = np.array([along_arm, across, np.cross(along_arm, across)])
        for pose, axis in zip(out, (*axes, *-axes)):
            turn = np.eye(4)
            x, y, z = axis * np.sin(_BEND)
            c = np.cos(_BEND)
            turn[:3, :3] = c * np.eye(3) + (1 - c) * np.outer(axis, axis) + [[0, -z, y], [z, 0, -x], [-y, x, 0]]
            turn[:3, 3] = centre - turn[:3, :3] @ centre
            pose[moving] = turn
    return out


def _share(point: np.ndarray, covered: np.ndarray) -> np.ndarray:
    """Насколько точка принадлежит ткани: под ней 1, дальше убывает до 0"""
    share = covered.astype(float)
    if not covered.all():
        gap = nearest(point[~covered], point[covered], 1)[1][:, 0]
        share[~covered] = np.clip(1.0 - gap / _FADE, 0.0, 1.0)
    return share


def _even(size: np.ndarray, point: np.ndarray) -> np.ndarray:
    """Глубина вмятины без зубцов: у кромки соседние точки уходили то на юнит, то никуда"""
    if not len(size):
        return size
    high, out = np.empty(len(size)), np.empty(len(size))
    for part, close, gap in around(point, _DENT):
        high[part] = np.where(gap < _DENT ** 2, size[close], 0.0).max(1)
    for part, close, gap in around(point, _DENT):
        pull = np.where(gap < _DENT ** 2, np.exp(-gap * (2.0 / _DENT) ** 2), 0.0)
        out[part] = pull @ high[close] / pull.sum(1)
    return out


def _spread(sink: np.ndarray, point: np.ndarray, covered: np.ndarray, share: np.ndarray) -> None:
    """Край руки у кромки ткани сходит на нет, а не торчит зубцами"""
    bare = np.flatnonzero(~covered & (share > 0.0))
    if len(bare):
        rows, gap = nearest(point[bare], point[covered], 6)
        pull = 1.0 / np.maximum(gap, 0.05)
        around = (sink[covered][rows] * pull[:, :, None]).sum(1) / pull.sum(1, keepdims=True)
        sink[bare] = around * share[bare, None]


def _smooth(sink: np.ndarray, point: np.ndarray, rows: np.ndarray) -> None:
    """Соседние точки тонут вместе: тёмная кромка перчатки лежит на ней отдельной
    полоской и вылезала зубцами"""
    if not len(rows):
        return
    near, own = point[rows], sink[rows]
    for part, close, gap in around(near, BELL * _TOUCH):
        pull = np.exp(-gap / _TOUCH ** 2)
        sink[rows[part]] = pull @ own[close] / pull.sum(1, keepdims=True)


def _press(sink: np.ndarray, point: np.ndarray, tri: np.ndarray, away: np.ndarray, cloth) -> None:
    """Дожимает треугольники, что торчат из ткани между утопленными вершинами:
    у раструба перчатки соседние вершины тонут в разные стороны"""
    for _ in range(_PRESSES):
        if not len(tri):
            return
        place = np.einsum("wk,tkc->twc", _INNER, (point + sink)[tri])
        way = np.einsum("wk,tkc->twc", _INNER, away[tri]).reshape(-1, 3)
        # Глубже ткань уже с другой стороны пальца
        reach = np.minimum(np.linalg.norm(way, axis=1) * (1.0 - _THIN), _INSIDE)
        way, flat = unit(way), place.reshape(-1, 3)
        out = -along(flat, way, *cloth, reach, 0.0).height
        out[np.isinf(out)] = 0.0
        rows = np.flatnonzero(out)
        # Над верхним слоем ткани, а не между слоями манжеты
        out[rows[np.isfinite(along(flat[rows], way[rows], *cloth, 0.0, _OUTSIDE + _DEEPEST).height)]] = 0.0
        out = out.reshape(len(tri), -1).max(1)
        tri, out = tri[out > 0], out[out > 0]
        more = np.zeros(len(point))
        np.maximum.at(more, tri, (out + _MARGIN)[:, None])
        # За ось не продавить: рука вылезла бы с другой стороны
        left = np.linalg.norm(away, axis=1) * _THIN + (sink * unit(away)).sum(1)
        sink -= unit(away) * np.minimum(more, left.clip(0.0))[:, None]


def _under_cloth(own: np.ndarray, covered: np.ndarray, above: Hits, cloth: np.ndarray) -> np.ndarray:
    """Веса ткани в месте над каждой закрытой точкой, у открытых свои"""
    out = own.copy()
    corner = 3 * above.triangle[covered, None] + np.arange(3)
    out[covered] = np.einsum("nk,nkj->nj", above.where[covered], cloth[corner])
    return out


def _together(own: np.ndarray, cloth: np.ndarray, joints: Mapping[int, Joint]) -> np.ndarray:
    """1 - рука и ткань над ней на одном участке, 0 - кисть под манжетой, что
    держится за предплечье"""
    part = sections(joints)
    parts = np.array([[part.get(b) == name for b in joints] for name in set(part.values())], float)
    return np.minimum(own @ parts.T, cloth @ parts.T).sum(1)


def _alike(one: np.ndarray, other: np.ndarray, slides: np.ndarray) -> np.ndarray:
    """1 - оба веса на рукаве, что ездит сам, или оба нет. Иначе одно тянуло бы другое за собой"""
    return 1.0 - np.abs(one[:, slides].sum(1) - other[:, slides].sum(1))


def _with_cloth(point: np.ndarray, share: np.ndarray, covered: np.ndarray, own: np.ndarray,
                cloth: np.ndarray, together: np.ndarray, slides: np.ndarray) -> np.ndarray:
    """Веса руки у ткани: под ней рука гнётся вместе с ней, иначе на согнутом
    запястье край манжеты прорывается наружу"""
    change = (cloth - own) * together[:, None]
    bare = np.flatnonzero((share > 0.0) & ~covered)
    if len(bare):
        under = np.flatnonzero(covered)
        near, _gap = nearest(point[bare], point[under], 1)
        # Кубом: на открытой коже чужие веса видны складками
        near = under[near[:, 0]]
        change[bare] = change[near] * (share[bare] ** 3 * _alike(own[near], own[bare], slides))[:, None]
    return np.maximum(own + change, 0.0)
